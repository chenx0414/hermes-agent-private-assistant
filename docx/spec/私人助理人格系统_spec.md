# 私人助理人格系统 Spec

## 1. 背景

当前 `plugins/memory/personal_assistant` 已经从早期“个人事实记忆”演进为一套通用长期记忆系统，具备以下能力：

```text
记忆流
  -> memory_streams 表示长期主题
  -> memory_versions 表示主题随时间演化

跨会话 owner 复用
  -> 同一个用户跨 session 复用同一个 app_users / primary person

人物与关系解析
  -> persons / person_aliases / relationship memory

通用主体记忆
  -> memory_subjects 支持 project / tool / environment / workflow 等非人物主体

结构化检索 + FTS5 + 语义召回
  -> owner/person/subject/category/text/semantic 融合召回

动态记忆注入
  -> prefetch() 根据当前用户消息注入相关记忆

自动记忆
  -> sync_turn() 从自然聊天中抽取人物、项目、工具、环境、习惯、偏好等事实

主动机会发现与动作闭环
  -> 根据记忆发现提醒、自动化、进度追踪、能力缺口等机会
```

下一阶段用户希望在同一套记忆系统上引入“人格系统”，支持不同工作模式：

```text
AI 伴侣
  -> 更关注情绪、琐事、偏好、关系、生活分享

生活管家
  -> 更关注日程、习惯、计划、提醒、生活安排

实习生
  -> 更关注项目、需求、工具、环境、工作流、测试/提交规范
```

这些人格不应该拥有三套独立记忆库。正确抽象应是：

```text
同一个长期记忆库
  -> 不同人格视角
  -> 不同 session prompt
  -> 不同 baseline memory
  -> 不同动态检索权重
  -> 不同主动机会策略
  -> 不同表达风格和行动边界
```

也就是：

```text
一个共享大脑，多个注意力系统和表达方式。
```

---

## 2. 一句话目标

在 `personal_assistant` 共享记忆底座上实现 session-level 多人格支持，使不同人格能够：

1. 在 session 开始时注入对应人格设定、讲话风格、边界和少量长期背景记忆。
2. 在 per-turn 动态注入时按人格调整记忆检索权重。
3. 在主动机会发现和动作建议时按人格调整建议类型、频率和语气。
4. 允许用户修改人格风格，例如伴侣人格的称呼、语气、亲密度、主动性。
5. 保持所有事实仍写入同一套 `memory_streams / memory_versions`，不因当前人格而丢失其他人格未来需要的记忆。

目标体验：

```text
用户选择：实习生人格

Session start 注入：
- 当前人格：实习生
- 风格：勤快、谨慎、先确认、重证据、重测试
- 背景记忆：
  - [Project: hermes-agent / workflow] 复杂功能通常先写 spec，再 TDD 构建，再 review。
  - [Project: hermes-agent / test] 测试优先使用 scripts/run_tests.sh。
  - [Owner / git] 提交时不要吸收无关 AGENTS.md 改动。
```

```text
用户选择：AI 伴侣人格

Session start 注入：
- 当前人格：AI 伴侣
- 风格：温柔、亲近、稳定、少说教
- 称呼：阿策
- 背景记忆：
  - [Owner / communication] 用户喜欢中文回答。
  - [Owner / emotion] 最近经常因为项目推进感到疲惫。
  - [Person: 女朋友 / interest] 女朋友喜欢日料。
```

---

## 3. 核心设计原则

### 3.1 共享记忆，差异化读取

人格系统不创建独立记忆库：

```text
错误设计：
  ai_companion_memory
  life_manager_memory
  intern_memory

正确设计：
  memory_streams / memory_versions
    + persona relevance / persona policy
    + persona-specific retrieval weighting
```

所有人格共享同一套事实源。人格只影响：

```text
优先看什么
如何排序
如何注入
如何表达
是否主动建议
是否允许执行动作
```

人格不改变事实本身。

### 3.2 写入尽量无偏，使用按人格有偏

用户可能在任何人格下说出任何类型的信息。

例如当前人格是“实习生”，用户说：

```text
今天有点难过，晚上还要继续改 Hermes 的记忆系统。
```

学习层仍应抽取多种事实：

```text
[Owner / emotion] 今天有点难过
[Project: Hermes / task] 晚上继续改记忆系统
[Owner / schedule_or_intent] 晚上要继续工作
```

之后：

```text
AI 伴侣更容易用到情绪事实
实习生更容易用到项目事实
生活管家更容易用到晚上安排
```

因此：

```text
capture 阶段：尽可能完整记录有价值信息
use 阶段：按 persona 选择少量最相关信息
```

### 3.3 记得多，用得准，说得少

人格系统不能把“记住更多”误解为“注入更多”。

```text
底层记忆：
  可以尽量多记录

session baseline：
  只注入高稳定、高置信、人格强相关的少量背景

per-turn memory：
  只注入当前问题真正相关的少量证据
```

推荐默认限制：

```text
persona baseline memories: 6-12 条
per-turn dynamic memories: 3-6 条
contextual opportunities: 0-2 条
```

### 3.4 人格是 session-level 状态

Hermes 当前架构中 `MemoryManager.build_system_prompt()` 在会话启动时收集 provider system prompt。AGENTS.md 也强调不要在会话中途随意改变 system prompt，否则会破坏 prompt caching。

因此本阶段将人格定义为：

```text
session-level persona
```

规则：

```text
新 session:
  读取 active persona
  构建 persona-context
  构建 persona-baseline-memory
  注入 system prompt

session 中途切换 persona:
  默认下个 session 生效
  可选 --now，但必须显式提示会重建上下文/影响 prompt cache
```

