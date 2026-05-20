# 会话记忆注入 - 功能规范 (Item 5)

## 概述
每次 session 开始时自动注入最近记忆/摘要（Neural Memory "surface" 功能）。

## 实现
- `provider.py:_get_recent_context()` — 从 conversation_logs 获取最近 N 条消息
- `system_prompt_block()` 注入 `<recent-context>` XML 块
- 每条消息截断为 200 字符，限制 5 条

## 测试
- `test_personal_assistant_memory_stream.py::TestRecentContext`
