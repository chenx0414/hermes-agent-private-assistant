# 主动机会动作闭环 Spec

## 1. 背景

当前 `personal_assistant` 已经具备 **主动机会发现系统**：

```text
长期记忆流 / 当前工具能力 / 时间 / 会话上下文
        ↓
Opportunity Detectors
        ↓
memory_opportunities
        ↓
suggest / opportunity_list / prefetch
```

它已经能发现并持久化这类机会：

```text
capability_gap      -> 用户有日程/外部系统需求，但缺少对应工具
habit_automation    -> 用户有重复习惯，可建议自动化
forgotten_intent    -> 用户说过计划，但长期无后续
progress_check      -> 用户有目标/项目，但进度长期未更新
```

但当前系统仍停留在：

```text
发现机会 -> 给出建议 -> 用户自己理解和处理
```

下一阶段要补齐的是：

```text
发现机会 -> 生成可执行动作 -> 用户确认 -> 执行/降级/记录结果
```

这就是 **主动机会动作闭环**。

它不是新的 detector，也不是新的记忆源，而是 `memory_opportunities` 之后的执行编排层：

```text
Opportunity
  -> OpportunityActionPlanner
  -> OpportunityAction
  -> confirmation prompt
  -> OpportunityActionExecutor
  -> action status / opportunity status
```

---

## 2. 一句话目标

为 `personal_assistant` 新增一个 **Opportunity Action Layer**，把已发现的机会转换成可确认、可执行、可追踪的动作，并在执行后更新机会和动作状态。

MVP 支持四类动作闭环：

```text
capability_gap
  -> setup_capability / explain_setup

habit_automation
  -> create_automation_plan / create_automation

forgotten_intent
  -> ask_followup / create_reminder_plan

progress_check
  -> ask_progress / create_checkpoint_plan
```

最终体验示例：

```text
Hermes:
我注意到你每周日晚都会创建周记。
我可以帮你创建一个每周日晚的提醒。

可执行动作：
1. 创建自动化计划：每周日晚提醒创建周记

是否执行？

用户:
执行

Hermes:
已记录该机会为 accepted，并生成自动化计划。
当前缺少 automation.create 能力，所以我还不能直接创建 cron。
建议启用自动化能力后继续执行。
```

---

## 3. 非目标

MVP 不做以下事情：

1. 不让 detector 直接执行动作。
2. 不绕过用户确认执行任何副作用。
3. 不直接调用外部日历、邮件、GitHub、消息发送等高风险工具。
4. 不实现完整自然语言命令执行系统。
5. 不把所有 opportunity 都自动转成 action；低分、过期、dismissed、snoozed 机会不生成可执行动作。
6. 不引入远程队列或后台 worker。
7. 不新增 TUI/GUI。
8. 不依赖 embedding。
9. 不把执行日志写成长期事实，除非用户明确要求记录。
10. 不破坏现有 `suggest`、`opportunity_list`、`opportunity_accept`、`opportunity_complete` 的兼容语义。

MVP 允许：

```text
本地数据库写入 action 状态
生成本地计划
生成确认文案
在能力可用时调用低/中风险本地动作
能力缺失时返回 needs_setup
```

---

## 4. 核心原则

### 4.1 Detector 只发现，不执行

`OpportunityDetector` 的职责保持不变：

```text
memory streams -> OpportunityCandidate
```

它可以填充：

```text
suggested_action
action_level
action_payload
required_capabilities
missing_capabilities
```

但不能：

```text
调用工具
创建 automation
写日历
发消息
改文件
修改 opportunity/action 状态
```

### 4.2 Action 是机会的执行投影

`Opportunity` 是“我发现了一个值得处理的机会”。

`OpportunityAction` 是“这个机会可以怎样处理”。

一个 opportunity 可以有多个 action：

```text
capability_gap: calendar.write missing
  -> explain_setup
  -> setup_capability
  -> create_todo_to_setup

habit_automation: weekly journal
  -> create_automation_plan
  -> create_automation
  -> snooze_suggestion
```

MVP 默认每条 opportunity 生成 1 个 recommended action，后续可扩展为多动作列表。

### 4.3 用户确认是执行边界

动作分为两步：

```text
plan action
  -> 只生成 action 记录和确认文案

execute action
  -> 只有用户确认后才执行
```

任何 level >= 2 的动作必须显式确认。

确认来源可以是：

```text
tool action: opportunity_action_confirm
CLI command: opportunities action confirm <action_id>
自然语言: 先不做 / 执行 / 稍后提醒
```

自然语言确认的解析可以后续增强；MVP 只要求 tool/CLI 显式确认。

### 4.4 能力缺失不是失败

如果动作需要能力但当前缺失：

```text
required_capabilities = ["automation.create"]
missing_capabilities = ["automation.create"]
```

执行结果不应是普通 `failed`，而应是：

```text
needs_setup
```

并返回：

