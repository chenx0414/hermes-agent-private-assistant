# 通用记忆系统定位升级 Spec

## 1. 背景

当前 `personal_assistant` 已经完成了长期记忆系统的关键基础能力：

```text
跨会话 owner 复用
  -> 同一个主用户跨 session 复用同一个 app_users / primary person

记忆流
  -> memory_streams 表示稳定长期主题
  -> memory_versions 表示主题随时间演化的版本

人物与关系解析
  -> persons / person_aliases / relationship memory
  -> 女朋友 / Emma / 小陈 / leader 等称呼解析到 person_id

结构化检索 + FTS5 + 语义召回
  -> owner / person / relation / category / text / semantic 融合召回

动态记忆注入
  -> AIAgent.run_conversation() 每轮通过 prefetch() 临时注入相关记忆

自动记忆
  -> sync_turn() 能从自然聊天中抽取部分 person_name / relation / category

人物建档 CLI
  -> 用户可以确定性创建和补齐人物档案
```

这套能力目前主要围绕“以人为本”的私人助理场景：

```text
我喜欢什么
女朋友喜欢什么
段勇是谁
我和某人的关系是什么
```

但真实 Hermes 使用场景不止是个人关系和偏好。用户希望 Hermes 作为长期工作伙伴，还能记住：

```text
项目约定
工具习惯
环境配置
测试命令
提交偏好
代码 review 方式
架构决策
故障排查经验
真实数据库路径
```

例如：

```text
hermes-agent 提交前必须使用 scripts/run_tests.sh。
用户习惯先写 spec，再 TDD，再标准 git 提交。
私人助理数据库路径是 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。
review 代码时要先列 findings。
如果问段勇是谁，应先查 personal_assistant，不要先 web 搜索。
```

这些不是“某个人的偏好”那么简单，而是用户、项目、工具、环境和工作流共同构成的长期工作记忆。

因此，本阶段要把 `personal_assistant` 从“人物中心的私人信息库”升级为：

```text
owner 中心的通用长期记忆系统
```

其中 `person` 仍然重要，但它只是通用记忆主体的一种。

---

## 2. 一句话目标

将当前模型：

```text
owner
  -> persons
      -> memory_streams
          -> memory_versions
```

升级为兼容现有实现的通用模型：

```text
owner
  -> subjects
      type = person | project | tool | environment | workflow | resource | organization | concept | general
      aliases
      -> memory_streams
          -> memory_versions
```

MVP 不要求立刻把 `persons` 表删除或重构成 `subjects` 表。MVP 的实现策略是：

```text
保留 persons 作为人物事实源
新增 memory_subjects 表承载非人物主体
在 memory_streams 上新增可选 memory_subject_id / subject_kind
非人物记忆仍使用 primary person 作为兼容锚点
检索、FTS、semantic、injection 理解新的 subject 语义
```

最终用户体验应变成：

```text
用户：这个 repo 提交前怎么跑测试？

注入：
Relevant memories:
- [Project: hermes-agent / project_convention] 提交前使用 scripts/run_tests.sh。
- [Owner / workflow_preference] 用户喜欢先 spec，再 TDD，再标准 git 提交。
```

```text
用户：私人助理数据库在哪？

注入：
Relevant memories:
- [Environment: Hermes personal_assistant / environment_config] 数据库路径是 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。
```

```text
用户：段勇是谁？

注入：
Relevant memories:
- [段勇 / personal_basic] 段勇是用户的 leader，工作在搜狐。
- [Owner -> 段勇 / relationship] leader。
```

---

## 3. 非目标

本阶段不做：

1. 不删除或重写现有 `persons` 表。
2. 不把历史 person memory 一次性迁移成全新 subject schema。
3. 不替换现有 `memory_streams / memory_versions` 记忆流模型。
4. 不引入外部数据库。
5. 不强制启用 embedding 或远程 embedding provider。
6. 不把所有工具输出、推理过程、计划草稿都写入记忆。
7. 不把临时 task state 当成长期记忆。
8. 不让动态注入破坏 prompt cache。
9. 不把 `memory_subjects` 设计成复杂知识图谱。
10. 不做跨 owner 共享记忆。
11. 不在一次 PR 中完成完整 UI/TUI 管理界面。

可以预留接口，但 MVP 必须保持：

```text
本地 SQLite
可降级
可测试
兼容旧 API
兼容已有数据库
```

---

## 4. 核心原则

### 4.1 owner 是记忆库主人，不是所有事实的主体

`app_users` 仍然表示这套本地记忆库属于谁：

```text
username = owner
```

但一条记忆的主体可以是：

```text
Owner 本人
段勇
hermes-agent 项目
scripts/run_tests.sh 工具习惯
Hermes runtime 环境
代码 review 工作流
某个架构决策
```

因此不能继续把所有非人物事实都硬塞成：

```text
Owner / personal_basic
```

### 4.2 person 是 subject 的一种，不是唯一 subject

新的抽象应是：

```text
subject_type = person
subject_type = project
subject_type = tool
subject_type = environment
subject_type = workflow
subject_type = resource
subject_type = organization
subject_type = concept
subject_type = general
```

其中：

```text
subject_type = person
```

继续由现有：

```text
persons
person_aliases
IdentityResolver
PersonAliasResolver
```

负责。

非人物 subject 由新增：

```text
memory_subjects
memory_subject_aliases
MemorySubjectResolver
```

负责。

### 4.3 记忆流仍然是唯一长期事实模型

无论主体是人、项目、工具还是环境，事实都必须落到：

