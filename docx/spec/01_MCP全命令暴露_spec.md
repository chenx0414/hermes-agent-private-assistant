# MCP 服务器全命令暴露 - 功能规范 (Item 1)

## 概述
当前 MCP 服务器仅暴露 7 个工具，但 CLI 和 Provider 已支持 40+ 操作。需要将所有 CLI 命令暴露为 MCP 工具，确保 Hermes 能够通过 MCP 协议完全操作私人助理记忆系统的所有功能。

## 现状分析

### 已暴露的 MCP 工具（7 个）
- memory_list - 列出所有记忆
- memory_add - 添加记忆
- memory_search - 搜索记忆
- memory_persona_list - 列出人设
- memory_persona_set - 设置人设
- memory_persona_style - 更新人设风格
- memory_stats - 记忆统计

### Provider 已支持但 MCP 未暴露的动作（30+ 个）
#### 记忆 CRUD
- update - 更新记忆
- remove - 删除记忆
- suggest - 主动建议
- evolve - 记忆演化

#### 人物管理
- person_add - 添加人物
- person_list - 列出人物
- person_show - 查看人物详情

#### 机会管理
- opportunity_list - 列出机会
- opportunity_scan - 扫描机会
- opportunity_dismiss - 忽略机会
- opportunity_snooze - 延后机会
- opportunity_accept - 接受机会
- opportunity_complete - 完成机会
- opportunity_action_plan - 规划动作
- opportunity_action_list - 列出动作
- opportunity_action_confirm - 确认动作
- opportunity_action_execute - 执行动作
- opportunity_action_cancel - 取消动作

#### 人设管理（补充）
- persona_get - 获取人设详情
- persona_create - 创建自定义人设
- persona_delete - 删除自定义人设
- persona_preview - 预览人设注入
- persona_reset - 重置人设
- persona_status - 人设状态

#### 训练管理
- train_scan - 扫描训练
- train_report - 训练报告
- train_apply - 应用训练
- train_rollback - 回滚训练
- train_status - 训练状态
- train_list - 列出训练
- train_candidates - 列出候选
- train_candidate_approve - 批准候选
- train_candidate_reject - 拒绝候选
- train_candidate_edit - 编辑候选
- train_candidate_reset - 重置候选

### 缺失的系统诊断工具
- memory_system_status - 系统状态诊断（嵌入/LMM/机会发现是否启用，如何配置）

## 设计方案

### 1. 新增 MCP 工具列表（约 30 个）

每个工具对应一个已存在的 provider action，工具参数与 CLI 参数一一对应。

### 2. 新增系统诊断工具 `memory_system_status`

返回当前系统的完整状态，包括：
- 嵌入向量是否启用、当前提供商、维度
- LLM 语义提取是否启用、当前提供商、模型
- 机会发现系统是否启用、最近触发时间
- 人设系统状态（当前人设、可用人设列表）
- 记忆统计摘要
- FTS 索引状态
- 语义索引状态

### 3. 新增系统帮助工具 `memory_help`

返回所有可用命令的分类列表和使用说明，让 Hermes 了解完整功能。

## 实现方案

### 修改文件
- `plugins/memory/personal_assistant/mcp_server.py` — 核心修改

### 工具命名规范
- `memory_<action>` — 记忆 CRUD 操作
- `memory_person_<action>` — 人物管理
- `memory_opportunity_<action>` — 机会管理
- `memory_persona_<action>` — 人设管理
- `memory_train_<action>` — 训练管理
- `memory_system_<action>` — 系统诊断

### Handler 模式
每个新工具复用现有的 provider.handle_tool_call() 接口，通过 action 参数路由到对应的 _action_ 方法。Handler 函数负责：
1. 从 MCP 参数映射到 provider action 参数
2. 调用 provider.handle_tool_call("memory", {"action": "...", ...})
3. 返回 JSON 结果

## 测试方案

### 新增测试文件
- `tests/plugins/memory/test_mcp_server_full.py` — 全面 MCP 工具测试

### 测试覆盖
1. **工具列表完整性** — 验证所有 37+ 工具都在 TOOLS 中注册
2. **Handler 存在性** — 验证每个工具都有对应的 handler
3. **参数传递正确性** — 验证 MCP 参数正确映射到 provider action
4. **错误处理** — 验证未知工具返回正确错误码
5. **system_status** — 验证系统状态工具返回完整信息
6. **memory_help** — 验证帮助工具返回完整命令列表

## 验收标准
1. MCP 服务器暴露所有 37+ 个工具
2. 每个工具都有对应的 handler 实现
3. 所有新增工具的单元测试通过
4. system_status 工具返回完整的系统状态信息
5. memory_help 工具返回分类完整的使用说明
6. 现有 1513 个测试不受影响
