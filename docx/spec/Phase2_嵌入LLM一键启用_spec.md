# Phase 2: 嵌入 + LLM 一键启用 Spec

## 1. 概述

当前问题：向量储存/检索和外部 LLM 调用功能已构建完成，但用户不知道如何启用。需要让这些功能"开箱即用"——自动检测可用服务、清晰的配置引导、透明的状态展示。

## 2. 嵌入提供者增强

### 2.1 新增 MinimaxEmbeddingProvider

使用 Minimax API 的真实嵌入服务。

```python
class MinimaxEmbeddingProvider:
    """Minimax embedding provider via Anthropic-compatible embeddings endpoint.

    Endpoint: {base_url}/embeddings
    Auth: Bearer token from MINIMAX_API_KEY
    Model: MiniMax-M2.7-highspeed (same as chat model)
    """

    name: str = "minimax"
    model: str = "MiniMax-M2.7-highspeed"

    def __init__(self, api_key: str, base_url: str, timeout_seconds: float = 5.0):
        ...

    def is_available(self) -> bool:
        ...

    def embed_texts(self, texts: list[str], *, timeout_seconds=None) -> list[EmbeddingResult]:
        """
        POST {base_url}/embeddings
        Body: {"model": self.model, "input": texts}
        Returns: List of EmbeddingResult with normalized vectors
        """
        ...
```

**关键设计决策：**
- Minimax 嵌入端点与 Anthropic 兼容 API 不同，使用 `/embeddings` 端点
- 但认证方式相同（Bearer token），所以可复用 API key
- L2 归一化后存储，与现有 `serialize_float32_l2` 兼容

### 2.2 新增 DeepSeekEmbeddingProvider

```python
class DeepSeekEmbeddingProvider:
    """DeepSeek embedding provider via Anthropic-compatible endpoint.

    Endpoint: {base_url}/embeddings
    Auth: Bearer token from DEEPSEEK_API_KEY
    Model: deepseek-v4-flash
    """

    name: str = "deepseek"
    model: str = "deepseek-v4-flash"
```

### 2.3 增强 OpenAICompatibleEmbeddingProvider

重命名现有 `OpenAICompatibleEmbeddingProvider` 为更通用的实现，并添加可配置的 dim 参数和更详细的错误日志（不泄露 key）。

### 2.4 嵌入提供者自动检测与降级链

在 `build_embedding_provider()` 中实现自动检测：

```python
def build_embedding_provider(config: EmbeddingConfig) -> EmbeddingProvider:
    """Build best available embedding provider with auto-detection."""

    # 1. If provider is explicitly set (not "auto"), use it
    if config.provider and config.provider != "auto":
        return _build_specific_provider(config)

    # 2. Auto-detect: try providers in order of preference
    for provider_name in ["minimax", "deepseek", "fake"]:
        provider = _try_build_provider(provider_name, config)
        if provider and provider.is_available():
            return provider

    # 3. Ultimate fallback
    return DisabledEmbeddingProvider()
```

**降级链 (preference order):**
1. **minimax** — if `MINIMAX_API_KEY` is set
2. **deepseek** — if `DEEPSEEK_API_KEY` is set (but no Minimax key)
3. **fake** — deterministic testing provider, always available
4. **disabled** — absolute fallback, returns empty results

**同步策略：**
- 当 LLM 已配置（如 LLM_PROVIDER=minimax）时，嵌入自动使用同一提供者
- 当用户同时设置了多个 API key 时，按优先级选择
- 启动时打印嵌入提供者选择信息（不泄露 API key）

### 2.5 嵌入端点要求

不同提供者对嵌入端点有不同要求。需要注意：

| 提供者 | 端点 | 认证 | 请求格式 | 响应格式 |
|--------|------|------|----------|----------|
| minimax | `{base}/embeddings` | Bearer token | `{model, input: [...]}` | `{data: [{embedding: [...]}]}` |
| deepseek | `{base}/embeddings` | Bearer token | `{model, input: [...]}` | `{data: [{embedding: [...]}]}` |
| openai_compat | `{base}/embeddings` | Bearer token | `{model, input: [...]}` | `{data: [{embedding: [...]}]}` |
| fake | N/A | N/A | N/A | Deterministic keyword vectors |

由于前三者都使用 OpenAI-compatible `/embeddings` 格式，可以统一实现。