```text
memory_streams
memory_versions
```

不能新增平行事实源，例如：

```text
project_notes
tool_preferences
env_configs
```

这些可以是 subject 类型或 category，但不能绕开记忆流。

### 4.4 自动记忆宁可少写，不能脏写

通用记忆比人物记忆更容易变脏。必须禁止写入：

```text
AI 自己的 thinking
assistant 的推理过程
一次性计划草稿
工具调用日志
测试输出噪声
未确认的推测
临时 todo
没有稳定价值的寒暄
```

写入条件必须更严格：

```text
用户明确表达长期偏好、约定、配置、决策
或用户显式要求记住
或系统从高精度规则识别出稳定工作事实
```

### 4.5 检索先私有记忆，后外部搜索

当 query 涉及：

```text
用户本人
用户认识的人
当前 repo / 当前项目
Hermes 本地配置
用户工具习惯
之前约定
之前决策
```

应优先走：

```text
personal_assistant search / prefetch
```

只有当本地记忆无命中，且问题需要外部事实时，才考虑 web search。

### 4.6 动态注入必须低噪声

通用记忆注入不能变成“所有项目规则都塞给模型”。注入策略必须按 query intent 选择：

```text
问人        -> person / relationship memories
问项目      -> project_convention / project_fact / decision
问工具      -> tool_habit / troubleshooting
问环境      -> environment_config
问怎么做    -> workflow_preference / project_convention
问之前为何  -> decision / history
```

泛请求必须不注入：

```text
帮我写个脚本
你能帮我吗
how are you
what is the weather
```

但带记忆意图的请求应注入：

```text
帮我看看这个 repo 提交前要注意什么
请帮我查一下私人助理数据库在哪
帮我回忆一下这个模块之前怎么设计的
```

---

## 5. 当前实现约束

### 5.1 `memory_streams.subject_person_id` 目前是 NOT NULL

当前 schema：

```sql
subject_person_id INTEGER NOT NULL
```

这意味着每条 stream 必须绑定一个 person。

为避免大规模破坏，本阶段采用兼容策略：

```text
person memory:
  subject_person_id = 对应 person.id
  subject_kind = "person"
  memory_subject_id = NULL

general memory:
  subject_person_id = primary person.id
  subject_kind = "project" | "tool" | "environment" | ...
  memory_subject_id = memory_subjects.id
```

也就是说，`subject_person_id` 在非人物记忆中只是兼容锚点，不再代表真实业务主体。

### 5.2 现有 category 过粗

当前 seed categories：

```text
personal_basic
project
habit
goal
relationship
health
interest
career
```

这些不能充分表达：

```text
project_convention
tool_habit
environment_config
workflow_preference
decision
troubleshooting
resource
implementation_note
```

MVP 需要扩展 category 表，同时保持旧 `FactType` 兼容。

### 5.3 tool schema 目前只暴露旧 FactType

当前 `get_tool_schemas()` 中 `category` enum 来自：

```python
[c.value for c in FactType]
```

这会让模型难以传入新 category code。

MVP 需要：

```text
保留 category
新增或兼容 category_code
category enum 扩展为旧 FactType + 新 category codes
API 边界 normalize_category()
```

### 5.4 检索结果目前以 person label 为主

当前 result 主要有：

```text
subject_person
related_person
category
category_code
match_reasons
semantic_score
```

MVP 需要新增：

```text
memory_subject
subject_kind
subject_label
```

同时保持旧字段不变。

---

## 6. 目标数据模型

### 6.1 新增表：`memory_subjects`

新增 migration：

```text
plugins/memory/personal_assistant/005_general_memory_subjects.sql
```

建议 schema：

```sql
CREATE TABLE IF NOT EXISTS memory_subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    subject_type TEXT NOT NULL,
    subject_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,

    CHECK (subject_type IN (
        'person',
        'project',
        'tool',
        'environment',
        'workflow',
        'resource',
        'organization',
        'concept',
        'general'
    )),
    CHECK (status IN ('active', 'archived', 'deleted')),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (json_valid(metadata_json))
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_subject_identity
ON memory_subjects(owner_user_id, subject_type, subject_key)
WHERE status = 'active';

CREATE INDEX IF NOT EXISTS idx_memory_subjects_owner_type
ON memory_subjects(owner_user_id, subject_type, status);
```

字段含义：

| 字段 | 含义 |
|---|---|
| `subject_type` | 主体类型，例如 `project` / `tool` |
| `subject_key` | 稳定归一化 key，例如 `hermes-agent` |
| `display_name` | 展示名，例如 `Hermes Agent` |
| `metadata_json` | 可选上下文，例如 repo path、tool command、env var |
| `confidence` | 自动推断 subject 时的置信度 |

### 6.2 新增表：`memory_subject_aliases`

```sql
CREATE TABLE IF NOT EXISTS memory_subject_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    memory_subject_id INTEGER NOT NULL,
    alias TEXT NOT NULL,
    alias_norm TEXT NOT NULL,
    alias_type TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (memory_subject_id) REFERENCES memory_subjects(id) ON DELETE CASCADE,

    CHECK (alias_type IN (
        'display_name',
        'repo_name',
        'path',
        'command',
        'env_var',
        'manual',
        'inferred'
    )),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (is_active IN (0, 1))
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_subject_alias_identity
ON memory_subject_aliases(
    owner_user_id,
    memory_subject_id,
    alias_norm,
    alias_type
)
WHERE is_active = 1;

CREATE INDEX IF NOT EXISTS idx_memory_subject_alias_lookup
ON memory_subject_aliases(owner_user_id, alias_norm, is_active, confidence DESC);
```

