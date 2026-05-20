# 原始对话归档 - 功能规范 (Item 4)

## 概述
自动存储所有用户/助手消息和工具调用结果到 SQLite，作为记忆 ground truth。

## 实现
- `012_conversation_logs.sql` — 表定义（session_id, turn_number, role, content, tool_name, tool_call_id, metadata_json）
- `provider.py:_log_conversation_turn()` — 存储单条消息
- `provider.py:_init_conversation_log()` — schema 初始化
- 长内容截断为 8000 字符
- `sync_turn()` 中自动调用

## 测试
- `test_personal_assistant_memory_stream.py::TestConversationLog`
