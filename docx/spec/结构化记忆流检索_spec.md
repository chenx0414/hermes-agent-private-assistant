# 结构化记忆流检索实现 Spec

## 1. 背景

当前 `personal_assistant` 记忆系统的写入层已经迁移到下面的长期模型：

```text
app_users
  -> persons
      -> memory_streams
          -> memory_versions
```

其中 `memory_streams` 表达稳定记忆主题，`memory_versions` 表达这个主题随时间演化的状态。

但是当前检索层仍然偏旧的“事实列表”模型：

1. `_action_search()` 主要查询 primary person。
2. `_action_list()` 主要查询 primary person。
3. `prefetch()` 主要查询 primary person。
4. 检索结果只像一条 fact，而不是一条带主体、关系、stream、version 的记忆流状态。
5. 查询逻辑只做简单 content 子串匹配，没有利用 `persons`、`memory_categories`、`memory_streams.related_person_id`、`current_memory_versions`、`memory_stream_overview` 这些结构化信息。

这会导致一个明显问题：

```text
已经可以写入：
  女朋友 -> interest -> 喜欢日料

但检索：
  “我女朋友喜欢什么？”

仍然可能查不到，或者无法把结果明确表达为“女朋友的记忆”。
```

本规范用于指导第一阶段检索增强：不引入向量检索，先把 SQLite 里的结构化记忆流查准、查全、查得可解释。

---

## 2. 目标

### 2.1 功能目标

本阶段要让检索层支持：

1. 在同一个 owner 下检索所有 persons 的当前记忆。
2. 根据查询中的人物、关系称谓、分类、关系意图过滤记忆。
3. 返回 stream-aware 结果，而不是只返回旧 fact 字段。
4. 支持关系记忆检索，例如“我和女朋友的关系”。
5. 支持人物概览检索，例如“Emma 是谁”。
6. 支持单条记忆流历史查询，例如“我的职业方向怎么变的”。
7. `prefetch()` 能按当前用户输入拉取相关记忆，并在结果中标明主体。
8. 保持旧 tool 输出的基本兼容性，现有调用方仍能读取 `facts/count/id/category/content/tags/score`。

### 2.2 架构目标

检索层需要形成和写入层 `IdentityResolver` 对称的抽象：

```text
用户 query
  -> MemoryQueryResolver
      -> 解析人物、关系、分类、检索模式、时间意图
  -> MemoryRetriever
      -> 调用 repositories 读取候选记忆流
      -> 打分、排序、格式化
  -> Provider
      -> 返回 tool JSON 或 prefetch 文本
```

Provider 不应该继续把自然语言解析、SQL 查询、打分、结果格式化都塞在 `_action_search()` 里。

---

## 3. 非目标

本阶段不做：

1. 向量检索。
2. embedding 生成、存储、更新。
3. 外部搜索服务。
4. 大规模全文搜索优化。
5. 复杂 LLM query rewriting。
6. 自动抽取模块 `learning.py` 的 person_name/relation 增强。
7. 多 owner 权限系统。
8. 复杂同名人物消歧。
9. `person_aliases` 新表。

可以预留接口，但第一阶段不要引入这些能力。

---

## 4. 核心原则

### 4.1 检索单位是 stream，不是孤立 fact

检索结果必须能回答：

```text
这条记忆属于谁？
这条记忆是哪一类？
这条记忆是哪条 stream 的当前状态？
当前 version 是哪一条？
这条 stream 有没有 related person？
为什么这条结果匹配 query？
```

### 4.2 默认不能丢掉其他人物记忆

`search` 的默认范围应该是当前 owner 下所有 persons 的当前记忆，而不是只查 primary person。

### 4.3 上下文注入必须标明主体

`prefetch()` 返回给模型的文本必须显式标注主体，避免把其他人的偏好误认为主用户偏好。

示例：

```text
- [Owner / project] Hermes Agent memory system is the current project.
- [女朋友 / interest] 喜欢日料。
- [Owner -> 女朋友 / relationship] romantic_partner。
```