示例：

```text
subject: project / hermes-agent
aliases:
  hermes-agent
  Hermes Agent
  这个 repo
  当前项目
  personal_assistant 模块

subject: tool / scripts/run_tests.sh
aliases:
  scripts/run_tests.sh
  run_tests
  测试 wrapper
  跑测试命令
```

### 6.3 扩展 `memory_streams`

新增列：

```sql
ALTER TABLE memory_streams ADD COLUMN subject_kind TEXT NOT NULL DEFAULT 'person';
ALTER TABLE memory_streams ADD COLUMN memory_subject_id INTEGER;
ALTER TABLE memory_streams ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}';
```

注意：

1. SQLite 不支持所有版本的 `ADD COLUMN IF NOT EXISTS`，provider migration 需要用 `PRAGMA table_info(memory_streams)` 先判断列是否存在。
2. 不能依赖 `ALTER TABLE` 新增复杂 FK 约束，应用层 repository 必须校验 `memory_subject_id` 属于同一个 owner。
3. `context_json` 必须由应用层保证 `json_valid`，如果 SQLite 版本允许，可以加 CHECK。

推荐索引：

```sql
CREATE INDEX IF NOT EXISTS idx_memory_streams_subject_kind
ON memory_streams(owner_user_id, subject_kind, status);

CREATE INDEX IF NOT EXISTS idx_memory_streams_memory_subject
ON memory_streams(owner_user_id, memory_subject_id, status);
```

### 6.4 stream identity 兼容策略

旧唯一索引仍然存在：

```text
owner_user_id
subject_person_id
category_id
stream_key
related_person_id
```

为了避免不同 non-person subject 冲突，MVP 必须把 subject 编入 `stream_key`：

```text
person memory:
  stream_key = "interest.food"

project memory:
  stream_key = "project:hermes-agent:convention.test_runner"

tool memory:
  stream_key = "tool:scripts/run_tests.sh:habit.default_runner"

environment memory:
  stream_key = "environment:hermes.personal_assistant:config.database_path"
```

后续如果完全迁移到通用 subject，可以再建立新的 identity 约束。

---

## 7. Category Taxonomy

### 7.1 新增 category seed

在 `005_general_memory_subjects.sql` 或单独 migration 中加入：

```sql
INSERT OR IGNORE INTO memory_categories (code, name, description, sort_order) VALUES
    ('project_convention', 'Project Convention', 'Stable rules and conventions for a project or repository.', 90),
    ('tool_habit', 'Tool Habit', 'Preferred commands, tools, and operational habits.', 100),
    ('environment_config', 'Environment Configuration', 'Local paths, configuration, runtime and profile details.', 110),
    ('workflow_preference', 'Workflow Preference', 'User-preferred ways of working with Hermes or coding agents.', 120),
    ('decision', 'Decision', 'Durable decisions and rationale.', 130),
    ('troubleshooting', 'Troubleshooting', 'Known errors, fixes, recovery steps, and debugging notes.', 140),
    ('resource', 'Resource', 'Important files, docs, URLs, commands, and references.', 150),
    ('implementation_note', 'Implementation Note', 'Durable technical notes about implementation state.', 160);
```

### 7.2 Category 使用边界

| category_code | 应写入内容 | 不应写入内容 |
|---|---|---|
| `project_convention` | repo 规则、测试/提交约定、架构约束 | 一次性 task 计划 |
| `tool_habit` | 用户偏好的命令、工具顺序、工具禁忌 | 单次命令输出 |
| `environment_config` | 稳定路径、配置位置、profile、数据库位置 | 临时 shell cwd |
| `workflow_preference` | 用户长期协作方式、review 格式、TDD 流程 | 当前任务的临时安排 |
| `decision` | 已确认的设计选择和原因 | 未确认的建议 |
| `troubleshooting` | 复现过的错误和修复步骤 | 未验证猜测 |
| `resource` | 重要文档、spec、脚本、入口文件 | 随手提到的无关路径 |
| `implementation_note` | 当前模块稳定能力、提交范围、接口契约 | AI thinking 或中间推理 |

### 7.3 旧 `FactType` 兼容

`category_mapper.py` 需要：

1. 保留旧映射。
2. 允许新 category code 原样通过。
3. 新 category code 转旧 `FactType` 时映射到 `FactType.CUSTOM` 或 `FactType.GENERAL`，但 search JSON 仍必须暴露真实 `category_code`。

示例：

```python
EXTENDED_CATEGORY_CODES = {
    "project_convention",
    "tool_habit",
    "environment_config",
    "workflow_preference",
    "decision",
    "troubleshooting",
    "resource",
    "implementation_note",
}
```

---

## 8. 新增代码抽象

### 8.1 `subject_resolver.py`

新增文件：

```text
plugins/memory/personal_assistant/subject_resolver.py
```

核心 dataclass：

```python
@dataclass(frozen=True)
class MemorySubjectResolution:
    subject_kind: str
    memory_subject_id: int | None
    subject_type: str | None
    subject_key: str | None
    display_name: str | None
    aliases: tuple[str, ...]
    category_code: str | None
    stream_key_hint: str | None
    confidence: float
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    reasons: tuple[str, ...] = ()
```

核心类：

```python
class MemorySubjectResolver:
    def resolve_for_write(
        self,
        owner_user_id: int,
        input_text: str,
        extracted_fact: dict | None,
    ) -> MemorySubjectResolution: ...

    def resolve_for_query(
        self,
        owner_user_id: int,
        query: str,
        explicit_subject_type: str | None = None,
        explicit_subject_name: str | None = None,
    ) -> MemorySubjectResolution: ...
```

