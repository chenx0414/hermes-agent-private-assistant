# 主动机会发现触发透明度 - 功能规范 (Item 4)

## 概述
当前主动机会发现系统的触发条件不明确。用户和 Hermes 不知道：
1. 机会发现何时触发
2. 触发后会发现什么
3. 最近一次触发的时间和结果

需要提供清晰的状态诊断工具，让机会发现的触发机制透明化。

## 设计方案

### 1. 新增 MCP 工具 `memory_opportunity_status`
返回机会发现系统的完整状态：
- 系统是否启用
- 触发条件说明（何时触发）
- 最近一次触发时间
- 最近发现的机会数
- 当前活跃机会列表摘要
- 触发历史（最近 5 次）

### 2. 新增 Provider 方法 `get_opportunity_status()`
在 provider.py 中新增方法，集中收集机会系统状态信息。

### 3. 触发条件文档化
在 system_status 和 opportunity_status 中明确说明：
- 触发时机：每次 add/update 记忆后自动触发
- 手动触发：opportunity_scan
- 评分阈值：不同触发源的评分阈值

## 实现文件
- `plugins/memory/personal_assistant/provider.py` — 新增 get_opportunity_status()
- `plugins/memory/personal_assistant/mcp_server.py` — 新增 handler 和 tool
- `tests/plugins/memory/test_mcp_server_full.py` — 新增测试

## 验收标准
1. memory_opportunity_status 返回完整的机会系统状态
2. 触发条件清晰可读
3. Hermes 可以回答"机会发现什么时候触发"这个问题
4. 所有新增测试通过