### 4.4 不确定检索意图时优先 current

默认查询只返回当前版本。

只有 query 明确包含历史意图时，才查询 version history：

```text
以前
变化
历史
之前
怎么变
timeline
history
changed
before
```

### 4.5 保持旧接口兼容

`search/list` 仍返回 `facts` 数组和 `count`，每个 fact 保留：

```text
id
category
content
tags
score
```

同时增加 stream-aware 字段。

---

## 5. 当前实现边界

当前相关文件：

```text
plugins/memory/personal_assistant/provider.py
plugins/memory/personal_assistant/repositories.py
plugins/memory/personal_assistant/identity_resolver.py
plugins/memory/personal_assistant/category_mapper.py
plugins/memory/personal_assistant/001_init_memory_schema.sql
```

当前可复用结构：

1. `current_memory_versions` 视图：当前 active stream 的当前 version。
2. `memory_stream_overview` 视图：stream + subject person + related person + category 概览。
3. `PersonRepository.list_by_owner()`：owner 下所有人物。
4. `MemoryStreamRepository.get_current_memories()`：当前仅支持指定 subject person。
5. `MemoryStreamRepository.get_relationship_memories()`：查两个人之间的 relationship memories。
6. `MemoryStreamRepository.find_persons_by_relation()`：通过 relationship memory 查 relation_type 对应 person。
7. `MemoryVersionRepository.get_history()`：查 stream 历史版本。

当前需要新增的重点不是 schema，而是检索组织方式。

---

## 6. 新增模块

### 6.1 `query_resolver.py`

新增文件：

```text
plugins/memory/personal_assistant/query_resolver.py
```

职责：

1. 把用户 query 转成结构化检索请求。
2. 识别人物引用。
3. 识别关系称谓。
4. 识别分类。
5. 识别检索模式。
6. 产出可解释的解析结果。

建议数据结构：

```python
from dataclasses import dataclass, field
from typing import Literal

MemorySearchMode = Literal[
    "current",
    "person_overview",
    "relationship",
    "history",
]

MemorySearchScope = Literal[
    "auto",
    "primary",
    "all",
    "person",
]

@dataclass(frozen=True)
class MemoryQueryResolution:
    original_query: str
    normalized_query: str
    mode: MemorySearchMode
    scope: MemorySearchScope
    subject_person_id: int | None
    related_person_id: int | None
    person_reference: str | None
    relation_type: str | None
    category_code: str | None
    query_terms: tuple[str, ...]
    include_history: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)
```

解析入口：

```python
class MemoryQueryResolver:
    def __init__(self, conn: Any) -> None:
        ...

    def resolve(
        self,
        owner_user_id: int,
        query: str,
        *,
        scope: str = "auto",
        category_code: str | None = None,
        person_name: str | None = None,
        include_history: bool | None = None,
    ) -> MemoryQueryResolution:
        ...
```

### 6.2 `retriever.py`

新增文件：

```text
plugins/memory/personal_assistant/retriever.py
```

职责：

1. 根据 `MemoryQueryResolution` 获取候选 stream。
2. 对候选结果打分。
3. 返回结构化结果。
4. 提供给 `search/list/prefetch` 共用。

建议数据结构：

```python
from dataclasses import dataclass, field

@dataclass(frozen=True)
class MemorySearchResult:
    stream_id: int
    version_id: int
    subject_person_id: int
    subject_display_name: str
    related_person_id: int | None
    related_display_name: str | None
    category_code: str
    category_name: str
    stream_key: str
    title: str
    summary: str
    content: dict
    tags: list[str]
    value_json: dict
    confidence: float
    importance: int
    valid_from: str | None
    recorded_at: str | None
    score: float
    match_reasons: tuple[str, ...] = field(default_factory=tuple)
```

核心方法：