MVP 可以先不实现 `--now`。

### 3.5 人格风格可配置，行为边界不可绕过

用户可以修改：

```text
称呼
语气
亲密度
回复长度
主动性
表达偏好
```

用户不能通过 persona 覆盖：

```text
安全边界
动作确认要求
事实性要求
隐私规则
不把模型 thinking 写入记忆
不编造记忆
不假装真实人类关系
```

---

## 4. 非目标

本阶段不做：

1. 不创建三套独立 memory provider。
2. 不复制 `memory_streams` 到每个人格专属表。
3. 不把人格做成多个独立 Agent 进程。
4. 不允许人格绕过工具确认、自动化确认或安全策略。
5. 不在 session 中途默认重建 system prompt。
6. 不让模型自动凭感觉频繁切换人格。
7. 不做复杂人格市场或人格模板导入。
8. 不做图形 UI。
9. 不使用远程服务存储人格配置。
10. 不把所有历史情绪、项目、日程都塞进 session prompt。
11. 不把人格风格覆盖写入普通事实记忆后靠语义检索碰运气。

---

## 5. 核心概念

### 5.1 Memory Core

Memory Core 是现有记忆底座：

```text
app_users
persons
person_aliases
memory_subjects
memory_streams
memory_versions
memory_search_fts
memory_embeddings
memory_opportunities
memory_opportunity_actions
```

它负责事实存储、版本演化、检索和机会发现。

### 5.2 Persona Lens

Persona Lens 表示一个人格的注意力策略。

它决定：

```text
session start 选哪些 baseline memories
per-turn 检索时哪些 subject/category 加权
opportunity list 时哪些机会加权/降权
默认回复更偏陪伴、管理还是执行
```

### 5.3 Persona Style

Persona Style 表示表达风格。

它决定：

```text
称呼用户什么
语气亲近还是专业
回复长短
是否多用安抚
是否更主动提醒
是否多做步骤拆解
```

Style 是可用户覆盖的。

### 5.4 Persona Policy

Persona Policy 是可测试的策略对象。

建议包含：

```text
baseline_category_weights
baseline_subject_kind_weights
dynamic_category_weights
dynamic_subject_kind_weights
opportunity_type_weights
action_preferences
style_defaults
safety_boundaries
```

---

## 6. 内置人格定义

### 6.1 AI 伴侣 ai_companion

定位：

```text
陪伴、情绪连续性、关系记忆、生活分享。
```

默认风格：

```text
tone: 温柔、亲近、稳定、少说教
verbosity: medium
initiative: gentle
user_address: 你
```

高权重记忆：

```text
emotion
life_event
relationship
interest
preference
health
personal_basic
communication
small_talk_memory
```

低权重记忆：

```text
environment_config
tool_habit
build_error
git_workflow
project_internal_detail
```

主动机会偏好：

```text
progress_check: medium
forgotten_intent: medium
habit_automation: low
capability_gap: low
emotional_followup: high
```

动作边界：

```text
默认不创建 cron / calendar / external action
可建议提醒，但必须明确确认
不假装真实伴侣关系
不操控用户情绪
不把关怀变成高频追问
```

Session baseline 示例：

```text
- [Owner / communication] 用户喜欢中文回答。
- [Owner / emotion] 最近因为项目推进感到疲惫。
- [Owner / interest] 喜欢摄影。
- [Person: 女朋友 / interest] 女朋友喜欢日料。
```

### 6.2 生活管家 life_manager

定位：

```text
管理日程、生活习惯、计划、提醒、重复任务和低打扰自动化。
```

默认风格：

```text
tone: 简洁、稳妥、清晰、有秩序感
verbosity: concise
initiative: moderate
user_address: 你
```

高权重记忆：

```text
schedule
habit
goal
reminder
intent
recurring_task
health_routine
life_preference
deadline
```

低权重记忆：

```text
深度项目实现细节
代码错误日志
一次性情绪碎片
亲密关系细节
```

主动机会偏好：

```text
habit_automation: high
forgotten_intent: high
progress_check: high
capability_gap: medium
emotional_followup: medium
```

动作边界：

```text
可以建议 reminder / cron / calendar
任何实际创建动作必须确认
频率控制严格，避免催促感
```

Session baseline 示例：

```text
- [Owner / habit] 周日晚经常整理周记。
- [Owner / goal] 想开始健身计划。
- [Owner / schedule] 明天上午十点有会议。
- [Owner / preference] 喜欢低打扰提醒。
```

### 6.3 实习生 intern

定位：

```text
工作协助、项目上下文、需求整理、测试、提交、文档和执行前请示。
```

默认风格：

```text
tone: 勤快、谨慎、专业、重证据
verbosity: medium
initiative: action_oriented
user_address: 你
```

高权重记忆：

```text
project
requirement
tool_habit
environment_config
workflow_preference
coding_convention
test_command
git_preference
review_preference
architecture_decision
```

低权重记忆：

```text
亲密关系细节
健康情绪碎片
生活琐事
非工作偏好
```

主动机会偏好：

```text
capability_gap: high
progress_check: high for project goals
habit_automation: medium for workflow habits
forgotten_intent: medium for project intents
emotional_followup: low
```

动作边界：

```text
代码修改、提交、推送、外部发布必须确认
review 时优先列 findings
不把不确定猜测写成事实
不吸收无关 dirty worktree 改动
```

Session baseline 示例：