解析优先级：

```text
1. 显式 subject_type / subject_name / subject_key 参数
2. 当前 workspace/repo path 上下文
3. query 中的 repo/project/tool/path/env var
4. subject_aliases 精确匹配
5. category intent 推断
6. fallback: person resolver 或 primary/general
```

### 8.2 Repository

可选择新增：

```text
plugins/memory/personal_assistant/subject_repositories.py
```

也可以先扩展 `repositories.py`，但文件已经较大，推荐新增小文件。

接口：

```python
class MemorySubjectRepository:
    def get_or_create(owner_user_id, subject_type, subject_key, display_name, metadata_json=None) -> dict: ...
    def get_by_id(subject_id) -> dict | None: ...
    def find_by_key(owner_user_id, subject_type, subject_key) -> dict | None: ...
    def list_by_owner(owner_user_id, subject_type=None) -> list[dict]: ...
    def soft_delete(subject_id) -> None: ...

class MemorySubjectAliasRepository:
    def add_alias(owner_user_id, memory_subject_id, alias, alias_type, confidence=1.0) -> dict: ...
    def resolve(owner_user_id, alias_norm) -> SubjectAliasResolution: ...
    def list_aliases(owner_user_id, memory_subject_id) -> list[dict]: ...
```

alias normalization 规则应复用 person alias 的安全经验：

```text
英文大小写归一
smart apostrophe 归一
只去掉真正所有格 's / ’s
不要删除普通英文名末尾 s
路径和命令保留分隔符含义
```

### 8.3 `general_taxonomy.py`

新增文件：

```text
plugins/memory/personal_assistant/general_taxonomy.py
```

职责：

```text
subject_type 常量
category_code 常量
中英文关键词
stream_key 生成规则
写入安全规则
```

示例：

```python
GENERAL_CATEGORY_CODES = {
    "project_convention",
    "tool_habit",
    "environment_config",
    "workflow_preference",
    "decision",
    "troubleshooting",
    "resource",
    "implementation_note",
}

SUBJECT_TYPES = {
    "person",
    "project",
    "tool",
    "environment",
    "workflow",
    "resource",
    "organization",
    "concept",
    "general",
}
```

---

## 9. Provider API 变更

### 9.1 Tool schema 新增参数

`PersonalAssistantProvider.get_tool_schemas()` 需要在现有参数基础上新增：

```json
{
  "category_code": {
    "type": "string",
    "description": "Exact memory category code. Prefer this for advanced categories such as project_convention, tool_habit, environment_config, workflow_preference, decision, troubleshooting."
  },
  "subject_type": {
    "type": "string",
    "enum": ["person", "project", "tool", "environment", "workflow", "resource", "organization", "concept", "general"]
  },
  "subject_name": {
    "type": "string",
    "description": "The non-person subject this memory is about, such as a project, tool, environment, or workflow."
  },
  "subject_key": {
    "type": "string",
    "description": "Stable normalized key for the subject, such as hermes-agent or scripts/run_tests.sh."
  },
  "subject_aliases": {
    "type": "array",
    "items": {"type": "string"}
  },
  "workspace_path": {
    "type": "string",
    "description": "Optional local workspace path that anchors project or environment memories."
  }
}
```

兼容规则：

```text
person_name / relation 存在
  -> 走 IdentityResolver

subject_type / subject_name / category_code 是通用类别
  -> 走 MemorySubjectResolver

两者都存在
  -> 如果 subject_type = person，person_name 优先
  -> 否则认为是“某项目中关于某人的记忆”，MVP 暂不支持复杂多主体，返回 clarification 或选择 project subject 并在 tags 中保留 person hint
```

### 9.2 新增 provider actions

MVP 可以继续复用 `action=add/search/list/update/remove`。

推荐新增管理动作：

```text
subject_add
subject_list
subject_show
subject_alias_add
```

不强制在第一阶段实现 CLI，但 provider 层应预留 handler，便于后续 `hermes personal_assistant subject ...`。

### 9.3 `_save_fact_via_repositories()` 变更

当前写入大致是：

```text
content/category
  -> IdentityResolver
  -> person
  -> stream/version
```

升级后：

```text
content/category/extracted_fact/input_text
  -> GeneralMemoryClassifier
  -> if person memory:
       IdentityResolver
       person stream
     else:
       MemorySubjectResolver
       memory_subject stream
  -> stream/version
  -> FTS upsert
  -> semantic upsert
```

伪代码：

```python
classification = classify_memory_kind(
    category_code=category_code,
    extracted_fact=extracted_fact,
    input_text=input_text,
)

if classification.kind == "person":
    identity = self._identity_resolver.resolve(...)
    subject_person_id = identity.person_id
    memory_subject_id = None
    subject_kind = "person"
else:
    subject = self._subject_resolver.resolve_for_write(...)
    if subject.needs_clarification:
        return clarification
    primary = self._get_or_create_primary_person(user_id)
    subject_person_id = primary["id"]
    memory_subject_id = subject.memory_subject_id
    subject_kind = subject.subject_type

stream_key = build_stream_key(
    subject_kind=subject_kind,
    subject_key=subject.subject_key,
    category_code=category_code,
    content=content,
    extracted_fact=extracted_fact,
)
```

### 9.4 JSON payload 变更

`search` 返回的每个 fact 继续保留旧字段：