```python
class MemoryRetriever:
    def __init__(self, conn: Any) -> None:
        ...

    def search_current(
        self,
        owner_user_id: int,
        resolution: MemoryQueryResolution,
        *,
        limit: int = 10,
    ) -> list[MemorySearchResult]:
        ...

    def list_current(
        self,
        owner_user_id: int,
        *,
        scope: str = "all",
        category_code: str | None = None,
        subject_person_id: int | None = None,
        limit: int | None = None,
    ) -> list[MemorySearchResult]:
        ...

    def get_stream_history(
        self,
        owner_user_id: int,
        stream_id: int,
    ) -> list[dict]:
        ...

    def format_prefetch(
        self,
        results: list[MemorySearchResult],
        *,
        locale: str,
        limit: int = 5,
    ) -> str:
        ...
```

---

## 7. Query 解析规则

### 7.1 人物解析

人物解析顺序：

1. 如果显式传入 `person_name`，优先使用。
2. 匹配 owner 下已有 `persons.display_name`。
3. 匹配 owner 下已有 `persons.nickname`。
4. 匹配关系称谓，例如 `女朋友`、`同事`、`朋友`。
5. 如果 query 中只有主用户代词，解析到 primary person。
6. 如果 query 中既有主用户代词又有关系称谓，关系称谓优先。

示例：

```text
query = "我女朋友喜欢什么"

不能因为出现“我”就解析到 primary person。
应该解析为：
  person_reference = "女朋友"
  relation_type = "romantic_partner"
  scope = "person"
```

实现可复用：

```text
identity_resolver.RELATION_TYPE_MAP
PersonRepository.list_by_owner()
MemoryStreamRepository.find_persons_by_relation()
```

### 7.2 分类解析

如果 tool 参数里显式传入 category，优先使用 `category_mapper.normalize_category()`。

如果没有显式 category，则用轻量关键词推断：

| category_code | 中文关键词 | 英文关键词 |
|---|---|---|
| `interest` | 喜欢、偏好、爱吃、想吃、日料、咖啡 | like, prefer, favorite, food |
| `project` | 项目、正在做、计划、开发 | project, build, working on |
| `habit` | 习惯、每天、经常、作息 | habit, routine, usually |
| `goal` | 目标、想要、打算、希望 | goal, want, plan |
| `relationship` | 关系、认识、伴侣、朋友、同事 | relationship, with, friend, partner |
| `health` | 健康、睡眠、运动、身体 | health, sleep, workout |
| `career` | 职业、工作、岗位、技能 | career, job, skill |
| `personal_basic` | 生日、名字、住址、基本信息 | name, birthday, profile |

分类推断只用于加权和过滤，不应因为推断不准而直接排除所有候选。

规则：

```text
显式 category -> hard filter
query 推断 category -> soft boost，必要时可作为 filter
```

MVP 建议：

1. `list` 的 category 参数使用 hard filter。
2. `search` 的显式 category 参数使用 hard filter。
3. `search` 的 query 推断 category 只用于加分。

### 7.3 检索模式解析

默认：

```text
mode = current
```

人物概览模式：

```text
query 包含：
  是谁
  介绍
  什么人
  who is
  tell me about

mode = person_overview
```

关系模式：

```text
query 包含：
  关系
  我和
  和我
  relationship
  relation

mode = relationship
```

历史模式：

```text
query 包含：
  以前
  之前
  变化
  历史
  怎么变
  timeline
  history
  changed
  before

mode = history
include_history = True
```

### 7.4 查询词

`query_terms` 用于非向量文本匹配。

英文：

1. lower。
2. 按空白和常见标点拆词。
3. 去掉长度为 1 的停用词。

中文：

1. 保留原始 query。
2. 提取已知 person/reference/category 关键词。
3. 对连续中文短句做 substring 匹配。

MVP 不要求中文分词库。

---

## 8. Repository 增强

### 8.1 `PersonRepository.find_by_reference()`

新增：

```python
def find_by_reference(
    self,
    owner_user_id: int,
    reference: str,
) -> dict | None:
    """Find a person by display_name or nickname within one owner."""
```

匹配规则：

```sql
WHERE owner_user_id = ?
  AND (
    lower(display_name) = lower(?)
    OR lower(nickname) = lower(?)
  )
```

注意：

