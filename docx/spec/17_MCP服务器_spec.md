# MCP 服务器 - 功能规范 (Item 17)

## 概述
将个人助理记忆系统暴露为 MCP stdio JSON-RPC 服务器，7 个工具。

## 实现
- `mcp_server.py` — MCP JSON-RPC 服务器（stdio 传输）
- 7 个工具：memory_list, memory_add, memory_search, memory_persona_list, memory_persona_set, memory_persona_style, memory_stats
- 错误消息已清理（不泄露内部异常）

## 测试
- 模块加载验证；服务器入口点无法单元测试（stdio 循环）