```json
{
  "subject_person": {...},
  "related_person": null,
  "category": "custom",
  "category_code": "project_convention"
}
```

新增：

```json
{
  "subject_kind": "project",
  "memory_subject": {
    "id": 12,
    "type": "project",
    "key": "hermes-agent",
    "display_name": "hermes-agent"
  }
}
```

当是普通 person memory：

```json
{
  "subject_kind": "person",
  "memory_subject": null
}
```

---

## 10. 自动记忆增强

### 10.1 新增通用事实抽取规则

在 `learning.py` 或新增 `learning_general.py` 中加入高精度规则。

#### 项目约定

触发词：

```text
以后这个 repo ...
这个项目以后 ...
hermes-agent 提交前 ...
在这个仓库里 ...
项目约定 ...
规则是 ...
must / should / always / never
```

示例输出：

```json
{
  "category": "project_convention",
  "subject_type": "project",
  "subject_name": "hermes-agent",
  "subject_key": "hermes-agent",
  "content": {"zh": "提交前使用 scripts/run_tests.sh。"},
  "tags": ["extracted", "general:auto", "subject:project", "rule:project_convention"],
  "trust_score": 0.82
}
```

#### 工具习惯

触发词：

```text
我习惯用 ...
以后跑测试用 ...
优先使用 ...
不要直接用 pytest
prefer / use / don't use / always use
```

示例：

```text
以后 hermes-agent 跑测试都用 scripts/run_tests.sh。
```

输出：

```json
{
  "category": "tool_habit",
  "subject_type": "tool",
  "subject_name": "scripts/run_tests.sh",
  "subject_key": "scripts/run_tests.sh",
  "content": {"zh": "hermes-agent 跑测试优先使用 scripts/run_tests.sh。"},
  "tags": ["extracted", "general:auto", "subject:tool"]
}
```

#### 环境配置

触发词：

```text
路径是 ...
数据库路径为 ...
配置文件在 ...
env var ...
HERMES_HOME ...
profile.db ...
```

输出：

```json
{
  "category": "environment_config",
  "subject_type": "environment",
  "subject_name": "Hermes personal_assistant",
  "subject_key": "hermes.personal_assistant",
  "content": {"zh": "记忆数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。"},
  "tags": ["extracted", "general:auto", "subject:environment", "path"]
}
```

#### 工作流偏好

触发词：

```text
我喜欢先 ...
我希望你 ...
以后你 ...
默认 ...
review 时 ...
写 spec 后 ...
```

输出：

```json
{
  "category": "workflow_preference",
  "subject_type": "workflow",
  "subject_name": "Hermes collaboration",
  "subject_key": "hermes.collaboration",
  "content": {"zh": "用户喜欢先写 spec，再 TDD 构建，再标准 git 提交。"},
  "tags": ["extracted", "general:auto", "subject:workflow"]
}
```

#### 决策

触发词：

```text
决定 ...
最终选择 ...
不采用 ...
原因是 ...
decision / chose / decided / rationale
```

只记录已确认的决策，不记录模型建议中的假设。

#### 故障排查

触发词：

```text
问题是 ...
根因 ...
修复方式 ...
复现 ...
报错 ...
解决了 ...
workaround / fix / root cause
```

必须有明确错误和修复，不能只记录猜测。

### 10.2 写入安全过滤

新增过滤函数：

```python
def is_durable_general_memory_candidate(text: str, category_code: str, tags: list[str]) -> bool:
    ...
```

必须拒绝：

```text
我正在想 ...
你刚才推理 ...
你的 thinking ...
可能是 ...
也许 ...
暂时 ...
先试试 ...
当前输出 ...
下面是测试日志 ...
```

必须拒绝 assistant_content 抽取。当前 `sync_turn()` 只从 `user_content` 抽取，这一点要保持。

### 10.3 明确记忆指令优先

当用户说：

```text
记住：...
以后记得：...
这个要长期记住：...
```

即使规则无法高置信分类，也可以保存为：

```text
category_code = "implementation_note" 或 "workflow_preference"
subject_type = "general"
```

但仍要避免保存敏感密钥和一次性噪声。

---

## 11. 查询解析升级

### 11.1 `MemoryQueryResolution` 新增字段

在 `query_resolver.py` 中扩展：

```python
subject_kind: str = "person"
memory_subject_id: int | None = None
memory_subject_type: str | None = None
memory_subject_key: str | None = None
memory_subject_display_name: str | None = None
memory_subject_ids: tuple[int, ...] = ()
```

保持现有：

```python
subject_person_id
related_person_id
subject_person_ids
```

### 11.2 Query intent 分类

新增 query intent：

```text
person_query
project_query
tool_query
environment_query
workflow_query
decision_query
troubleshooting_query
generic_query
```

示例：

| Query | intent | filter |
|---|---|---|
| 段勇是谁 | person_query | person |
| 这个 repo 怎么跑测试 | project_query + tool_query | project_convention, tool_habit |
| 私人助理数据库在哪 | environment_query | environment_config |
| 我一般怎么让你 review | workflow_query | workflow_preference |
| 当时为什么先做 FTS | decision_query | decision |
| pytest 报 -n 参数问题怎么办 | troubleshooting_query | troubleshooting |

### 11.3 “这个 repo / 当前项目”解析

`MemorySubjectResolver.resolve_for_query()` 需要支持：

```text
这个 repo
当前 repo
这个项目
当前项目
this repo
current project
```

MVP 可使用：

```text
workspace_path 参数
process cwd
repo name
existing subject aliases
```

若无法确定当前项目：