```text
需要配置什么能力
为什么需要
配置后可以继续做什么
当前已生成什么本地计划
```

### 4.5 状态必须可审计

系统要能回答：

```text
这个动作从哪个 opportunity 来？
用户什么时候确认？
执行时调用了什么能力？
执行是否成功？
失败原因是什么？
是否产生了外部副作用？
是否已完成 opportunity？
```

因此需要单独的 `memory_opportunity_actions` 表。

---

## 5. 用户场景

### 5.1 能力缺口：会议与日历工具

已有记忆：

```text
明天上午十点有会议
```

机会：

```text
opportunity_type = capability_gap
missing_capabilities = ["calendar.write"]
suggested_action = "setup_capability"
```

动作计划：

```text
action_type = setup_capability
required_capabilities = ["calendar.write"]
status = planned
execution_mode = explain_only
```

用户确认后：

```text
如果没有 calendar.write:
  action.status = needs_setup
  opportunity.status = accepted
  返回配置建议

如果已有 calendar.write:
  MVP 仍不直接写日历
  action.status = blocked
  reason = external_side_effect_not_supported_in_mvp
```

MVP 不写真实日历。

### 5.2 习惯自动化：每周日晚周记

已有记忆：

```text
每周日晚创建周记
周日晚上整理一周工作
```

机会：

```text
opportunity_type = habit_automation
suggested_action = "create_recurring_automation"
required_capabilities = ["automation.create"]
```

动作计划：

```text
action_type = create_automation
title = 每周日晚提醒创建周记
schedule_hint = weekly sunday evening
payload = {
  "prompt": "提醒用户创建周记并整理一周工作",
  "schedule": {
    "frequency": "weekly",
    "day_of_week": "sunday",
    "time_of_day": "evening"
  }
}
```

用户确认后：

```text
如果 automation.create 可用:
  调用 automation adapter 创建任务
  action.status = completed
  opportunity.status = completed

如果 automation.create 缺失:
  action.status = needs_setup
  opportunity.status = accepted
  返回需要启用自动化能力
```

### 5.3 遗忘提醒：健身计划

已有记忆：

```text
我打算下周开始健身
```

两周后无后续：

```text
opportunity_type = forgotten_intent
suggested_action = "ask_followup_or_create_reminder"
```

动作计划：

```text
action_type = ask_followup
level = 1
payload = {
  "question": "你之前提到想开始健身，现在还要继续这个计划吗？"
}
```

用户确认后：

```text
ask_followup:
  action.status = completed
  opportunity.status = shown 或 accepted

create_reminder_plan:
  只生成本地提醒计划
  不直接创建外部提醒
```

### 5.4 进度追踪：论文目标

已有记忆：

```text
3 个月内完成论文
```

两周无进展更新：

```text
opportunity_type = progress_check
suggested_action = "ask_progress"
```

动作计划：

```text
action_type = ask_progress
payload = {
  "question": "论文目标已有一段时间没有更新，当前进度如何？",
  "followup_options": [
    "记录当前进展",
    "分解下一步任务",
    "稍后提醒"
  ]
}
```

执行后：

```text
如果用户回复进展:
  由现有自动记忆链路写入 progress/project 记忆
  action.status = completed
  opportunity.status = completed 或 snoozed
```

---

## 6. 架构设计

### 6.1 新增模块

建议新增 4 个文件：

```text
plugins/memory/personal_assistant/opportunity_actions.py
plugins/memory/personal_assistant/opportunity_action_repository.py
plugins/memory/personal_assistant/opportunity_action_planner.py
plugins/memory/personal_assistant/opportunity_action_executor.py
```

职责：

```text
opportunity_actions.py
  数据模型、枚举、状态机、校验函数

opportunity_action_repository.py
  SQLite 持久化和状态更新

opportunity_action_planner.py
  Opportunity -> OpportunityActionCandidate

opportunity_action_executor.py
  OpportunityAction -> ExecutionResult
```

如果实现时文件过碎，可合并为：

```text
opportunity_actions.py
opportunity_action_repository.py
```

但不要继续把主体逻辑塞进 `provider.py`。

### 6.2 现有模块变更

```text
provider.py
  初始化 action repository/planner/executor
  新增 tool actions
  对接 opportunity_accept / opportunity_complete

opportunities.py
  只做轻量 formatter 扩展
  不承载执行逻辑

capabilities.py
  扩展 capability -> action adapter 映射

cli.py
  新增 opportunities action 子命令

get_tool_schemas()
  增加 action enum 和参数 schema
```

### 6.3 数据流

```text
用户显式询问建议 / prefetch 注入 opportunity
        ↓
用户选择一个 opportunity
        ↓
opportunity_action_plan
        ↓
OpportunityActionPlanner 根据 opportunity 生成 action
        ↓
返回 confirmation_prompt
        ↓
用户确认
        ↓
opportunity_action_execute
        ↓
Executor 检查状态、风险、能力
        ↓
执行 / needs_setup / blocked / failed
        ↓
写 memory_opportunity_actions
        ↓
更新 memory_opportunities 状态
```