1. 不要跨 owner 查 person。
2. MVP 只做 exact match，避免误匹配。
3. 中文 exact match 可以直接等值匹配。

### 8.2 `MemoryStreamRepository.get_current_memories_for_owner()`

新增：

```python
def get_current_memories_for_owner(
    self,
    owner_user_id: int,
    *,
    category_code: str | None = None,
    subject_person_id: int | None = None,
    related_person_id: int | None = None,
    limit: int | None = None,
) -> list[dict]:
    """Get current memories for an owner across persons."""
```

建议基于 `current_memory_versions` 查询，并 join `persons`、`memory_categories`：

```sql
SELECT
    m.*,
    sp.display_name AS subject_display_name,
    sp.nickname AS subject_nickname,
    rp.display_name AS related_display_name,
    rp.nickname AS related_nickname,
    c.code AS category_code,
    c.name AS category_name
FROM current_memory_versions m
JOIN persons sp ON sp.id = m.subject_person_id
LEFT JOIN persons rp ON rp.id = m.related_person_id
JOIN memory_categories c ON c.id = m.category_id
WHERE m.owner_user_id = ?
  AND (? IS NULL OR c.code = ?)
  AND (? IS NULL OR m.subject_person_id = ?)
  AND (? IS NULL OR m.related_person_id = ?)
ORDER BY
  sp.is_primary DESC,
  m.importance DESC,
  m.recorded_at DESC,
  m.title ASC
```

SQLite 参数需要展开，不要直接拼用户输入。

### 8.3 `MemoryStreamRepository.get_stream_with_context()`

新增：

```python
def get_stream_with_context(
    self,
    owner_user_id: int,
    stream_id: int,
) -> dict | None:
    """Get one stream with subject, related person, category and current version."""
```

用途：

1. update/remove 前确认 stream belongs to owner。
2. history 查询前确认 stream belongs to owner。
3. 结果格式化时补齐 context。

### 8.4 `MemoryStreamRepository.get_stream_history_with_context()`

新增：

```python
def get_stream_history_with_context(
    self,
    owner_user_id: int,
    stream_id: int,
) -> list[dict]:
    """Get all versions for a stream with stream/person/category context."""
```

返回字段应包含：

```text
stream_id
version_id
version_no
subject_person_id
subject_display_name
related_person_id
related_display_name
category_code
category_name
stream_key
title
operation
summary
value_json
confidence
valid_from
valid_to
recorded_at
observed_at
```

### 8.5 `MemoryStreamRepository.search_current_memories()`

MVP 可以先不在 SQL 层做复杂打分，但 repository 可以提供基础候选查询：

```python
def search_current_memories(
    self,
    owner_user_id: int,
    *,
    query: str,
    category_code: str | None = None,
    subject_person_id: int | None = None,
    related_person_id: int | None = None,
    limit: int = 50,
) -> list[dict]:
    """Return current memory candidates for non-vector search."""
```

基础 SQL 可以用 `LIKE` 查：

```text
m.title
m.summary
m.value_json
subject display_name
related display_name
category code/name
stream_key
```

注意：

1. `LIKE` 参数必须用绑定变量。
2. `%` 和 `_` 要 escape，避免用户 query 改变匹配范围。
3. SQL 只负责候选召回，最终排序由 `MemoryRetriever` 完成。

---

## 9. MemoryRetriever 打分规则

### 9.1 候选召回

`search_current()` 的候选来源：

1. 如果 `resolution.subject_person_id` 存在，先查该 person 当前记忆。
2. 如果 `resolution.related_person_id` 存在，查 related memory。
3. 如果 mode 是 relationship，查 relationship category。
4. 否则查 owner 下所有 current memories。

MVP 可以先召回最多 50 条，再在 Python 里打分排序。

### 9.2 分数

建议分数范围不强制归一化，但输出时可保留一位小数。

基础分：

