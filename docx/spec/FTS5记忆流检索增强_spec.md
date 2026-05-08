# FTS5 记忆流检索增强 Spec

## 1. 背景

当前个人助理记忆系统已经完成第一阶段结构化检索：

```text
用户 query
  -> MemoryQueryResolver
      -> 解析 person / relation / category / mode / scope
  -> MemoryRetriever
      -> 基于 SQLite 结构查询 current memory streams
      -> Python 打分
  -> Provider
      -> 返回 stream-aware facts 或 prefetch 文本
```

这让系统能正确回答：

```text
我女朋友喜欢什么
Emma's career direction changed
我和女朋友关系怎么样
```

并且结果能标明：

```text
subject_person
related_person
category_code
stream_id
version_id
match_reasons
```

但是当前文本召回仍然偏弱，主要依赖：

1. 结构化过滤。
2. `value_json/title/summary` 子串匹配。
3. Python 侧轻量打分。

这会带来几个问题：

1. 英文词形、短语和多字段匹配能力有限。
2. 查询词出现在 title、summary、content、tags、person name、category name 时无法统一打分。
3. `LIKE` 候选召回效率和可解释性都有限。
4. 中文短词需要保留 substring 能力，例如 `日料` 要能命中 `女朋友喜欢日料`。
5. 后续向量检索如果直接接入，会缺少一个稳定的文本召回和结构化融合层。

本阶段目标是在不引入向量检索的前提下，引入 SQLite FTS5 作为文本召回层，并继续保持“记忆流结构是主干，全文检索是辅助”的原则。

---

## 2. 一句话目标

新增一个本地全文检索索引：

```text
MemorySearchIndex = current memory stream/version 的可重建全文索引
```

让检索流程变成：

```text
QueryResolver 解析结构化意图
  -> MemorySearchIndex 用 FTS5 召回文本候选
  -> MemoryRetriever 合并结构化候选和 FTS 候选
  -> 统一打分、排序、返回 stream-aware results
```

---

## 3. 核心原则

### 3.1 FTS5 不是事实源

唯一事实源仍然是：

```text
memory_streams
memory_versions
persons
memory_categories
current_memory_versions
```

FTS5 索引是可删除、可重建的派生数据。

任何时候如果 FTS index 丢失或损坏，都应该能通过 current memory views 重建。

### 3.2 FTS5 不替代结构化过滤

FTS5 只负责文本召回。

下面这些仍然必须由结构化字段控制：

```text
owner_user_id
subject_person_id
related_person_id
category_code
stream_id
version_id
mode
scope
```

禁止只靠文本相似度决定“这条记忆属于谁”。

### 3.3 默认检索当前版本

本阶段索引只索引当前 active memory versions：

```text
current_memory_versions
```

历史版本查询仍走：

```text
MemoryStreamRepository.get_stream_history_with_context()
```

如果 query 是 history mode：

1. 先通过 FTS/结构化检索找到最相关 current stream。
2. 再给 top stream 附加 version history。

### 3.4 中文必须有专门策略

SQLite FTS5 默认 `unicode61` tokenizer 不等同于中文分词器。

例如：

```text
女朋友喜欢日料
```

可能被当成一个长 token，查询 `日料` 未必能命中。

因此本阶段必须补一个 CJK n-gram 索引字段，保证短中文词可以召回。

### 3.5 可降级

如果运行环境的 SQLite 不支持 FTS5：

1. Provider 初始化不能失败。
2. 记录 warning。
3. 检索自动降级到当前结构化检索和 `LIKE` 候选路径。

---

## 4. 非目标

本阶段不做：

1. 向量检索。
2. embedding 生成和存储。
3. 外部搜索服务。
4. person alias 新表。
5. 复杂中文分词库。
6. LLM query rewriting。
7. 自动抽取 `person_name/relation`。
8. 多设备索引同步。
9. 历史版本全文搜索。

这些可以在 FTS5 索引稳定后继续迭代。

---

## 5. 新增文件和模块

建议新增：

```text
plugins/memory/personal_assistant/search_index.py
```

