# 主动机会动作执行适配器 Spec

## 1. 背景

当前 `personal_assistant` 已经完成了三层主动机会能力：

```text
记忆流 / 工具能力 / 时间上下文
        ↓
OpportunityEngine
        ↓
memory_opportunities
        ↓
OpportunityActionPlanner
        ↓
memory_opportunity_actions
        ↓
OpportunityActionExecutor
```

目前动作闭环已经能完成：

1. 从机会生成可执行动作。
2. 要求用户确认后才执行。
3. 执行成功后把 action 标记为 `completed`。
4. 能力缺失时把 action 标记为 `needs_setup`。
5. action 完成或需要配置后，把对应 opportunity 标记为不再活跃。
6. 同类兄弟机会会被抑制，避免重复顶上来。

但当前 `automation.create` 仍停留在抽象适配器层：

```text
OpportunityActionExecutor
  -> AutomationAdapter
  -> NoopAutomationAdapter / FakeAutomationAdapter
```

也就是说，系统已经会提出：

```text
我注意到你每周日晚都会创建周记，是否创建自动化提醒？
```

但真实 Hermes 还不能把这个动作落到现有的 cron 调度系统中。

本阶段要做的是新增 **主动机会动作执行适配器层**，让 `automation.create` 在能力可用时真正创建 Hermes cron job。

---

## 2. 一句话目标

为 `personal_assistant` 的机会动作系统新增真实执行适配器：

```text
create_automation action
        ↓
HermesAutomationAdapter
        ↓
cron.jobs.create_job(...)
        ↓
~/.hermes/cron/jobs.json
```

最终目标是：

```text
用户确认习惯自动化建议
        ↓
personal_assistant 创建 cron job
        ↓
action.result_json 记录 cron job id / schedule / prompt
        ↓
opportunity 标记 completed
        ↓
同类 pending/shown/snoozed 机会被抑制
```

---

## 3. 非目标

本阶段只做 **本地 Hermes cron 适配器**，不扩展到其他外部系统。

不做：

1. 不接入 Google Calendar、Outlook Calendar、邮件、GitHub、Slack 等外部动作。
2. 不让 detector 直接执行动作。
3. 不绕过用户确认。
4. 不让 LLM 直接生成任意 shell/terminal 动作。
5. 不新增后台 worker。
6. 不新增独立调度系统。
7. 不替代 `cron/jobs.py`。
8. 不把机会执行结果自动写成长久事实，除非未来另有 spec。
9. 不修改 `run_agent.py`、`cli.py`、`hermes_cli/main.py` 等核心入口。
10. 不要求真实 cron tick 在测试中运行，只验证 cron job 被正确创建。

允许：

```text
本地 cron job 写入
本地数据库状态更新
幂等执行保护
能力可用性检测
调度 hint 规范化
安全降级为 needs_setup / failed / blocked
```

---

## 4. 当前代码基础

### 4.1 已有执行层

当前文件：

```text
plugins/memory/personal_assistant/opportunity_action_executor.py
```

已有概念：

```python
class AutomationAdapter(Protocol):
    @property
    def capability(self) -> str: ...
    def is_available(self) -> bool: ...
    def create_recurring(...): ...
```

已有实现：

```text
NoopAutomationAdapter
FakeAutomationAdapter
OpportunityActionExecutor
```

当前执行逻辑：

```text
action.status != confirmed
  -> blocked

execution_mode == automation_create
  -> if adapter unavailable: needs_setup
  -> if adapter available: adapter.create_recurring(...)
  -> success: completed
  -> failure: failed
```

### 4.2 已有 cron 落地点

当前文件：

```text
cron/jobs.py
```

可用函数：

```python
create_job(
    prompt: str,
    schedule: str,
    name: Optional[str] = None,
    repeat: Optional[int] = None,
    deliver: Optional[str] = None,
    origin: Optional[Dict[str, Any]] = None,
    skill: Optional[str] = None,
    skills: Optional[List[str]] = None,
    model: Optional[str] = None,
    provider: Optional[str] = None,
    base_url: Optional[str] = None,
    script: Optional[str] = None,
    context_from: Optional[Union[str, List[str]]] = None,
    enabled_toolsets: Optional[List[str]] = None,
    workdir: Optional[str] = None,
) -> Dict[str, Any]
```