| 匹配项 | 加分 |
|---|---:|
| subject person exact match | +50 |
| related person exact match | +45 |
| relation_type match | +40 |
| explicit category match | +35 |
| inferred category match | +15 |
| title match | +25 |
| summary match | +20 |
| content text match | +20 |
| tag match | +15 |
| stream_key match | +10 |
| relationship mode and category is relationship | +25 |
| person_overview mode and subject matches | +20 |

质量加权：

```text
importance / 10
confidence * 5
```

最近性加权可以后续添加，MVP 不强制。

### 9.3 结果过滤

如果 query 非空：

1. 有 person/category hard filter 时，允许无文本命中但 subject/category 命中的结果进入。
2. 没有任何结构化命中时，必须至少命中 title、summary、content、tags、person name、category 中的一项。
3. score <= 0 的结果不返回。

如果 query 为空：

1. `list` 可以返回当前记忆。
2. `search` 返回空结果或前 N 条重要记忆均可，但建议返回空结果并提示需要 query。

---

## 10. Provider 行为变更

### 10.1 初始化

`PersonalAssistantProvider._init_repositories()` 需要初始化：

```python
self._query_resolver = MemoryQueryResolver(self._conn)
self._retriever = MemoryRetriever(self._conn)
```

### 10.2 Tool schema 增强

在 `get_tool_schemas()` 中为 `search/list` 支持以下可选参数：

```text
scope: primary | all | person | auto
person_name: string
include_history: boolean
stream_id: string
limit: integer
```

已有 `query/category/locale/person_name/relation` 继续保留。

参数语义：

| 参数 | 适用 action | 含义 |
|---|---|---|
| `scope` | search/list | 检索范围 |
| `person_name` | search/list | 指定人物 |
| `include_history` | search | 是否包含 stream history |
| `stream_id` | search | 指定某条 stream 查询 history/current |
| `limit` | search/list | 返回数量 |

### 10.3 `_action_search()`

新流程：

```text
1. 读取 query/category/person_name/scope/include_history/stream_id/limit。
2. get_or_create owner。
3. 如果 stream_id + include_history，直接查 stream history。
4. normalize category。
5. 调 MemoryQueryResolver.resolve()。
6. 调 MemoryRetriever.search_current()。
7. 如果 resolution.include_history，给 top result 附加 history summary。
8. 返回兼容 facts JSON。
```

返回格式：

```json
{
  "facts": [
    {
      "id": "30",
      "stream_id": "12",
      "version_id": "30",
      "category": "preference",
      "category_code": "interest",
      "content": "喜欢日料",
      "summary": "喜欢日料",
      "title": "喜欢日料",
      "tags": [],
      "score": 92.5,
      "match_reasons": ["subject_person", "category", "content"],
      "subject_person": {
        "id": 2,
        "display_name": "女朋友",
        "is_primary": false
      },
      "related_person": null,
      "valid_from": "2026-05-07T...",
      "recorded_at": "2026-05-07T...",
      "is_current": true
    }
  ],
  "count": 1,
  "query": "我女朋友喜欢什么",
  "mode": "current",
  "scope": "person"
}
```

兼容要求：

1. `id` 继续使用当前 version id。
2. `category` 继续返回旧 `FactType` 值，例如 `interest` 对外可显示为 `preference`。
3. `content` 继续按 locale 返回单字符串。
4. 新增 `category_code` 表达真实 memory category。

### 10.4 `_action_list()`

新流程：

```text
1. 读取 category/scope/person_name/limit。
2. 默认 scope = "all"。
3. 如果 person_name 存在，解析到 person 后 scope = "person"。
4. 调 MemoryRetriever.list_current()。
5. 返回兼容 facts JSON。
```

默认返回 owner 下所有 current memories，并通过 `subject_person` 区分主体。

如果担心输出过多，默认 limit 可设为 50。

### 10.5 `prefetch()`

新流程：

```text
1. query 为空则返回空字符串。
2. get_or_create owner。
3. resolve query。
4. search_current(limit=5)。
5. format_prefetch()。
```

输出格式：

```text
- [Owner / project] 正在构建 Hermes Agent 个人助理记忆系统。
- [女朋友 / interest] 喜欢日料。
- [Owner -> 女朋友 / relationship] romantic_partner。
```