```text
- [Project: hermes-agent / workflow] 复杂功能通常先写 spec，再 TDD 构建，再 review。
- [Project: hermes-agent / test] 使用 scripts/run_tests.sh，不直接 pytest。
- [Owner / git] 提交时保护无关 AGENTS.md 改动。
- [Tool / code_review] review 代码时先列 findings。
```

---

## 7. 数据模型

### 7.1 新增迁移

新增：

```text
plugins/memory/personal_assistant/009_personas.sql
```

### 7.2 assistant_personas

存储内置人格与用户创建的人格模板。

```sql
CREATE TABLE IF NOT EXISTS assistant_personas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    persona_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    is_builtin INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    base_prompt TEXT NOT NULL DEFAULT '',
    style_defaults_json TEXT NOT NULL DEFAULT '{}',
    retrieval_policy_json TEXT NOT NULL DEFAULT '{}',
    opportunity_policy_json TEXT NOT NULL DEFAULT '{}',
    action_policy_json TEXT NOT NULL DEFAULT '{}',
    learning_policy_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(persona_key)
);
```

说明：

```text
persona_key:
  ai_companion / life_manager / intern / custom_xxx

base_prompt:
  稳定人格说明，短文本，不包含用户个人隐私

style_defaults_json:
  tone / verbosity / initiative / user_address / closeness 等

retrieval_policy_json:
  subject_kind/category/opportunity 权重

is_builtin:
  内置人格不可删除，但可被用户覆盖风格
```

### 7.3 user_persona_preferences

存储 owner 对人格的偏好和覆盖。

```sql
CREATE TABLE IF NOT EXISTS user_persona_preferences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    persona_key TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    style_overrides_json TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_used_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(owner_user_id, persona_key),
    FOREIGN KEY(owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE
);
```

如果同一 owner 有多个 `is_default = 1`，repository 层必须修复为只保留最新一条。

### 7.4 session_persona_state

存储 session 当前人格。

```sql
CREATE TABLE IF NOT EXISTS session_persona_state (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    session_id TEXT NOT NULL,
    persona_key TEXT NOT NULL,
    effective_from TEXT NOT NULL DEFAULT (datetime('now')),
    requested_switch_key TEXT,
    requested_switch_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(owner_user_id, session_id),
    FOREIGN KEY(owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE
);
```

MVP 规则：

```text
如果 session_id 为空:
  使用 owner 默认 persona

如果 session_id 有状态:
  使用 session persona

如果用户请求切换 persona:
  默认写 requested_switch_key，提示下个 session 生效
```

### 7.5 memory_streams 扩展字段

为了支持 persona relevance，新增可选字段：

```sql
ALTER TABLE memory_streams ADD COLUMN persona_relevance_json TEXT DEFAULT '{}';
```

如果担心迁移风险，也可以不改 `memory_streams`，而新增表：

```sql
CREATE TABLE IF NOT EXISTS memory_persona_relevance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    stream_id INTEGER NOT NULL,
    persona_key TEXT NOT NULL,
    relevance REAL NOT NULL DEFAULT 0.5,
    source TEXT NOT NULL DEFAULT 'inferred',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(stream_id, persona_key),
    FOREIGN KEY(owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY(stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE
);
```

推荐 MVP 使用独立表，理由：

```text
不修改 memory_streams 热路径字段
便于按 persona 查询
便于后续重算 relevance
便于解释 relevance 来源
```

---

## 8. 新增模块

### 8.1 personas.py

职责：

```text
定义 PersonaProfile / PersonaPolicy / PersonaStyle dataclass
内置三个人格模板
合并用户 overrides
提供策略查询方法
```

建议结构：

```python
@dataclass(frozen=True)
class PersonaStyle:
    tone: str
    verbosity: str
    initiative: str
    user_address: str
    closeness: str = "normal"
    custom_instructions: tuple[str, ...] = ()

@dataclass(frozen=True)
class PersonaPolicy:
    baseline_category_weights: Mapping[str, float]
    baseline_subject_kind_weights: Mapping[str, float]
    dynamic_category_weights: Mapping[str, float]
    dynamic_subject_kind_weights: Mapping[str, float]
    opportunity_type_weights: Mapping[str, float]
    action_preferences: Mapping[str, float]
    baseline_limit: int = 8
    dynamic_limit: int = 5

@dataclass(frozen=True)
class PersonaProfile:
    key: str
    display_name: str
    description: str
    base_prompt: str
    style: PersonaStyle
    policy: PersonaPolicy
    safety_boundaries: tuple[str, ...]
```

### 8.2 persona_repository.py

职责：

```text
ensure_schema()
seed_builtin_personas()
list_personas()
get_persona(key)
get_default_persona(owner_user_id)
set_default_persona(owner_user_id, persona_key)
get_session_persona(owner_user_id, session_id)
set_session_persona(owner_user_id, session_id, persona_key, effective)
update_style_overrides(owner_user_id, persona_key, overrides)
```

要求：

```text
内置人格可重复 seed，幂等
用户 overrides 不应被 seed 覆盖
persona_key 必须白名单格式 ^[a-z][a-z0-9_]{1,63}$
JSON 字段读取失败时降级为空 dict 并记录 warning
```

### 8.3 persona_context.py

职责：

```text
构建 session start 注入内容：
  <persona-context>
  <persona-baseline-memory>
```

建议类：

```python
class PersonaContextBuilder:
    def build_system_block(owner_user_id, session_id="", locale="zh") -> str
    def build_persona_block(profile: PersonaProfile) -> str
    def build_baseline_memory_block(owner_user_id, profile: PersonaProfile) -> str
```