---

## 7. 数据模型

### 7.1 新表：memory_opportunity_actions

新增迁移：

```text
plugins/memory/personal_assistant/008_memory_opportunity_actions.sql
```

Schema：

```sql
CREATE TABLE IF NOT EXISTS memory_opportunity_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,
    opportunity_id INTEGER NOT NULL,

    action_key TEXT NOT NULL,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned',

    title TEXT NOT NULL,
    description TEXT NOT NULL,
    confirmation_prompt TEXT NOT NULL,

    risk_level TEXT NOT NULL DEFAULT 'low',
    action_level INTEGER NOT NULL DEFAULT 1,
    execution_mode TEXT NOT NULL DEFAULT 'local_plan',

    required_capabilities_json TEXT NOT NULL DEFAULT '[]',
    available_capabilities_json TEXT NOT NULL DEFAULT '[]',
    missing_capabilities_json TEXT NOT NULL DEFAULT '[]',

    arguments_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    error_json TEXT NOT NULL DEFAULT '{}',

    planned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    confirmed_at TEXT,
    started_at TEXT,
    completed_at TEXT,
    failed_at TEXT,
    cancelled_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
    FOREIGN KEY(opportunity_id) REFERENCES memory_opportunities(id)
);
```

索引：

```sql
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_opportunity_actions_owner_key
ON memory_opportunity_actions(owner_user_id, action_key);

CREATE INDEX IF NOT EXISTS idx_memory_opportunity_actions_opportunity_status
ON memory_opportunity_actions(opportunity_id, status);

CREATE INDEX IF NOT EXISTS idx_memory_opportunity_actions_owner_status
ON memory_opportunity_actions(owner_user_id, status, updated_at DESC);
```

### 7.2 action_key

`action_key` 必须稳定，避免重复生成动作：

```text
<opportunity_id>:<action_type>:<payload_hash>
```

例如：

```text
42:create_automation:sha1:7f3a2c91
```

payload hash 只基于稳定字段：

```text
action_type
opportunity_key
normalized arguments
required_capabilities
```

不要包含：

```text
created_at
updated_at
score
文案标点
```

### 7.3 action status

合法状态：

```text
planned       已生成，未确认
confirmed     用户已确认，尚未开始
running       正在执行
needs_setup   缺少能力，无法执行但可继续
blocked       策略禁止执行
completed     执行完成
failed        执行失败
cancelled     用户取消
expired       机会过期或动作过期
```

状态流转：

```text
planned -> confirmed
planned -> cancelled
planned -> expired

confirmed -> running
confirmed -> needs_setup
confirmed -> blocked
confirmed -> cancelled

running -> completed
running -> failed
running -> needs_setup
running -> blocked

needs_setup -> confirmed
needs_setup -> cancelled

failed -> confirmed
failed -> cancelled
```

禁止：

```text
completed -> running
cancelled -> running
expired -> running
blocked -> running
```

### 7.4 execution_mode

```text
explain_only
  只返回说明，不产生写入或外部副作用

local_plan
  只写 memory_opportunity_actions.result_json 中的计划

memory_write
  可写 personal_assistant 本地记忆，需要确认

automation_create
  创建自动化，必须有 automation.create 能力

external_tool
  外部工具调用，MVP 默认 blocked
```

MVP 允许：

```text
explain_only
local_plan
memory_write
automation_create 仅在明确 adapter 可用时开启
```

MVP 禁止：

```text
email.send
calendar.write
github.issue.create
shell.run
filesystem.write
```

这些能力可以返回 `blocked` 或 `needs_setup`，不能自动执行。

---

## 8. Python 数据模型

### 8.1 OpportunityActionCandidate

```python
@dataclass(frozen=True)
class OpportunityActionCandidate:
    action_key: str
    opportunity_id: int
    owner_user_id: int

    action_type: str
    title: str
    description: str
    confirmation_prompt: str

    risk_level: str = "low"
    action_level: int = 1
    execution_mode: str = "local_plan"

    required_capabilities: tuple[str, ...] = ()
    available_capabilities: tuple[str, ...] = ()
    missing_capabilities: tuple[str, ...] = ()

    arguments: Mapping[str, Any] = field(default_factory=dict)
```

### 8.2 OpportunityAction

```python
@dataclass(frozen=True)
class OpportunityAction:
    id: int
    owner_user_id: int
    opportunity_id: int

    action_key: str
    action_type: str
    status: str

    title: str
    description: str
    confirmation_prompt: str

    risk_level: str
    action_level: int
    execution_mode: str

    required_capabilities: tuple[str, ...]
    available_capabilities: tuple[str, ...]
    missing_capabilities: tuple[str, ...]

    arguments: Mapping[str, Any]
    result: Mapping[str, Any]
    error: Mapping[str, Any]

    planned_at: str
    confirmed_at: str | None
    started_at: str | None
    completed_at: str | None
    failed_at: str | None
    cancelled_at: str | None
```

