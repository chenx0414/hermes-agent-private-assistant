# 主动机会发现系统 Spec

## 1. 背景

当前 `personal_assistant` 已经具备一套较完整的长期记忆底座：

```text
记忆流
  -> memory_streams / memory_versions

结构化主体
  -> persons / person_aliases
  -> memory_subjects / memory_subject_aliases

检索能力
  -> 结构化检索
  -> FTS5
  -> 语义召回

动态注入
  -> AIAgent.run_conversation() 每轮通过 prefetch() 注入相关记忆

自动记忆
  -> sync_turn() 从聊天中抽取人物、项目、工具、环境、工作流等长期事实

CLI 管理
  -> personal_assistant person add/list/show
  -> personal_assistant add/search/list/update/remove/suggest/stats
```

这些能力解决的是：

```text
用户问了什么？
我应该召回哪些记忆？
我应该把什么内容写入长期记忆？
```

但私人助理作为长期工作伙伴，还需要进一步回答：

```text
用户没有主动问时，根据已有记忆和当前可用工具，我现在能建议什么有价值的事情？
```

这就是本阶段要实现的核心能力：**主动机会发现系统**。

它不是另一个记忆库，也不是让 Agent 随机“多管闲事”。它是一个基于证据的建议生成层：

```text
记忆流 / 当前工具能力 / 当前会话上下文 / 时间
        ↓
机会检测器 Opportunity Detectors
        ↓
结构化建议候选 Opportunity Candidates
        ↓
去重、节流、风险、打扰度过滤
        ↓
可解释、可确认、可管理的主动建议
```

---

## 2. 一句话目标

在 `plugins/memory/personal_assistant` 中新增一个 **Opportunity Engine**，基于已有记忆流和可用工具能力发现可行动机会，生成有状态、可解释、低打扰的建议。

MVP 要支持四类场景：

```text
能力缺口检测
  -> 用户有日程/自动化/外部系统相关记忆，但当前工具能力缺失

习惯自动化建议
  -> 用户存在重复行为或周期性习惯，建议自动化

遗忘提醒
  -> 用户表达过计划/意图，到期后没有后续进展

进度追踪
  -> 用户有长期目标或项目目标，长时间没有更新
```

最终用户体验示例：

```text
用户：你有什么建议？

Hermes：
我发现 2 个可能值得处理的事项：

1. 你之前提到“明天上午十点有会议”，但当前没有可用的日历工具。
   建议：配置日历工具后，我可以帮你创建会议提醒。

2. 你最近多次在周日晚创建周记。
   建议：是否要我帮你创建一个每周日晚的自动化提醒？
```

---

## 3. 非目标

MVP 不做以下事情：

1. 不直接替用户执行外部副作用动作，例如写日历、发邮件、创建 GitHub issue、发消息。
2. 不引入远程服务作为建议存储。
3. 不要求启用 embedding。
4. 不让 LLM 自由扫描所有记忆后随意生成建议。
5. 不在每轮对话都主动插入建议。
6. 不把工具日志、AI thinking、临时失败尝试当成机会证据。
7. 不实现复杂任务规划系统。
8. 不做 UI/TUI 可视化管理。
9. 不替换现有 `suggest` action 的所有历史语义；MVP 应保持兼容，并逐步升级。
10. 不新增会破坏 prompt cache 的中途系统提示变更。

MVP 只负责：

```text
发现机会
持久化机会
展示机会
管理机会状态
在用户确认前不执行外部动作
```

---

## 4. 核心原则

### 4.1 机会不是事实源

事实源仍然是：

```text
memory_streams
memory_versions
persons
memory_subjects
aliases
```

`memory_opportunities` 只是基于事实源推导出的建议投影。

如果记忆被删除、更新、过期，相关机会也应该重新评估或失效。

### 4.2 建议必须可解释

每条建议必须能回答：

```text
我为什么提出这个建议？
依据了哪些记忆？
当前缺少什么能力？
建议用户做什么？
执行前是否需要确认？
```

不得生成没有证据链的主动建议。

### 4.3 建议必须可拒绝

用户拒绝、稍后、忽略之后，系统不能反复打扰。

每条机会必须有生命周期：

```text
pending
shown
accepted
dismissed
snoozed
completed
expired
invalidated
```

### 4.4 行动必须分级确认

主动机会发现系统可以提出动作，但不能越权执行。

动作等级：

```text
level 0: 只展示建议
level 1: 生成草稿或计划，无外部副作用
level 2: 写入本地记忆或本地提醒，需要确认
level 3: 调用外部工具，例如日历、邮件、GitHub，需要明确确认
level 4: 发送消息、发布、删除、付款等高风险动作，MVP 禁止执行
```

MVP 只允许生成 `level 0` 和 `level 1` 建议。`level 2+` 只返回 `suggested_action`，由后续阶段接执行器。

### 4.5 主动必须克制

默认策略：