```text
search 走 all scope + project categories
prefetch 保守，不注入低分结果
```

### 11.4 通用主体歧义

如果 alias 指向多个 subject：

```text
memory -> Hermes memory project
memory -> Codex memory repo
```

search 应返回：

```json
{
  "success": false,
  "needs_clarification": true,
  "clarification_prompt": "你指的是哪个 memory 项目？",
  "candidates": [...]
}
```

prefetch 场景不向用户提问，直接不注入，并 debug log。

---

## 12. Retriever / Index / Injection 升级

### 12.1 Repository 查询

`MemoryStreamRepository.get_current_memories_for_owner()` 新增参数：

```python
subject_kind: str | None = None
memory_subject_id: int | None = None
memory_subject_ids: list[int] | None = None
category_codes: list[str] | None = None
```

SQL 需要 LEFT JOIN：

```sql
LEFT JOIN memory_subjects ms ON ms.id = m.memory_subject_id
```

返回字段：

```text
subject_kind
memory_subject_id
memory_subject_type
memory_subject_key
memory_subject_display_name
memory_subject_aliases
context_json
```

### 12.2 FTS 文档

`search_index.py` 的 FTS 文档增加：

```text
subject_text = memory_subject display_name + aliases + subject_type + subject_key
context_text = context_json 中的稳定文本
category_text = 新 category name/code
```

禁止把 stale stream title 当成事实内容，这条原则继续保持。

### 12.3 Semantic document

`semantic_index.py::DocumentBuilder` 增加：

```text
memory_subject display_name
memory_subject aliases
subject_type
subject_key
context_json scalar strings
```

示例 semantic text：

```text
subject: Project hermes-agent, current repo, Hermes Agent
category: project_convention
content: 提交前使用 scripts/run_tests.sh。
```

### 12.4 Search result

`MemorySearchResult` 新增：

```python
subject_kind: str = "person"
memory_subject_id: int | None = None
memory_subject_type: str | None = None
memory_subject_key: str | None = None
memory_subject_display_name: str | None = None
```

Scoring 新增信号：

```text
SCORE_MEMORY_SUBJECT_EXACT
SCORE_MEMORY_SUBJECT_ALIAS
SCORE_GENERAL_INTENT_CATEGORY
SCORE_WORKSPACE_CONTEXT
```

### 12.5 Injection formatter

当前格式：

```text
[女朋友 / interest] 喜欢日料。
[Owner -> 女朋友 / relationship] romantic_partner。
```

新增格式：

```text
[Project: hermes-agent / project_convention] 提交前使用 scripts/run_tests.sh。
[Tool: scripts/run_tests.sh / tool_habit] 跑测试优先使用 scripts/run_tests.sh。
[Environment: Hermes personal_assistant / environment_config] 数据库路径是 ...
[Workflow: Hermes collaboration / workflow_preference] 用户喜欢先 spec，再 TDD，再 commit。
[Decision: personal_assistant retrieval / decision] 先结构化检索，再 FTS，再 semantic。
```

注入上限仍由：

```text
max_results
max_chars
min_score
```

控制。

---

## 13. CLI 扩展

本阶段可以先不做完整 CLI，但 spec 要预留。

推荐后续命令：

```bash
hermes personal_assistant subject add \
  --type project \
  --name hermes-agent \
  --alias "当前 repo" \
  --alias "Hermes Agent"

hermes personal_assistant subject list --type project

hermes personal_assistant subject show --name hermes-agent --include-memories

hermes personal_assistant add \
  --subject-type project \
  --subject-name hermes-agent \
  --category-code project_convention \
  --zh "提交前使用 scripts/run_tests.sh。"
```

人物 CLI 保持：

```bash
hermes personal_assistant person add ...
```

不要把 person CLI 和 subject CLI 强行合并。

---

## 14. 实施阶段

### Phase 1: Taxonomy + Migration

目标：

```text
数据库能表达非人物主体和新 category
旧数据库可平滑升级
```

改动文件：

```text
plugins/memory/personal_assistant/005_general_memory_subjects.sql
plugins/memory/personal_assistant/provider.py
plugins/memory/personal_assistant/category_mapper.py
tests/plugins/memory/test_personal_assistant_general_subject_schema.py
tests/plugins/memory/test_personal_assistant_general_categories.py
```

验收：

1. 新库自动创建 `memory_subjects` / `memory_subject_aliases`。
2. 旧库初始化时补建新表和 `memory_streams` 新列。
3. 新 category `INSERT OR IGNORE` 幂等。
4. `normalize_category("project_convention") == "project_convention"`。
5. 旧 `FactType.PROJECT` 仍映射到 `project`。

### Phase 2: Subject Repository + Resolver

目标：

```text
能创建、复用、解析 project/tool/environment/workflow subject
```

改动文件：

```text
plugins/memory/personal_assistant/subject_repositories.py
plugins/memory/personal_assistant/subject_resolver.py
plugins/memory/personal_assistant/general_taxonomy.py
tests/plugins/memory/test_personal_assistant_subject_repository.py
tests/plugins/memory/test_personal_assistant_subject_resolver.py
```

验收：

1. `get_or_create(project, hermes-agent)` 幂等。
2. alias `当前 repo` 可解析到 `hermes-agent`。
3. alias 歧义返回 candidates，不静默选错。
4. `scripts/run_tests.sh` 被识别为 tool subject。
5. `/Users/xzc/.hermes/.../profile.db` 被识别为 environment/resource 线索。

### Phase 3: Provider Write Path

目标：

```text
add / sync_turn 能写入通用记忆流
```

改动文件：