### 8.3 OpportunityActionExecutionResult

```python
@dataclass(frozen=True)
class OpportunityActionExecutionResult:
    success: bool
    status: str
    message: str

    action_id: int
    opportunity_id: int

    result: Mapping[str, Any] = field(default_factory=dict)
    error: Mapping[str, Any] = field(default_factory=dict)
    missing_capabilities: tuple[str, ...] = ()
```

---

## 9. Action Planner

### 9.1 职责

`OpportunityActionPlanner` 输入一个 `Opportunity`，输出一个或多个 `OpportunityActionCandidate`。

它负责：

```text
选择 action_type
构造 arguments
构造 confirmation_prompt
计算 required/missing capabilities
设置 execution_mode
生成稳定 action_key
```

它不负责：

```text
执行工具
更新状态
写 result_json
直接修改 opportunity
```

### 9.2 planner 输入

```python
planner.plan(
    opportunity: Opportunity,
    capabilities: CapabilitySnapshot,
    locale: str = "zh",
) -> list[OpportunityActionCandidate]
```

### 9.3 planner 规则

#### capability_gap

如果：

```text
opportunity_type = capability_gap
missing_capabilities 非空
```

生成：

```text
action_type = setup_capability
execution_mode = explain_only
status = planned
required_capabilities = missing_capabilities
```

arguments：

```json
{
  "capabilities": ["calendar.write"],
  "setup_hints": {
    "calendar.write": "Configure a calendar integration with write access"
  },
  "source_opportunity_type": "capability_gap"
}
```

#### habit_automation

如果：

```text
opportunity_type = habit_automation
suggested_action in ["create_recurring_automation", "create_recurring_reminder"]
```

生成：

```text
action_type = create_automation
execution_mode = automation_create
required_capabilities = ["automation.create"]
```

arguments：

```json
{
  "automation_kind": "recurring_reminder",
  "title": "每周日晚提醒创建周记",
  "prompt": "提醒用户创建周记并整理一周工作",
  "schedule_hint": {
    "frequency": "weekly",
    "day_of_week": "sunday",
    "time_of_day": "evening"
  },
  "source_stream_ids": [12, 15]
}
```

如果 `automation.create` 缺失，仍然生成 action，但执行会进入 `needs_setup`。

#### forgotten_intent

生成：

```text
action_type = ask_followup
execution_mode = local_plan
required_capabilities = []
```

arguments：

```json
{
  "question": "你之前提到想开始健身，现在还要继续这个计划吗？",
  "followup_actions": [
    "record_progress",
    "create_reminder_plan",
    "dismiss"
  ]
}
```

#### progress_check

生成：

```text
action_type = ask_progress
execution_mode = local_plan
required_capabilities = []
```

arguments：

```json
{
  "question": "论文目标已有一段时间没有更新，当前进度如何？",
  "followup_actions": [
    "record_progress",
    "break_down_next_step",
    "snooze"
  ]
}
```

---

## 10. Action Executor

### 10.1 职责

`OpportunityActionExecutor` 输入一个已确认 action，输出执行结果。

执行前必须检查：

```text
action.status 是否允许执行
opportunity.status 是否仍有效
required_capabilities 是否可用
risk_level/action_level 是否允许
execution_mode 是否在 MVP 允许列表中
```

### 10.2 执行策略

#### explain_only

不调用任何工具。

结果：

```text
action.status = completed
opportunity.status = accepted
```

返回：

```json
{
  "success": true,
  "status": "completed",
  "message": "当前需要配置 calendar.write。配置后我可以帮你创建会议提醒。"
}
```

#### local_plan

写入 `result_json`：

```json
{
  "plan_created": true,
  "plan_type": "followup_question",
  "question": "论文目标已有一段时间没有更新，当前进度如何？"
}
```

结果：

```text
action.status = completed
opportunity.status = accepted 或 completed
```

对于 `ask_followup` / `ask_progress`，MVP 推荐：

```text
action.status = completed
opportunity.status = shown 或 accepted
```

如果用户在后续回复中提供进展，再由现有记忆链路决定是否 complete opportunity。

#### automation_create

执行前：

```text
如果 missing_capabilities 包含 automation.create:
  action.status = needs_setup
  opportunity.status = accepted
  不调用外部工具
```

如果可用：

```text
通过 adapter 创建自动化
action.status = completed
opportunity.status = completed
```

MVP 的 adapter 可以先抽象，不直接依赖 `codex_app.automation_update`：

```python
class AutomationAdapter(Protocol):
    def create_recurring(self, *, title: str, prompt: str, schedule_hint: Mapping[str, Any]) -> Mapping[str, Any]:
        ...
```

默认实现：

```text
NoopAutomationAdapter
  -> available = False
  -> returns needs_setup
```

测试中使用 fake adapter。

#### external_tool

MVP 默认：