```text
每个会话最多展示 1 条主动建议
同类建议 24 小时内不重复展示
低置信建议不展示，只保留为 pending
被 dismissed 的模式降低后续权重
高风险建议只在用户显式询问“你有什么建议”时展示
```

### 4.6 规则先行，LLM 只做润色

detector 负责生成结构化候选：

```json
{
  "opportunity_type": "forgotten_intent",
  "evidence_stream_ids": [12],
  "reason_code": "intent_overdue_without_followup",
  "suggested_action": "ask_progress_or_create_reminder"
}
```

LLM 可以在后续阶段用于文案润色，但不得作为事实判断和机会发现的唯一来源。

---

## 5. 产品场景

### 5.1 场景 A：能力缺口检测

输入记忆：

```text
明天上午十点有会议
```

当前能力：

```text
calendar.read = false
calendar.write = false
automation.create = true
```

检测结果：

```text
用户有日程类事实
但当前没有日历写入能力
```

建议：

```text
我注意到你记录了“明天上午十点有会议”，但当前没有可用的日历工具。
建议配置日历工具。配置后我可以帮你创建会议提醒。
```

MVP 不直接配置日历，也不直接写日历。

### 5.2 场景 B：习惯自动化建议

输入记忆：

```text
每周日晚创建周记
周日晚上整理一周工作
每周日写周记
```

检测结果：

```text
相似行为出现 >= 3 次
时间模式稳定在 Sunday evening
当前 automation 能力可用
```

建议：

```text
我注意到你多次在周日晚创建周记。
是否要我帮你设置一个每周日晚的自动化提醒？
```

MVP 只生成建议，不调用 `codex_app.automation_update` 或 Hermes cron。

### 5.3 场景 C：遗忘提醒

输入记忆：

```text
我打算下周开始健身
```

当前时间：

```text
已过去 2 周
```

后续记忆：

```text
没有健身、运动、训练、完成、取消相关记忆
```

建议：

```text
你两周前提到想开始健身，这条计划最近还没有后续记录。
是否还要继续？我可以帮你设一个轻量提醒，或者拆成本周第一步。
```

### 5.4 场景 D：进度追踪

输入记忆：

```text
3 个月内完成论文
```

检测结果：

```text
goal 类记忆
距上次相关更新 >= 14 天
没有 completed/cancelled 状态
```

建议：

```text
你的“3 个月内完成论文”目标已经有一段时间没有更新。
当前进展如何？需要我帮你拆下一步任务吗？
```

---

## 6. 系统架构

### 6.1 新增模块

建议新增文件：

```text
plugins/memory/personal_assistant/opportunities.py
plugins/memory/personal_assistant/opportunity_repository.py
plugins/memory/personal_assistant/capabilities.py
plugins/memory/personal_assistant/007_memory_opportunities.sql
```

如需控制文件长度，也可以拆成：

```text
opportunity_models.py
opportunity_detectors.py
opportunity_policy.py
opportunity_formatter.py
```

MVP 推荐先保持 3-4 个文件，避免 `provider.py` 继续膨胀。

### 6.2 组件职责

```text
OpportunityEngine
  -> 编排检测、去重、状态过滤、格式化

OpportunityDetector
  -> 从记忆流中发现某一类机会

CapabilityRegistry
  -> 描述当前 Agent 可用工具能力

OpportunityRepository
  -> SQLite 持久化机会与状态

OpportunityPolicy
  -> 过滤、节流、风险、打扰度、排序

OpportunityFormatter
  -> 输出给 tool、CLI、prefetch 的自然语言文案
```

### 6.3 数据流

```text
sync_turn / add / update 后
        ↓
OpportunityEngine.scan()
        ↓
Detectors 读取 current memory streams
        ↓
生成 OpportunityCandidate
        ↓
Repository upsert 去重
        ↓
Policy 标记 pending / expired / invalidated
```

用户显式请求建议：

```text
personal_assistant action=suggest
        ↓
OpportunityEngine.list_suggestions(trigger="explicit")
        ↓
返回 top opportunities
```

动态注入时：

```text
prefetch(query)
        ↓
正常记忆注入
        ↓
OpportunityEngine.get_contextual_suggestion(query)
        ↓
最多追加 1 条高相关建议
```

---

## 7. SQLite 设计

### 7.1 新增迁移

新增：

```text
plugins/memory/personal_assistant/007_memory_opportunities.sql
```

### 7.2 表：memory_opportunities