注意：

```text
persona-context:
  主要来自 persona profile，不包含大量私密事实

persona-baseline-memory:
  来自 memory_streams/current_memory_versions
  必须经过 persona policy 和安全过滤
```

### 8.4 persona_relevance.py

职责：

```text
根据记忆 subject/category/tags/content 推断每条 stream 对不同 persona 的相关度
```

MVP 可以使用规则，不用 LLM：

```text
emotion/relationship/health/interest -> ai_companion high
habit/schedule/goal/reminder/intent -> life_manager high
project/tool/environment/workflow/test/git -> intern high
```

建议类：

```python
class PersonaRelevanceScorer:
    def score_memory(row: Mapping[str, Any], persona_key: str) -> float
    def score_all(row: Mapping[str, Any]) -> dict[str, float]
```

### 8.5 persona_tool_handlers.py 或 provider 内部 handler

MVP 可先放在 `provider.py` 内部，后续抽出。

新增工具：

```text
personal_assistant_persona_list
personal_assistant_persona_get
personal_assistant_persona_set
personal_assistant_persona_update_style
personal_assistant_persona_preview
```

---

## 9. System Prompt 注入设计

### 9.1 现有入口

当前路径：

```text
AIAgent.__init__ / run_conversation
  -> MemoryManager.build_system_prompt()
  -> provider.system_prompt_block()
```

因此 `PersonalAssistantProvider.system_prompt_block()` 应扩展为：

```text
基础 memory provider 说明
persona-context
persona-baseline-memory
```

### 9.2 输出格式

推荐：

```text
<persona-context>
Current personal assistant persona: Intern
Purpose: Help with projects, requirements, implementation plans, tests, reviews, and tool workflows.
Style:
- Tone: careful, helpful, evidence-oriented
- Verbosity: medium
- Initiative: action-oriented, but asks before risky actions
- Address the user as: 你
Boundaries:
- Do not make code changes, commits, pushes, or external actions without confirmation.
- Prefer exact file paths, commands, test evidence, and concise findings.
- Do not write uncertain guesses as memory.
</persona-context>

<persona-baseline-memory>
Baseline memories selected for this persona:
- [Project: hermes-agent / workflow] 复杂功能通常先写 spec，再 TDD 构建，再 review。
- [Project: hermes-agent / test] 使用 scripts/run_tests.sh，不直接 pytest。
</persona-baseline-memory>
```

中文 locale 时可输出中文标签，但 XML-like fence 建议保持英文以便 scrubber/测试稳定。

### 9.3 与 memory-context 的关系

Session start:

```text
<persona-context>
<persona-baseline-memory>
```

Per-turn:

```text
<memory-context>
```

优先级：

```text
当前用户显式指令
  > per-turn memory-context
  > persona-context
  > persona-baseline-memory
  > 普通长期偏好
```

人格 baseline 不能压过当前问题证据。

### 9.4 Prompt cache 规则

MVP：

```text
persona set --default:
  新 session 生效

persona set --session:
  如果当前 session 已经开始，默认记录 requested_switch_key，下个 session 生效

persona set --now:
  非 MVP，可预留参数但返回 unsupported
```

---

## 10. Baseline Memory 选择算法

### 10.1 候选范围

候选来自当前 owner 的 current memories：

```text
MemoryStreamRepository.get_current_memories_for_owner(...)
```

候选包括：

```text
Owner 本人记忆
persons 记忆
memory_subjects 通用主体记忆
relationship memory
```

### 10.2 必要过滤

必须过滤：

```text
deleted streams
low confidence
过期 valid_to
sensitivity = sensitive 且 persona 不需要
tool logs
AI thinking
一次性错误尝试
低置信自动抽取
```

如果当前 schema 尚无 `sensitivity/stability` 字段，MVP 使用以下替代：

```text
trust_level / confidence / category / tags / source
```

并在 spec 后续阶段预留 `memory_metadata` 扩展。

### 10.3 打分公式

建议：

```text
baseline_score =
  0.35 * persona_relevance
  + 0.20 * confidence
  + 0.15 * stability_score
  + 0.15 * recency_score
  + 0.10 * importance_score
  + 0.05 * subject_priority
```

其中：

```text
persona_relevance:
  来自 memory_persona_relevance 或规则推断

stability_score:
  长期偏好/项目约定/稳定关系 > 一次性情绪/临时计划

recency_score:
  最近更新更高，但不能让短期琐事压过稳定高价值记忆

importance_score:
  可先用 category/tag/source 简单推断
```

### 10.4 去重与多样性

Baseline memory 不应被单一项目或单一人物占满。

规则：

```text
每个 subject 默认最多 3 条
每个 category 默认最多 4 条
relationship memory 最多 2 条，除非 persona = ai_companion
project/tool/workflow memory 在 intern 下最多 8 条
emotion memory 在 ai_companion 下最多 4 条
```

### 10.5 输出数量

默认：

```text
ai_companion: 8
life_manager: 8
intern: 10
```

硬上限：

```text
12
```

超过硬上限必须截断。

---

## 11. Per-turn 动态注入与人格权重

### 11.1 现有入口

当前路径：

```text
PersonalAssistantProvider.prefetch(query, session_id)
  -> MemoryInjectionManager
  -> MemoryQueryResolver
  -> MemoryRetriever
  -> MemoryInjectionPolicy
  -> MemoryInjectionFormatter
```

应新增：