```text
action.status = blocked
error.code = "external_tool_execution_not_supported"
```

不调用工具。

---

## 11. Repository API

### 11.1 OpportunityActionRepository

```python
class OpportunityActionRepository:
    def upsert_candidate(
        self,
        candidate: OpportunityActionCandidate,
    ) -> OpportunityAction:
        ...

    def get(self, action_id: int) -> OpportunityAction | None:
        ...

    def list_for_opportunity(
        self,
        opportunity_id: int,
        *,
        include_terminal: bool = True,
    ) -> list[OpportunityAction]:
        ...

    def list_active(
        self,
        owner_user_id: int,
        *,
        limit: int = 20,
    ) -> list[OpportunityAction]:
        ...

    def mark_confirmed(self, action_id: int) -> OpportunityAction:
        ...

    def mark_running(self, action_id: int) -> OpportunityAction:
        ...

    def mark_completed(
        self,
        action_id: int,
        *,
        result: Mapping[str, Any],
    ) -> OpportunityAction:
        ...

    def mark_needs_setup(
        self,
        action_id: int,
        *,
        missing_capabilities: Sequence[str],
        result: Mapping[str, Any],
    ) -> OpportunityAction:
        ...

    def mark_blocked(
        self,
        action_id: int,
        *,
        error: Mapping[str, Any],
    ) -> OpportunityAction:
        ...

    def mark_failed(
        self,
        action_id: int,
        *,
        error: Mapping[str, Any],
    ) -> OpportunityAction:
        ...

    def cancel(self, action_id: int) -> OpportunityAction:
        ...
```

### 11.2 状态更新规则

Repository 必须防止非法状态流转。

非法流转返回结构化错误：

```json
{
  "success": false,
  "error": {
    "code": "invalid_action_transition",
    "from": "completed",
    "to": "running"
  }
}
```

Provider 可把它转成 tool response。

### 11.3 事务

执行动作时涉及两张表：

```text
memory_opportunity_actions
memory_opportunities
```

必须在同一个事务内完成：

```text
mark action completed/needs_setup/failed
update opportunity accepted/completed
```

如果执行失败：

```text
action 进入 failed 或 blocked
opportunity 不应误标 completed
```

---

## 12. Provider Tool Actions

### 12.1 新增 action enum

`get_tool_schemas()` 中 `action.enum` 增加：

```text
opportunity_action_plan
opportunity_action_list
opportunity_action_confirm
opportunity_action_execute
opportunity_action_cancel
```

### 12.2 参数

新增 schema 参数：

```json
{
  "opportunity_id": {
    "type": "integer",
    "description": "Opportunity ID for planning actions"
  },
  "action_id": {
    "type": "integer",
    "description": "Opportunity action ID for confirmation/execution/cancel"
  },
  "action_type": {
    "type": "string",
    "description": "Optional action type filter"
  },
  "confirm": {
    "type": "boolean",
    "description": "Explicit user confirmation for executing an action"
  },
  "dry_run": {
    "type": "boolean",
    "description": "Plan or validate without executing"
  }
}
```

### 12.3 opportunity_action_plan

输入：

```json
{
  "action": "opportunity_action_plan",
  "opportunity_id": 42
}
```

输出：

```json
{
  "success": true,
  "opportunity_id": 42,
  "actions": [
    {
      "id": 7,
      "action_type": "create_automation",
      "status": "planned",
      "title": "每周日晚提醒创建周记",
      "confirmation_prompt": "是否创建每周日晚提醒你创建周记的自动化？",
      "required_capabilities": ["automation.create"],
      "missing_capabilities": ["automation.create"],
      "risk_level": "medium",
      "action_level": 2
    }
  ],
  "recommended_action_id": 7
}
```

### 12.4 opportunity_action_list

输入：

```json
{
  "action": "opportunity_action_list",
  "opportunity_id": 42
}
```

输出：

```json
{
  "success": true,
  "actions": [...]
}
```

### 12.5 opportunity_action_confirm

只确认，不执行。

输入：

```json
{
  "action": "opportunity_action_confirm",
  "action_id": 7,
  "confirm": true
}
```

输出：

```json
{
  "success": true,
  "action": {
    "id": 7,
    "status": "confirmed"
  }
}
```

如果 `confirm=false`：

```text
action.status = cancelled
opportunity.status 不变或 dismissed，按参数决定
```

MVP 默认只取消 action，不 dismiss opportunity。

### 12.6 opportunity_action_execute

必须要求显式 `confirm=true`，否则只返回确认提示。

输入：

```json
{
  "action": "opportunity_action_execute",
  "action_id": 7,
  "confirm": true
}
```

输出成功：

```json
{
  "success": true,
  "status": "completed",
  "message": "已创建自动化。",
  "action": {
    "id": 7,
    "status": "completed"
  },
  "opportunity": {
    "id": 42,
    "status": "completed"
  }
}
```

输出缺能力：