约束：

1. 每条必须包含 subject。
2. relationship 必须包含 `subject -> related`。
3. 不要输出没有内容的 JSON。
4. 如果结果只有低分弱匹配，可以返回空字符串。

### 10.6 `_active_facts_from_repositories()`

本阶段可暂时保持 primary person，避免 system prompt 被所有人物记忆污染。

后续可以单独做一个 spec：根据当前 query 动态注入 owner 下相关 persons 的 facts。

---

## 11. 历史查询

### 11.1 显式 stream history

当工具调用包含：

```json
{
  "action": "search",
  "stream_id": "12",
  "include_history": true
}
```

应返回该 stream 的所有 versions：

```json
{
  "stream_id": "12",
  "history": [
    {
      "version_id": "28",
      "version_no": 1,
      "summary": "想做后端工程师",
      "valid_from": "2023-01-01T...",
      "valid_to": "2025-06-01T...",
      "operation": "set"
    },
    {
      "version_id": "29",
      "version_no": 2,
      "summary": "想转向 AI 产品",
      "valid_from": "2025-06-01T...",
      "valid_to": null,
      "operation": "update"
    }
  ],
  "count": 2
}
```

### 11.2 自然语言 history intent

当 query 为：

```text
我的职业方向怎么变的
```

流程：

1. `MemoryQueryResolver` 解析 `mode = history`。
2. `MemoryRetriever.search_current()` 找到最相关 current stream。
3. 对 top 1 或 top 3 streams 调 `get_stream_history()`。
4. 返回 `facts` 加 `history` 字段。

MVP 可以只给 top 1 附 history，避免输出过大。

---

## 12. 关系检索

### 12.1 查询“我和某人的关系”

示例：

```text
我和女朋友关系怎么样
```

解析：

```text
mode = relationship
subject_person_id = primary_person.id
related_person_id = girlfriend.id
category_code = relationship
```

检索：

```text
MemoryStreamRepository.get_relationship_memories(owner, primary, girlfriend)
```

或使用通用 `get_current_memories_for_owner(category_code="relationship", related_person_id=girlfriend.id)`。

### 12.2 查询“某人是谁”

示例：

```text
Emma 是谁
```

解析：

```text
mode = person_overview
subject_person_id = Emma.id
```

返回内容应优先包含：

1. Owner 与 Emma 的 relationship memory。
2. Emma 的 `personal_basic`。
3. Emma 的高 importance 记忆。
4. Emma 的最近 current memories。

---

## 13. 错误处理

### 13.1 找不到 person

检索时找不到 person 不需要创建 person，也不需要 clarification。

返回：

```json
{
  "facts": [],
  "count": 0,
  "query": "小王喜欢什么",
  "message": "No matching person or memory found"
}
```

注意：写入才需要 clarification，检索不应创建新 person。

### 13.2 无效 stream_id

返回：

```json
{
  "error": "stream not found"
}
```

不得泄漏其他 owner 的 stream。

### 13.3 JSON 解析失败

如果某条 `value_json` 解析失败：

1. 跳过该条或返回空 content。
2. 记录 debug/warning log。
3. 不影响其他结果。

---

## 14. TDD 实施计划

### 14.1 Repository 测试

新增或扩展：

```text
tests/plugins/memory/test_personal_assistant_repositories.py
```

测试用例：

1. `test_get_current_memories_for_owner_returns_all_persons`
   - 创建 primary person 和 girlfriend person。
   - 分别创建 interest memory。
   - 查询 owner current memories。
   - 断言两个人的 memories 都返回。

2. `test_get_current_memories_for_owner_filters_subject_person`
   - 指定 girlfriend person。
   - 只返回 girlfriend memories。

3. `test_get_current_memories_for_owner_filters_category`
   - 创建 interest 和 project。
   - 只返回 interest。

4. `test_get_current_memories_for_owner_includes_related_person_context`
   - 创建 relationship memory。
   - 断言返回 `subject_display_name` 和 `related_display_name`。