职责：

1. 管理 FTS5 schema。
2. 检测 SQLite FTS5 可用性。
3. 从 current memory rows 构建索引文档。
4. upsert / delete / rebuild 索引。
5. 安全构造 FTS5 MATCH 查询。
6. 执行 FTS 搜索并返回 stream-aware 候选行。

建议核心类：

```python
class MemorySearchIndexRepository:
    def __init__(self, conn: Any) -> None:
        ...

    def is_available(self) -> bool:
        ...

    def ensure_schema(self) -> bool:
        ...

    def rebuild_all(self, owner_user_id: int | None = None) -> int:
        ...

    def upsert_current_stream(self, stream_id: int) -> bool:
        ...

    def delete_stream(self, stream_id: int) -> None:
        ...

    def search(
        self,
        owner_user_id: int,
        query: str,
        *,
        category_code: str | None = None,
        subject_person_id: int | None = None,
        related_person_id: int | None = None,
        limit: int = 50,
    ) -> list[dict]:
        ...
```

建议辅助函数：

```python
def normalize_search_text(value: str) -> str:
    ...

def extract_content_text(value_json: dict) -> str:
    ...

def build_cjk_ngrams(text: str, *, min_n: int = 2, max_n: int = 4) -> str:
    ...

def build_fts_query(query: str) -> str | None:
    ...
```

---

## 6. SQLite Schema

### 6.1 新增 FTS5 虚拟表

新增 migration 文件：

```text
plugins/memory/personal_assistant/002_memory_search_fts.sql
```

内容建议：

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS memory_search_fts USING fts5(
    title,
    summary,
    content_text,
    tags_text,
    person_text,
    relation_text,
    category_text,
    cjk_text,

    stream_id UNINDEXED,
    version_id UNINDEXED,
    owner_user_id UNINDEXED,
    subject_person_id UNINDEXED,
    related_person_id UNINDEXED,
    category_code UNINDEXED,
    recorded_at UNINDEXED,
    valid_from UNINDEXED,

    tokenize = 'unicode61 remove_diacritics 2',
    prefix = '2 3 4'
);
```

字段解释：

| 字段 | 用途 |
|---|---|
| `title` | stream title |
| `summary` | current version summary |
| `content_text` | `value_json.content` 和其他可搜索值 |
| `tags_text` | tags |
| `person_text` | subject / related display name / nickname |
| `relation_text` | relation_type、relationship summary |
| `category_text` | category code / name |
| `cjk_text` | 中文 bigram/trigram/4-gram |
| `stream_id` | 原始 stream id |
| `version_id` | 当前 version id |
| `owner_user_id` | owner filter |
| `subject_person_id` | subject filter |
| `related_person_id` | related filter |
| `category_code` | category filter |
| `recorded_at` | 排序和调试 |
| `valid_from` | 时间解释 |

### 6.2 rowid 规则

建议用 current `version_id` 作为 FTS rowid：

```sql
INSERT INTO memory_search_fts(rowid, ...)
VALUES (:version_id, ...);
```

这样：

1. 一条 current version 对应一条 FTS row。
2. 新 version 产生时，可以删除旧 stream 的 FTS row 后插入新 version。
3. 通过 rowid 可以快速定位 version。

### 6.3 为什么不用外部 content table

FTS5 支持 external content table，但本阶段不建议使用。

原因：

1. 当前 source 是多个表和视图 join 出来的结果，不是单表。
2. `value_json` 需要 Python 解析。
3. CJK n-gram 需要 Python 生成。
4. 普通 FTS table 更容易 rebuild 和测试。

以后如果索引体积成为问题，再考虑 contentless/external content。

---

## 7. 索引文档构建

### 7.1 输入 row

索引应从 current memory context row 构建，字段至少来自：

```text
current_memory_versions m
persons subject
persons related
memory_categories c
```

可以复用或新增 repository 方法：

```python
MemoryStreamRepository.get_current_memories_for_owner(...)
MemoryStreamRepository.get_stream_current_with_context(stream_id)
```

如果当前没有 `get_stream_current_with_context()`，建议新增：

```python
def get_current_stream_with_context(
    self,
    stream_id: int,
) -> dict | None:
    """Get one active current stream/version row with person and category context."""