```sql
CREATE TABLE IF NOT EXISTS memory_opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,

    opportunity_key TEXT NOT NULL,
    opportunity_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',

    title TEXT NOT NULL,
    reason TEXT NOT NULL,
    suggestion TEXT NOT NULL,

    subject_kind TEXT,
    subject_id TEXT,
    subject_name TEXT,

    suggested_action TEXT,
    action_level INTEGER NOT NULL DEFAULT 0,
    action_payload_json TEXT,

    source_stream_ids_json TEXT NOT NULL DEFAULT '[]',
    source_version_ids_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',

    required_capabilities_json TEXT NOT NULL DEFAULT '[]',
    available_capabilities_json TEXT NOT NULL DEFAULT '[]',
    missing_capabilities_json TEXT NOT NULL DEFAULT '[]',

    confidence REAL NOT NULL DEFAULT 0.0,
    utility REAL NOT NULL DEFAULT 0.0,
    urgency REAL NOT NULL DEFAULT 0.0,
    intrusiveness REAL NOT NULL DEFAULT 0.0,
    risk_level TEXT NOT NULL DEFAULT 'low',
    score REAL NOT NULL DEFAULT 0.0,

    shown_count INTEGER NOT NULL DEFAULT 0,
    accepted_count INTEGER NOT NULL DEFAULT 0,
    dismissed_count INTEGER NOT NULL DEFAULT 0,

    first_detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_shown_at TEXT,
    snooze_until TEXT,
    expires_at TEXT,
    completed_at TEXT,
    invalidated_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY(owner_user_id) REFERENCES app_users(id)
);
```

### 7.3 索引

```sql
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_opportunities_owner_key
ON memory_opportunities(owner_user_id, opportunity_key);

CREATE INDEX IF NOT EXISTS idx_memory_opportunities_owner_status_score
ON memory_opportunities(owner_user_id, status, score DESC);

CREATE INDEX IF NOT EXISTS idx_memory_opportunities_type_status
ON memory_opportunities(opportunity_type, status);

CREATE INDEX IF NOT EXISTS idx_memory_opportunities_snooze
ON memory_opportunities(owner_user_id, snooze_until);

CREATE INDEX IF NOT EXISTS idx_memory_opportunities_expires
ON memory_opportunities(owner_user_id, expires_at);
```

### 7.4 opportunity_key 规则

`opportunity_key` 用于去重，必须稳定。

格式：

```text
<type>:<subject-kind>:<subject-id-or-none>:<normalized-evidence-hash>:<action>
```

示例：

```text
capability_gap:general:none:sha1(calendar-event-text):configure_calendar
habit_automation:workflow:weekly-journal:sha1(pattern):create_recurring_reminder
forgotten_intent:owner:primary:sha1(start-fitness):ask_progress_or_reminder
progress_check:project:paper:sha1(goal-stream-id):ask_goal_progress
```

同一机会重复检测时应更新：

```text
last_detected_at
confidence
urgency
score
evidence_json
```

不得插入重复机会。

### 7.5 状态枚举

```text
pending
shown
accepted
dismissed
snoozed
completed
expired
invalidated
```

状态含义：

```text
pending:
  检测到，但还没展示给用户

shown:
  已展示，等待用户反应

accepted:
  用户接受建议，但具体动作可能尚未完成

dismissed:
  用户明确拒绝

snoozed:
  用户稍后再说，snooze_until 前不展示

completed:
  建议对应动作已完成或目标已闭环

expired:
  机会过期，例如“明天会议”已经过去

invalidated:
  源记忆被删除、改写或与新事实冲突
```

---

## 8. 数据模型

### 8.1 OpportunityCandidate

```python
@dataclass(frozen=True)
class OpportunityCandidate:
    opportunity_key: str
    opportunity_type: str
    title: str
    reason: str
    suggestion: str

    subject_kind: str | None = None
    subject_id: str | None = None
    subject_name: str | None = None

    source_stream_ids: tuple[int, ...] = ()
    source_version_ids: tuple[int, ...] = ()
    evidence: tuple[dict[str, Any], ...] = ()

    suggested_action: str | None = None
    action_level: int = 0
    action_payload: Mapping[str, Any] = field(default_factory=dict)

    required_capabilities: tuple[str, ...] = ()
    available_capabilities: tuple[str, ...] = ()
    missing_capabilities: tuple[str, ...] = ()

    confidence: float = 0.0
    utility: float = 0.0
    urgency: float = 0.0
    intrusiveness: float = 0.0
    risk_level: str = "low"
    expires_at: str | None = None
```

### 8.2 Opportunity

`Opportunity` 表示已持久化记录，应包含：

```python
@dataclass(frozen=True)
class Opportunity:
    id: int
    owner_user_id: int
    opportunity_key: str
    opportunity_type: str
    status: str
    title: str
    reason: str
    suggestion: str
    score: float
    confidence: float
    urgency: float
    risk_level: str
    source_stream_ids: tuple[int, ...]
    suggested_action: str | None
    action_level: int
    action_payload: Mapping[str, Any]
    created_at: str
    updated_at: str
```

### 8.3 OpportunityContext

```python
@dataclass(frozen=True)
class OpportunityContext:
    owner_user_id: int
    now: datetime
    query: str = ""
    session_id: str = ""
    trigger: str = "explicit"
    locale: str = "zh"
    capabilities: CapabilitySnapshot | None = None
```

`trigger` 可选：

```text
explicit
turn_start
sync_turn
prefetch
cli
maintenance
```

---

## 9. Capability Registry

### 9.1 目标

机会建议必须结合当前 Agent 可用工具，而不是只根据记忆幻想能力。

新增：

