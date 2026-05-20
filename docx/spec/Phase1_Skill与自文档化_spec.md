# Phase 1: Skill 增强 + 记忆系统自文档化 Spec

## 1. 概述

让 Hermes Agent 自己深入理解私人助理记忆系统，成为"原生大脑"。通过 Skill 更新、MCP 诊断工具和 CLI 自诊断命令，使 Hermes 能够自查、自诊、自愈。

## 2. Skill 文件更新

### 2.1 文件：`skills/productivity/personal-assistant-memory/SKILL.md`

在现有 SKILL.md 基础上新增以下章节：

#### 2.1.1 Session Startup Protocol（会话启动自查协议）

```
## Session Startup Protocol

At the start of every session, before answering the user's first message:

1. Call `memory_system_health` via MCP to check system status
2. If embedding is disabled: inform the user they can enable semantic search via config
3. If LLM is not configured: inform the user they can enable smart memory extraction
4. If persona is not set: suggest using a persona for better interaction

Do NOT interrupt the user with this information unless:
- The user's first message relates to personal/private facts
- The system is in a critically degraded state
- The user explicitly asks about memory capabilities
```

#### 2.1.2 Configuration Guide Protocol（配置引导协议）

```
## Configuration Guide Protocol

When the user asks "how to enable X" or the system detects missing configuration:

### LLM (Smart Memory Extraction)
Required env vars: `LLM_PROVIDER=minimax` (or deepseek/ollama) + `MINIMAX_API_KEY=sk-...`
Verify with: `memory_llm_status`
After setting: restart session, LLM will auto-detect

### Embeddings (Semantic Search)
Required: embeddings use the SAME provider as LLM. If `LLM_PROVIDER=minimax`, embeddings auto-configure.
Verify with: `memory_embedding_status`
Quick enable: call `memory_quick_setup` MCP tool

### Personas
Set with: `/persona set life_manager --default`
List with: `/persona list`
Preview with: `/persona preview intern`
```

#### 2.1.3 Enhanced Write Rules（增强写入规则）

```
## Enhanced Write Rules

### Auto-Save Triggers (save without asking)
- User explicitly states a fact: "I like Python", "My girlfriend is Emma"
- User corrects a previous fact: "No, actually..."
- User shares biographical information: "I work at...", "I live in..."

### Ask-Before-Save Triggers (confirm with user)
- Ambiguous relationships: "I just met Xiao Wang"
- Potentially temporary: "I'm trying out Vim this week"
- Uncertain attribution: unclear if fact is about user or someone else

### Never-Save Triggers
- Assistant's own reasoning, plans, or guesses
- Temporary task state or progress
- Raw tool output not confirmed as fact
- Emotional expressions without factual content: "I'm tired today"
```

#### 2.1.4 Enhanced Person Recognition（人物识别增强）

```
## Enhanced Person Recognition

When processing conversations, use context cues to identify person references:

### Context Tracking
- Track the "focus person" across conversation turns
- If turn N mentions "she" and turn N-1 established a female person, attribute accordingly
- If ambiguous, resolve by asking: "Did you mean Emma or someone else?"

### Scene Grouping (TencentDB L2 inspired)
- Group related facts about the same person within a session
- When a person is mentioned multiple times, link facts into a "scene"
- Use scene context to improve retrieval: "what did we discuss about Emma last time?"

### Alias Discovery
- Auto-detect new aliases: "my boss" → resolve to known person or create new
- "那个后端" → check if matches known person with backend context
- Cross-reference with Chinese/English name pairs
```

## 3. MCP 诊断工具

### 3.1 memory_system_health

全系统健康检查，返回每个子系统的状态。

```json
{
  "name": "memory_system_health",
  "description": "检查私人助理记忆系统的全面健康状态",
  "inputSchema": {
    "type": "object",
    "properties": {},
    "required": []
  }
}
```

**返回结构：**
```json
{
  "status": "healthy",       // healthy | degraded | critical
  "checks": {
    "database": {
      "status": "ok",
      "details": {"path": "~/.hermes/...", "size": "2.3MB", "wal_enabled": true}
    },
    "fts_index": {
      "status": "ok",
      "details": {"documents": 1234, "last_sync": "2026-05-20T10:00:00"}
    },
    "embeddings": {
      "status": "ok",        // ok | degraded | disabled
      "details": {"provider": "minimax", "model": "MiniMax-M2.7-highspeed", "dim": 1536}
    },
    "llm": {
      "status": "ok",
      "details": {"provider": "minimax", "model": "MiniMax-M2.7-highspeed", "available": true}
    },
    "persona": {
      "status": "ok",
      "details": {"active": "ai_companion", "has_custom_style": true}
    },
    "recent_activity": {
      "conversations_today": 5,
      "facts_extracted_today": 12,
      "last_sync_time": "2026-05-20T10:30:00"
    }
  },
  "recommendations": []
}
```

