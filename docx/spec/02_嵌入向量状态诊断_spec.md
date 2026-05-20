# 嵌入向量状态诊断与配置 - 功能规范 (Item 2)

## 概述
当前嵌入向量的启用方法不清晰。用户和 Hermes 都难以查明是否启用了向量查询，也不知道如何启用。需要提供清晰的状态诊断工具和配置能力。

## 现状问题
1. **状态不可见**：没有专门的 MCP 工具让 Hermes 查询嵌入向量状态
2. **配置不透明**：环境变量 `HERMES_EMBEDDING_ENABLED` 和 `HERMES_EMBEDDING_PROVIDER` 的配置方式没有文档化在工具中
3. **运行时不可切换**：无法在运行时动态启用/禁用嵌入向量

## 设计方案

### 1. 新增 MCP 工具 `memory_embedding_status`
返回嵌入向量的完整状态：
- 是否启用
- 当前提供商名称和类型
- 模型名称和维度
- 提供商是否可用（is_available 检查）
- 语义索引是否存在
- 相关环境变量状态
- 详细的启用/禁用方法说明

### 2. 新增 Provider 方法 `get_embedding_status()`
在 provider.py 中新增方法，集中收集嵌入向量状态信息。

### 3. 增强 `memory_system_status`
在已有的 system_status 中链接到 embedding_status 详情。

## 实现文件
- `plugins/memory/personal_assistant/mcp_server.py` — 新增 handler 和 tool
- `plugins/memory/personal_assistant/provider.py` — 新增 get_embedding_status()
- `tests/plugins/memory/test_mcp_server_full.py` — 新增测试

## 验收标准
1. memory_embedding_status 返回完整且清晰的嵌入向量状态
2. 状态中包含明确的启用/禁用说明
3. Hermes 可以通过该工具了解当前嵌入向量配置
4. 所有新增测试通过