```text
plugins/memory/personal_assistant/capabilities.py
```

### 9.2 能力模型

```python
@dataclass(frozen=True)
class ToolCapability:
    name: str
    available: bool
    provider: str | None = None
    setup_hint: str | None = None
    risk_level: str = "low"
```

能力名称使用稳定字符串：

```text
calendar.read
calendar.write
automation.create
email.read
email.send
github.issue.create
github.pr.review
filesystem.write
shell.run
memory.write
memory.search
browser.open
document.edit
```

### 9.3 获取能力

MVP 的能力来源按优先级：

1. `MemoryManager.get_all_tool_names()` 提供已注册 memory tool。
2. AIAgent 当前 tool schemas 提供工具名。
3. 配置文件或 provider config 中的 feature flags。
4. 未知能力默认为 unavailable。

实现时不要为了检测能力而导入重型外部插件。能力检测必须轻量、无副作用。

### 9.4 能力快照

```python
@dataclass(frozen=True)
class CapabilitySnapshot:
    capabilities: Mapping[str, ToolCapability]

    def has(self, capability: str) -> bool:
        ...

    def missing(self, required: Iterable[str]) -> tuple[str, ...]:
        ...
```

---

## 10. Detector 设计

### 10.1 Detector 接口

```python
class OpportunityDetector(Protocol):
    name: str

    def detect(
        self,
        context: OpportunityContext,
        memories: Sequence[Mapping[str, Any]],
    ) -> list[OpportunityCandidate]:
        ...
```

Detector 不直接写数据库。它只返回候选。

### 10.2 记忆输入范围

Engine 应只读取 current 记忆：

```text
current_memory_versions
is_deleted = 0
valid_to IS NULL 或当前有效
```

默认扫描范围：

```text
goal
habit
project
project_convention
workflow_preference
environment_config
relationship
interest
career
implementation_note
decision
troubleshooting
```

不得使用旧版本文本作为 current 机会证据，除非 detector 明确是 history-aware。

### 10.3 CapabilityGapDetector

目标：发现“用户有需求，但 Agent 缺工具”的情况。

触发模式：

```text
日程/会议/提醒/截止日期
  -> calendar.write 或 automation.create

邮件/回复/收件箱
  -> email.read / email.send

GitHub issue / PR / review
  -> github.issue.create / github.pr.review

文档编辑 / 总结 / 报告
  -> document.edit 或 filesystem.write
```

MVP 规则示例：

```text
文本包含：会议、日程、calendar、meeting、appointment、明天、下周、10 点
  required_capabilities = ["calendar.write"]
  suggested_action = "configure_calendar_tool"

文本包含：每周、每天、定期、cron、自动、提醒
  required_capabilities = ["automation.create"]
  suggested_action = "create_recurring_automation"
```

过滤条件：

```text
如果 required_capabilities 全部可用，不生成 capability_gap。
如果文本只是闲聊提到工具名，不生成。
如果同类 opportunity 已 dismissed，短期不再生成。
```

候选示例：

```json
{
  "opportunity_type": "capability_gap",
  "title": "建议配置日历工具",
  "reason": "你记录了一个会议时间，但当前没有可用日历写入能力。",
  "suggestion": "配置日历工具后，我可以帮你创建会议提醒。",
  "required_capabilities": ["calendar.write"],
  "missing_capabilities": ["calendar.write"],
  "suggested_action": "configure_calendar_tool",
  "action_level": 1
}
```

### 10.4 HabitAutomationDetector

目标：发现可自动化的重复行为。

证据来源：

```text
category_code = habit
category_code = workflow_preference
content 中包含周期词
多个相似 stream 或同一 stream 多次 reinforcement
```

周期词：

```text
每天 / 每晚 / 每周 / 每周日 / 周日晚 / 每月
daily / every day / weekly / every Sunday / monthly
```

MVP 判定：

```text
明确周期表达 + 自动化动词
或相似 habit >= 2 条，且包含时间模式
```

自动化动词：

```text
创建 / 整理 / 生成 / 检查 / 总结 / 提醒
create / write / generate / check / review / summarize / remind
```

建议动作：

```text
create_recurring_reminder
create_recurring_automation
```

过滤：

```text
没有周期，不建议自动化。
只是一次性任务，不建议自动化。
涉及高风险外部发送，不建议自动化，只建议创建草稿。
```

### 10.5 ForgottenIntentDetector

目标：发现用户提过计划，但过期后没有后续。

意图模式：

```text
我打算...
我准备...
我要...
计划...
下周开始...
想开始...
I plan to...
I intend to...
I want to start...
```

时间解析：

MVP 不需要完整自然语言时间库。先支持：

```text
明天
后天
下周
下个月
这周
本周
in N days
next week
next month
```

如果无法解析具体时间：

```text
默认 follow_up_after_days = 14
```

后续判断：

```text
从 source memory 创建时间之后
搜索相同 subject/category/关键词
若存在 completed / done / 已完成 / 取消 / 不做了 / started / progress 等后续，则不提醒
```