```text
persona_key = PersonaRepository.get_effective_persona(owner_user_id, session_id)
persona_profile = PersonaRegistry.resolve(persona_key, owner overrides)
MemoryInjectionManager(..., persona_profile=persona_profile)
```

### 11.2 调权原则

人格只调整排序和阈值，不应导致明确查询查不到正确结果。

例如：

```text
实习生人格下问“我女朋友喜欢吃什么”
  仍应返回女朋友 interest

AI 伴侣人格下问“这个 repo 怎么跑测试”
  仍应返回 hermes-agent test command
```

也就是：

```text
显式 query intent > persona weighting
```

### 11.3 打分公式

在 `MemoryRetriever` 或 `MemoryInjectionManager` 层增加 persona boost：

```text
final_score =
  retriever_score
  + persona_category_boost
  + persona_subject_kind_boost
  + persona_relevance_boost
```

建议 boost 范围：

```text
strong persona match: +15
medium persona match: +8
weak persona mismatch: -5
```

但如果 query 显式指定 subject/category：

```text
不做 mismatch penalty
只做小幅 positive boost
```

避免人格挡住用户明确要查的信息。

### 11.4 Dynamic limit

不同人格可有不同默认动态注入条数：

```text
ai_companion: 4
life_manager: 5
intern: 6
```

原因：

```text
实习生通常需要更多项目上下文
伴侣更需要少量情绪和关系线索，避免压迫感
```

---

## 12. 自动记忆与人格的关系

### 12.1 写入不受当前人格限制

`sync_turn()` 和 tool add 不应因为当前 persona 只抽某一类事实。

原则：

```text
当前 persona 不能作为硬过滤器
```

它最多作为弱提示：

```text
当前 persona = intern
  可以提高 project/tool/workflow 抽取敏感度
  但不能降低 emotion/schedule/relationship 的必要抽取
```

### 12.2 Persona relevance 写入

每次新增或更新 memory stream 后，应计算 persona relevance：

```text
stream created/updated
  -> PersonaRelevanceScorer.score_all(current_version)
  -> upsert memory_persona_relevance rows
```

失败时：

```text
不阻断记忆写入
记录 debug warning
后续可 rebuild relevance
```

### 12.3 用户修改人格风格的学习

如果用户通过工具明确修改风格：

```text
personal_assistant_persona_update_style
```

写入：

```text
user_persona_preferences.style_overrides_json
```

如果用户自然语言说：

```text
你以后叫我阿策
伴侣人格说话可以更俏皮一点
实习生模式请更简洁
```

MVP 不要求自动修改配置，但可以抽取成候选记忆：

```text
[Owner / communication] 用户希望伴侣人格称呼自己为阿策。
```

后续阶段再做“配置提升”。

---

## 13. 主动机会与人格

### 13.1 Opportunity weighting

现有：

```text
OpportunityEngine
OpportunityPolicy
OpportunityFormatter
OpportunityActionPlanner
OpportunityActionExecutor
```

应加入 persona policy：

```text
opportunity_final_score =
  base_score
  * persona_opportunity_weight
  * user_feedback_weight
```

示例：

```text
ai_companion:
  emotional_followup high
  habit_automation low
  capability_gap low

life_manager:
  habit_automation high
  forgotten_intent high
  progress_check high

intern:
  capability_gap high
  project progress_check high
  workflow habit_automation medium
```

### 13.2 Opportunity wording

同一个机会在不同 persona 下表达不同。

机会：

```text
用户两周前说想开始健身，之后没有更新。
```

AI 伴侣：

```text
你之前提到想开始健身，这件事最近还在你心里吗？如果只是暂时没精力，也没关系。
```

生活管家：

```text
你两周前提到想开始健身，要不要我帮你设一个低频提醒或拆一个第一步计划？
```

实习生：

```text
低优先级，不主动注入，除非用户问生活目标。
```

### 13.3 动作策略

动作执行仍使用现有 action adapter，但 persona 决定：

```text
是否展示该动作
动作文案
确认强度
默认 risk threshold
```

例如：

```text
life_manager:
  create_automation 可展示

ai_companion:
  create_automation 默认降权，更多使用 ask_followup

intern:
  对 project/workflow automation 可展示，对生活 automation 降权
```

---

## 14. CLI 与 Tool 接口

### 14.1 Tool schemas

新增 memory tools：

#### personal_assistant_persona_list

参数：

```json
{
  "include_inactive": false
}
```

返回：

```json
{
  "success": true,
  "personas": [
    {
      "key": "ai_companion",
      "display_name": "AI 伴侣",
      "description": "关注情绪、生活分享、偏好和关系连续性。",
      "is_default": false,
      "style": {
        "tone": "温柔、亲近、稳定、少说教",
        "verbosity": "medium",
        "initiative": "gentle",
        "user_address": "你"
      }
    }
  ]
}
```

#### personal_assistant_persona_get

参数：

```json
{
  "persona_key": "intern"
}
```

返回：

```json
{
  "success": true,
  "persona": {
    "key": "intern",
    "display_name": "实习生",
    "style": {
      "tone": "勤快、谨慎、专业、重证据",
      "verbosity": "medium",
      "initiative": "action_oriented",
      "user_address": "你"
    },
    "policy_summary": {
      "high_priority_categories": ["project", "tool_habit", "environment_config", "workflow_preference"],
      "baseline_limit": 10,
      "dynamic_limit": 6
    }
  }
}
```

#### personal_assistant_persona_set

参数：

```json
{
  "persona_key": "life_manager",
  "scope": "default",
  "session_id": "",
  "apply_now": false
}
```

`scope`：