**健康状态判定：**
- `healthy`: 所有核心组件正常（DB + FTS + 至少 fake embeddings）
- `degraded`: 部分增强功能不可用（如真实 embeddings 配置但连接失败）
- `critical`: 数据库不可用或损坏

### 3.2 memory_quick_setup

一键配置向导。

```json
{
  "name": "memory_quick_setup",
  "description": "快速配置记忆系统组件",
  "inputSchema": {
    "type": "object",
    "properties": {
      "component": {
        "type": "string",
        "description": "要配置的组件：llm, embeddings, persona, all",
        "enum": ["llm", "embeddings", "persona", "all"]
      },
      "provider": {
        "type": "string",
        "description": "LLM/嵌入提供者：minimax, deepseek, ollama"
      },
      "persona_key": {
        "type": "string",
        "description": "人设 key：ai_companion, life_manager, intern"
      }
    }
  }
}
```

**返回结构：**
```json
{
  "configured": ["embeddings", "llm"],
  "next_steps": [
    "设置环境变量: export MINIMAX_API_KEY=sk-cp-...",
    "重启 Hermes 会话以生效"
  ],
  "env_template": "export MINIMAX_API_KEY=your_key_here\nexport LLM_PROVIDER=minimax\n..."
}
```

### 3.3 memory_guide

根据当前配置状态生成个性化使用指南。

```json
{
  "name": "memory_guide",
  "description": "根据当前配置生成个性化的记忆系统使用指南",
  "inputSchema": {
    "type": "object",
    "properties": {
      "topic": {
        "type": "string",
        "description": "指南主题：quickstart, personas, training, search, all",
        "enum": ["quickstart", "personas", "training", "search", "all"]
      }
    }
  }
}
```

## 4. CLI 自诊断命令

### 4.1 `hermes personal_assistant diagnose`

```bash
hermes personal_assistant diagnose              # 标准输出
hermes personal_assistant diagnose --json       # JSON 输出
hermes personal_assistant diagnose --markdown   # Markdown 报告
hermes personal_assistant diagnose --verbose    # 详细模式
```

输出示例（标准模式）：
```
Hermes Personal Assistant Memory System - Health Report
========================================================

Database    ✓ OK  (~/.hermes/plugins/personal_assistant/profile.db, 2.3MB, WAL)
FTS Index   ✓ OK  (1234 documents, last sync: 2026-05-20 10:00)
Embeddings  ✓ OK  (provider: minimax, model: MiniMax-M2.7-highspeed, dim: 1536)
LLM         ✓ OK  (provider: minimax, model: MiniMax-M2.7-highspeed)
Persona     ✓ OK  (active: ai_companion, custom style: yes)

System Status: HEALTHY
Recent: 5 conversations today, 12 facts extracted

Recommendations:
  (none - system is optimally configured)
```

## 5. system_diagnostics.py 模块

新建 `plugins/memory/personal_assistant/system_diagnostics.py`，作为诊断逻辑的集中模块。

```python
@dataclass
class SystemHealthReport:
    status: str  # "healthy" | "degraded" | "critical"
    checks: dict[str, CheckResult]
    recommendations: list[str]

@dataclass
class CheckResult:
    status: str  # "ok" | "warning" | "error" | "disabled"
    details: dict[str, Any]

def run_health_check(provider: PersonalAssistantProvider) -> SystemHealthReport:
    """Run full system health check."""
    ...

def generate_env_template(provider: str) -> str:
    """Generate environment variable template for the given provider."""
    ...

def generate_usage_guide(topic: str, config: dict) -> str:
    """Generate personalized usage guide based on current config."""
    ...
```

## 6. 实现注意事项

1. **MCP 工具命名**：遵循已有约定 `memory_<category>_<action>`，即 `memory_system_health`、`memory_quick_setup`、`memory_guide`
2. **SKILL.md 协议**：遵循现有 "协议" 风格（Tool Priority / Read Workflow / Write Rules 等）
3. **向后兼容**：所有现有 MCP 工具签名不变
4. **无外部依赖**：诊断功能仅依赖标准库 + 内部模块
5. **API Key 掩码**：输出中的 API Key 显示为 `sk-cp-...cAE`（前6后3）

## 7. 测试清单

- [ ] `system_diagnostics.py` 单元测试（覆盖率 95%+）
- [ ] 3 个新 MCP 工具的集成测试
- [ ] CLI `diagnose` 命令测试（text/json/markdown 输出格式）
- [ ] Skill 协议在真实 Hermes 会话中的端到端验证
- [ ] 降级状态测试（DB 不可用、嵌入不可用、LLM 不可用）