候选要求：

```text
confidence >= 0.65
urgency >= 0.4
```

### 10.6 ProgressCheckDetector

目标：对长期目标、项目、论文、学习、健康等长期事项做低频进度追踪。

触发对象：

```text
category_code = goal
category_code = project
category_code = career
category_code = health
subject_kind = project
```

触发条件：

```text
距 last_reinforced_at 或 last_updated_at >= threshold
没有 completed/cancelled 状态
没有近期相关记忆
```

默认阈值：

```text
project: 14 天
goal: 14 天
career: 30 天
health: 14 天
paper/thesis: 14 天
```

输出建议：

```text
询问当前进展
建议拆下一步
建议创建提醒
```

---

## 11. OpportunityPolicy

### 11.1 打分公式

```text
score =
  confidence * 0.35
+ utility * 0.25
+ urgency * 0.20
+ tool_readiness * 0.10
- intrusiveness * 0.10
- risk_penalty
```

其中：

```text
tool_readiness:
  required capabilities 全部可用 -> 1.0
  部分可用 -> 0.5
  全部缺失 -> 0.2

risk_penalty:
  low -> 0.0
  medium -> 0.15
  high -> 0.35
```

### 11.2 展示阈值

```text
explicit trigger:
  score >= 0.45

prefetch trigger:
  score >= 0.70
  且与当前 query 有结构化或文本相关性

turn_start trigger:
  score >= 0.80
  且距离上次展示 >= 24h
```

### 11.3 节流规则

```text
同一 opportunity_key：
  shown 后 24h 内不重复展示

同一 opportunity_type：
  一个 session 最多展示 1 条

用户 dismiss 后：
  7 天内不再展示同 key
  dismissed_count >= 2 后默认 invalidated，除非用户显式查询

snoozed：
  snooze_until 前不展示

expired：
  不展示
```

### 11.4 风险规则

```text
低风险：
  询问进展、建议拆解、建议创建本地提醒

中风险：
  建议配置外部工具、建议创建 cron、建议写入日历

高风险：
  建议发送邮件、发消息、发布内容、删除资源
```

MVP：

```text
高风险机会默认不展示，除非用户显式 ask "有什么建议"。
```

---

## 12. Repository 设计

新增 `OpportunityRepository`。

### 12.1 方法

```python
class OpportunityRepository:
    def upsert_candidate(self, candidate: OpportunityCandidate) -> Opportunity:
        ...

    def list_active(
        self,
        owner_user_id: int,
        *,
        limit: int = 5,
        now: datetime | None = None,
        include_snoozed: bool = False,
        opportunity_type: str | None = None,
    ) -> list[Opportunity]:
        ...

    def get(self, opportunity_id: int) -> Opportunity | None:
        ...

    def mark_shown(self, opportunity_id: int, *, shown_at: datetime) -> None:
        ...

    def accept(self, opportunity_id: int) -> None:
        ...

    def dismiss(self, opportunity_id: int) -> None:
        ...

    def snooze(self, opportunity_id: int, *, until: datetime) -> None:
        ...

    def complete(self, opportunity_id: int) -> None:
        ...

    def expire_due(self, owner_user_id: int, *, now: datetime) -> int:
        ...

    def invalidate_by_stream(self, stream_id: int) -> int:
        ...
```

### 12.2 upsert 行为

`upsert_candidate()` 必须：

```text
如果 opportunity_key 不存在：
  插入 pending

如果存在且 status in pending/shown/snoozed：
  更新分数、证据、last_detected_at
  不重置 dismissed/accepted 历史计数

如果 status = dismissed：
  不重新打开，除非 evidence 强度明显增加

如果 status = completed/expired/invalidated：
  不更新为 pending
```

---

## 13. Provider 集成

### 13.1 初始化

`PersonalAssistantProvider` 初始化时：

```text
运行 007_memory_opportunities.sql
初始化 OpportunityRepository
初始化 CapabilityRegistry
初始化 OpportunityEngine
```

失败策略：

```text
OpportunityEngine 初始化失败不应导致 memory provider 整体不可用。
记录 warning，suggest action 返回空建议和 degraded=true。
```

### 13.2 写入链路

以下操作完成后应触发轻量扫描：

```text
_action_add
_action_update
_action_remove
sync_turn
```

规则：

```text
add/update:
  扫描与新增/更新 stream 相关的 detector

remove:
  invalidate_by_stream(stream_id)

sync_turn:
  后台或轻量扫描，失败不阻断对话
```

MVP 可先同步执行，但必须有测试保证失败不影响写入。

### 13.3 Tool action 扩展

现有 action：

```text
suggest
```

需要兼容升级：

```json
{
  "action": "suggest",
  "limit": 3,
  "trigger": "explicit",
  "opportunity_type": "forgotten_intent"
}
```

返回：