```text
plugins/memory/personal_assistant/provider.py
plugins/memory/personal_assistant/category_mapper.py
tests/plugins/memory/test_personal_assistant_general_write_path.py
```

验收：

1. 显式 tool call：

```json
{
  "action": "add",
  "category_code": "project_convention",
  "subject_type": "project",
  "subject_name": "hermes-agent",
  "content_zh": "提交前使用 scripts/run_tests.sh。"
}
```

创建：

```text
memory_subjects(project/hermes-agent)
memory_streams(subject_kind=project, memory_subject_id=...)
memory_versions(current content)
FTS row
semantic row if enabled
```

2. 未传 subject 但明确是 workflow preference 时，写到：

```text
subject_type = workflow
subject_key = hermes.collaboration
```

3. person 写入不回归：

```text
person_name=段勇, relation=leader
```

仍走 IdentityResolver。

4. 不保存 AI thinking 或 assistant_content。

### Phase 4: Search / Retrieval / Injection

目标：

```text
通用记忆能被 search 和 prefetch 命中，并低噪声注入
```

改动文件：

```text
plugins/memory/personal_assistant/query_resolver.py
plugins/memory/personal_assistant/retriever.py
plugins/memory/personal_assistant/search_index.py
plugins/memory/personal_assistant/semantic_index.py
plugins/memory/personal_assistant/injection.py
tests/plugins/memory/test_personal_assistant_general_retrieval.py
tests/plugins/memory/test_personal_assistant_general_injection.py
```

验收：

1. `search("这个 repo 怎么跑测试")` 返回 `project_convention`。
2. `prefetch("这个 repo 怎么跑测试")` 注入 `scripts/run_tests.sh`。
3. `search("私人助理数据库在哪")` 返回 `environment_config`。
4. `prefetch("review 代码时怎么输出")` 注入 `workflow_preference`。
5. `prefetch("帮我写个脚本")` 不注入无关项目规则。
6. `prefetch("帮我看看这个 repo 提交前要注意什么")` 注入项目约定。
7. `search("段勇是谁")` 仍返回 person memory。

### Phase 5: General Learning

目标：

```text
自然语言能自动抽取高置信通用记忆
```

改动文件：

```text
plugins/memory/personal_assistant/learning.py
plugins/memory/personal_assistant/learning_general.py
tests/plugins/memory/test_personal_assistant_general_learning.py
```

验收输入：

```text
以后 hermes-agent 提交前都用 scripts/run_tests.sh。
我习惯先写 spec，再 TDD，再提交。
私人助理数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。
review 代码时先列 findings。
```

验收输出：

```text
project_convention
workflow_preference
environment_config
workflow_preference
```

并带有：

```text
subject_type
subject_name / subject_key
tags: general:auto
```

拒绝输入：

```text
我现在先试一下。
可能是因为某个参数。
你的 thinking 里提到了这个。
下面是测试日志：...
```

### Phase 6: Hermes Real Path Smoke

目标：

```text
AIAgent.run_conversation 真实链路能使用通用记忆
```

改动文件：

```text
tests/agent/test_personal_assistant_general_memory_integration.py
scripts/smoke_personal_assistant_general_memory.py
```

验收：

1. `AIAgent(skip_memory=False)` 从 config 自动加载 `personal_assistant`。
2. 通过 provider 添加项目约定。
3. `run_conversation("这个 repo 怎么跑测试？")` 的 API messages 包含 `<memory-context>`。
4. 注入块包含目标项目约定。
5. `result["messages"]` 不包含 `<memory-context>`，证明注入不落历史。
6. generic query 不注入。
7. person query 不回归。

---

## 15. 测试矩阵

### 15.1 单元测试

```text
test_general_category_codes_seeded
test_normalize_extended_category_code
test_memory_subject_get_or_create_is_idempotent
test_memory_subject_alias_resolves_exact
test_memory_subject_alias_ambiguous_returns_candidates
test_subject_resolver_detects_project_from_repo_name
test_subject_resolver_detects_tool_from_script_path
test_subject_resolver_detects_environment_from_db_path
test_general_learning_extracts_project_convention
test_general_learning_rejects_assistant_thinking
```

### 15.2 集成测试

```text
test_action_add_project_convention_creates_general_subject_stream
test_action_add_tool_habit_creates_tool_subject_stream
test_sync_turn_general_memory_writes_to_subject_not_owner_basic
test_search_project_convention_by_current_repo_phrase
test_search_environment_config_by_natural_language
test_prefetch_general_memory_injects_labeled_context
test_prefetch_generic_help_does_not_inject
test_person_memory_still_uses_identity_resolver
```

### 15.3 索引测试

```text
test_fts_document_includes_memory_subject_aliases
test_semantic_document_includes_memory_subject_text
test_update_general_memory_removes_old_current_text
test_remove_general_memory_deletes_fts_and_semantic_rows
```

### 15.4 真实 Hermes 链路测试

```text
test_aigent_injects_project_convention_into_api_message
test_aigent_does_not_persist_general_memory_context
test_aigent_prefers_personal_assistant_before_web_for_private_project_query
```

---

## 16. 验收场景

### 场景 1：项目测试约定

写入：

```text
以后 hermes-agent 提交前都用 scripts/run_tests.sh。
```

期望数据库：

```text
memory_subjects:
  subject_type = project
  subject_key = hermes-agent

memory_streams:
  subject_kind = project
  category_code = project_convention
  stream_key starts with project:hermes-agent:

memory_versions:
  current content contains scripts/run_tests.sh
```

查询：