```

### 7.2 `content_text`

`value_json` 可能是：

```json
{
  "content": {
    "en": "Likes Japanese food",
    "zh": "喜欢日料"
  },
  "tags": ["food", "japanese"],
  "trust_score": 0.8
}
```

也可能是 relationship memory：

```json
{
  "relation_type": "romantic_partner",
  "status": "together"
}
```

`extract_content_text()` 规则：

1. 如果有 `content` dict，取所有语言值。
2. 如果有 `tags` list，放入 `tags_text`。
3. 对其他简单字符串、数字、布尔值，可以递归提取为文本。
4. 忽略超大嵌套对象，MVP 可限制递归深度 3。
5. 不要把 key 中的内部字段名大量混入文本，除非它有检索价值，比如 `relation_type`。

建议：

```text
content_text = content.en + content.zh + summary + selected scalar values
tags_text = tags joined by space
relation_text = relation_type + relationship summary
```

### 7.3 `person_text`

包含：

```text
subject_display_name
subject_nickname
related_display_name
related_nickname
```

注意：

1. person_text 只用于文本召回和加分。
2. 真正的 person 过滤仍用 `subject_person_id/related_person_id`。

### 7.4 `category_text`

包含：

```text
category_code
category_name
旧 FactType 映射名
```

例如：

```text
interest preference 兴趣 偏好
career skill 职业 技能
relationship relation 关系
```

可以在 Python 中维护一个小的 category synonym map。

---

## 8. CJK n-gram 策略

### 8.1 为什么需要 n-gram

没有中文分词器时，FTS5 可能不能让：

```text
query = 日料
document = 女朋友喜欢日料
```

稳定命中。

因此索引时为所有 CJK 连续片段生成 n-gram：

```text
女朋友喜欢日料

bigram:
女朋 朋友 友喜 喜欢 欢日 日料

trigram:
女朋友 朋友喜 友喜欢 喜欢日 欢日料

4-gram:
女朋友喜 朋友喜欢 友喜欢日 喜欢日料
```

这些 n-gram 写入 `cjk_text`。

### 8.2 Query 侧

如果 query 含 CJK：

1. 生成 query 的 CJK n-gram。
2. 优先使用长度 2 到 4 的 n-gram。
3. 对短 query，例如 `日料`，直接用 `日料`。
4. 对长 query，例如 `女朋友喜欢什么`，过滤掉常见停用词后再生成 n-gram。

MVP 停用词：

```text
我
我的
什么
是谁
喜欢什么
怎么样
关系
吗
呢
的
了
```

### 8.3 FTS 表达式

不要把用户原始 query 直接放进 `MATCH`。

应该构造安全 tokens：

```text
"emma" OR "career" OR "女朋友" OR "日料"
```

对于英文 token 可以使用 prefix：

```text
"photograph"* OR "career"*
```

对于 CJK n-gram 通常不用 prefix。

---

## 9. FTS 查询安全

### 9.1 禁止直接拼接用户查询

错误做法：

```python
sql = f"WHERE memory_search_fts MATCH '{query}'"
```

正确做法：

```python
fts_query = build_fts_query(query)
cursor = conn.execute(
    "SELECT ... FROM memory_search_fts WHERE memory_search_fts MATCH ?",
    (fts_query,),
)
```

### 9.2 Token 白名单

`build_fts_query()` 只允许：

1. 英文数字下划线 token。
2. CJK token。
3. 由代码生成的 `OR`。
4. 由代码生成的双引号。
5. 由代码生成的 `*` prefix marker。

过滤用户输入中的：

```text
"
'
:
NEAR
AND
OR
NOT
(
)
*
^
```

用户输入里的这些字符只作为分隔符，不作为 FTS 语法。

### 9.3 空查询

如果 query 为空或无法构造 FTS tokens：

1. `search()` 返回空列表。
2. Retriever 回到结构化候选。

---

## 10. 索引同步

### 10.1 Provider 写入路径

当前主要写入入口：

```text
_save_fact_via_repositories()
_ensure_relationship_memory()
_action_update()
_action_remove()
sync_turn()
```

本阶段建议先在 Provider 层同步索引，而不是把索引逻辑塞进所有 repository。

原因：

1. Provider 已经是 memory plugin 的业务入口。
2. Repository 仍保持 SQLite 表访问职责。
3. 索引是派生读模型，不应该让基础 repository 强依赖它。

### 10.2 初始化

`PersonalAssistantProvider._init_repositories()` 增加：

```python
from .search_index import MemorySearchIndexRepository