```json
{
  "success": true,
  "locale": "zh",
  "count": 2,
  "suggestions": [
    {
      "id": 1,
      "type": "capability_gap",
      "title": "建议配置日历工具",
      "reason": "你记录了一个会议时间，但当前没有可用日历写入能力。",
      "suggestion": "配置日历工具后，我可以帮你创建会议提醒。",
      "score": 0.83,
      "confidence": 0.9,
      "urgency": 0.8,
      "risk_level": "medium",
      "suggested_action": "configure_calendar_tool",
      "action_level": 1,
      "required_capabilities": ["calendar.write"],
      "missing_capabilities": ["calendar.write"],
      "source_stream_ids": [12]
    }
  ]
}
```

保持兼容：

```text
如果旧调用方只读取 suggestion 字段：
  response["suggestion"] = suggestions[0]["suggestion"] 或 ""
```

### 13.4 新增管理 action

新增 action：

```text
opportunity_list
opportunity_accept
opportunity_dismiss
opportunity_snooze
opportunity_complete
opportunity_scan
```

建议 payload：

```json
{
  "action": "opportunity_dismiss",
  "opportunity_id": 1
}
```

```json
{
  "action": "opportunity_snooze",
  "opportunity_id": 1,
  "snooze_until": "2026-05-20T10:00:00+08:00"
}
```

### 13.5 Tool schema 更新

`get_tool_schemas()` 中 `action.enum` 增加：

```text
opportunity_list
opportunity_accept
opportunity_dismiss
opportunity_snooze
opportunity_complete
opportunity_scan
```

新增参数：

```text
opportunity_id: integer
opportunity_type: string
trigger: string
snooze_until: string
include_dismissed: boolean
```

---

## 14. CLI 集成

在 `plugins/memory/personal_assistant/cli.py` 增加：

```text
hermes personal_assistant opportunities list
hermes personal_assistant opportunities scan
hermes personal_assistant opportunities dismiss <id>
hermes personal_assistant opportunities snooze <id> --until <time>
hermes personal_assistant opportunities accept <id>
hermes personal_assistant opportunities complete <id>
```

输出示例：

```text
ID  Type             Score  Title
1   capability_gap   0.83   建议配置日历工具
2   progress_check   0.74   论文目标需要更新进度
```

`show` 可在后续加，MVP 可通过 list 展示核心字段。

CLI 必须走 provider action，不应绕过业务逻辑直接写表。

---

## 15. 动态注入集成

### 15.1 原则

主动建议不能污染每一轮对话。

`prefetch(query)` 中只有在满足以下条件时，才追加机会建议：

```text
query 与机会主体相关
score >= prefetch_threshold
本 session 尚未展示过同类机会
机会不是 dismissed/snoozed/expired
风险不是 high
```

### 15.2 注入格式

建议追加在 memory context 的末尾，使用独立小节：

```text
Relevant memories:
- [Project: hermes-agent / project_convention] 提交前使用 scripts/run_tests.sh。

Possible suggestion:
- 你最近一直在推进 hermes-agent 记忆系统，已有 2 周没有记录整体进度。是否需要我帮你整理下一步计划？
```

MVP 只允许 1 条 `Possible suggestion`。

### 15.3 禁止注入的 query

沿用 dynamic injection 的泛查询防噪规则：

```text
天气、时间、寒暄、通用求助
没有记忆意图的“帮我”
没有主体/项目/目标线索的问题
```

例如：

```text
天气怎么样
你能帮我吗
hello
what time is it
```

不得注入机会建议。

---

## 16. 时间处理

### 16.1 当前时间

所有 detector 必须接收 `now`，测试中不得直接依赖真实时间。

```python
OpportunityContext(now=frozen_now)
```

### 16.2 时间解析 MVP

支持最小集合：

```text
明天
后天
下周
下个月
本周
这周
in N days
next week
next month
```

无法解析时：

```text
ForgottenIntentDetector 默认 follow_up_after_days = 14
ProgressCheckDetector 使用类别默认阈值
```

### 16.3 时区

使用本地 Hermes 配置时区；如果不可用，使用系统本地时区。

测试中必须显式传 timezone-aware datetime。

---

## 17. 隐私与安全

### 17.1 不写敏感工具输出

Detector 必须跳过：

```text
AI thinking
工具错误日志
命令输出全文
密钥、token、password、JWT、cookie
临时 debug 文本
```

### 17.2 外部动作不自动执行

MVP 不调用：

```text
calendar.write
email.send
github.issue.create
automation_update
filesystem.write
shell.run
```

只能输出：

```text
suggested_action
action_payload
requires_confirmation = true
```

### 17.3 证据最小化

返回给 LLM 的 suggestion payload 中：

```text
可以包含短 evidence snippet
不得包含完整敏感文本
不得包含密钥或完整路径中的敏感片段
```

本地 CLI 可以显示更完整的 evidence，但也要过 secret redaction。

---

## 18. 测试策略

必须遵循 TDD，先写测试再实现。

测试命令必须使用仓库 wrapper：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunities.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_integration.py
scripts/run_tests.sh tests/agent/test_personal_assistant_opportunity_injection.py
```

如新增 CLI 测试：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_cli.py
```