```json
{
  "success": false,
  "status": "needs_setup",
  "message": "当前缺少 automation.create，暂时不能直接创建自动化。",
  "missing_capabilities": ["automation.create"],
  "action": {
    "id": 7,
    "status": "needs_setup"
  },
  "setup_hints": {
    "automation.create": "Enable automation capabilities"
  }
}
```

输出 blocked：

```json
{
  "success": false,
  "status": "blocked",
  "error": {
    "code": "external_tool_execution_not_supported",
    "message": "MVP 不支持执行该外部动作。"
  }
}
```

### 12.7 opportunity_action_cancel

输入：

```json
{
  "action": "opportunity_action_cancel",
  "action_id": 7
}
```

输出：

```json
{
  "success": true,
  "action": {
    "id": 7,
    "status": "cancelled"
  }
}
```

---

## 13. CLI 集成

### 13.1 命令形态

沿用现有 `personal_assistant` CLI 插件入口。

新增：

```bash
hermes personal_assistant opportunities actions plan <opportunity-id>
hermes personal_assistant opportunities actions list [--opportunity-id ID]
hermes personal_assistant opportunities actions confirm <action-id>
hermes personal_assistant opportunities actions execute <action-id> [--yes]
hermes personal_assistant opportunities actions cancel <action-id>
```

如果当前 CLI 已采用扁平子命令，也可实现为：

```bash
hermes personal_assistant opportunity-action-plan <opportunity-id>
hermes personal_assistant opportunity-action-list
hermes personal_assistant opportunity-action-execute <action-id> --yes
```

但推荐层级式命令，因为动作属于 opportunities 子域。

### 13.2 CLI 规则

1. CLI 必须走 provider action，不直接写表。
2. `execute` 默认不执行，必须传 `--yes` 或交互确认。
3. CI 测试中不得依赖真实交互输入。
4. 缺能力时 CLI exit code 仍为 0，只展示 `needs_setup`，因为这是可预期业务结果。
5. 非法状态流转 exit code 为 1。

### 13.3 CLI 输出示例

```text
Action #7: 每周日晚提醒创建周记
Status: planned
Risk: medium
Requires: automation.create
Missing: automation.create

是否创建每周日晚提醒你创建周记的自动化？
```

执行后缺能力：

```text
Needs setup: automation.create
当前无法直接创建自动化。启用 automation.create 后可继续执行该动作。
```

---

## 14. 与现有 opportunity actions 的关系

当前 provider 已有：

```text
opportunity_accept
opportunity_complete
opportunity_dismiss
opportunity_snooze
```

这些是 **opportunity 状态管理 action**。

本 spec 新增的是 **opportunity action execution**：

```text
opportunity_action_plan
opportunity_action_confirm
opportunity_action_execute
```

两者关系：

```text
opportunity_accept
  -> 用户接受这个建议，但不一定执行具体动作

opportunity_action_execute
  -> 用户确认执行某个具体动作
```

MVP 可在 `opportunity_action_execute` 时自动调用 repository.accept(opportunity_id)，但不能让 `opportunity_accept` 自动执行动作。

---

## 15. 与动态记忆注入的关系

动态注入只展示机会和可能动作，不自动执行。

注入文本建议格式：

```text
Possible suggestions:
- [habit_automation] 你最近多次在周日晚创建周记。
  可执行动作：创建每周日晚提醒。
  若要执行，请使用 opportunity_action_plan / opportunity_action_execute。
```

不在注入文本里塞完整 JSON。

注入过滤规则保持：

```text
只注入与当前 query 相关的机会
每轮最多 1 条机会
低分机会不注入
dismissed/snoozed/completed 不注入
```

Action Layer 不改变 `prefetch()` 的主职责。

---

## 16. 能力与 Adapter

### 16.1 CapabilityRegistry

继续使用现有：

```text
CapabilityRegistry
CapabilitySnapshot
ToolCapability
```

Action Planner 使用 snapshot 计算：

```text
available_capabilities
missing_capabilities
```

Action Executor 执行前必须重新获取 snapshot，不能信任旧 action 中持久化的 available/missing。

原因：

```text
用户可能在 action planned 后配置了新工具
```

### 16.2 Adapter 抽象

新增：

```python
class OpportunityActionAdapter(Protocol):
    capability: str

    def execute(self, action: OpportunityAction) -> OpportunityActionExecutionResult:
        ...
```

MVP 先实现：

```text
NoopSetupAdapter
  capability = setup_capability
  execution_mode = explain_only

NoopAutomationAdapter
  capability = automation.create
  默认 unavailable

FakeAutomationAdapter
  测试用
```

不要在 `opportunity_action_executor.py` 里硬编码所有外部工具调用。

### 16.3 automation.create

在当前 Codex App 环境里有 `codex_app.automation_update` 工具，但 Hermes 运行时不一定有。

因此 MVP 不直接耦合该工具。

正确抽象：