self._search_index = MemorySearchIndexRepository(self._conn)
self._search_index_available = self._search_index.ensure_schema()
```

初始化后执行轻量一致性检查：

```text
如果 fts 表为空，但 current_memory_versions 有数据 -> rebuild_all()
```

不要每次启动都无条件 rebuild，避免大库启动慢。

可以提供：

```python
_maybe_rebuild_search_index()
```

### 10.3 新增 stream

`_save_fact_via_repositories()` 成功写入后：

```python
stream_id = result["stream_id"] 或从 fact_id 查 version.stream_id
self._search_index.upsert_current_stream(stream_id)
```

如果同步失败：

1. 记录 warning。
2. 不让写入失败。
3. 检索可降级到结构化路径。

### 10.4 relationship memory

`_ensure_relationship_memory()` 创建 relationship stream 后，也要：

```python
self._search_index.upsert_current_stream(relationship_stream_id)
```

这样关系查询能通过 person/relation text 召回。

### 10.5 update

`_action_update()` 调用 `MemoryVersionRepository.add()` 后：

```python
self._search_index.upsert_current_stream(current_version["stream_id"])
```

注意：

1. upsert 应先删除该 stream 的旧 FTS row。
2. 再插入当前 version。
3. 这样旧 version 不会继续被 search 当前记忆命中。

### 10.6 remove

`_action_remove()` soft delete stream 后：

```python
self._search_index.delete_stream(stream_id)
```

### 10.7 sync_turn

`sync_turn()` 本身调用 `_save_fact_via_repositories()`，因此不需要重复同步。

### 10.8 person 更新

如果后续有修改 person display_name/nickname 的入口，需要：

```text
rebuild streams where subject_person_id = person.id OR related_person_id = person.id
```

MVP 可以先在 `PersonRepository.update()` 的调用方处理，或者提供：

```python
MemorySearchIndexRepository.rebuild_person(person_id)
```

当前如果没有实际 person update tool，可以列为后续增强。

---

## 11. Retriever 接入

### 11.1 候选来源

`MemoryRetriever.search_current()` 应从两个来源召回候选：

```text
structured_candidates
fts_candidates
```

结构化候选用于保证：

1. scope/person/category/relationship 模式稳定。
2. query 为空时仍可 list。
3. FTS 不可用时仍可搜索。

FTS 候选用于增强：

1. title/summary/content/tags/person/category 多字段文本召回。
2. 英文前缀、词项、短语召回。
3. 中文 n-gram 召回。

### 11.2 合并策略

用 `(stream_id, version_id)` 去重：

```python
candidate_map: dict[tuple[int, int], dict] = {}
```

每个候选附加：

```text
candidate_sources = ["structured", "fts"]
fts_rank
fts_columns
```

如果同一 row 同时来自 structured 和 FTS：

```text
match_reasons += ["fts"]
score += FTS_MATCH_BOOST
```

### 11.3 FTS score

SQLite FTS5 `bm25()` 值越小越相关。

建议转换：

```python
def fts_rank_to_score(rank: float) -> float:
    return max(0.0, 30.0 / (1.0 + abs(rank)))