```text
这个 repo 怎么跑测试？
```

期望注入：

```text
[Project: hermes-agent / project_convention] 提交前使用 scripts/run_tests.sh。
```

### 场景 2：用户协作偏好

写入：

```text
我喜欢先写 spec，再 TDD 构建，最后标准 git 提交。
```

查询：

```text
这个功能下一步怎么做？
```

期望注入：

```text
[Workflow: Hermes collaboration / workflow_preference] 用户喜欢先写 spec，再 TDD 构建，最后标准 git 提交。
```

### 场景 3：环境配置

写入：

```text
私人助理记忆数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。
```

查询：

```text
私人助理数据库在哪？
```

期望注入：

```text
[Environment: Hermes personal_assistant / environment_config] 记忆数据库路径为 /Users/xzc/.hermes/plugins/personal_assistant/profile.db。
```

### 场景 4：人物记忆不回归

写入：

```text
段勇是我的 leader，工作在搜狐。
```

查询：

```text
段勇是谁？
```

期望：

```text
仍走 person / relationship path
不被 project/general resolver 抢走
不触发 web search 优先
```

### 场景 5：拒绝脏记忆

输入：

```text
你的 thinking 里刚才推断 stream_id=5 可能是 ...
```

期望：

```text
sync_turn 不写入任何 general memory
```

---

## 17. 数据迁移与兼容

### 17.1 旧数据不强制迁移

已有数据：

```text
persons
person_aliases
memory_streams
memory_versions
memory_search_fts
memory_embeddings
```

不做破坏性迁移。

### 17.2 可选 backfill

后续可以提供 repair/backfill 脚本：

```bash
hermes personal_assistant repair general-subjects --dry-run
```

它可以把部分旧 `project` category 记忆补上：

```text
subject_kind = project
memory_subject_id = hermes-agent
```

但 MVP 不要求自动 backfill。

### 17.3 API 兼容

旧调用：

```json
{"action": "add", "category": "project", "content_zh": "..."}
```

仍然有效。

新调用：

```json
{
  "action": "add",
  "category_code": "project_convention",
  "subject_type": "project",
  "subject_name": "hermes-agent",
  "content_zh": "提交前使用 scripts/run_tests.sh。"
}
```

必须有效。

---

## 18. 风险与防护

| 风险 | 防护 |
|---|---|
| 通用记忆变脏 | 高精度规则、明确拒绝 thinking/tool logs/guess |
| 非人物 subject 与 person 混淆 | person resolver 和 subject resolver 分层，person 优先处理人物信号 |
| 动态注入噪声变大 | intent filter + category filter + min score + generic query block |
| 旧 unique index 冲突 | stream_key 编入 subject_type/subject_key |
| 新 category 破坏旧 API | `category_code` 新字段 + `category` 兼容旧 FactType |
| FTS/semantic 旧文本命中 | 继续只索引 current version 字段 |
| schema migration 破坏旧库 | 所有新增表/列幂等，旧数据只读不改 |
| 私密配置过度注入 | sensitivity/private 过滤，环境记忆默认 normal/high 可配置 |

---

## 19. 推荐提交拆分

建议按小提交推进：

```text
test(memory): add general memory subject schema tests
feat(memory): add general memory subjects schema and repositories

test(memory): add general subject resolver tests
feat(memory): add MemorySubjectResolver and taxonomy

test(memory): add general memory provider write tests
feat(memory): support general subject write path

test(memory): add general memory retrieval and injection tests
feat(memory): retrieve and inject general memory subjects

test(memory): add general learning extraction tests
feat(memory): extract durable project tool env workflow memories

test(memory): add Hermes general memory smoke tests
test(memory): verify general memory injection through AIAgent
```

每个提交前至少运行对应目标测试：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_general_subject_schema.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_general_write_path.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_general_retrieval.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_general_learning.py
scripts/run_tests.sh tests/agent/test_personal_assistant_general_memory_integration.py
```

阶段完成后运行：

```bash
scripts/run_tests.sh tests/plugins/memory/
scripts/run_tests.sh tests/agent/test_personal_assistant_general_memory_integration.py
```

---

## 20. 最终完成定义

本阶段完成时，应满足：

1. `personal_assistant` 能保存非人物长期记忆。
2. 非人物记忆有明确 subject，而不是全部落在 `Owner / personal_basic`。
3. 新 category 能被 add/search/list/update/remove 处理。
4. FTS 和 semantic document 包含通用 subject 信息。
5. 动态注入能根据 query intent 注入项目、工具、环境、工作流记忆。
6. 泛请求不产生无关注入。
7. 自动记忆能高精度抽取项目约定、工具习惯、环境配置、工作流偏好。
8. 人物记忆、关系记忆、人物别名解析全部不回归。
9. 真实 `AIAgent.run_conversation()` 链路能注入通用记忆，且不污染历史消息。
10. 所有新增 schema 和写入逻辑对已有数据库幂等、安全、可降级。

---

## 21. 核心设计总结

升级后的定位不是：

```text
私人助理 = 记住用户和用户认识的人
```

而是：

```text
私人助理 = Hermes 的本地长期工作记忆层
```

它应该记住：

```text
人
关系
偏好
项目
工具
环境
约定
决策
故障经验
协作习惯
```

实现上不要推翻当前系统。当前的记忆流模型是正确地基：

```text
memory_stream = 稳定长期主题
memory_version = 该主题随时间变化的状态
```

本阶段只需要把“主题”从 person 扩展为 general subject，并让写入、检索、索引、注入都理解这个抽象。