```text
PersonalAssistantProvider
  -> 可选注入 automation_adapter
  -> 没有 adapter 时视为 capability missing
```

未来可由 Hermes automation/cron 模块实现 adapter。

---

## 17. 安全策略

### 17.1 风险分级

```text
low
  explain_only
  local_plan
  ask_followup
  ask_progress

medium
  memory_write
  automation_create
  calendar.write
  github.issue.create

high
  email.send
  shell.run
  filesystem.write
  message.send
```

### 17.2 MVP 允许矩阵

| execution_mode | 默认允许 | 需要确认 | 外部副作用 |
| --- | --- | --- | --- |
| explain_only | 是 | 否 | 否 |
| local_plan | 是 | 是 | 否 |
| memory_write | 是 | 是 | 本地记忆 |
| automation_create | 条件允许 | 是 | 取决于 adapter |
| external_tool | 否 | 是 | 是 |

### 17.3 明确禁止

MVP 禁止自动执行：

```text
email.send
message.send
calendar.write
github.issue.create
shell.run
filesystem.write
payment.*
delete.*
publish.*
```

如果 opportunity 建议这些动作：

```text
action.status = blocked
error.code = "risk_level_not_supported"
```

### 17.4 日志脱敏

`arguments_json`、`result_json`、`error_json` 不得保存：

```text
API key
token
password
JWT
cookie
authorization header
```

写入前应调用现有或新增的 redaction helper。

---

## 18. 错误处理

### 18.1 机会不存在

```json
{
  "success": false,
  "error": {
    "code": "opportunity_not_found"
  }
}
```

### 18.2 动作不存在

```json
{
  "success": false,
  "error": {
    "code": "opportunity_action_not_found"
  }
}
```

### 18.3 机会已不可用

如果 opportunity 状态为：

```text
dismissed
completed
expired
invalidated
```

plan/execute 返回：

```json
{
  "success": false,
  "error": {
    "code": "opportunity_not_active",
    "status": "completed"
  }
}
```

### 18.4 缺能力

不视为异常，不记录 stack trace。

```json
{
  "success": false,
  "status": "needs_setup",
  "missing_capabilities": ["automation.create"]
}
```

### 18.5 Adapter 异常

捕获异常并保存脱敏错误：

```json
{
  "code": "adapter_execution_failed",
  "adapter": "automation",
  "message": "..."
}
```

`action.status = failed`。

---

## 19. TDD 实施计划

必须先写测试，再实现。

测试命令使用仓库 wrapper：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_actions.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_repository.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_integration.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_cli.py
```

### Phase 1：Schema 与 Repository

新增：

```text
008_memory_opportunity_actions.sql
opportunity_action_repository.py
tests/plugins/memory/test_personal_assistant_opportunity_action_repository.py
```

验收：

```text
新库自动创建 memory_opportunity_actions
旧库初始化后迁移成功
upsert_candidate 不重复创建
list_for_opportunity 正确排序
状态流转合法
非法状态流转被拒绝
completed/cancelled/expired 不可重新执行
```

### Phase 2：Action Models 与 Planner

新增：

```text
opportunity_actions.py
opportunity_action_planner.py
tests/plugins/memory/test_personal_assistant_opportunity_actions.py
```

验收：

```text
capability_gap -> setup_capability
habit_automation -> create_automation
forgotten_intent -> ask_followup
progress_check -> ask_progress
action_key 稳定
missing_capabilities 正确计算
confirmation_prompt 中文可读
低分或 inactive opportunity 不生成 action
```

### Phase 3：Executor 与 Adapter

新增：

```text
opportunity_action_executor.py
tests/plugins/memory/test_personal_assistant_opportunity_action_executor.py
```

验收：

```text
explain_only 完成且无副作用
local_plan 写 result_json
automation_create 缺能力 -> needs_setup
automation_create fake adapter 可用 -> completed
external_tool -> blocked
adapter 抛异常 -> failed
执行时重新检查 capability snapshot
```

### Phase 4：Provider Tool Actions

修改：

```text
provider.py
get_tool_schemas()
```

新增/更新测试：

```text
test_personal_assistant_opportunity_action_integration.py
```

验收：

```text
opportunity_action_plan 返回 actions[]
opportunity_action_confirm 只确认不执行
opportunity_action_execute confirm=false 返回确认提示
opportunity_action_execute confirm=true 执行
needs_setup payload 可读
blocked payload 可读
旧 suggest / opportunity_list 兼容
旧 opportunity_accept 不自动执行 action
```

### Phase 5：CLI 集成

修改：

```text
plugins/memory/personal_assistant/cli.py
tests/plugins/memory/test_personal_assistant_cli.py
```

验收：

```text
actions plan 调 provider
actions list 调 provider
actions execute 默认要求确认
actions execute --yes 调 provider confirm=true
needs_setup exit code 0
非法状态流转 exit code 1
CLI 不直接写数据库
```

### Phase 6：真实场景冒烟

新增：

```text
scripts/smoke_personal_assistant_opportunity_actions.py
```

验收场景：

```text
1. 添加会议记忆 -> scan -> capability_gap -> plan setup_capability -> execute -> needs_setup
2. 添加周记习惯 -> scan -> habit_automation -> plan create_automation -> execute without adapter -> needs_setup
3. fake automation adapter -> execute -> completed
4. 添加论文目标 -> scan -> progress_check -> ask_progress -> local_plan completed
5. dismiss/snooze/completed opportunity 不再生成新的 active action
```

---

## 20. 验收标准

### 20.1 功能验收

必须满足：

```text
每条 active opportunity 可以生成至少一个 recommended action
action 有稳定 action_key
action 有 confirmation_prompt
action 记录 required/missing capabilities
用户确认前不会执行
缺能力时进入 needs_setup
执行完成后 action 和 opportunity 状态一致
```

四类机会：

```text
capability_gap -> setup_capability
habit_automation -> create_automation
forgotten_intent -> ask_followup
progress_check -> ask_progress
```

### 20.2 安全验收

必须满足：

```text
confirm=false 不执行动作
缺少 confirm 参数不执行 level >= 2 动作
external_tool 默认 blocked
高风险能力不自动调用
缺能力不抛异常
执行日志脱敏
```

### 20.3 状态机验收

必须满足：

```text
planned -> confirmed -> running -> completed
planned -> cancelled
confirmed -> needs_setup
confirmed -> blocked
running -> failed
```

禁止：

```text
completed -> running
cancelled -> running
expired -> running
blocked -> running
```

### 20.4 兼容验收

必须满足：

```text
现有 memory_opportunities 数据不需要重建
现有 opportunity_list/suggest/dismiss/snooze/accept/complete 行为不破坏
没有 action 表时 provider 初始化会自动迁移
旧数据库迁移后可 plan/execute 新 action
```

### 20.5 测试验收

必须通过：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_repository.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_actions.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_executor.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_integration.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_cli.py
python3 scripts/smoke_personal_assistant_opportunity_actions.py
```

