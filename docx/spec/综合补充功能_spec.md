# 记忆流去重 - 功能规范 (Item 3)

## 概述
增强记忆存储功能，检测重复记忆并在检测到时以带时间戳的新版本更新现有记忆流，而非创建重复条目。

## 架构
- Jaccard 相似度检测器：比较新内容与现有流版本
- 当相似度 > 0.7 时标记为重复
- 如果检测到重复，创建一个带有 `is_dedup_update: true` 元数据的新版本
- 如果未检测到重复，正常创建新流

## 实现
- Provider: `_check_content_dedup()` 方法（Jaccard 词集比较）
- 重复内容以新版本添加到同一流上，避免重复
- 子串包含检测用于完全包含

## 测试
- 已测试：唯一内容无去重、相似内容合并、不同类别单独存储

---

# 原始对话归档 - 功能规范 (Item 4)

## 概述
自动将所有原始用户/助手消息和工具调用结果存储到本地 SQLite，为所有记忆操作提供 ground truth。

## 架构
- `conversation_logs` SQLite 表（012_conversation_logs.sql）
- 字段：session_id、turn_number、role、content、tool_name、tool_call_id、metadata_json
- 使用 role CHECK 约束（user、assistant、tool、system）

## 实现
- Provider: `_log_conversation_turn(role, content, ...)` 
- 在 `sync_turn()` 中自动调用
- 长内容截断为 8000 字符
- 非致命——归档失败不会中断正常操作

## 测试
- 已测试：用户/工具消息存储、长内容截断、禁用模式跳过

---

# 会话记忆注入 - 功能规范 (Item 5)

## 概述
在每次会话开始时自动注入最近记忆和摘要，使得 Agent 无需任何设置即可了解用户基本信息。

## 架构
- Provider: `_get_recent_context(limit=5)` 从对话日志中获取最近上下文
- `system_prompt_block()` 在系统提示中注入 `<recent-context>` 块
- 最近对话在注入前反转顺序并截断

## 实现
- 最近 N 条消息从 conversation_logs 获取
- 每条消息截断为 200 字符
- 格式化为 `<recent-context>` XML 块

## 测试
- 已测试：无日志时为空、上下文包含对话内容、注入到系统提示块中

---

# 向量存储启用 - 功能规范 (Item 12)

## 概述
启用默认的向量/语义索引，替换之前的 opt-in 行为，使语义搜索开箱即用。

## 架构
- `HERMES_EMBEDDING_ENABLED` 现在默认为 "true"（之前为 "false"）
- Fake embedding provider 用于测试/默认使用
- 生产环境可配置外部嵌入 API

## 实现
- 在 provider.py 中将默认值从 "false" 改为 "true"
- 更新测试以显式设置 "false" 来测试禁用行为
- 外部嵌入提供商通过环境变量配置

## 测试
- 已更新：`test_semantic_index_disabled_by_default` → `test_semantic_index_can_be_disabled`
- 已更新：E2E 和 provider 测试中的显式禁用标志

---

# MCP 服务器 - 功能规范 (Item 17)

## 概述
将个人助理记忆系统作为 MCP 服务器暴露，使任何 MCP 客户端（Claude Code、Codex、OpenClaw 等）都能使用完整功能。

## 架构
- 基于 stdio 的 JSON-RPC MCP 服务器
- 7 个工具：memory_list、memory_add、memory_search、memory_persona_list、memory_persona_set、memory_persona_style、memory_stats
- Provider 单例模式实现跨请求状态共享

## 实现
- `mcp_server.py`：通过 stdio 的 MCP JSON-RPC 服务器
- 协议版本：2024-11-05
- 错误处理：捕获异常，记录日志，返回通用错误消息

## 安全
- 错误消息经过清理——不会泄露内部异常
- 无身份验证（本地 stdio 通信）

## 测试
- 通过模块导入验证——服务器入口点无法进行单元测试（stdio 循环）

---

# 安装脚本 - 功能规范 (Item 20)

## 概述
一个脚本即可在新机器上安装完整的 Hermes 个人助理记忆系统。

## 步骤
1. 检查 Python >= 3.11
2. 创建 Hermes 主目录结构
3. 通过 uv 或 pip 安装依赖
4. 初始化 SQLite 数据库（schema + 测试数据）
5. 创建环境配置模板
6. 验证安装

## 测试
- 通过 shellcheck 验证脚本语法
- 数据库初始化通过 Python 内联验证