`create_job()` 会：

```text
parse_schedule(schedule)
compute_next_run(...)
append job to cron/jobs.json
return job dict
```

`parse_schedule()` 已支持：

```text
every 30m
every 2h
0 9 * * *
2026-05-18T10:00:00
```

因此本阶段不应重写 cron 解析器，而应把 opportunity action 的 `schedule_hint` 转换为 `cron.jobs.create_job()` 已接受的 schedule string。

---

## 5. 目标用户体验

### 5.1 习惯自动化

已有记忆：

```text
[Owner / workflow.habit] 每周日晚创建周记
[Owner / workflow.habit] 每周日晚整理下周计划
```

机会：

```json
{
  "opportunity_type": "habit_automation",
  "title": "每周日晚创建周记",
  "suggested_action": "create_automation"
}
```

动作：

```json
{
  "action_type": "create_automation",
  "execution_mode": "automation_create",
  "required_capabilities": ["automation.create"],
  "arguments": {
    "automation_kind": "recurring_reminder",
    "title": "每周日晚创建周记",
    "prompt": "提醒我创建周记，并询问本周完成了什么、下周关注什么。",
    "schedule_hint": {
      "frequency": "weekly",
      "day_of_week": "sunday",
      "time_of_day": "evening"
    }
  }
}
```

用户确认：

```text
执行
```

真实结果：

```json
{
  "success": true,
  "status": "completed",
  "result": {
    "adapter": "hermes_cron",
    "cron_job_id": "abc123def456",
    "schedule": "0 20 * * 0",
    "schedule_display": "0 20 * * 0",
    "name": "每周日晚创建周记"
  }
}
```

### 5.2 能力不可用降级

如果 cron 模块不可导入、cron extra 缺失、或适配器配置为关闭：

```json
{
  "success": false,
  "status": "needs_setup",
  "missing_capabilities": ["automation.create"],
  "message": "当前缺少 automation.create，暂时不能直接创建自动化。"
}
```

对应 opportunity 应标记为 `accepted`，不再继续出现在 active list。

### 5.3 调度信息不足

如果 action 缺少可转换的 schedule：

```json
{
  "success": false,
  "status": "blocked",
  "error": {
    "code": "schedule_hint_insufficient",
    "message": "缺少频率或执行时间，无法创建 cron job。"
  }
}
```

MVP 不新增多轮澄清状态。后续可在动作规划阶段生成 `ask_followup` action。

---

## 6. 核心设计

### 6.1 总体架构

```mermaid
flowchart TD
    A["OpportunityAction confirmed"] --> B["OpportunityActionExecutor"]
    B --> C{"execution_mode"}
    C -->|"automation_create"| D["OpportunityActionAdapterRegistry"]
    D --> E{"automation.create available?"}
    E -->|"no"| F["mark action needs_setup"]
    E -->|"yes"| G["HermesAutomationAdapter"]
    G --> H["ScheduleNormalizer"]
    H --> I["cron.jobs.create_job"]
    I --> J["mark action completed"]
    J --> K["provider marks opportunity completed"]
    K --> L["suppress sibling opportunities"]
```

### 6.2 适配器层职责

适配器只负责把已确认的 action 转换成真实本地动作。

适配器不负责：

```text
发现机会
生成动作
用户确认
更新 opportunity 状态
长期记忆写入
```

适配器负责：

```text
声明 capability
检测自身是否可用
校验 action.arguments
规范化 schedule_hint
调用真实 backend
返回可审计 result
```

---

## 7. 文件改动

### 7.1 新增 `opportunity_action_adapters.py`

路径：

```text
plugins/memory/personal_assistant/opportunity_action_adapters.py
```

职责：

```text
定义通用 adapter protocol
定义 adapter registry
实现 Hermes cron automation adapter
实现 schedule hint normalizer
保留 Noop/Fake adapter 或从 executor 迁移过来
```

建议结构：

```python
@dataclass(frozen=True)
class AdapterExecutionResult:
    success: bool
    status: str
    message: str
    result: Mapping[str, Any] = field(default_factory=dict)
    error: Mapping[str, Any] | None = None
    missing_capabilities: tuple[str, ...] = ()


class OpportunityActionAdapter(Protocol):
    @property
    def capability(self) -> str: ...

    @property
    def provider(self) -> str: ...

    def is_available(self) -> bool: ...

    def describe_capability(self) -> ToolCapability: ...

    def execute(self, action: OpportunityAction) -> AdapterExecutionResult: ...
```