## 3. LLM 客户端增强

### 3.1 LLM 自动检测

在 `create_llm_client()` 中增加自动检测逻辑：

```python
def create_llm_client() -> LLMClient | None:
    """Create LLM client based on environment variables. Auto-detect if not set."""

    provider = os.environ.get("LLM_PROVIDER", "").lower()

    if not provider:
        # Auto-detect: check each provider's API key
        for candidate in ["minimax", "deepseek", "ollama"]:
            cfg = DEFAULT_PROVIDERS.get(candidate, {})
            api_key_env = cfg.get("api_key_env", "")
            if api_key_env and os.environ.get(api_key_env):
                provider = candidate
                break

    if not provider:
        return None

    return _create_client_for_provider(provider)
```

### 3.2 LLM 配置信息暴露

在 Provider 上新增方法：

```python
def get_llm_status(self) -> dict:
    """Return LLM configuration and availability status."""
    return {
        "provider": self._llm_provider_name,
        "model": self._llm_model,
        "available": self._llm_client is not None and self._llm_client.is_available(),
        "configured_via": "env:LLM_PROVIDER" if os.environ.get("LLM_PROVIDER") else "auto-detected",
        "api_key_set": bool(os.environ.get(f"{self._llm_provider_name.upper()}_API_KEY")),
    }
```

### 3.3 环境变量模板生成

```python
def generate_env_template(providers: list[str] | None = None) -> str:
    """Generate shell environment variable template.

    If providers is None, generate for all known providers.
    """
    ...
```

输出示例：
```bash
# Hermes Personal Assistant Memory — Environment Configuration
# Copy to ~/.hermes/env or export in your shell profile

# LLM Provider (choose one):
export LLM_PROVIDER=minimax
export MINIMAX_API_KEY=sk-cp-your-key-here

# Alternative providers:
# export LLM_PROVIDER=deepseek
# export DEEPSEEK_API_KEY=sk-fc-your-key-here

# Embeddings (uses same provider as LLM by default):
# export HERMES_EMBEDDING_PROVIDER=auto     # auto-detect (default)
# export HERMES_EMBEDDING_ENABLED=true       # enabled by default

# Local models:
# export LLM_PROVIDER=ollama
# export LLM_BASE_URL=http://localhost:11434
```

## 4. 状态透明度

### 4.1 启动日志

Provider.initialize() 时输出简洁状态：

```
[Hermes Memory] DB ✓  FTS ✓  Embeddings: minimax ✓  LLM: minimax ✓  Persona: ai_companion
```

### 4.2 Health Check 集成

将嵌入和 LLM 状态检查整合到 `memory_system_health`：
- 每个组件检测：配置是否完整、API key 是否设置、连接是否可用
- 连接性检查使用短超时（2秒），避免启动延迟
- 连接失败不视作致命错误——降级为 `degraded`

### 4.3 Dashboard 增强（可选）

在 Dashboard HTML 添加"系统状态"面板，显示：
- 各组件红/黄/绿状态指示灯
- 最近活动统计
- 配置建议

## 5. 实现文件清单

### 修改文件
- `plugins/memory/personal_assistant/embeddings.py`
  - 新增 `MinimaxEmbeddingProvider`
  - 新增 `DeepSeekEmbeddingProvider`
  - 更新 `build_embedding_provider()` 支持 auto-detection
  - 更新 `EmbeddingConfig` 默认值：`provider="auto"`

- `plugins/memory/personal_assistant/llm_client.py`
  - 更新 `create_llm_client()` 支持 auto-detection
  - 新增 `get_llm_config_info()` 返回配置来源

- `plugins/memory/personal_assistant/provider.py`
  - 更新 `initialize()` 使用新的 auto-detection
  - 输出简洁启动状态日志

## 6. 验证清单

- [ ] `MinimaxEmbeddingProvider` 单元测试（mock API）
- [ ] `DeepSeekEmbeddingProvider` 单元测试（mock API）
- [ ] Auto-detection 单元测试（各种环境变量组合）
- [ ] 降级链测试（minimax → deepseek → fake → disabled）
- [ ] LLM auto-detection 测试
- [ ] 环境变量模板生成测试
- [ ] 嵌入 endpoint 请求格式验证
- [ ] API key 不泄露验证（检查日志输出）
