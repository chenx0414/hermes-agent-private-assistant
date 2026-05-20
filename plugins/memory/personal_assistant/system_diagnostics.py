"""System diagnostics for Hermes Personal Assistant Memory.

Provides health checks, environment template generation, and usage guides.
Integrates with MCP tools (memory_system_health, memory_quick_setup, memory_guide)
and CLI (hermes personal_assistant diagnose).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CheckResult:
    """Result of a single health check."""

    status: str  # "ok" | "warning" | "error" | "disabled"
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SystemHealthReport:
    """Complete system health report."""

    status: str  # "healthy" | "degraded" | "critical"
    checks: dict[str, CheckResult] = field(default_factory=dict)
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": {
                name: {"status": c.status, "details": c.details}
                for name, c in self.checks.items()
            },
            "recommendations": self.recommendations,
        }


def mask_api_key(value: str | None) -> str:
    """Mask an API key, showing only first 6 and last 3 characters."""
    if not value:
        return ""
    if len(value) <= 9:
        return value
    return f"{value[:6]}...{value[-3:]}"


def _check_database(provider: Any) -> CheckResult:
    """Check database connectivity and basic health."""
    conn = getattr(provider, "_conn", None)
    storage_path = getattr(provider, "_storage_path", "unknown")

    if conn is None:
        return CheckResult(
            status="error",
            details={"path": storage_path, "error": "No database connection"},
        )

    try:
        cursor = conn.execute("SELECT 1")
        cursor.fetchone()
        # Get database file info
        details: dict[str, Any] = {"path": storage_path, "connected": True}
        try:
            cursor = conn.execute("PRAGMA journal_mode")
            row = cursor.fetchone()
            if row:
                details["journal_mode"] = row[0]
        except Exception:
            pass
        try:
            cursor = conn.execute("PRAGMA page_count")
            row = cursor.fetchone()
            if row:
                details["page_count"] = row[0]
        except Exception:
            pass
        return CheckResult(status="ok", details=details)
    except Exception as e:
        return CheckResult(
            status="error",
            details={"path": storage_path, "error": str(e)},
        )


def _check_fts(provider: Any) -> CheckResult:
    """Check FTS5 search index status."""
    available = getattr(provider, "_search_index_available", False)

    if available:
        details: dict[str, Any] = {"available": True}
        # Try to get document count
        try:
            fts_status = provider.get_fts_status()
            details["document_count"] = fts_status.get("document_count", 0)
        except Exception:
            details["document_count"] = "unknown"
        return CheckResult(status="ok", details=details)
    else:
        return CheckResult(
            status="error",
            details={"available": False, "error": "FTS5 index not available"},
        )


def _check_embeddings(provider: Any) -> CheckResult:
    """Check embedding/vector search status."""
    import os

    try:
        emb_status = provider.get_embedding_status()
    except Exception:
        return CheckResult(
            status="error",
            details={"error": "Failed to query embedding status"},
        )

    if not emb_status.get("enabled"):
        env = emb_status.get("environment", {})
        # Mask any API keys in environment details
        safe_env = {}
        for k, v in env.items():
            if "API_KEY" in k:
                safe_env[k] = mask_api_key(v)
            else:
                safe_env[k] = v
        return CheckResult(
            status="disabled",
            details={
                "reason": "Embeddings not enabled",
                "config": safe_env,
            },
        )

    if emb_status.get("provider_available"):
        return CheckResult(
            status="ok",
            details={
                "provider": emb_status.get("provider_name", "unknown"),
                "model": emb_status.get("model", "unknown"),
                "indexed_count": emb_status.get("semantic_index_count", 0),
            },
        )
    else:
        return CheckResult(
            status="warning",
            details={
                "provider": emb_status.get("provider_name", "unknown"),
                "reason": "Provider configured but not available",
                "how_to_fix": emb_status.get("how_to_enable", ""),
            },
        )


def _check_llm(provider: Any) -> CheckResult:
    """Check LLM client status."""
    try:
        llm_status = provider.get_llm_status()
    except Exception:
        return CheckResult(
            status="error",
            details={"error": "Failed to query LLM status"},
        )

    if not llm_status.get("enabled"):
        return CheckResult(
            status="disabled",
            details={
                "reason": "LLM not configured",
                "config": llm_status.get("environment", {}),
            },
        )

    if llm_status.get("client_available"):
        return CheckResult(
            status="ok",
            details={
                "provider": llm_status.get("provider", "unknown"),
                "model": llm_status.get("model", "unknown"),
                "client_type": llm_status.get("client_type", ""),
            },
        )
    else:
        return CheckResult(
            status="warning",
            details={
                "provider": llm_status.get("provider", "unknown"),
                "reason": "LLM client configured but not available",
                "how_to_fix": llm_status.get("how_to_enable", ""),
            },
        )


def _check_persona(provider: Any) -> CheckResult:
    """Check persona configuration."""
    active_key = getattr(provider, "_active_persona_key", None)

    if active_key:
        return CheckResult(
            status="ok",
            details={"active": active_key},
        )
    else:
        return CheckResult(
            status="disabled",
            details={"reason": "No persona active"},
        )


def _compute_overall_status(checks: dict[str, CheckResult]) -> str:
    """Compute overall system status from individual checks."""
    statuses = [c.status for c in checks.values()]

    if "error" in statuses:
        # Database error is critical; other errors cause degraded
        db_check = checks.get("database")
        if db_check and db_check.status == "error":
            return "critical"
        return "degraded"

    if all(s == "ok" for s in statuses):
        return "healthy"

    # Some components disabled or warning
    return "degraded"


def _generate_recommendations(
    checks: dict[str, CheckResult], provider: Any
) -> list[str]:
    """Generate actionable recommendations based on health check results."""
    recs: list[str] = []

    for name, check in checks.items():
        if name == "embeddings" and check.status == "disabled":
            recs.append(
                "启用语义搜索: 设置 LLM_PROVIDER 和对应的 API_KEY 环境变量后，"
                "嵌入功能将自动启用"
            )
        elif name == "embeddings" and check.status == "warning":
            recs.append(
                "嵌入提供者配置了但不可用，请检查 API 密钥和网络连接"
            )
        elif name == "llm" and check.status == "disabled":
            recs.append(
                "启用智能记忆提取: export LLM_PROVIDER=minimax "
                "&& export MINIMAX_API_KEY=sk-cp-..."
            )
        elif name == "llm" and check.status == "warning":
            recs.append(
                "LLM 提供者配置了但不可用，将降级为正则提取。"
                "检查 API 密钥和网络。"
            )
        elif name == "persona" and check.status == "disabled":
            recs.append(
                "设一个人设以获得更好体验: /persona set intern 适合工作, "
                "/persona set ai_companion 适合日常聊天"
            )
        elif name == "fts_index" and check.status == "error":
            recs.append(
                "FTS5 全文索引不可用。尝试重建: "
                "重启 Hermes 或删除数据库后重新初始化"
            )

    return recs


def run_health_check(provider: Any) -> SystemHealthReport:
    """Run a comprehensive health check on the memory system.

    Args:
        provider: PersonalAssistantProvider instance (or compatible mock).

    Returns:
        SystemHealthReport with status and per-component details.
    """
    checks: dict[str, CheckResult] = {}

    checks["database"] = _check_database(provider)
    checks["fts_index"] = _check_fts(provider)
    checks["embeddings"] = _check_embeddings(provider)
    checks["llm"] = _check_llm(provider)
    checks["persona"] = _check_persona(provider)

    overall = _compute_overall_status(checks)
    recommendations = _generate_recommendations(checks, provider)

    return SystemHealthReport(
        status=overall,
        checks=checks,
        recommendations=recommendations,
    )


# =============================================================================
# Environment Template Generation
# =============================================================================

_ENV_TEMPLATES: dict[str, str] = {
    "minimax": (
        "# Hermes Personal Assistant Memory — Minimax 配置\n"
        "export LLM_PROVIDER=minimax\n"
        "export MINIMAX_API_KEY=sk-cp-your-key-here\n"
        "# 嵌入会自动使用 Minimax API\n"
        "# export HERMES_EMBEDDING_PROVIDER=auto\n"
        "# export HERMES_EMBEDDING_ENABLED=true\n"
    ),
    "deepseek": (
        "# Hermes Personal Assistant Memory — DeepSeek 配置\n"
        "export LLM_PROVIDER=deepseek\n"
        "export DEEPSEEK_API_KEY=sk-fc-your-key-here\n"
        "# 嵌入会自动使用 DeepSeek API\n"
        "# export HERMES_EMBEDDING_PROVIDER=auto\n"
        "# export HERMES_EMBEDDING_ENABLED=true\n"
    ),
    "ollama": (
        "# Hermes Personal Assistant Memory — Ollama 本地配置\n"
        "export LLM_PROVIDER=ollama\n"
        "export LLM_BASE_URL=http://localhost:11434\n"
        "export LLM_MODEL=qwen2.5:7b\n"
        "# 注意: Ollama 不支持远程嵌入，将使用 fake 嵌入\n"
    ),
}


def generate_env_template(provider: str | None = None) -> str:
    """Generate shell environment variable template.

    Args:
        provider: Specific provider to generate for, or None for all.

    Returns:
        Shell-formatted export commands.
    """
    if provider and provider in _ENV_TEMPLATES:
        return _ENV_TEMPLATES[provider]

    # Generate for all known providers
    header = (
        "# ============================================================\n"
        "# Hermes Personal Assistant Memory — 环境变量配置模板\n"
        "# 复制需要的部分到 ~/.bashrc / ~/.zshrc 或 ~/.hermes/env\n"
        "# ============================================================\n\n"
    )
    parts = [header]

    parts.append("# --- 推荐: Minimax ---")
    parts.append(_ENV_TEMPLATES["minimax"])

    parts.append("# --- 备选: DeepSeek ---")
    parts.append(_ENV_TEMPLATES["deepseek"])

    parts.append("# --- 本地: Ollama ---")
    parts.append(_ENV_TEMPLATES["ollama"])

    parts.append(
        "# --- 高级选项 ---\n"
        "# HERMES_EMBEDDING_PROVIDER=auto    # auto/minimax/deepseek/fake/disabled\n"
        "# HERMES_EMBEDDING_ENABLED=true     # 启用/禁用语义搜索\n"
        "# HERMES_EMBEDDING_MODEL=           # 覆盖默认嵌入模型\n"
    )

    return "\n".join(parts)


# =============================================================================
# Usage Guide Generation
# =============================================================================

def build_system_config(provider: Any) -> dict[str, Any]:
    """Build a system configuration snapshot from the provider.

    Returns a dict suitable for feeding to generate_usage_guide().
    """
    import json as json_module

    config: dict[str, Any] = {}

    # LLM status
    try:
        llm_status = provider.get_llm_status()
        config["llm_enabled"] = llm_status.get("enabled", False)
        config["llm_provider"] = llm_status.get("provider", "none")
    except Exception:
        config["llm_enabled"] = False
        config["llm_provider"] = "none"

    # Embeddings status
    try:
        emb_status = provider.get_embedding_status()
        config["embeddings_enabled"] = emb_status.get("enabled", False)
        config["embeddings_provider"] = emb_status.get("provider_name", "disabled")
    except Exception:
        config["embeddings_enabled"] = False
        config["embeddings_provider"] = "disabled"

    # Persona status
    config["persona_active"] = getattr(provider, "_active_persona_key", None) is not None
    config["persona_key"] = getattr(provider, "_active_persona_key", None)

    # FTS status
    config["fts_available"] = getattr(provider, "_search_index_available", False)

    # Total memories
    try:
        stats_raw = provider.handle_tool_call("personal_assistant", {
            "action": "stats",
            "locale": "zh",
        })
        stats = json_module.loads(stats_raw)
        config["total_memories"] = stats.get("total_facts", 0)
    except Exception:
        config["total_memories"] = 0

    return config


def generate_usage_guide(topic: str, config: dict[str, Any]) -> str:
    """Generate a personalized usage guide based on current configuration.

    Args:
        topic: Guide topic — "quickstart", "personas", "training", "search", "all"
        config: Current system configuration dict with keys:
            - llm_enabled, llm_provider
            - embeddings_enabled, embeddings_provider
            - persona_active, persona_key
            - fts_available
            - total_memories

    Returns:
        Guide text in Chinese (or bilingual).
    """
    if topic == "quickstart":
        return _guide_quickstart(config)
    elif topic == "personas":
        return _guide_personas(config)
    elif topic == "training":
        return _guide_training(config)
    elif topic == "search":
        return _guide_search(config)
    elif topic == "all":
        parts = [
            _guide_quickstart(config),
            _guide_personas(config),
            _guide_search(config),
            _guide_training(config),
        ]
        return "\n\n---\n\n".join(parts)
    else:
        return _guide_quickstart(config)


def _guide_quickstart(config: dict[str, Any]) -> str:
    lines = [
        "## 快速开始",
        "",
        "私人助理记忆系统让你拥有跨会话的长期记忆。以下是基本用法：",
        "",
        "### 1. 添加记忆",
        "直接告诉 Hermes 关于你的事实，它会自动保存：",
        '- "我喜欢用 Python 写后端" → 自动保存为技能偏好',
        '- "我的女朋友叫 Emma" → 自动创建人物档案',
        '- "这个项目用 pytest 跑测试" → 自动保存为项目约定',
        "",
        "也可以手动通过 MCP 工具添加：",
        "  memory_add(content_en=\"User prefers dark mode\", category_code=\"preference\")",
        "",
        "### 2. 搜索记忆",
        "问 Hermes 关于你的事情，它会先搜索记忆再回答：",
        '- "我女朋友喜欢吃什么？" → 从私人记忆回答',
        '- "我之前用什么工具部署的？" → 从项目记忆回答',
        "",
        "### 3. 管理记忆",
        "列出所有记忆：memory_list()",
        "更新记忆：memory_update(fact_id=\"...\", content_en=\"...\")",
        "删除记忆：memory_remove(fact_id=\"...\")",
        "",
    ]

    # Add config-specific guidance
    if not config.get("llm_enabled"):
        lines.extend([
            "### 启用智能记忆提取（推荐）",
            "当前 LLM 未配置。启用后，Hermes 会更准确地理解你的话并提取关键事实。",
            "",
            "```bash",
            "export LLM_PROVIDER=minimax",
            "export MINIMAX_API_KEY=sk-cp-your-key",
            "# 重启 Hermes 后生效",
            "```",
            "",
        ])

    if not config.get("embeddings_enabled"):
        lines.extend([
            "### 启用语义搜索",
            "当前嵌入未配置。启用后可以按意义搜索而不仅仅是关键词匹配。",
            "嵌入会自动使用与 LLM 相同的提供者。",
            "",
        ])

    if not config.get("persona_active"):
        lines.extend([
            "### 设置人设（建议）",
            "人设决定了 Hermes 的记忆关注点和回复风格：",
            "- 工作场景：`/persona set intern`",
            "- 日常聊天：`/persona set ai_companion`",
            "- 生活管家：`/persona set life_manager`",
            "",
        ])

    return "\n".join(lines)


def _guide_personas(config: dict[str, Any]) -> str:
    active = config.get("persona_key", "none")
    lines = [
        "## 人设系统指南",
        "",
        "人设决定了记忆系统关注哪些信息、如何回答你的问题。",
        "",
        "### 三个内置人设",
        "",
        "| 人设 | 关注点 | 适合场景 |",
        "|------|--------|----------|",
        "| `intern` | 项目、工具、工作流、约定 | 写代码、技术问题 |",
        "| `life_manager` | 日程、习惯、健康、任务 | 规划、提醒、日常管理 |",
        "| `ai_companion` | 情感、关系、偏好、生活 | 闲聊、情感支持 |",
        "",
        f"### 当前状态: {'已激活 ' + active if active != 'none' and active else '未设置'}",
        "",
        "### 常用命令",
        "```bash",
        "/persona list              # 列出所有人设",
        "/persona set intern        # 切换到实习生",
        "/persona status            # 查看当前人设和配置",
        "/persona style ai_companion --tone 温柔 --user-address 阿策  # 自定义风格",
        "/persona preview intern    # 预览人设的 system prompt",
        "```",
        "",
        "### 自定义人设",
        "```bash",
        "/persona create --key my_coach --name \"我的教练\"",
        "/persona style my_coach --tone 严厉 --user-address 学员",
        "```",
        "",
    ]
    return "\n".join(lines)


def _guide_training(config: dict[str, Any]) -> str:
    lines = [
        "## 批量训练指南",
        "",
        "从历史资料（日记、聊天记录、项目文档）批量提取记忆。",
        "",
        "### 扫描目录",
        "```bash",
        "# 扫描日记目录，提取人物和事件",
        "hermes personal_assistant train scan ~/Documents/diary --mode diary --use-llm",
        "",
        "# 扫描项目文档",
        "hermes personal_assistant train scan ~/project --mode project",
        "```",
        "",
        "### 查看训练结果",
        "```bash",
        "hermes personal_assistant train report   # 查看上次扫描报告",
        "hermes personal_assistant train candidates  # 查看待确认的记忆候选",
        "```",
        "",
        "### 应用训练结果",
        "```bash",
        "hermes personal_assistant train apply     # 应用已确认的记忆",
        "hermes personal_assistant train rollback  # 回滚上次训练",
        "```",
        "",
        "### MCP 工具",
        "- `memory_train_scan(path=\"/path/to/dir\", mode=\"diary\")`",
        "- `memory_train_report()`",
        "- `memory_train_apply()`",
        "",
    ]
    return "\n".join(lines)


def _guide_search(config: dict[str, Any]) -> str:
    embeddings_info = ""
    if config.get("embeddings_enabled"):
        embeddings_info = (
            f"语义搜索已启用 (提供者: {config.get('embeddings_provider', 'unknown')})。"
            f"你的查询会同时使用关键词和语义匹配。"
        )
    else:
        embeddings_info = (
            "当前仅使用全文搜索 (FTS5)。启用语义搜索可获得更好的结果："
            "设置 LLM_PROVIDER 和对应 API key 即可自动启用。"
        )

    lines = [
        "## 搜索指南",
        "",
        embeddings_info,
        "",
        "### 搜索类型",
        "",
        "1. **全文搜索 (FTS5)**: 按关键词匹配，支持中英文混合查询",
        "2. **语义搜索**: 按意义匹配，即使没有相同关键词也能找到相关记忆",
        "3. **混合检索 (RRF)**: 融合全文 + 语义 + 类别过滤的结果",
        "",
        "### 搜索技巧",
        "",
        "- 用自然语言问：\"我女朋友喜欢什么？\" 而不是 \"女朋友 喜欢\"",
        "- 精准查询用人物名：\"Emma 在做什么项目？\"",
        "- 关系查询：\"我和段勇什么关系？\"",
        "",
        "### MCP 工具",
        "```",
        "memory_search(query=\"Python\", locale=\"zh\")",
        "memory_list(category=\"preference\")",
        "```",
        "",
        "### CLI 命令",
        "```bash",
        "hermes personal_assistant search --query \"跑步\" --locale zh",
        "hermes personal_assistant list",
        "hermes personal_assistant stats",
        "```",
        "",
    ]
    return "\n".join(lines)


# =============================================================================
# Formatting Functions
# =============================================================================

def format_health_report_text(report: SystemHealthReport) -> str:
    """Format health report as plain text (for CLI default output)."""
    status_labels = {
        "ok": "OK",
        "warning": "WARN",
        "error": "ERR",
        "disabled": "OFF",
    }

    symbols = {
        "ok": "[OK]",
        "warning": "[WARN]",
        "error": "[ERR]",
        "disabled": "[OFF]",
    }

    lines = [
        "Hermes Personal Assistant Memory System — Health Report",
        "=" * 60,
        "",
    ]

    for name, check in report.checks.items():
        sym = symbols.get(check.status, "[???]")
        label_map = {
            "database": "Database",
            "fts_index": "FTS Index",
            "embeddings": "Embeddings",
            "llm": "LLM",
            "persona": "Persona",
        }
        display = label_map.get(name, name.replace("_", " ").title())
        detail_str = ", ".join(f"{k}={v}" for k, v in check.details.items()
                              if k not in ("path", "connected", "available"))
        if detail_str:
            lines.append(f"  {display:15s} {sym:6s} ({detail_str})")
        else:
            lines.append(f"  {display:15s} {sym:6s}")

    lines.append("")
    status_display = {
        "healthy": "HEALTHY",
        "degraded": "DEGRADED",
        "critical": "CRITICAL",
    }
    lines.append(f"System Status: {status_display.get(report.status, report.status.upper())}")

    if report.recommendations:
        lines.append("")
        lines.append("Recommendations:")
        for i, rec in enumerate(report.recommendations, 1):
            lines.append(f"  {i}. {rec}")

    return "\n".join(lines)


def format_health_report_json(report: SystemHealthReport) -> str:
    """Format health report as JSON string."""
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


def format_health_report_markdown(report: SystemHealthReport) -> str:
    """Format health report as Markdown."""
    lines = [
        "# Hermes Personal Assistant Memory — Health Report",
        "",
        f"**System Status: {report.status.upper()}**",
        "",
        "| Component | Status | Details |",
        "|-----------|--------|---------|",
    ]

    for name, check in report.checks.items():
        label_map = {
            "database": "Database",
            "fts_index": "FTS Index",
            "embeddings": "Embeddings",
            "llm": "LLM",
            "persona": "Persona",
        }
        display = label_map.get(name, name)
        detail_str = ", ".join(
            f"{k}={v}" for k, v in check.details.items()
            if k not in ("path", "connected", "available", "how_to_fix")
        )
        lines.append(f"| {display} | {check.status} | {detail_str} |")

    if report.recommendations:
        lines.append("")
        lines.append("## Recommendations")
        for rec in report.recommendations:
            lines.append(f"- {rec}")

    return "\n".join(lines)