同时建议跑现有机会发现回归：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_opportunity_integration.py \
  tests/plugins/memory/test_personal_assistant_opportunity_detectors.py \
  tests/plugins/memory/test_personal_assistant_opportunities.py \
  tests/plugins/memory/test_personal_assistant_opportunity_repository.py \
  tests/plugins/memory/test_personal_assistant_capabilities.py
```

---

## 21. 最终用户验收剧本

### 剧本 1：能力缺口

```text
记录：明天上午十点有会议
扫描：生成 capability_gap
计划：生成 setup_capability action
执行：返回 needs_setup，提示缺 calendar.write
验收：不写日历，不报错，状态可追踪
```

### 剧本 2：习惯自动化

```text
记录：每周日晚创建周记
记录：周日晚上整理一周工作
扫描：生成 habit_automation
计划：生成 create_automation action
执行无 adapter：needs_setup
执行 fake adapter：completed
验收：opportunity completed，action result_json 包含 automation id
```

### 剧本 3：遗忘提醒

```text
记录：我打算下周开始健身
模拟两周后且无后续
扫描：生成 forgotten_intent
计划：生成 ask_followup action
执行：local_plan completed
验收：不会自动写提醒，只生成追问计划
```

### 剧本 4：进度追踪

```text
记录：3个月内完成论文
模拟两周无更新
扫描：生成 progress_check
计划：生成 ask_progress action
执行：local_plan completed
验收：返回进度追问，不污染长期记忆
```

---

## 22. 实现注意事项

1. `provider.py` 只做编排，不承载 planner/executor 细节。
2. 所有 JSON 字段写入前要保证可序列化。
3. 所有时间字段使用 timezone-aware UTC ISO string。
4. Repository 不吞异常；Provider 负责转成 tool JSON。
5. 测试不要写真实 `~/.hermes`。
6. fake adapter 只能在测试中注入，不作为默认生产能力。
7. `automation.create` 能力是否可用必须来自 capability snapshot，不要硬编码为 true。
8. action result 不应被 learning 自动抽取为长期事实。
9. `memory_opportunity_actions` 是执行审计表，不是用户事实表。
10. 用户取消 action 不应自动 dismiss opportunity，除非用户明确 dismiss。

---

## 23. 推荐提交拆分

```text
test(memory): add opportunity action repository tests
feat(memory): add opportunity action schema and repository

test(memory): add opportunity action planner tests
feat(memory): add opportunity action planner and models

test(memory): add opportunity action executor tests
feat(memory): add opportunity action executor and adapters

test(memory): add opportunity action provider integration tests
feat(memory): expose opportunity action tool actions

test(memory): add opportunity action CLI tests
feat(memory): add opportunity action CLI commands

test(memory): add opportunity action smoke script
```

如果实现中出现较大修复，使用：

```text
fix(memory): ...
```

不要把无关文档、AGENTS、配置文件吸收到实现提交里。