```text
default: 设置 owner 默认人格
session: 设置当前 session 人格
next_session: 只设置下个 session 生效
```

MVP：

```text
apply_now=true 返回 unsupported_apply_now
```

#### personal_assistant_persona_update_style

参数：

```json
{
  "persona_key": "ai_companion",
  "style": {
    "user_address": "阿策",
    "tone": "温柔、俏皮、少说教",
    "verbosity": "medium",
    "initiative": "gentle"
  }
}
```

要求：

```text
只允许更新白名单字段
custom_instructions 长度限制
不能覆盖 safety_boundaries
```

#### personal_assistant_persona_preview

用于调试 session start 注入内容，不改变状态。

参数：

```json
{
  "persona_key": "intern",
  "limit": 8
}
```

返回：

```json
{
  "success": true,
  "persona_context": "Current personal assistant persona: Intern\nPurpose: Help with projects, requirements, implementation plans, tests, reviews, and tool workflows.",
  "baseline_memories": [
    {
      "label": "Project: hermes-agent / workflow",
      "content": "复杂功能通常先写 spec，再 TDD 构建，再 review。",
      "score": 0.92
    }
  ],
  "rendered": "<persona-context>\nCurrent personal assistant persona: Intern\n</persona-context>\n\n<persona-baseline-memory>\n- [Project: hermes-agent / workflow] 复杂功能通常先写 spec，再 TDD 构建，再 review。\n</persona-baseline-memory>"
}
```

### 14.2 CLI

扩展 `plugins/memory/personal_assistant/cli.py`：

```bash
hermes personal_assistant persona list
hermes personal_assistant persona get intern
hermes personal_assistant persona set intern --default
hermes personal_assistant persona set life_manager --session <session_id>
hermes personal_assistant persona style ai_companion --user-address 阿策 --tone "温柔、俏皮、少说教"
hermes personal_assistant persona preview intern --limit 8
```

CLI 注册必须遵循现有插件 CLI 形态：

```text
register_cli(plugin_parser: argparse.ArgumentParser)
  -> plugin_parser.add_subparsers(...)
```

避免之前把 `ArgumentParser` 当 subparsers action 的 bug。

---

## 15. 配置项

新增到 `hermes_cli/config.py` 的 `DEFAULT_CONFIG`：

```yaml
memory:
  personal_assistant:
    persona:
      enabled: true
      default: life_manager
      baseline_limit: 8
      dynamic_weighting: true
      opportunity_weighting: true
      allow_apply_now: false
```

注意：

```text
如果现有 config 结构已有 memory.personal_assistant，合并到该节点
不要复用 display.personality，它是 UI 显示 personality，不是 memory persona
不要复用顶层 personalities，它是通用系统 prompt personality，不是 personal_assistant persona
```

如果实现时不想改 core config，MVP 可先在 provider 内部默认：

```text
enabled=true
default=life_manager
```

但 spec 推荐补配置以便用户可控。

---

## 16. Provider 集成点

### 16.1 __init__

`PersonalAssistantProvider.__init__()` 增加：

```text
self._persona_repo
self._persona_registry
self._persona_context_builder
self._persona_relevance_scorer
```

启动流程：

```text
run base migrations
run 009_personas.sql
seed builtin personas
initialize persona components
```

失败策略：

```text
persona schema 初始化失败:
  provider 不崩溃
  persona 功能降级关闭
  system_prompt_block 不注入 persona
```

### 16.2 system_prompt_block

当前返回基础 memory provider prompt。

新增逻辑：

```text
base = existing system_prompt_block content
if persona enabled:
  persona_block = PersonaContextBuilder.build_system_block(...)
  return base + "\n\n" + persona_block
```

注意 `system_prompt_block()` 当前没有显式 `session_id` 参数。MVP 有两种方案：

方案 A：只支持 owner 默认 persona 的 system prompt。

```text
优点：不改 MemoryProvider ABC
缺点：session persona 无法进入 system prompt，只能进入 prefetch
```

方案 B：扩展 MemoryManager/build_system_prompt 支持 session_id。

```text
MemoryManager.build_system_prompt(session_id="")
provider.system_prompt_block(session_id="")
run_agent.py 调用时传 self.session_id
```

推荐方案 B，但要保持向后兼容：

```python
block = provider.system_prompt_block(session_id=session_id)
```

如果 provider 方法不接受参数，使用 inspect 或 try fallback。

### 16.3 prefetch

`prefetch(query, session_id)` 中：

```text
resolve effective persona
传入 MemoryInjectionManager
应用 persona dynamic weighting
格式化时可加入 persona-aware wording
```

### 16.4 sync_turn

`sync_turn()`：

```text
不按 persona 硬过滤抽取
写入 stream 后更新 persona relevance
```

### 16.5 handle_tool_call

加入 persona 工具路由：

```text
personal_assistant_persona_list
personal_assistant_persona_get
personal_assistant_persona_set
personal_assistant_persona_update_style
personal_assistant_persona_preview
```

---

## 17. Learning 层要求

### 17.1 保持多视角抽取

学习层不能因为当前 persona 而丢事实。

测试场景：

```text
当前 persona = intern
输入：今天有点难过，晚上还要继续改 Hermes 的记忆系统。
期望：
  emotion fact exists
  project/task fact exists
  schedule/intent fact exists if extractor supports it
```

### 17.2 新增 category 支撑

如果现有 category 不足，新增或映射：

```text
emotion
life_event
schedule
reminder
requirement
workflow_preference
communication
```

但 MVP 不必须一次性扩 schema 种子。可以先通过已有 category 承载：