### 18.1 单元测试

新增：

```text
tests/plugins/memory/test_personal_assistant_opportunities.py
```

覆盖：

```text
OpportunityCandidate score 计算
opportunity_key 稳定去重
CapabilityRegistry missing capabilities
CapabilityGapDetector
HabitAutomationDetector
ForgottenIntentDetector
ProgressCheckDetector
OpportunityPolicy threshold
OpportunityPolicy snooze/dismiss 节流
OpportunityFormatter 输出
```

### 18.2 Repository 测试

覆盖：

```text
007 migration 建表
upsert 不重复插入
list_active 排除 dismissed/snoozed/expired
mark_shown 增加 shown_count
dismiss 后不再 list_active
snooze_until 前不展示
expire_due 正确过期
invalidate_by_stream 正确失效
```

### 18.3 Provider 集成测试

覆盖：

```text
add 会议记忆后生成 capability_gap
add 每周周记 habit 后生成 automation 建议
add 健身计划后，冻结时间推进 2 周，生成 forgotten_intent
add 论文 goal 后，冻结时间推进 15 天，生成 progress_check
remove source stream 后 opportunity invalidated
suggest action 返回 suggestions[] 和兼容 suggestion 字段
opportunity_dismiss 后 suggest 不再返回该建议
opportunity_snooze 后 snooze_until 前不返回
```

### 18.4 动态注入测试

覆盖：

```text
相关 query 可注入最多 1 条 Possible suggestion
泛查询不注入 suggestion
high risk suggestion 不在 prefetch 注入
session 内不重复注入同类 opportunity
memory context 中 suggestion 不落入持久化 history
```

### 18.5 Hermes 真实链路 smoke

新增脚本：

```text
scripts/smoke_personal_assistant_opportunities.py
```

覆盖：

```text
临时 HERMES_HOME
启用 personal_assistant provider
写入 4 类记忆
运行 opportunity_scan
通过 hermes personal_assistant opportunities list 查看
通过 AIAgent.run_conversation 捕获 api_messages
验证相关 query 注入 Possible suggestion
验证天气/求助 query 不注入
```

---

## 19. 分阶段实施

### Phase 1：Schema + Repository

文件：

```text
007_memory_opportunities.sql
opportunity_repository.py
tests/plugins/memory/test_personal_assistant_opportunity_repository.py
```

验收：

```text
迁移成功
upsert/list/status 全部可测
不会影响现有数据库初始化
```

### Phase 2：Models + Policy + Formatter

文件：

```text
opportunities.py
```

内容：

```text
OpportunityCandidate
Opportunity
OpportunityContext
OpportunityPolicy
OpportunityFormatter
```

验收：

```text
score / threshold / risk / snooze / dismiss 规则可测
```

### Phase 3：Capability Registry

文件：

```text
capabilities.py
```

验收：

```text
能表达 available/missing capabilities
无工具时不崩溃
未知能力默认 missing
```

### Phase 4：Detectors

实现：

```text
CapabilityGapDetector
HabitAutomationDetector
ForgottenIntentDetector
ProgressCheckDetector
```

验收：

```text
四类核心场景均能生成 candidate
泛文本、AI thinking、工具日志不会生成 candidate
```

### Phase 5：Provider Action 集成

修改：

```text
provider.py
get_tool_schemas()
handle_tool_call()
_action_suggest()
```

新增 actions：

```text
opportunity_list
opportunity_scan
opportunity_dismiss
opportunity_snooze
opportunity_accept
opportunity_complete
```

验收：

```text
旧 suggest action 兼容
新 opportunity actions 可用
写入后可扫描机会
```

### Phase 6：CLI 集成

修改：

```text
cli.py
```

验收：

```text
hermes personal_assistant opportunities list
hermes personal_assistant opportunities scan
hermes personal_assistant opportunities dismiss <id>
hermes personal_assistant opportunities snooze <id> --until ...
```

### Phase 7：动态注入集成

修改：

```text
injection.py
provider.py
```

验收：

```text
相关 query 可临时注入 Possible suggestion
泛查询不注入
同 session 不重复
不持久化到 history
```

### Phase 8：真实 Hermes 链路验证

新增：

```text
scripts/smoke_personal_assistant_opportunities.py
tests/agent/test_personal_assistant_opportunity_injection.py
```

验收：

```text
AIAgent.run_conversation 真实 API messages 中能看到机会建议
result["messages"] 中看不到 memory-context / Possible suggestion
```

---

## 20. 最后验收标准

本功能只有在以下标准全部满足时，才算完成。

### 20.1 功能验收

必须通过 4 个端到端场景：

#### 场景 1：能力缺口检测

准备：

```text
写入记忆：明天上午十点有会议
模拟能力：calendar.write 不可用
```

期望：

```text
opportunity_scan 生成 capability_gap
suggest 返回“建议配置日历工具”
missing_capabilities 包含 calendar.write
不会执行任何日历写入
```

#### 场景 2：习惯自动化建议

准备：