### 7.2 新增 `ScheduleNormalizer`

同文件或独立小文件均可。若超过 300 行，拆为：

```text
plugins/memory/personal_assistant/opportunity_schedule.py
```

职责：

```text
schedule_hint -> cron schedule string
```

输入：

```json
{
  "frequency": "weekly",
  "day_of_week": "sunday",
  "time_of_day": "evening"
}
```

输出：

```json
{
  "success": true,
  "schedule": "0 20 * * 0",
  "display": "每周日 20:00",
  "timezone": "Asia/Shanghai"
}
```

失败：

```json
{
  "success": false,
  "error": {
    "code": "schedule_hint_insufficient",
    "message": "Missing frequency or time"
  }
}
```

### 7.3 修改 `opportunity_action_executor.py`

目标：

```text
executor 不再只持有 automation_adapter
改为持有 adapter registry
```

建议：

```python
class OpportunityActionExecutor:
    def __init__(self, adapter_registry: OpportunityActionAdapterRegistry | None = None):
        self._adapter_registry = adapter_registry or OpportunityActionAdapterRegistry.default()
```

`_execute_automation_create()` 改为：

```text
adapter = registry.get("automation.create")
if adapter missing/unavailable:
    mark_needs_setup(...)
else:
    result = adapter.execute(action)
    map AdapterExecutionResult -> repo status
```

保留兼容：

```python
def __init__(self, automation_adapter: AutomationAdapter | None = None, ...):
```

可在短期内支持旧测试，但新代码应优先走 registry。

### 7.4 修改 `provider.py`

初始化动作系统时：

```text
_init_opportunity_action_system()
  -> build adapter registry
  -> register HermesAutomationAdapter when enabled
  -> register capabilities into CapabilityRegistry
  -> OpportunityActionExecutor(adapter_registry=...)
```

注意：

1. 初始化失败必须降级，不得影响 memory provider 启动。
2. 适配器可用性检测必须轻量。
3. 不得在初始化时创建 cron job。
4. 不得在初始化时执行 cron tick。

### 7.5 修改 `capabilities.py`

新增方法：

```python
def register_adapter_capabilities(self, adapters: Iterable[OpportunityActionAdapter]) -> None:
    ...
```

或者在 provider 初始化中手动调用：

```python
self._capability_registry.register(adapter.describe_capability())
```

`automation.create` 应在 Hermes cron adapter 可用时变为：

```json
{
  "name": "automation.create",
  "available": true,
  "provider": "hermes_cron",
  "risk_level": "medium",
  "setup_hint": "Hermes cron is available"
}
```

不可用时保持：

```json
{
  "available": false,
  "setup_hint": "Enable Hermes cron automation"
}
```

### 7.6 可选修改 CLI

如果已有 CLI/action tool 已经走 provider 的 `opportunity_action_execute`，不需要新增命令。

只需要保证：

```text
hermes personal_assistant opportunity action execute <id> --yes
```

或现有等价命令最终能执行到真实 adapter。

如当前 CLI 没有清晰暴露 action result，可补充显示：

```text
created cron job: <id>
schedule: <schedule_display>
next_run_at: <next_run_at>
```

不要在本阶段新增全新顶层 `hermes cron` 命令；已有 cron CLI 已存在。

---

## 8. Schedule Hint 规范

### 8.1 输入字段

`schedule_hint` 支持：

```text
frequency       daily | weekly | monthly | recurring | once
day_of_week     monday | tuesday | ... | sunday
day_of_month    1-31
time            HH:MM
time_of_day     morning | noon | afternoon | evening | night
timezone        IANA timezone string
interval        every 30m / every 2h 等原生 cron/jobs.py 支持格式
cron            原生 cron expression
run_at          ISO datetime
```

### 8.2 优先级

转换优先级：

```text
cron
  -> 原样传给 create_job(schedule=cron)

interval
  -> 原样传给 create_job(schedule=interval)

run_at
  -> 原样传给 create_job(schedule=run_at)

frequency + normalized time fields
  -> 转换为 cron expression
```

### 8.3 默认时间

当有 `time_of_day` 但没有 `time`：