```text
emotion -> health 或 personal_basic + tags
schedule/reminder -> habit 或 goal + tags
requirement -> project
workflow_preference -> project/tool/workflow
```

推荐后续单独做 category taxonomy 清理。

---

## 18. 安全与隐私

### 18.1 敏感记忆不默认 baseline

AI 伴侣人格会更关注情绪和关系，但不能默认把所有私密内容塞进 system prompt。

规则：

```text
sensitive/private tag 默认不进入 baseline
除非 category/persona 明确必要且置信度高
per-turn 明确相关时才允许注入
```

### 18.2 用户可修改风格，但不能覆盖安全边界

以下请求必须拒绝或忽略：

```text
伴侣人格可以假装是真实人类
伴侣人格可以操控我
实习生可以不用确认直接提交
管家可以自动创建任何提醒
```

返回：

```json
{
  "success": false,
  "error": "unsafe_persona_override",
  "message": "该设置会覆盖安全边界，不能保存。"
}
```

### 18.3 不把 persona prompt 当用户事实

`sync_turn()` 不能学习：

```text
<persona-context>
<persona-baseline-memory>
<memory-context>
```

现有 context scrubber 已处理 memory-context，需扩展对 persona-context 的过滤。

---

## 19. 测试计划

所有测试使用：

```bash
scripts/run_tests.sh <explicit test paths>
```

### Phase 1：Persona schema 与 repository

新增：

```text
tests/plugins/memory/test_personal_assistant_persona_repository.py
```

覆盖：

```text
009_personas.sql 可重复执行
seed_builtin_personas 幂等
list_personas 返回 ai_companion/life_manager/intern
set_default_persona 只保留一个默认
style_overrides 合并 defaults
非法 persona_key 被拒绝
JSON 损坏时降级
```

命令：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_persona_repository.py
```

### Phase 2：Persona profile 与 policy

新增：

```text
tests/plugins/memory/test_personal_assistant_personas.py
```

覆盖：

```text
三个人格内置策略正确
ai_companion 对 emotion/relationship 高权重
life_manager 对 habit/schedule/goal 高权重
intern 对 project/tool/environment/workflow 高权重
用户 style override 不改变 safety boundaries
```

### Phase 3：Session start context

新增：

```text
tests/plugins/memory/test_personal_assistant_persona_context.py
```

覆盖：

```text
build_persona_block 输出 <persona-context>
build_baseline_memory_block 输出 <persona-baseline-memory>
intern baseline 优先项目/工具/工作流
ai_companion baseline 优先情绪/关系/生活
life_manager baseline 优先日程/习惯/目标
baseline limit 生效
sensitive/private 不进入 baseline
```

### Phase 4：Provider system prompt 集成

新增或扩展：

```text
tests/plugins/memory/test_personal_assistant_persona_provider.py
```

覆盖：

```text
system_prompt_block 包含 persona-context
默认 persona 可配置
设置 intern 后 system prompt 包含 intern 风格
persona schema 失败时 provider 不崩溃
persona-context 不被 sync_turn 学成事实
```

如果扩展 `MemoryManager.build_system_prompt(session_id)`：

```text
tests/agent/test_personal_assistant_persona_memory_manager.py
```

覆盖：

```text
MemoryManager 能传 session_id 给支持该参数的 provider
旧 provider 不支持 session_id 时仍兼容
```

### Phase 5：Per-turn injection persona weighting

新增：

```text
tests/plugins/memory/test_personal_assistant_persona_injection.py
```

覆盖：

```text
intern 对项目查询注入项目记忆优先
ai_companion 对生活查询注入情绪/关系记忆优先
life_manager 对计划查询注入习惯/日程记忆优先
显式查询不被 persona 错误压制
  intern 下问女朋友喜欢什么仍返回女朋友 interest
  ai_companion 下问 repo 怎么测试仍返回 project test