```

也可以 MVP 简化：

```text
FTS match +25
title/person/category 命中继续由 Python scorer 加分
```

推荐初始分：

| 匹配 | 加分 |
|---|---:|
| FTS match | +25 |
| FTS title/person/category strong match | +10 |
| CJK n-gram match | +20 |
| structured subject match | 保持 +50 |
| structured category match | 保持 +35 |

结构化主体分数仍应高于纯文本分数。

### 11.4 FTS 候选过滤

FTS 搜索必须传入结构过滤：

```python
search_index.search(
    owner_user_id=owner_user_id,
    query=resolution.original_query,
    category_code=resolution.category_code,
    subject_person_id=resolution.subject_person_id,
    related_person_id=resolution.related_person_id,
)
```

如果 `scope=primary`，必须带 primary subject filter。

如果 `scope=all`，不带 subject filter。

### 11.5 relationship mode

relationship mode 下：

1. category hard filter 为 `relationship`。
2. 如果 related_person_id 已解析，带 related filter。
3. FTS query 可匹配 relation_type、related name、summary。

### 11.6 history mode

history mode 下：

1. 先使用 FTS/结构化检索找 top current streams。
2. Provider 对 top stream 附加 `versions`。
3. FTS 不索引非 current versions。

---

## 12. SearchIndex 返回格式

`MemorySearchIndexRepository.search()` 返回 dict row，建议字段：

```text
stream_id
version_id
owner_user_id
subject_person_id
related_person_id
category_code
fts_rank
fts_score
fts_match
title
summary
content_text
tags_text
person_text
relation_text
category_text
recorded_at
valid_from
```

但 Retriever 最终仍要把结果转成：

```python
MemorySearchResult
```

不要让 Provider 直接消费 FTS row。

---

## 13. Provider 行为变化

### 13.1 search

`_action_search()` 外部 JSON 兼容不变：

```json
{
  "facts": [],
  "count": 0,
  "query": "...",
  "mode": "current",
  "scope": "..."
}
```

每个 fact 继续保留：

```text
id
stream_id
version_id
category
category_code
content
summary
title
tags
score
match_reasons
subject_person
related_person
valid_from
recorded_at
is_current
```

新增 match reasons：

```text
fts
fts_title
fts_content
cjk_ngram
```

### 13.2 list

`list` 默认不需要 FTS。

原因：

1. list 是结构化枚举，不是文本搜索。
2. FTS 只增强 search/prefetch。

### 13.3 prefetch

`prefetch(query)` 应使用增强后的 `MemoryRetriever.search_current()`。

要求不变：

1. 每条必须标明 subject。
2. relationship 必须标明 `subject -> related`。
3. 弱匹配可以不返回。

---

## 14. Migration 方案

### 14.1 新库

新库初始化顺序：

```text
001_init_memory_schema.sql
002_memory_search_fts.sql
```

### 14.2 旧库

旧库启动时：

```text
_run_migrations()
  -> ensure base schema
  -> _ensure_owner_username_unique()
  -> _ensure_search_index_schema()
  -> _maybe_rebuild_search_index()