```text
morning    -> 09:00
noon       -> 12:00
afternoon  -> 15:00
evening    -> 20:00
night      -> 21:00
```

当既没有 `time` 也没有 `time_of_day`：

```text
blocked: schedule_hint_insufficient
```

不要静默选择默认时间。因为这是会产生真实提醒的副作用。

### 8.4 星期映射

```text
monday    -> 1
tuesday   -> 2
wednesday -> 3
thursday  -> 4
friday    -> 5
saturday  -> 6
sunday    -> 0
```

### 8.5 例子

```json
{"frequency": "daily", "time": "09:30"}
```

```text
30 9 * * *
```

```json
{"frequency": "weekly", "day_of_week": "sunday", "time_of_day": "evening"}
```

```text
0 20 * * 0
```

```json
{"frequency": "monthly", "day_of_month": 1, "time": "10:00"}
```

```text
0 10 1 * *
```

---

## 9. HermesAutomationAdapter 设计

### 9.1 Capability

```text
capability: automation.create
provider: hermes_cron
risk_level: medium
```

`is_available()` 判定：

```text
cron.jobs.create_job 可导入
cron.jobs.parse_schedule 可导入
cron jobs 存储目录可创建或已存在
```

不要求 gateway 正在运行。因为 cron job 可以被创建，只是执行依赖 scheduler/gateway。

### 9.2 execute(action)

流程：

```text
1. 校验 action.action_type == create_automation
2. 校验 action.execution_mode == automation_create
3. 提取 title / prompt / schedule_hint
4. ScheduleNormalizer.normalize(schedule_hint)
5. 构造 cron origin
6. 调用 cron.jobs.create_job(...)
7. 返回 AdapterExecutionResult
```

### 9.3 create_job 参数

```python
create_job(
    prompt=prompt,
    schedule=schedule,
    name=title,
    repeat=None,
    deliver="local",
    origin={
        "source": "personal_assistant",
        "opportunity_id": action.opportunity_id,
        "action_id": action.id,
        "action_key": action.action_key,
    },
    enabled_toolsets=None,
    workdir=None,
)
```

`deliver` MVP 使用 `"local"`，避免误向用户外部消息平台发送内容。未来可根据会话来源使用 `"origin"`。

### 9.4 result_json

成功时写入：

```json
{
  "adapter": "hermes_cron",
  "capability": "automation.create",
  "cron_job_id": "abc123def456",
  "name": "每周日晚创建周记",
  "schedule": "0 20 * * 0",
  "schedule_display": "0 20 * * 0",
  "next_run_at": "2026-05-24T20:00:00+08:00",
  "prompt": "提醒我创建周记...",
  "origin": {
    "source": "personal_assistant",
    "opportunity_id": 12,
    "action_id": 34,
    "action_key": "12:create_automation:sha1:abcd1234"
  }
}
```

失败时写入：

```json
{
  "adapter": "hermes_cron",
  "error": {
    "code": "schedule_hint_insufficient",
    "message": "Missing execution time"
  }
}
```

---

## 10. 幂等性

真实适配器必须避免重复创建 cron job。

### 10.1 第一层：action 状态

`OpportunityActionExecutor.execute()` 已要求：

```text
action.status == confirmed
```

执行成功后 action 变成 `completed`，再次执行应被阻止。

### 10.2 第二层：cron origin 查重

为了防止并发或历史数据造成重复，`HermesAutomationAdapter` 在 create 前应扫描 `cron.jobs.list_jobs()`：

```text
job.origin.source == personal_assistant
job.origin.action_key == action.action_key
job.enabled == true
```

如果找到已有 job，返回成功但标记：

```json
{
  "already_exists": true,
  "cron_job_id": "existing-id"
}
```

不要创建第二个 job。

### 10.3 并发边界

MVP 不实现跨进程锁。因为 `cron.jobs.create_job()` 自身使用 JSON 文件存储，本阶段只要求在单进程测试与正常 CLI 路径下幂等。

后续如发现并发重复，再在 cron jobs 层增加文件锁。

---

## 11. 安全要求

### 11.1 必须用户确认

任何真实 cron 创建都必须满足：

```text
action.status == confirmed
```

CLI 如果没有 `--yes`，应只确认 action 或展示确认提示，不应直接执行真实 adapter。

### 11.2 不执行高风险动作