5. `test_get_stream_history_with_context_returns_versions`
   - 创建 stream 后 add version。
   - 查询 history。
   - 断言 version_no、subject、category、title 都存在。

6. `test_search_current_memories_uses_bound_like_query`
   - query 包含 `%` 或 `_`。
   - 不应异常，也不应扩大为全量误匹配。

### 14.2 QueryResolver 测试

新增：

```text
tests/plugins/memory/test_personal_assistant_query_resolver.py
```

测试用例：

1. `test_resolves_relation_reference_before_primary_pronoun`
   - query: `我女朋友喜欢什么`
   - 断言解析到 girlfriend，而不是 primary。

2. `test_resolves_known_person_by_display_name`
   - query: `Emma 喜欢什么`
   - 断言 subject_person_id = Emma。

3. `test_resolves_relationship_mode`
   - query: `我和女朋友关系怎么样`
   - 断言 mode = relationship。

4. `test_resolves_history_mode`
   - query: `我的职业方向怎么变的`
   - 断言 mode = history, include_history = True。

5. `test_resolves_person_overview_mode`
   - query: `Emma 是谁`
   - 断言 mode = person_overview。

6. `test_explicit_category_overrides_keyword_inference`
   - 显式 category = project。
   - 即使 query 有“喜欢”，仍以 project 为准。

### 14.3 Retriever 测试

新增：

```text
tests/plugins/memory/test_personal_assistant_retriever.py
```

测试用例：

1. `test_search_current_returns_stream_aware_result`
   - 断言 result 包含 stream_id、version_id、subject_display_name、category_code。

2. `test_search_current_scores_person_match_above_content_only_match`
   - 一个结果只 content 命中。
   - 一个结果 subject + category 命中。
   - subject + category 应排前。

3. `test_search_current_relationship_mode_prioritizes_relationship_memory`
   - relationship memory 排在普通 content match 前。

4. `test_list_current_defaults_to_all_persons`
   - primary 和 girlfriend memories 都返回。

5. `test_format_prefetch_labels_subject_person`
   - 输出含 `[女朋友 / interest]`。

6. `test_format_prefetch_labels_relationship_edges`
   - 输出含 `[Owner -> 女朋友 / relationship]`。

### 14.4 Provider 测试

扩展：

```text
tests/plugins/memory/test_personal_assistant_provider_repositories.py
tests/plugins/memory/test_personal_assistant_provider.py
```

测试用例：

1. `test_search_finds_other_person_memory`
   - add girlfriend interest。
   - search `日料`。
   - 断言返回 subject_person.display_name = `女朋友`。

2. `test_search_by_relation_query_finds_other_person_memory`
   - search `我女朋友喜欢什么`。
   - 断言返回 girlfriend interest。

3. `test_search_relationship_query_returns_relationship_memory`
   - search `我和女朋友关系`。
   - 断言 category_code = relationship，related_person.display_name = `女朋友`。

4. `test_list_default_includes_all_persons`
   - add owner memory 和 girlfriend memory。
   - list。
   - 断言两个 subject 都出现。

5. `test_list_person_name_filters_to_person`
   - list person_name = `女朋友`。
   - 只返回 girlfriend memories。

6. `test_search_history_includes_versions`
   - update 一条 career stream。
   - search `职业方向怎么变的` 或 stream_id + include_history。
   - 断言 history 至少两个版本。

7. `test_prefetch_includes_subject_labels`
   - query `女朋友喜欢什么`。
   - prefetch 输出 `[女朋友 / interest]`。

### 14.5 回归测试

必须保证现有测试仍通过：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

不要直接运行 `pytest`。

---

## 15. 分阶段实现顺序

### Phase 1: Repository

1. 给 `PersonRepository` 增加 `find_by_reference()`。
2. 给 `MemoryStreamRepository` 增加 owner 级 current 查询。
3. 增加 stream context 查询。
4. 增加 stream history with context 查询。
5. 增加 repository tests。

完成后，底层必须能不依赖 provider 查出：