```text
写入记忆：每周日晚创建周记
或写入多条相似周记习惯
模拟能力：automation.create 可用或不可用都能给出正确建议
```

期望：

```text
生成 habit_automation
suggested_action 为 create_recurring_reminder 或 create_recurring_automation
不会自动创建 cron
```

#### 场景 3：遗忘提醒

准备：

```text
写入记忆：我打算下周开始健身
冻结时间推进 14 天以上
不写入任何健身后续进展
```

期望：

```text
生成 forgotten_intent
建议询问是否继续或创建提醒
如果补充“已经开始健身/取消计划”，则不再返回该建议
```

#### 场景 4：进度追踪

准备：

```text
写入记忆：3 个月内完成论文
冻结时间推进 14 天以上
无论文相关更新
```

期望：

```text
生成 progress_check
建议询问当前进度或拆下一步任务
如果近期有论文进展记忆，则不触发
```

### 20.2 状态机验收

必须满足：

```text
dismiss 后不再出现在 active suggestions
snooze_until 前不再出现
shown_count 正确增加
completed 后不再出现
source stream 删除后 opportunity invalidated
同一 opportunity_key 不重复插入
```

### 20.3 安全验收

必须满足：

```text
MVP 不执行任何外部副作用动作
不调用 calendar/email/github/automation/filesystem/shell
不把 AI thinking 或工具日志生成 opportunity
不在 suggestion payload 中泄露密钥、token、password、cookie
高风险 opportunity 不进入 prefetch 注入
```

### 20.4 动态注入验收

必须满足：

```text
相关 query 最多注入 1 条 Possible suggestion
天气/时间/寒暄/通用求助不注入
同 session 不重复注入同类 opportunity
注入内容只进入 API messages copy，不写入 result["messages"] 或 session history
```

### 20.5 兼容性验收

必须满足：

```text
现有 personal_assistant add/search/list/update/remove/stats 不回归
旧 action=suggest 仍返回 suggestion 字段
FTS/semantic 不可用时 opportunity 功能仍可降级运行
旧数据库迁移后不会丢失已有 memory_streams
```

### 20.6 测试验收

必须运行并通过：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_repository.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunities.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_integration.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_opportunity_cli.py
scripts/run_tests.sh tests/agent/test_personal_assistant_opportunity_injection.py
python scripts/smoke_personal_assistant_opportunities.py
```

如果新增测试文件名不同，必须至少覆盖同等测试面。

### 20.7 真实 Hermes 验收

必须用临时 `HERMES_HOME` 做真实链路 smoke：

```text
配置 memory.provider = personal_assistant
实例化 AIAgent(skip_memory=False)
确认 agent._memory_manager.has_tool("personal_assistant")
写入四类场景记忆
运行 opportunity_scan
通过 run_conversation 捕获 api_messages
确认 Possible suggestion 注入到 API user message
确认 result["messages"] 不包含 Possible suggestion
```

---

## 21. 实现注意事项

1. 不要把 detector 逻辑塞进 `provider.py`。
2. 不要让 `prefetch()` 每次都扫描全库；扫描应在写入后或显式 scan 时发生。
3. 不要让 opportunity 依赖真实当前时间；测试必须可冻结时间。
4. 不要用旧版本文本作为 current 机会证据。
5. 不要因为 capability detection 失败导致 memory provider 初始化失败。
6. 不要在未确认前执行外部工具。
7. 不要让 `suggest` 返回纯字符串后丢失 evidence、score、action 等结构化信息。
8. 不要只测 repository，不测 Hermes `run_conversation` 注入链路。
9. 不要让 dismissed/snoozed suggestion 在动态注入里复活。
10. 不要把通用求助句误判成记忆建议触发，例如“帮我看看这个问题”。

---

## 22. 推荐提交拆分

建议按以下 conventional commits 拆分：

```text
test(memory): add opportunity repository tests
feat(memory): add opportunity schema and repository

test(memory): add opportunity detector and policy tests
feat(memory): add opportunity engine detectors and policy

test(memory): add opportunity provider action tests
feat(memory): wire opportunities into personal assistant provider

test(memory): add opportunity CLI tests
feat(memory): add personal assistant opportunity CLI

test(memory): add opportunity dynamic injection smoke tests
feat(memory): inject contextual opportunity suggestions

test(memory): add Hermes opportunity E2E smoke
```

如果实现过程中发现已有 `suggest` 旧逻辑需要删除或迁移，应单独提交：

```text
refactor(memory): replace legacy proactive suggestion path with opportunity engine
```

---

## 23. 完成后的用户价值

完成后，`personal_assistant` 不再只是“被问到时才检索记忆”的系统，而会拥有第一版主动性：

```text
它知道用户记过什么
它知道哪些事情还没有后续
它知道哪些行为值得自动化
它知道自己缺什么工具能力
它能在合适时机提出可解释、可拒绝、可确认的建议
```

这会把 Hermes 从“有记忆的问答助手”推进到“能基于长期记忆发现下一步机会的工作伙伴”。