本阶段只允许：

```text
automation_create -> cron job creation
```

仍然阻止：

```text
external_tool
shell.run
email.send
calendar.write
github.issue.create
filesystem.write
```

### 11.3 prompt 清洗

写入 cron job 的 prompt 应来自 action.arguments 中的结构化字段，不允许直接拼接未经约束的大段 tool log。

至少限制：

```text
prompt 最大长度: 2000 字符
title 最大长度: 120 字符
```

超过则截断，并在 result 中记录：

```json
{"truncated": true}
```

### 11.4 不泄漏敏感信息

result_json 不应保存：

```text
API key
token
password
完整环境变量
```

如果 prompt 中出现明显密钥模式，应拒绝创建并返回：

```json
{
  "code": "sensitive_prompt_rejected"
}
```

MVP 可实现轻量正则：

```text
api_key
secret
token
password
sk-
Bearer
```

---

## 12. 状态映射

### 12.1 成功

```text
adapter success
  -> action.completed
  -> opportunity.completed
  -> suppress siblings
```

### 12.2 适配器不可用

```text
adapter unavailable
  -> action.needs_setup
  -> opportunity.accepted
  -> suppress siblings
```

### 12.3 参数不足

```text
schedule insufficient
  -> action.blocked
  -> opportunity 保持 active
```

原因：

```text
blocked 表示当前 action 不可执行，但 opportunity 仍可能需要后续生成 followup action。
```

### 12.4 adapter 异常

```text
unexpected exception
  -> action.failed
  -> opportunity 保持 active
```

异常信息进入 action error，但不得包含敏感数据。

---

## 13. TDD 实施阶段

### Phase 1：ScheduleNormalizer

先写测试：

```text
tests/plugins/memory/test_personal_assistant_opportunity_schedule.py
```

覆盖：

1. daily + time -> cron。
2. weekly + sunday + evening -> cron。
3. monthly + day_of_month + time -> cron。
4. cron 字段原样通过。
5. interval 字段原样通过。
6. run_at 字段原样通过。
7. 缺 time 返回 insufficient。
8. 非法 day_of_week 返回 invalid_schedule_hint。
9. 非法 time 返回 invalid_schedule_hint。

命令：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_schedule.py
```

### Phase 2：Adapter Protocol + Registry

先写测试：

```text
tests/plugins/memory/test_personal_assistant_opportunity_action_adapters.py
```

覆盖：

1. registry 可注册 adapter。
2. registry 可按 capability 获取 adapter。
3. unavailable adapter 生成 `ToolCapability(available=False)`。
4. available adapter 生成 `ToolCapability(available=True)`。
5. duplicate capability 后注册覆盖前注册，或明确拒绝重复注册。

建议行为：

```text
后注册覆盖前注册
```

方便测试注入 fake adapter。

### Phase 3：HermesAutomationAdapter

先写测试，使用 fake cron service，不直接写真实 `~/.hermes`：

```text
tests/plugins/memory/test_personal_assistant_hermes_automation_adapter.py
```

Fake service：

```python
class FakeCronService:
    def create_job(...): ...
    def list_jobs(...): ...