```

### 14.3 FTS5 不可用

如果执行：

```sql
CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(content);
```

失败，则：

```text
self._search_index_available = False
```

并跳过 `002_memory_search_fts.sql`。

日志：

```text
FTS5 is not available in this SQLite build; memory search will use structured fallback.
```

### 14.4 重建命令

可以先只提供内部方法：

```python
provider.rebuild_search_index() -> dict
```

后续再暴露 CLI：

```bash
hermes personal-assistant rebuild-search-index
```

本阶段不强制 CLI。

---

## 15. 一致性策略

### 15.1 写入成功，索引失败

写入不能因为索引失败而失败。

行为：

```text
memory write succeeds
index warning logged
future search falls back or misses FTS boost
rebuild can repair
```

### 15.2 索引 stale

风险：

1. update 后旧 version 仍在 FTS。
2. remove 后 deleted stream 仍在 FTS。
3. person rename 后 person_text 旧。

防护：

1. `upsert_current_stream()` 先 `DELETE WHERE stream_id = ?`。
2. `delete_stream()` 删除 stream rows。
3. `rebuild_all()` 可修复所有 stale rows。
4. Retriever 可以在 FTS row 转结果前用 `get_stream_current_with_context()` 复查 current 状态。

MVP 推荐：

```text
FTS search row -> stream_id/version_id -> load current context row -> merge score
```

这样即使 FTS row stale，也不会返回 deleted/non-current memory。

---

## 16. TDD 实施计划

### 16.1 Phase 1: FTS schema 和可用性

新增测试：

```text
tests/plugins/memory/test_personal_assistant_search_index.py
```

用例：

1. `test_fts5_available_probe_returns_bool`
2. `test_ensure_schema_creates_memory_search_fts`
3. `test_ensure_schema_is_idempotent`
4. `test_provider_initializes_when_fts5_unavailable`

如果 CI SQLite 支持 FTS5：

```text
memory_search_fts should exist
```

如果不支持：

```text
tests should skip FTS-specific assertions
```

### 16.2 Phase 2: 文档构建和 rebuild

测试：

1. `test_build_document_extracts_content_en_and_zh`
2. `test_build_document_extracts_tags`
3. `test_build_document_extracts_relation_type`
4. `test_build_cjk_ngrams_contains_short_terms`
5. `test_rebuild_all_indexes_current_memories`
6. `test_rebuild_all_does_not_index_deleted_streams`

重点断言：

```text
女朋友喜欢日料 -> cjk_text contains 日料
content.en + content.zh both searchable
tags searchable
relationship relation_type searchable
```

### 16.3 Phase 3: upsert/delete 同步

测试：

1. `test_upsert_current_stream_inserts_current_version`
2. `test_upsert_current_stream_replaces_old_version`
3. `test_delete_stream_removes_fts_rows`
4. `test_update_memory_refreshes_index`
5. `test_remove_memory_removes_index`

Provider 级：

1. add 后 FTS 能搜到。
2. update 后旧文本搜不到，新文本搜得到。
3. remove 后文本搜不到。

### 16.4 Phase 4: SearchIndex 查询

测试：

1. `test_search_finds_title_match`
2. `test_search_finds_summary_match`
3. `test_search_finds_content_match`
4. `test_search_finds_tag_match`
5. `test_search_finds_person_name_match`
6. `test_search_finds_category_synonym_match`
7. `test_search_filters_owner`
8. `test_search_filters_subject_person`
9. `test_search_filters_related_person`
10. `test_search_filters_category`
11. `test_search_escapes_fts_syntax_characters`

### 16.5 Phase 5: Retriever 接入

测试：

```text
tests/plugins/memory/test_personal_assistant_retriever.py
```

新增用例：

1. `test_search_current_uses_fts_candidates`
2. `test_fts_match_adds_match_reason`
3. `test_structured_person_match_still_beats_text_only_match`
4. `test_category_hard_filter_applies_to_fts_candidates`
5. `test_scope_primary_applies_to_fts_candidates`
6. `test_relationship_mode_uses_fts_relation_text`
7. `test_history_mode_uses_fts_to_find_top_stream_then_versions`

### 16.6 Phase 6: Provider / prefetch 验收

测试：

```text
tests/plugins/memory/test_personal_assistant_provider.py
```

用例：

1. `test_search_finds_english_prefix_or_term_via_fts`
2. `test_search_finds_chinese_short_term_via_cjk_ngrams`
3. `test_search_finds_tag_only_memory`
4. `test_search_finds_person_name_when_content_does_not_include_name`
5. `test_prefetch_uses_fts_and_keeps_subject_label`
6. `test_search_falls_back_when_fts_unavailable`

---

## 17. 验收标准

### 17.1 必须通过的行为

1. `search "photography"` 能通过 FTS 命中 title/summary/content。
2. `search "日料"` 能命中 `女朋友喜欢日料`。
3. `search "Japanese"` 能命中 `Likes Japanese food`。
4. `search "food"` 能命中 tags 或 content。
5. `search "Emma"` 能命中 Emma 的记忆，即使 content 没有 Emma。
6. `search "romantic_partner"` 能命中 relationship memory。
7. `search category="project"` 不返回 interest。
8. `search scope="primary"` 不返回 non-primary person memories。
9. update 后旧文本不再作为 current memory 返回。
10. remove 后 deleted stream 不再返回。
11. FTS5 不可用时 provider 初始化和 search 不崩溃。
12. prefetch 输出仍保持 `[subject / category]` 和 `[subject -> related / relationship]` 格式。

### 17.2 必须保持的兼容性

1. `search` JSON 继续包含 `facts/count/query/mode/scope`。
2. fact 继续包含 `id/category/content/tags/score`。
3. 新增 FTS 不改变写入语义。
4. 不确定主体时仍然不能默认写到 Owner。
5. 历史查询仍然返回 stream versions。
6. `list` 默认仍是结构化 current memories 枚举。

### 17.3 测试命令

必须使用：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

不要直接运行 `pytest`。

---

## 18. 推荐实施顺序

### Step 1: SearchIndex schema

1. 新增 `search_index.py`。
2. 实现 FTS5 availability probe。
3. 实现 `ensure_schema()`。
4. 添加 `002_memory_search_fts.sql`。
5. Provider 初始化接入，但先不影响 search。

### Step 2: Document builder

1. 实现 `extract_content_text()`。
2. 实现 `build_cjk_ngrams()`。
3. 实现 `_build_index_document(row)`。
4. 写单元测试。

### Step 3: Rebuild / upsert / delete

1. 实现 `rebuild_all()`。
2. 实现 `upsert_current_stream()`。
3. 实现 `delete_stream()`。
4. 在 Provider add/update/remove 后同步索引。

### Step 4: FTS search API

1. 实现 `build_fts_query()`。
2. 实现 `search()`。
3. 覆盖英文、中文、tag、person、category、relationship。

### Step 5: Retriever 融合

1. `search_current()` 获取 structured candidates。
2. 如果 FTS 可用，获取 fts candidates。
3. 合并候选。
4. 增加 FTS score 和 match reasons。
5. 保持结构化主体分数优先级。

### Step 6: Provider / prefetch 验证

1. Provider search 输出新增 `fts` match reason。
2. prefetch 使用增强检索。
3. 更新文档。
4. 跑 memory 测试。

---

## 19. 代码边界建议

### 19.1 不要让 Provider 拼 FTS SQL

Provider 只负责：

```text
parse args
call QueryResolver
call Retriever
format JSON
```

FTS SQL 放在 `search_index.py`。

### 19.2 不要让 QueryResolver 知道 FTS

QueryResolver 只输出结构化意图。

FTS query 构造属于 SearchIndex。

### 19.3 Retriever 是融合层

Retriever 负责：

```text
structured candidates
fts candidates
merge
score
format prefetch
```

### 19.4 Repository 仍保持基础表访问

`repositories.py` 可以新增 current context 查询，但不应该承载 FTS query parser。

---

## 20. 后续阶段衔接

FTS5 完成后，下一阶段可以继续做：

```text
person_aliases
learning 自动抽取 person_name/relation
动态 system prompt 相关记忆注入
向量检索
```

FTS5 在这些阶段中的位置：

```text
结构化解析负责查准主体
FTS5 负责查全文候选
alias 负责更稳定的人物映射
learning 负责更自动的写入
向量负责语义相似召回
```

向量检索未来应叠加在这个流程上：

```text
structured candidates
fts candidates
vector candidates
  -> merge by stream_id/version_id
  -> unified scoring
```

---

## 21. 总结

本阶段的目标不是把检索改成“全文搜索优先”，而是给已经完成的结构化记忆流检索补一个可靠的文本召回层。

最终形态：

```text
用户自然语言 query
  -> QueryResolver 解析结构意图
  -> FTS5 召回相关文本
  -> SQLite 结构过滤 owner/person/category/relation
  -> Retriever 合并和打分
  -> 返回带 stream/version/person context 的结果
```

这样系统既能避免“错人”，也能提升“找得到”的能力，并为后续 alias、自动抽取和向量检索打好基础。
