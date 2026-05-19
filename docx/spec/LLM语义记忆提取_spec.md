# LLM 增强语义记忆提取 - 功能规范

## 概述
接入外部 LLM API（Minimax、DeepSeek、本地 Ollama），使用 LLM 进行语义记忆提取和摘要，增强现有基于正则表达式的学习系统。

## API 端点

| 提供商 | 请求地址 | 模型名称 | 协议 |
|--------|---------|---------|------|
| Minimax | `https://api.minimaxi.com/anthropic` | `MiniMax-M2.7-highspeed` | Anthropic Messages API |
| DeepSeek | `https://api.deepseek.com/anthropic` | `deepseek-v4-flash` | Anthropic Messages API |
| Ollama | `http://localhost:11434/api/chat` | 可配置 | Ollama Chat API |

## 架构

```
learning.py (现有) ──→ RegexExtractor (现有)
                  ──→ LLMExtractor (新增)
                         ├── AnthropicCompatibleClient (Minimax, DeepSeek)
                         └── OllamaClient
```

## 功能需求

### F1: LLM 客户端抽象
- 统一的 `LLMClient` 协议/基类
- `AnthropicCompatibleClient`: 使用 `anthropic` SDK 通过自定义 base_url 连接 Minimax/DeepSeek
- `OllamaClient`: 使用 `requests` 调用 Ollama Chat API
- 工厂函数根据配置选择客户端

### F2: 语义记忆提取
- 从对话上下文中提取结构化记忆事实
- 输出格式: `[{content_zh, content_en, category_code, confidence, subject_kind, evidence_text}]`
- Prompt 设计: 系统提示定义提取规则 + 用户消息包含对话内容
- 失败时降级到现有正则提取器

### F3: 记忆摘要
- 对多条现有记忆进行摘要合并
- 去重检测: 当发现重复记忆时合并为带时间属性的记忆流
- 输出格式: `{merged_content_zh, merged_content_en, original_ids}`

### F4: 配置
- 通过环境变量或配置文件选择 LLM 提供商和模型
- `LLM_PROVIDER=minimax|deepseek|ollama|none`
- `LLM_MODEL` 覆盖默认模型
- `LLM_API_KEY` API 密钥
- `LLM_BASE_URL` 自定义 base URL (用于兼容 API)

### F5: 与现有系统集成
- `learning.py` 的 `extract_facts()` 添加 `use_llm` 参数
- 当 LLM 不可用时自动降级到正则提取器
- LLM 提取结果与正则提取结果合并去重

## 测试要求
- LLM 客户端单元测试 (mock API 响应)
- 提取器集成测试 (使用真实 API 或 mock)
- 降级行为测试 (LLM 不可用时)
- Prompt 模板测试

## 参考实现
- Hindsight: Pydantic 结构化提取 + 指数退避重试
- Mem0: 简单 JSON 输出 + MD5 去重
- Claude-Mem: 子进程 Agent + XML 解析