```

覆盖：

1. adapter available 时创建 job。
2. result 包含 cron_job_id / schedule / next_run_at。
3. deliver 默认为 local。
4. origin 包含 action_id / opportunity_id / action_key。
5. 同 action_key 重复执行不创建第二个 job。
6. schedule_hint 不足返回 blocked。
7. prompt 太长会截断或拒绝。
8. 敏感 prompt 会拒绝。

### Phase 4：Executor 接入 Registry

修改：

```text
opportunity_action_executor.py
```

测试：

```text
tests/plugins/memory/test_personal_assistant_opportunity_action_executor.py
```

新增覆盖：

1. automation_create 通过 registry 找 adapter。
2. adapter unavailable -> needs_setup。
3. adapter success -> completed。
4. adapter blocked -> blocked。
5. adapter failed -> failed。
6. 旧 `automation_adapter=` 初始化兼容测试仍通过。

### Phase 5：Provider Capability 接入

修改：

```text
provider.py
capabilities.py
```

测试：

```text
tests/plugins/memory/test_personal_assistant_opportunity_action_integration.py
```

新增覆盖：

1. provider 初始化时注册 `automation.create`。
2. cron adapter 可用时，habit_automation action 的 `missing_capabilities` 为空。
3. cron adapter 不可用时，`missing_capabilities` 包含 `automation.create`。
4. `opportunity_action_execute(confirm=True)` 成功创建 cron job。
5. 成功后 opportunity 不在 active list。
6. `needs_setup` 后 opportunity 不在 active list。

### Phase 6：CLI / Tool Smoke

如果已有 CLI 命令可执行 action，增加或更新：

```text
tests/plugins/memory/test_personal_assistant_cli.py
```

覆盖：

1. list actions 展示 automation action。
2. execute without `--yes` 不创建 cron。
3. execute with `--yes` 创建 cron。
4. 输出包含 cron job id。

### Phase 7：真实 smoke 脚本

新增：

```text
scripts/smoke_personal_assistant_opportunity_action_adapters.py
```

使用临时 `HERMES_HOME`：

```text
1. 初始化 PersonalAssistantProvider(storage_path=temp/profile.db)
2. 注入或启用 HermesAutomationAdapter
3. 创建重复习惯记忆
4. scan opportunity
5. plan action
6. confirm action
7. execute action
8. 读取 temp HERMES_HOME/cron/jobs.json
9. 断言 job 存在
10. 断言 opportunity 不在 active list
```

命令：

```bash
python3 scripts/smoke_personal_assistant_opportunity_action_adapters.py
```

---

## 14. 推荐测试命令

按阶段运行：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_schedule.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_adapters.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_hermes_automation_adapter.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_executor.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_action_integration.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_cli.py
python3 scripts/smoke_personal_assistant_opportunity_action_adapters.py
```

最终回归：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_opportunity_action_integration.py \
  tests/plugins/memory/test_personal_assistant_opportunity_action_executor.py \
  tests/plugins/memory/test_personal_assistant_opportunity_action_repository.py \
  tests/plugins/memory/test_personal_assistant_cli.py
```

如新增文件较多，再跑：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

---

## 15. 验收标准

### 15.1 功能验收

必须满足：

1. `habit_automation` 能生成 `create_automation` action。
2. 当 Hermes cron adapter 可用时，`automation.create` 在 capability snapshot 中为 available。
3. 用户确认 action 后，执行会真实创建 cron job。
4. cron job 写入临时或真实 Hermes home 的 `cron/jobs.json`。
5. action `result_json` 包含 `cron_job_id`、`schedule`、`schedule_display`、`origin`。
6. action 执行成功后状态为 `completed`。
7. opportunity 执行成功后状态为 `completed`。
8. 同类 pending/shown/snoozed opportunity 被抑制。
9. 适配器不可用时 action 进入 `needs_setup`，opportunity 进入 `accepted`。
10. schedule_hint 不足时 action 进入 `blocked`，不创建 cron job。

### 15.2 安全验收

必须满足：

1. 未确认 action 不会创建 cron job。
2. CLI 无 `--yes` 不会执行真实创建。
3. `external_tool` 仍被阻止。
4. 敏感 prompt 被拒绝或脱敏，不进入 cron job。
5. result_json 不包含密钥、token、password。
6. 初始化 provider 不产生任何 cron job。

### 15.3 幂等验收

必须满足：

1. 同一个 completed action 再执行不会创建第二个 job。
2. 同一个 `action_key` 已存在 cron job 时，adapter 返回 existing job。
3. sibling opportunity suppression 仍然有效。

### 15.4 回归验收

必须满足：

1. 原有 opportunity action closed-loop 测试全部通过。
2. 原有 personal_assistant memory 测试通过。
3. 新增 smoke 脚本通过。
4. 不污染真实 `~/.hermes`，测试必须使用临时 `HERMES_HOME`。

---

## 16. 最小可交付版本

MVP 合格范围：

```text
automation.create -> Hermes cron job
```

不要求：

```text
calendar.write
email.send
github issue
browser action
filesystem write
真实 gateway delivery
真实 cron tick 执行
```

MVP 完成后，系统能力从：

```text
发现机会 -> 生成动作 -> 确认 -> 标记完成/需要配置
```

升级为：

```text
发现机会 -> 生成动作 -> 确认 -> 创建真实 Hermes cron job -> 记录执行结果
```

这一步是主动机会系统从“建议系统”走向“可执行个人助理”的第一个真实落点。