```text
owner 下所有 persons 的 current memories
某个人的 current memories
某条 stream 的 history
relationship memory 的 subject/related context
```

### Phase 2: QueryResolver

1. 新增 `query_resolver.py`。
2. 复用 `RELATION_TYPE_MAP`。
3. 实现 person/reference/category/mode 解析。
4. 增加 query resolver tests。

完成后，下面 query 应解析正确：

```text
我喜欢摄影 -> primary/current/interest
我女朋友喜欢什么 -> girlfriend/current/interest
我和女朋友关系如何 -> relationship
Emma 是谁 -> person_overview
职业方向怎么变的 -> history/career
```

### Phase 3: Retriever

1. 新增 `retriever.py`。
2. 实现候选召回。
3. 实现 Python 打分。
4. 实现 stream-aware result。
5. 实现 prefetch formatting。
6. 增加 retriever tests。

完成后，检索结果必须带：

```text
stream_id
version_id
subject_person
related_person
category_code
title
summary
content
score
match_reasons
```

### Phase 4: Provider 接入

1. 初始化 `_query_resolver` 和 `_retriever`。
2. 改造 `_action_search()`。
3. 改造 `_action_list()`。
4. 改造 `prefetch()`。
5. 保持 `_active_facts_from_repositories()` 暂不扩大范围。
6. 增加 provider tests。

### Phase 5: 验证和文档更新

1. 跑 memory 测试。
2. 更新 `docx/个人助理记忆系统设计说明.md` 的“查询边界”部分。
3. 如有 CLI 参数变化，同步更新 CLI 文档或 help。

---

## 16. 验收标准

### 16.1 必须通过的行为

1. `search "photography"` 能找到主用户 interest memory。
2. `search "我女朋友喜欢什么"` 能找到女朋友 interest memory。
3. `search "日料"` 能找到女朋友 interest memory，并标明 subject 是女朋友。
4. `search "我和女朋友关系"` 能返回 relationship memory。
5. `list` 默认能返回 owner 下 primary 和 non-primary persons 的 current memories。
6. `list person_name="女朋友"` 只返回女朋友 memories。
7. `prefetch("女朋友喜欢什么")` 输出包含 `[女朋友 / interest]`。
8. `search stream_id + include_history` 能返回该 stream 的 versions。
9. query 中出现 `我女朋友` 不会被误解析成 primary person。
10. 找不到 person 时，检索返回空结果，不创建 person。

### 16.2 必须保持的兼容性

1. `search` 返回 JSON 仍包含 `facts` 和 `count`。
2. `list` 返回 JSON 仍包含 `facts` 和 `count`。
3. 每个 fact 仍包含 `id/category/content/tags/score`。
4. 旧 category 参数如 `preference` 仍能映射到 `interest`。
5. 测试必须通过：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

---

## 17. 后续扩展

第一阶段完成后，再考虑：

1. SQLite FTS5 文本索引。
2. `person_aliases` 表。
3. learning 自动抽取 `person_name/relation`。
4. query-time LLM 重写。
5. 向量检索。
6. system prompt 动态注入相关 persons 的记忆。

推荐顺序：

```text
结构化检索 -> FTS5 -> 别名/消歧 -> 自动抽取增强 -> 向量检索
```

原因：

1. 当前最大收益来自用好已有结构。
2. FTS5 能解决一部分文本召回问题，但不能替代 person/category/relationship 过滤。
3. 向量检索适合语义相似，但不能单独解决“这条记忆属于谁”的问题。

---

## 18. 总结

本阶段的关键不是让搜索变得“更智能”，而是让搜索真正尊重当前的记忆模型。

写入层已经在表达：

```text
谁的记忆
哪条记忆流
当前哪个版本
与谁有关
属于什么分类
```

检索层也必须返回同样的信息。

最终目标是：

```text
用户问一句自然语言问题
系统先解析结构化意图
再用 SQLite 的 owner/person/category/stream/version 结构查准
最后返回带主体、关系和版本上下文的结果
```

只有完成这一步，后续 FTS5 和向量检索才有稳定的结构化地基。