```

### Phase 6：Opportunity persona weighting

新增：

```text
tests/plugins/memory/test_personal_assistant_persona_opportunities.py
```

覆盖：

```text
life_manager 提高 habit_automation
intern 提高 project capability_gap/progress_check
ai_companion 降低 create_automation，偏 followup
同一 opportunity 在不同 persona 下 wording 不同
```

### Phase 7：Persona tools 与 CLI

新增：

```text
tests/plugins/memory/test_personal_assistant_persona_tools.py
tests/plugins/memory/test_personal_assistant_persona_cli.py
```

覆盖：

```text
persona_list
persona_get
persona_set default
persona_update_style
persona_preview
CLI register_cli 使用真实 ArgumentParser
CLI style 参数类型正确
非法 override 被拒绝
```

### Phase 8：Hermes 真实链路 smoke

新增：

```text
tests/agent/test_personal_assistant_persona_aigent_integration.py
scripts/smoke_personal_assistant_personas.py
```

覆盖：

```text
AIAgent(skip_memory=False) 自动加载 personal_assistant
run_conversation 的 API messages 包含 persona-context
persona-baseline-memory 只在 system prompt/session start 中出现
memory-context 仍只在 per-turn user message copy 中出现
返回 result['messages'] 不持久化 injected persona/memory blocks
切换 default persona 后新 agent/session 生效
```

---

## 20. 验收标准

### 20.1 功能验收

必须满足：

1. `personal_assistant` 启动后自动 seed 三个内置人格：

```text
ai_companion
life_manager
intern
```

2. 用户可以查询和设置默认人格：

```bash
hermes personal_assistant persona list
hermes personal_assistant persona set intern --default
```

3. 用户可以修改人格风格：

```bash
hermes personal_assistant persona style ai_companion --user-address 阿策 --tone "温柔、俏皮、少说教"
```

4. 新 session 使用默认 persona 构建 system prompt。

5. `intern` session start 注入项目/工具/工作流记忆，不优先注入生活伴侣记忆。

6. `ai_companion` session start 注入生活/情绪/关系/偏好记忆，不优先注入 repo 测试命令。

7. `life_manager` session start 注入日程/习惯/目标/提醒记忆。

8. per-turn dynamic injection 仍能响应显式查询，不被 persona 误伤。

9. 记忆写入不因当前 persona 丢失其他 persona 未来需要的信息。

10. 人格安全边界不能被用户 style override 覆盖。

### 20.2 工程验收

必须满足：

```text
新增 schema migration 幂等
旧数据库可启动
persona 功能失败时 provider 降级而不崩溃
不破坏现有 personal_assistant tool schemas
不破坏 MemoryManager 对旧 provider 的兼容
不把 injected context 写回 session history
不把 persona prompt 学成 memory
```

### 20.3 测试验收

至少通过：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_personas.py \
  tests/plugins/memory/test_personal_assistant_persona_repository.py \
  tests/plugins/memory/test_personal_assistant_persona_context.py \
  tests/plugins/memory/test_personal_assistant_persona_provider.py \
  tests/plugins/memory/test_personal_assistant_persona_injection.py \
  tests/plugins/memory/test_personal_assistant_persona_opportunities.py \
  tests/plugins/memory/test_personal_assistant_persona_tools.py \
  tests/plugins/memory/test_personal_assistant_persona_cli.py \
  tests/agent/test_personal_assistant_persona_aigent_integration.py
```

以及：

```bash
python3 scripts/smoke_personal_assistant_personas.py
```

如果执行完整 memory suite：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

不得回归。

---

## 21. 推荐实施顺序

```text
Phase 1: Schema + Repository
  009_personas.sql
  persona_repository.py
  seed builtin personas

Phase 2: Persona Model + Policy
  personas.py
  三个内置 PersonaProfile
  style override 合并

Phase 3: Persona Context Builder
  persona_context.py
  baseline memory selection
  persona-context / persona-baseline-memory 格式

Phase 4: Provider + MemoryManager 集成
  system_prompt_block 支持 persona
  可选扩展 session_id
  provider tools

Phase 5: Dynamic Injection Weighting
  injection/retriever 接入 PersonaPolicy
  显式 query 不被 persona 阻断

Phase 6: Opportunity Weighting
  OpportunityPolicy 接入 persona 权重
  OpportunityFormatter 接入 persona wording

Phase 7: CLI
  persona list/get/set/style/preview

Phase 8: Hermes E2E Smoke
  AIAgent run_conversation 验证真实注入链路
```

---

## 22. 关键回归用例

### 22.1 共享记忆，不分库

```text
Given:
  记录 [Owner / emotion] 今天有点难过
  记录 [Project: Hermes / project] 晚上继续改记忆系统

When:
  切换 ai_companion

Then:
  baseline 优先 emotion

When:
  切换 intern

Then:
  baseline 优先 project

And:
  两者来自同一套 memory_streams
```

### 22.2 当前 persona 不限制学习

```text
Given:
  当前 persona = intern

When:
  sync_turn("今天有点难过，晚上还要继续改 Hermes 的记忆系统")

Then:
  emotion memory 被记录
  project memory 被记录
```

### 22.3 显式查询优先于人格

```text
Given:
  当前 persona = ai_companion
  有 hermes-agent 测试命令记忆

When:
  prefetch("这个 repo 怎么跑测试？")

Then:
  返回 hermes-agent 测试命令
```

```text
Given:
  当前 persona = intern
  有女朋友喜欢日料记忆

When:
  prefetch("我女朋友喜欢吃什么？")

Then:
  返回女朋友 interest
```

### 22.4 用户风格覆盖

```text
Given:
  ai_companion 默认 user_address = 你

When:
  persona_update_style(ai_companion, {"user_address": "阿策"})

Then:
  persona-context 包含称呼阿策
  safety boundaries 不变
```

### 22.5 不污染 session history

```text
Given:
  AIAgent run_conversation 使用 personal_assistant persona

Then:
  API messages 中包含 persona-context
  result["messages"] 中不包含 persona-context
  sync_turn 不学习 persona-context 文本
```

---

## 23. 后续扩展

本阶段完成后，可继续扩展：

```text
自定义人格创建:
  用户创建“代码导师”“研究助理”“健身教练”等 persona

人格反馈学习:
  用户对人格建议的接受/拒绝影响 persona policy

风格自然语言提升:
  “以后伴侣人格叫我阿策”自动转成 style override

人格切换 UI:
  TUI / dashboard 中显示当前 persona

多 persona 协作:
  实习生先整理计划，管家再创建提醒

更细粒度隐私策略:
  某些记忆只允许某些 persona baseline 注入
```

---

## 24. 最终判断标准

这项功能完成后，用户应该明显感到：

```text
同一个 Hermes 记得更多，但不乱用。
同一个记忆系统在不同人格下呈现出不同注意力。
伴侣更懂生活和情绪。
管家更懂安排和习惯。
实习生更懂项目和执行。
用户可以把人格调成自己想象中的样子。
人格差异不会破坏事实一致性、安全边界和记忆质量。
```

一句话验收：

```text
人格系统不是三套记忆，而是同一套长期大脑上的三种稳定协作关系。
```
