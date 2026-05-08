# 语义召回 Spec

## 1. 背景

当前 `personal_assistant` 记忆系统已经完成了几层关键能力：

```text
跨会话身份解析
  -> 同一个 owner 跨 session 复用同一个 app_users 和 primary person

结构化记忆流检索
  -> 按 owner / person / relation / category / stream / version 检索

FTS5 全文召回
  -> 对 title/summary/content/tags/person/category 做本地全文召回

人物别名与关系别名解析
  -> 把 女朋友 / 对象 / Emma / 小陈 / colleague 等称呼解析为 person_id

自动记忆增强
  -> learning 层能从自然聊天中抽取 person_name / relation / category

动态记忆注入
  -> AIAgent.run_conversation() 每轮通过 prefetch() 临时注入相关记忆
```

现在系统已经具备一个比较稳的本地记忆流主干：

```text
app_users
  -> persons
      -> memory_streams
          -> memory_versions
```

其中：

1. `memory_streams` 表达长期稳定的记忆主题。
2. `memory_versions` 表达该主题随时间变化的当前状态和历史状态。
3. `current_memory_versions` 是 current memory 的读取入口。
4. FTS5 索引是 current memory 的可重建全文索引。
5. 动态注入只把本轮相关记忆追加到当前 user message 副本，不改 system prompt，也不污染 session history。

但是结构化检索和 FTS5 仍然主要依赖显式字段和词面匹配。它们擅长：

```text
女朋友喜欢什么       -> relation/person + category
Emma backend         -> person + FTS token
日料                 -> CJK n-gram
我和女朋友关系       -> relationship mode
```

它们不擅长：

```text
她最近在忙什么
  -> 命中 Emma is working on backend

上次说的那个记忆项目
  -> 命中 Hermes memory project / personal assistant memory system

跟吃饭有关的偏好
  -> 命中 喜欢日料 / 火锅 / coffee / sushi

职业方向有什么变化
  -> 命中 career direction / backend engineer / product direction

那个客户评估的系统
  -> 命中 Client Acme is evaluating our memory system
```

这类查询的核心不是“有没有相同字词”，而是“语义上是否接近”。因此下一阶段需要引入语义召回。

本阶段目标不是替换现有检索，而是在现有结构化检索、FTS5、alias、动态注入之上增加一个可降级的 semantic recall layer。

---

## 2. 一句话目标

新增一个本地可重建的 embedding 索引层：

```text
MemoryEmbeddingIndex = current memory stream/version 的语义向量索引
```

让检索流程从：

```text
QueryResolver
  -> structured candidates
  -> FTS candidates
  -> score / rank
```

升级为：

```text
QueryResolver
  -> structured candidates
  -> FTS candidates
  -> semantic candidates
  -> unified scoring / dedupe / filtering
  -> search/list/prefetch
```

语义召回要补齐的是“文本不同但意思相近”的候选召回能力，同时继续保持：

```text
owner / person / relationship / category / current version
```

这些结构化边界是硬约束。

---

## 3. 核心原则

### 3.1 语义索引不是事实源

唯一事实源仍然是：

```text
app_users
persons
person_aliases
memory_categories
memory_streams
memory_versions
current_memory_versions
```

`memory_embeddings` 只是可删除、可重建的派生索引。

如果 embedding 表丢失、损坏、模型切换、维度变化，都应该能通过 current memory rows 重建。

### 3.2 语义召回不替代结构化过滤

向量相似度只能回答：

```text
这条记忆和 query 在语义上是否接近？
```

它不能回答：

```text
她是谁？
这条记忆属于谁？
这是 owner 的偏好还是女朋友的偏好？
这个 relationship 的方向是什么？
这个 category 是否允许被查？
```

因此 semantic search 必须始终带上：

```text
owner_user_id
subject_person_id      可选硬过滤
related_person_id      可选硬过滤
category_code          可选硬过滤
stream_id              可选硬过滤
current version join   必须
```

禁止出现：

```text
query embedding
  -> 全库向量相似度
  -> 直接返回 topK
```

必须是：

```text
结构化解析先确定检索范围
  -> 在这个范围内做语义召回
```

### 3.3 默认只索引 current version

本阶段只索引当前有效版本：

```text
current_memory_versions
```

不要把所有历史版本都放入语义检索默认候选，否则会重新引入已经修复过的 stale memory 问题：

```text
先记录：女朋友喜欢日料
更新为：女朋友喜欢火锅

搜索：日料
不能返回当前火锅记忆
```

历史语义检索可以后续单独做。

本阶段如果 query 是 history mode：

1. 先用 current semantic/FTS/structured 找到最相关 stream。
2. 再通过已有 history repository 读取该 stream 的 versions。

### 3.4 embedding document 必须来自当前版本字段

构建 embedding 文本时，禁止使用可能陈旧的 `memory_streams.title` 作为事实内容。

推荐来源：

```text
current version value_json.content
current version value_json.tags
current version relation_type / status
subject person display_name / nickname / active aliases
related person display_name / nickname / active aliases
category code / category name
```

谨慎来源：

```text
memory_versions.summary
```

如果当前 update path 能保证 summary 与 current value_json 同步，可以纳入低权重文本；否则本阶段不把 summary 放进 embedding document，只用于展示。

禁止来源：

```text
memory_streams.title
memory_streams.description
旧版本 memory_versions
```

原因：stream-level title/description 是主题级字段，创建后未必随版本更新。语义索引如果包含它们，会让旧事实继续命中 current search。

### 3.5 语义召回必须可降级

如果没有配置 embedding provider、embedding provider 不可用、网络失败、模型返回错误、维度不一致：

1. Provider 初始化不能失败。
2. 事实写入不能失败。
3. search/list/prefetch 不能失败。
4. 自动回退到结构化检索 + FTS5。
5. 日志记录 debug/warning，但不要向用户暴露内部异常。

### 3.6 动态注入比 tool search 更保守

`personal_assistant search` 是用户显式查询记忆，可以适度放宽语义结果。

`prefetch()` 是自动注入给模型的上下文，必须更严格。

动态注入中，semantic-only 结果必须满足更高门槛：

```text
有明确结构化信号
  或 semantic similarity >= injection_min_similarity
```

并且仍然要经过现有 generic query / help request / memory intent 过滤。

---

## 4. 非目标

本阶段不做：

1. 替换结构化检索。
2. 替换 FTS5。
3. 替换 alias resolver。
4. 向量数据库服务。
5. FAISS / sqlite-vec / sqlite-vss 依赖。
6. 历史版本向量检索。
7. 多模态 embedding。
8. LLM query rewriting。
9. 跨 owner 语义检索。
10. 自动把所有 private/sensitive memory 发给外部 embedding API。
11. 语义聚类、记忆合并、自动纠错。
12. 基于向量相似度自动创建关系。

可以预留接口，但 MVP 必须保持本地 SQLite、同步、可测试、可降级。

---

## 5. 总体架构

### 5.1 新增层级

新增：

```text
plugins/memory/personal_assistant/embeddings.py
plugins/memory/personal_assistant/semantic_index.py
plugins/memory/personal_assistant/004_memory_embeddings.sql
```

可选新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_semantic_schema.py
tests/plugins/memory/test_personal_assistant_semantic_index.py
tests/plugins/memory/test_personal_assistant_semantic_retriever.py
tests/plugins/memory/test_personal_assistant_semantic_provider.py
tests/plugins/memory/test_personal_assistant_semantic_injection.py
```

### 5.2 检索链路

目标链路：

```text
Provider._action_search()
Provider.prefetch()
  -> MemoryQueryResolver.resolve()
      -> person / relation / alias / category / mode / scope
  -> MemoryRetriever.search_current()
      -> structured candidates
      -> FTS candidates
      -> semantic candidates
      -> candidate dedupe by (stream_id, version_id)
      -> unified scoring
      -> result filtering
  -> Provider / InjectionFormatter
```

### 5.3 写入链路

目标链路：

```text
_action_add()
sync_turn()
  -> IdentityResolver
  -> MemoryStreamRepository.create/update
  -> MemorySearchIndexRepository.upsert_current_stream()
  -> MemoryEmbeddingIndexRepository.upsert_current_stream()
```

更新：

```text
_action_update()
  -> MemoryVersionRepository.add()
  -> FTS upsert current stream
  -> embedding upsert current stream
  -> 删除或忽略旧 version embedding
```

删除：

```text
_action_remove()
  -> MemoryStreamRepository.soft_delete()
  -> FTS delete_stream()
  -> embedding delete_stream()
```

embedding 同步失败不能回滚事实写入。

---

## 6. 数据模型

### 6.1 新增迁移文件

新增：

```text
plugins/memory/personal_assistant/004_memory_embeddings.sql
```

如果当前迁移顺序是：

```text
001_init_memory_schema.sql
002_memory_search_fts.sql
003_person_aliases.sql
```

则 semantic migration 使用 `004`。

### 6.2 新表：`memory_embeddings`

建议 schema：

```sql
CREATE TABLE IF NOT EXISTS memory_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,
    stream_id INTEGER NOT NULL,
    version_id INTEGER NOT NULL,
    subject_person_id INTEGER NOT NULL,
    related_person_id INTEGER,
    category_code TEXT NOT NULL,

    embedding_provider TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_dim INTEGER NOT NULL,
    embedding_format TEXT NOT NULL DEFAULT 'float32_l2',
    embedding BLOB NOT NULL,

    document_hash TEXT NOT NULL,
    document_kind TEXT NOT NULL DEFAULT 'current_memory',

    status TEXT NOT NULL DEFAULT 'active',
    last_error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE,
    FOREIGN KEY (version_id) REFERENCES memory_versions(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_person_id) REFERENCES persons(id) ON DELETE CASCADE,
    FOREIGN KEY (related_person_id) REFERENCES persons(id) ON DELETE SET NULL,

    CHECK (embedding_dim > 0),
    CHECK (embedding_format IN ('float32_l2')),
    CHECK (document_kind IN ('current_memory')),
    CHECK (status IN ('active', 'stale', 'error'))
);
```

说明：

| 字段 | 含义 |
|------|------|
| `owner_user_id` | owner 隔离，所有查询必须带 |
| `stream_id` | 记忆流 |
| `version_id` | 当前版本 |
| `subject_person_id` | 主体 person |
| `related_person_id` | 关系边另一端 |
| `category_code` | 冗余 category code，便于过滤 |
| `embedding_provider` | embedding 来源，例如 `openai_compatible` / `fake` |
| `embedding_model` | embedding 模型名 |
| `embedding_dim` | 维度 |
| `embedding_format` | MVP 固定 `float32_l2` |
| `embedding` | L2 normalized float32 little-endian BLOB |
| `document_hash` | embedding document hash，用于判断是否过期 |
| `document_kind` | MVP 固定 current memory |
| `status` | active/stale/error |
| `last_error` | 最近一次 embedding 失败摘要 |

### 6.3 索引

```sql
CREATE UNIQUE INDEX IF NOT EXISTS ux_memory_embedding_identity
ON memory_embeddings (
    owner_user_id,
    stream_id,
    version_id,
    embedding_provider,
    embedding_model
);

CREATE INDEX IF NOT EXISTS idx_memory_embeddings_owner
ON memory_embeddings(owner_user_id, embedding_provider, embedding_model, status);

CREATE INDEX IF NOT EXISTS idx_memory_embeddings_subject
ON memory_embeddings(owner_user_id, subject_person_id, embedding_provider, embedding_model, status);

CREATE INDEX IF NOT EXISTS idx_memory_embeddings_related
ON memory_embeddings(owner_user_id, related_person_id, embedding_provider, embedding_model, status);

CREATE INDEX IF NOT EXISTS idx_memory_embeddings_category
ON memory_embeddings(owner_user_id, category_code, embedding_provider, embedding_model, status);

CREATE INDEX IF NOT EXISTS idx_memory_embeddings_stream
ON memory_embeddings(stream_id);

CREATE INDEX IF NOT EXISTS idx_memory_embeddings_version
ON memory_embeddings(version_id);
```

### 6.4 更新时间触发器

```sql
CREATE TRIGGER IF NOT EXISTS trg_memory_embeddings_updated_at
AFTER UPDATE ON memory_embeddings
FOR EACH ROW
BEGIN
    UPDATE memory_embeddings
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;
```

### 6.5 migration 记录

如果已有 `schema_migrations` 表，则插入：

```sql
INSERT OR IGNORE INTO schema_migrations (version, name)
VALUES (4, '004_memory_embeddings');
```

### 6.6 隐私约束

默认不 embedding `sensitivity = 'private'` 的 stream。

建议配置：

```yaml
memory:
  personal_assistant:
    semantic:
      include_private: false
```

如果 `include_private=false`：

```text
private memory
  -> 仍可通过结构化 search/list 显式查看
  -> 不生成 embedding
  -> 不参与 semantic recall
```

原因：embedding provider 未来可能是远程服务，private memory 默认不应外发。

---

## 7. Embedding 抽象

### 7.1 新模块

新增：

```text
plugins/memory/personal_assistant/embeddings.py
```

职责：

1. 定义 embedding provider protocol。
2. 读取 semantic 配置。
3. 提供 disabled provider。
4. 提供测试 fake provider。
5. 提供 OpenAI-compatible provider 的最小实现。
6. 提供向量序列化、反序列化、归一化、cosine similarity。
7. 提供 query embedding LRU cache。

### 7.2 数据结构

```python
from dataclasses import dataclass
from typing import Protocol

@dataclass(frozen=True)
class EmbeddingConfig:
    enabled: bool = False
    provider: str = "disabled"
    model: str = ""
    base_url: str = ""
    api_key_env: str = ""
    dim: int | None = None
    batch_size: int = 16
    timeout_seconds: float = 5.0
    prefetch_timeout_seconds: float = 1.5
    max_scan: int = 1000
    min_similarity: float = 0.35
    injection_min_similarity: float = 0.48
    include_private: bool = False
    sync_on_write: bool = True
    rebuild_on_startup: bool = False

@dataclass(frozen=True)
class EmbeddingResult:
    vector: tuple[float, ...]
    provider: str
    model: str
    dim: int

class EmbeddingProvider(Protocol):
    name: str
    model: str

    def is_available(self) -> bool:
        ...

    def embed_texts(self, texts: list[str], *, timeout_seconds: float | None = None) -> list[EmbeddingResult]:
        ...
```

### 7.3 Provider 类型

#### DisabledEmbeddingProvider

默认 provider。

行为：

```text
is_available() -> False
embed_texts() -> []
```

当 semantic disabled 或配置不完整时使用。

#### FakeEmbeddingProvider

仅测试使用。

要求：

1. deterministic。
2. 不访问网络。
3. 可通过文本关键字映射到固定向量。
4. 能稳定表达测试语义，例如：

```text
"日料" / "sushi" / "吃饭" / "food"      -> food vector
"backend" / "project" / "working"        -> project vector
"career" / "job" / "职业方向"             -> career vector
```

不要把 fake provider 作为真实语义能力宣传。

#### OpenAICompatibleEmbeddingProvider

MVP 可以提供最小 OpenAI-compatible implementation：

```text
POST {base_url}/embeddings
Authorization: Bearer {api_key}
{
  "model": "...",
  "input": ["text1", "text2"]
}
```

配置示例：

```yaml
memory:
  personal_assistant:
    semantic:
      enabled: true
      provider: openai_compatible
      model: text-embedding-3-small
      base_url: https://api.openai.com/v1
      api_key_env: OPENAI_API_KEY
      timeout_seconds: 5
      prefetch_timeout_seconds: 1.5
```

实现约束：

1. 不要硬编码 API key。
2. 从 env var 读取 secret。
3. provider 不可用时 graceful degradation。
4. 请求失败不影响事实写入。
5. 不要在日志中打印完整 embedding input。
6. 不要在日志中打印 API key。

### 7.4 Config 读取

建议在 `PersonalAssistantProvider._init_repositories()` 或 helper 中读取：

```python
from hermes_cli.config import load_config
```

配置路径：

```yaml
memory:
  personal_assistant:
    semantic:
      enabled: false
      provider: disabled
      model: ""
      base_url: ""
      api_key_env: ""
      dim: null
      batch_size: 16
      timeout_seconds: 5.0
      prefetch_timeout_seconds: 1.5
      max_scan: 1000
      min_similarity: 0.35
      injection_min_similarity: 0.48
      include_private: false
      sync_on_write: true
      rebuild_on_startup: false
```

在 `hermes_cli/config.py` 的 `DEFAULT_CONFIG["memory"]` 下新增 `personal_assistant.semantic` 默认值即可。新增 key 不需要 bump config version，除非需要迁移旧结构。

### 7.5 向量格式

MVP 使用：

```text
float32_l2
```

即：

1. provider 返回 float list。
2. 转为 Python `float`。
3. L2 normalize。
4. 使用 `struct.pack("<{dim}f", *vector)` 存为 BLOB。
5. 读取时 `struct.unpack("<{dim}f", blob)`。
6. 因为已 L2 normalize，cosine similarity = dot product。

不要使用 JSON 存储向量，避免空间膨胀和解析成本。

---

## 8. Embedding Document 构建

### 8.1 新模块职责

`semantic_index.py` 负责从 current row 构建 embedding document。

建议：

```python
@dataclass(frozen=True)
class SemanticDocument:
    owner_user_id: int
    stream_id: int
    version_id: int
    subject_person_id: int
    related_person_id: int | None
    category_code: str
    text: str
    document_hash: str
    sensitivity: str
```

### 8.2 文本来源

推荐构建格式：

```text
subject: Emma, 小陈, colleague
related: Owner
category: project Project
content: Emma is working on backend
tags: memory system backend
relation: colleague active
```

对于中文：

```text
subject: 女朋友, 对象, girlfriend
category: interest Interest
content: 女朋友喜欢日料
tags: food japanese
relation: romantic_partner active
```

字段来源：

| 文本块 | 来源 |
|--------|------|
| `subject` | `subject_display_name`、nickname、active aliases |
| `related` | `related_display_name`、nickname、active aliases |
| `category` | `category_code`、category display name |
| `content` | `value_json.content` 中所有语言文本 |
| `tags` | `value_json.tags` |
| `relation` | `value_json.relation_type`、`value_json.status` |

禁止把 `stream.title` 当作 content 放入 embedding document。

### 8.3 document_hash

`document_hash` 必须由下列字段稳定生成：

```text
embedding document text
embedding provider name
embedding model
embedding dim if configured
```

建议：

```python
sha256(json.dumps({
    "text": text,
    "provider": provider,
    "model": model,
    "dim": dim,
}, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
```

用途：

1. 判断 current embedding 是否过期。
2. 避免重复 embedding。
3. 支持 rebuild idempotency。

### 8.4 不同语言

不要为中英文分别建两条 embedding。

MVP 一条 current version 对应一条 embedding document，document 内包含所有语言字段。

理由：

1. memory stream 的事实单位是一个 current version。
2. 多语言内容是同一事实的不同表达。
3. 一条向量更容易去重和维护。

---

## 9. Semantic Index Repository

### 9.1 新模块

新增：

```text
plugins/memory/personal_assistant/semantic_index.py
```

建议核心类：

```python
class MemoryEmbeddingIndexRepository:
    def __init__(
        self,
        conn: Any,
        embedding_provider: EmbeddingProvider,
        config: EmbeddingConfig,
    ) -> None:
        ...
```

### 9.2 方法

```python
def ensure_schema(self) -> bool:
    """Create memory_embeddings schema if needed."""

def is_available(self) -> bool:
    """True when semantic config is enabled and embedding_provider is available."""

def build_document_from_current_row(self, row: dict) -> SemanticDocument | None:
    """Build embedding document from a current_memory_versions row."""

def upsert_current_stream(self, stream_id: int) -> bool:
    """Embed current version for one stream, if needed."""

def delete_stream(self, stream_id: int) -> None:
    """Delete all embeddings for a stream."""

def rebuild_all(self, owner_user_id: int | None = None) -> int:
    """Rebuild embeddings for current memories."""

def find_missing_or_stale_current(
    self,
    owner_user_id: int | None = None,
    *,
    limit: int = 100,
) -> list[SemanticDocument]:
    """Find current memories without fresh embeddings."""

def search(
    self,
    owner_user_id: int,
    query: str,
    *,
    subject_person_id: int | None = None,
    related_person_id: int | None = None,
    category_code: str | None = None,
    stream_id: int | None = None,
    limit: int = 50,
    min_similarity: float | None = None,
    timeout_seconds: float | None = None,
) -> list[dict]:
    """Return current memory rows plus semantic_score."""
```

### 9.3 upsert 行为

`upsert_current_stream(stream_id)`：

1. 读取该 stream 的 current row。
2. 如果 stream 不存在、已 deleted、current version 是 delete，则删除该 stream embeddings。
3. 如果 stream sensitivity 是 private 且 `include_private=false`，删除该 stream embeddings 并返回 true。
4. 构建 `SemanticDocument`。
5. 查找同 provider/model/version 的 existing embedding。
6. 如果 `document_hash` 相同，跳过。
7. 调用 embedding provider。
8. 存储 normalized float32 BLOB。
9. 删除同 stream 下非 current version 的 active embeddings，或标记 `status='stale'`。

推荐直接删除旧 current 外的 embeddings：

```sql
DELETE FROM memory_embeddings
WHERE stream_id = ?
  AND version_id != ?
  AND embedding_provider = ?
  AND embedding_model = ?;
```

这样可以最大程度避免 stale semantic recall。

### 9.4 search 行为

MVP 不使用外部 vector extension。

`search()` 流程：

```text
1. provider embed query
2. SQL 按 owner/person/related/category/stream/status/current join 缩小候选
3. 拉取最多 max_scan 条 embedding BLOB
4. Python 反序列化并计算 cosine
5. 过滤 similarity < min_similarity
6. 按 similarity desc 排序
7. join/enrich current_memory_versions row
8. 返回 rows，附加 semantic_score
```

SQL 必须 join current view，确保只返回 current：

```sql
SELECT
    cmv.*,
    e.embedding,
    e.embedding_dim,
    e.document_hash
FROM memory_embeddings e
JOIN current_memory_versions cmv
  ON cmv.stream_id = e.stream_id
 AND cmv.version_id = e.version_id
WHERE e.owner_user_id = ?
  AND e.embedding_provider = ?
  AND e.embedding_model = ?
  AND e.status = 'active'
  AND cmv.stream_status = 'active'
  -- optional filters
```

禁止只查 `memory_embeddings` 不 join current view。

### 9.5 错误处理

如果 embedding query 失败：

```text
search() -> []
```

如果 upsert embedding 失败：

1. 捕获异常。
2. 对当前 stream/version 可写入 `status='error'` 和 `last_error`。
3. 返回 false。
4. 不抛出到 provider 写入路径。

---

## 10. Provider 接入

### 10.1 初始化

`PersonalAssistantProvider._init_repositories()` 需要初始化：

```python
self._embedding_config = load_embedding_config()
self._embedding_provider = build_embedding_provider(self._embedding_config)
self._semantic_index = MemoryEmbeddingIndexRepository(
    self._conn,
    self._embedding_provider,
    self._embedding_config,
)
self._semantic_index_available = self._semantic_index.ensure_schema() and self._semantic_index.is_available()
```

如果 semantic disabled：

```text
_semantic_index_available = False
```

但 schema 可以仍然创建，便于后续启用。

### 10.2 启动重建

默认不要在每次启动时全量 embedding。

配置：

```yaml
rebuild_on_startup: false
```

如果为 true：

```text
initialize()
  -> find missing/stale current rows
  -> batch rebuild with limit
```

MVP 更推荐写入时同步 embedding，另提供 rebuild 方法给 CLI 或测试使用。

### 10.3 写入同步

所有创建或更新 current memory 的地方，在 FTS 同步后调用：

```python
self._sync_semantic_index_for_stream(stream_id)
```

helper：

```python
def _sync_semantic_index_for_stream(self, stream_id: int) -> None:
    if not self._semantic_index_available:
        return
    if not self._embedding_config.sync_on_write:
        return
    try:
        self._semantic_index.upsert_current_stream(stream_id)
    except Exception:
        logger.debug("Personal assistant semantic index sync failed", exc_info=True)
```

删除：

```python
def _delete_semantic_index_for_stream(self, stream_id: int) -> None:
    if not self._semantic_index:
        return
    try:
        self._semantic_index.delete_stream(stream_id)
    except Exception:
        logger.debug("Personal assistant semantic index delete failed", exc_info=True)
```

### 10.4 stats 增强

`stats` action 可以增加：

```json
{
  "semantic_enabled": true,
  "semantic_provider": "openai_compatible",
  "semantic_model": "text-embedding-3-small",
  "semantic_embedding_count": 42,
  "semantic_stale_count": 0,
  "semantic_error_count": 1
}
```

保持向后兼容，不删除旧字段。

### 10.5 可选 rebuild action

可以扩展 `personal_assistant` tool action：

```text
rebuild_semantic_index
```

也可以先不暴露给模型，只在 repository 测试中使用。

如果暴露，必须防止模型频繁调用：

1. 需要明确 action。
2. limit 默认 100。
3. 返回 rebuild count。
4. 不要自动在普通对话中触发全量 rebuild。

---

## 11. Retriever 接入

### 11.1 `MemorySearchResult` 扩展

在 `retriever.py` 中扩展 dataclass：

```python
@dataclass(frozen=True)
class MemorySearchResult:
    ...
    semantic_score: float | None = None
```

保持默认值，避免破坏旧测试。

`match_reasons` 增加：

```text
semantic
semantic_strong
semantic_person_filtered
```

不要把 semantic_score 命名为 `score`，避免和最终融合分数混淆。

### 11.2 候选合并

`MemoryRetriever.search_current()` 变为：

```text
structured_candidates = ...
fts_candidates = ...
semantic_candidates = ...

candidate_map[(stream_id, version_id)] = row
fts_ranks[(stream_id, version_id)] = fts_rank
semantic_scores[(stream_id, version_id)] = semantic_score
```

去重规则：

1. structured candidate 优先保留完整 row。
2. FTS/semantic candidate 如果缺字段，必须 enrich 为 current row。
3. 同一 candidate 同时来自 FTS 和 semantic，两个信号都进入 scoring。

### 11.3 语义候选过滤

调用 semantic search 时必须传入 resolution filters：

```python
semantic_index.search(
    owner_user_id=owner_user_id,
    query=resolution.original_query,
    subject_person_id=resolution.subject_person_id,
    related_person_id=resolution.related_person_id,
    category_code=resolution.category_code,
    limit=50,
    min_similarity=config.min_similarity,
)
```

如果 `resolution.subject_person_ids` 是 group relation：

```text
对每个 subject_person_id 分别 semantic search
合并去重
```

或者 repository 支持 `subject_person_ids` IN 查询。

不要忽略 group filter。

### 11.4 打分

新增常量：

```python
SCORE_SEMANTIC_MATCH = 30
SCORE_SEMANTIC_STRONG_MATCH = 15
SCORE_SEMANTIC_TOP_RANK = 10
```

建议融合公式：

```python
semantic_component = SCORE_SEMANTIC_MATCH * normalized_similarity

if semantic_score >= 0.72:
    semantic_component += SCORE_SEMANTIC_STRONG_MATCH

rank_component = SCORE_SEMANTIC_TOP_RANK / semantic_rank_pos

score += semantic_component + rank_component
```

其中：

```python
normalized_similarity = clamp(
    (semantic_score - min_similarity) / (1.0 - min_similarity),
    0.0,
    1.0,
)
```

示例：

```text
min_similarity = 0.35
semantic_score = 0.35 -> 0 boost
semantic_score = 0.60 -> medium boost
semantic_score = 0.80 -> strong boost
```

不要使用固定 `+30`，否则弱语义命中和强语义命中无法区分。

### 11.5 category-only 问题

之前已经修过：

```text
非空 search query 下，category 不能单独作为文本命中理由
```

语义接入后仍要保持：

```text
category-only 不是 semantic match
semantic-only 可以作为文本命中，但必须满足 min_similarity
```

也就是说，旧词更新场景必须继续通过：

```text
女朋友喜欢日料 -> update -> 女朋友喜欢火锅
search("日料") 不应返回当前火锅
```

semantic document 不包含旧内容时，query "日料" 不应命中 current 火锅。

### 11.6 FTS 与 semantic 的关系

FTS 和 semantic 是互补信号：

| 查询 | 主要召回 |
|------|----------|
| `日料` | FTS/CJK n-gram |
| `backend` | FTS |
| `跟吃饭有关` | semantic |
| `她最近在忙什么` | alias/focus + semantic |
| `Emma backend` | person + FTS + semantic |

排序时：

1. person/category/relationship 确定候选边界。
2. FTS 强词面命中通常应该高于弱 semantic。
3. strong semantic 可以补足 FTS 没有词面命中的情况。
4. 同时命中 FTS 和 semantic 的结果应该明显靠前。

---

## 12. QueryResolver 与语义召回

### 12.1 不强行扩展 QueryResolver

本阶段不需要让 QueryResolver 做 LLM rewrite。

QueryResolver 继续负责：

```text
person / alias / relation / category / mode / scope / include_history
```

Semantic layer 负责：

```text
query text -> query embedding
```

### 12.2 结构化信号优先

示例：

```text
请帮我看看 Emma 最近忙什么
```

动态注入层会先 strip help prefix：

```text
Emma 最近忙什么
```

QueryResolver 得到：

```text
subject_person_id = Emma
query = Emma 最近忙什么
```

Semantic search 必须只在 Emma 的 current memories 内搜索。

### 12.3 scope 行为

`scope=primary`：

```text
semantic search 只查 primary person
```

`scope=person`：

```text
必须有 subject_person_id，否则返回 clarification / 空结果
```

`scope=all`：

```text
查 owner 下所有 persons，但仍不跨 owner
```

`scope=auto`：

```text
按 QueryResolver 现有规则解析
```

### 12.4 group relation

查询：

```text
同事最近在做什么
```

如果 alias resolver 返回 group：

```text
subject_person_ids = [Emma, Bob, ...]
```

semantic search 必须限制在这些 persons 内，不应该返回 owner 或女朋友记忆。

---

## 13. 动态记忆注入接入

### 13.1 默认自动受益

因为 `MemoryInjectionManager` 已经调用：

```python
self._retriever.search_current(...)
```

所以 `MemoryRetriever` 接入 semantic 后，`prefetch()` 可以自动受益。

不要在 injection 层重新实现 semantic search。

### 13.2 Policy 增强

`MemoryInjectionPolicy` 需要识别 semantic-only 结果：

```python
def _has_substantive_match(query, result):
    if "summary" in reasons or "content" in reasons or "fts" in reasons:
        ...
    if "semantic" in reasons:
        return result.semantic_score >= semantic_threshold
```

建议：

```text
tool search min_similarity:       0.35
dynamic injection min_similarity: 0.48
strong semantic:                  0.72
```

### 13.3 Generic query 仍然不能注入

以下 query 仍然应该返回空 prefetch：

```text
Can you help me?
你能帮我吗？
What is the weather?
现在几点？
请帮我写个脚本
帮我看看这个问题
```

即使 embedding 模型认为这些句子和某条记忆“有一点像”，也不能注入。

现有 generic request 过滤必须在 semantic 之前生效。

### 13.4 help prefix + memory intent

以下 query 应该允许注入，并且先剥离 help prefix：

```text
请帮我看看 Emma 最近在忙什么
  -> Emma 最近在忙什么

帮我查一下女朋友喜欢吃什么
  -> 女朋友喜欢吃什么

帮我回忆一下上次说的那个记忆项目
  -> 上次说的那个记忆项目
```

剥离后的 query 再进入 QueryResolver 和 semantic search。

### 13.5 session focus

已有 session focus：

```text
上一轮：Emma 最近在做什么？
本轮：她呢？
```

语义召回接入后，第二轮应该：

```text
pronoun query
  -> apply focus: subject_person_id = Emma
  -> semantic search within Emma memories
  -> inject Emma project memory
```

不能把 focus 用于普通无主体 query：

```text
上一轮：Emma 最近在做什么？
本轮：What is the weather?
```

仍然不注入。

---

## 14. 搜索结果 payload

### 14.1 Tool search JSON

`personal_assistant search` 保持旧字段：

```json
{
  "success": true,
  "facts": [
    {
      "id": "12",
      "stream_id": 5,
      "version_id": 8,
      "category": "project",
      "content": {"en": "Emma is working on backend"},
      "tags": [],
      "score": 87.3,
      "match_reasons": ["subject_person", "semantic"],
      "subject_person": {
        "id": 3,
        "display_name": "Emma"
      },
      "semantic_score": 0.78
    }
  ],
  "count": 1
}
```

新增字段：

```text
semantic_score
```

可选新增：

```text
retrieval_sources: ["structured", "fts", "semantic"]
```

但不要删除已有字段：

```text
facts
count
id
category
content
tags
score
match_reasons
stream_id
version_id
```

### 14.2 Prefetch 文本

保持现有格式：

```text
Relevant memories:
- [Emma / project] Emma is working on backend
- [女朋友 / interest] 女朋友喜欢日料
- [Owner -> 女朋友 / relationship] romantic_partner
```

不要把 semantic_score 暴露给模型上下文，除非后续有明确需要。

模型需要知道的是事实，不是检索算法。

---

## 15. CLI 和运维

### 15.1 memory status

`hermes memory status` 可以继续只显示 provider 激活状态，本阶段不强制改。

### 15.2 personal_assistant stats

建议增强：

```text
semantic_enabled: true/false
semantic_provider: openai_compatible
semantic_model: text-embedding-3-small
semantic_embedding_count: 42
semantic_stale_count: 0
semantic_error_count: 0
```

### 15.3 rebuild 命令

如果需要 CLI：

```bash
hermes personal_assistant semantic rebuild --limit 100
hermes personal_assistant semantic stats
```

也可以先不加 CLI，先通过 provider action 和 repository tests 验证。

若新增 CLI，必须只影响 active provider，并遵循当前 memory plugin CLI 模式。

---

## 16. 安全与隐私

### 16.1 不泄露 secrets

日志中禁止打印：

```text
API key
Authorization header
完整 embedding request body
完整 private memory content
```

错误日志最多记录：

```text
provider name
model name
status code
error type
短错误摘要
stream_id/version_id
```

### 16.2 private memory 默认不外发

默认：

```yaml
include_private: false
```

如果用户开启远程 embedding provider，private memory 仍不 embedding。

如果未来允许 private embedding，必须明确配置：

```yaml
include_private: true
```

并在文档里说明风险。

### 16.3 SQL 安全

所有 SQL 条件必须参数化。

禁止：

```python
f"WHERE category_code = '{category_code}'"
```

必须：

```python
where.append("category_code = ?")
params.append(category_code)
```

### 16.4 网络边界

OpenAI-compatible embedding provider 是外部网络调用。

实现要求：

1. 仅在 `enabled=true` 且 provider 配置完整时启用。
2. 设置 timeout。
3. 不在 import 时发起网络请求。
4. 不在 provider 初始化时批量外发全部记忆，除非 `rebuild_on_startup=true`。
5. prefetch timeout 更短，避免拖慢对话。

---

## 17. TDD 实施计划

### Phase 1: Schema 与向量序列化

新增测试：

```text
tests/plugins/memory/test_personal_assistant_semantic_schema.py
```

测试项：

1. `test_004_memory_embeddings_schema_created`
   - brand-new database 初始化后存在 `memory_embeddings`。
   - 存在必要索引。

2. `test_existing_database_gets_memory_embeddings_schema`
   - 旧库已有 `memory_streams` 但无 `memory_embeddings`。
   - initialize 后补建 schema。

3. `test_embedding_vector_roundtrip_float32_l2`
   - list[float] -> BLOB -> tuple[float]。
   - 反序列化后维度一致。
   - norm 接近 1。

4. `test_cosine_similarity_uses_normalized_dot_product`
   - 相同向量相似度接近 1。
   - 正交向量接近 0。

5. `test_embedding_identity_unique_per_provider_model_version`
   - 同 owner/stream/version/provider/model 不重复插入。
   - 不同 model 可以并存。

### Phase 2: Document Builder 与 Provider 抽象

新增测试：

```text
tests/plugins/memory/test_personal_assistant_semantic_document.py
```

测试项：

1. `test_document_uses_current_value_json_content`
   - content 中的中英文都进入 document。

2. `test_document_does_not_use_stale_stream_title`
   - stream title 含旧词 `日料`。
   - current value_json 是 `火锅`。
   - document 不包含 `日料`。

3. `test_document_includes_person_aliases`
   - Emma 有 alias 小陈。
   - document 包含 Emma 和 小陈。

4. `test_document_includes_relationship_context`
   - relationship memory 包含 subject/related/relation_type。

5. `test_private_stream_skipped_by_default`
   - sensitivity private 时返回 None 或不生成 embedding。

6. `test_fake_embedding_provider_is_deterministic`
   - 相同 text 返回相同 vector。

7. `test_disabled_embedding_provider_is_unavailable`
   - semantic disabled 时 search 返回空，不抛异常。

### Phase 3: Semantic Index Repository

新增测试：

```text
tests/plugins/memory/test_personal_assistant_semantic_index.py
```

测试项：

1. `test_upsert_current_stream_creates_embedding`
   - add memory 后调用 upsert。
   - `memory_embeddings` 有一条 active embedding。

2. `test_upsert_skips_when_document_hash_unchanged`
   - 第二次 upsert 不重复调用 fake provider。

3. `test_update_replaces_old_version_embedding`
   - 日料 -> 火锅。
   - old version embedding 被删除或不再 active。

4. `test_delete_stream_deletes_embeddings`
   - remove 后 embedding 删除。

5. `test_search_respects_owner_filter`
   - 两个 owner 同内容。
   - owner A 搜不到 owner B。

6. `test_search_respects_subject_filter`
   - Owner 和 Emma 都有 project。
   - subject=Emma 只返回 Emma。

7. `test_search_respects_category_filter`
   - interest 和 project 都语义接近。
   - category=project 只返回 project。

8. `test_embedding_provider_failure_returns_empty_search`
   - fake provider 抛异常。
   - search 返回空且不影响调用方。

### Phase 4: Provider 写入同步

新增测试：

```text
tests/plugins/memory/test_personal_assistant_semantic_provider.py
```

测试项：

1. `test_add_syncs_semantic_embedding`
   - `_action_add()` 成功后 embedding 存在。

2. `test_sync_turn_syncs_semantic_embedding`
   - 自动记忆写入后 embedding 存在。

3. `test_update_refreshes_semantic_embedding`
   - update 后旧词 semantic 不再命中。

4. `test_remove_deletes_semantic_embedding`
   - remove 后 semantic search 不返回。

5. `test_embedding_failure_does_not_fail_memory_write`
   - provider 抛异常。
   - add 仍 success。

6. `test_stats_includes_semantic_counts`
   - stats 返回 embedding count/error count。

### Phase 5: Retriever 融合

新增测试：

```text
tests/plugins/memory/test_personal_assistant_semantic_retriever.py
```

测试项：

1. `test_semantic_candidate_returned_without_fts_overlap`
   - 记忆：`女朋友喜欢日料`
   - query：`跟吃饭有关的偏好`
   - FTS 不命中或弱命中，semantic 命中。

2. `test_semantic_match_reason_and_score_exposed`
   - result.match_reasons 包含 `semantic`。
   - result.semantic_score 有值。

3. `test_semantic_boost_preserves_stronger_similarity_order`
   - 两条 semantic candidate。
   - 更高 similarity 排前。

4. `test_semantic_does_not_override_person_filter`
   - query 语义接近 Owner 和 Emma。
   - person_name=Emma 时只返回 Emma。

5. `test_semantic_does_not_override_category_filter`
   - category=project 时不返回 interest。

6. `test_fts_and_semantic_combined_result_ranks_higher`
   - 同时命中 FTS/semantic 的结果高于仅 semantic 的结果。

7. `test_old_text_after_update_not_returned_by_semantic`
   - 日料 -> 火锅。
   - query 日料不返回 current 火锅。

8. `test_group_relation_semantic_search_filters_subject_person_ids`
   - 同事 Emma/Bob 和 Owner 都有 project。
   - query 同事最近忙什么，只返回同事组。

### Phase 6: 动态注入

新增测试：

```text
tests/plugins/memory/test_personal_assistant_semantic_injection.py
```

测试项：

1. `test_prefetch_semantic_food_preference`
   - query `跟吃饭有关的偏好`
   - 注入 `[女朋友 / interest] 女朋友喜欢日料`。

2. `test_prefetch_semantic_project_reference`
   - query `上次说的那个记忆项目`
   - 注入 project memory。

3. `test_prefetch_pronoun_focus_uses_semantic_with_subject_filter`
   - 上一轮 Emma 建立 focus。
   - 本轮 `她最近忙什么` 注入 Emma project。

4. `test_prefetch_generic_help_not_injected_by_semantic`
   - `你能帮我吗？` 返回空。

5. `test_prefetch_weather_not_injected_by_semantic`
   - `What is the weather?` 返回空。

6. `test_prefetch_help_prefix_memory_intent_uses_stripped_query_for_semantic`
   - `请帮我回忆一下 Emma 最近在做什么`
   - 不被 `我` 解析到 Owner。

7. `test_prefetch_semantic_only_requires_higher_threshold`
   - weak semantic candidate 不注入。
   - tool search 可以返回或低分返回。

### Phase 7: Hermes 真实链路 smoke

新增或扩展真实链路测试思路：

```text
临时 HERMES_HOME
  -> config memory.provider=personal_assistant
  -> semantic fake provider enabled
  -> AIAgent.run_conversation()
  -> fake OpenAI-compatible client 截获 messages
```

验收：

1. 当前 user message 的 API copy 包含 `<memory-context>`。
2. 语义命中的 memory 在 context 中。
3. `result["messages"]` 不包含 `<memory-context>`。
4. generic query 不注入。
5. session focus query 注入正确人物。

可以参考已有动态注入真实链路 smoke 的方法：真实 `AIAgent`，fake model client，不访问外部 API。

---

## 18. 分阶段实现顺序

### Phase 1: Schema + Vector Utils

实现：

1. `004_memory_embeddings.sql`。
2. migration runner 补建 schema。
3. `embeddings.py` 中 vector normalize / serialize / deserialize / cosine。
4. 基础 schema tests。

完成标准：

```text
semantic schema tests pass
不影响现有 memory tests
```

### Phase 2: Embedding Provider Abstraction

实现：

1. `EmbeddingConfig`。
2. `DisabledEmbeddingProvider`。
3. `FakeEmbeddingProvider` 或测试专用 fake。
4. `OpenAICompatibleEmbeddingProvider` 最小实现。
5. config loader。

完成标准：

```text
disabled provider graceful
fake provider deterministic
无 API key 时不会初始化失败
```

### Phase 3: Semantic Document + Repository

实现：

1. `SemanticDocument`。
2. document builder。
3. `MemoryEmbeddingIndexRepository`。
4. upsert/delete/rebuild/search。

完成标准：

```text
旧 title 不进入 document
update 后旧 version embedding 不参与 current search
owner/person/category filters 全部生效
```

### Phase 4: Provider Write Sync

实现：

1. 初始化 semantic index。
2. add/update/remove/sync_turn 同步 semantic index。
3. embedding failure non-fatal。
4. stats 增强。

完成标准：

```text
事实写入成功不依赖 embedding 成功
semantic index 能随 current version 更新
```

### Phase 5: Retriever Fusion

实现：

1. `MemoryRetriever.search_current()` 合并 semantic candidates。
2. `MemorySearchResult.semantic_score`。
3. semantic scoring。
4. result filtering。

完成标准：

```text
semantic-only query 能召回
person/category hard filters 不被绕过
FTS/semantic/structured 排序稳定
```

### Phase 6: Dynamic Injection Policy

实现：

1. injection policy 支持 semantic-only substantive match。
2. semantic injection threshold 更高。
3. generic/help/weather/time query 仍不注入。
4. help prefix + memory intent 走 stripped query。

完成标准：

```text
动态注入低噪声
不会因为向量泛化把无关记忆塞进上下文
```

### Phase 7: Validation

运行：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_semantic_schema.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_semantic_index.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_semantic_retriever.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_semantic_provider.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_semantic_injection.py
scripts/run_tests.sh tests/plugins/memory/
scripts/run_tests.sh tests/agent/test_memory_provider.py
```

如果新增 AIAgent smoke test，也运行对应测试。

---

## 19. 验收标准

### 19.1 必须通过的行为

1. `search("跟吃饭有关的偏好")` 能返回 `女朋友喜欢日料`，即使没有词面重合。
2. `search("上次说的那个记忆项目")` 能返回相关 project stream。
3. `search("Emma 最近忙什么")` 只返回 Emma 相关 current memories。
4. `search("同事最近忙什么")` 只返回 colleague group，不返回 Owner。
5. `prefetch("她最近忙什么")` 在 session focus 指向 Emma 时注入 Emma project。
6. `prefetch("你能帮我吗？")` 不注入。
7. `prefetch("What is the weather?")` 不注入。
8. `prefetch("请帮我看看 Emma 最近忙什么")` 不被 `我` 误解析到 Owner。
9. 更新后旧事实不通过 semantic current search 返回。
10. semantic provider 失败时，结构化/FTS 检索仍正常。

### 19.2 必须保持的兼容性

1. `personal_assistant search` 旧 JSON 字段不删除。
2. `personal_assistant list` 行为不变。
3. FTS5 disabled 时仍可使用结构化检索。
4. semantic disabled 时所有现有 memory tests 继续通过。
5. memory provider 初始化不依赖外部 API。
6. 动态注入仍只改 API-call-time user message 副本。
7. system prompt 不因每轮语义召回变化。
8. session history 不保存 `<memory-context>`。

### 19.3 性能目标

MVP 以个人本地记忆库为目标：

```text
current memories < 5000
semantic max_scan 默认 1000
prefetch timeout 默认 1.5s
tool search timeout 默认 5s
```

要求：

1. semantic search 超时返回空 semantic candidates。
2. 不阻塞结构化/FTS 检索。
3. Python cosine scan 在 max_scan 内完成。
4. 后续如果记忆量增长，再考虑 sqlite-vec/FAISS。

### 19.4 安全目标

1. private memory 默认不 embedding。
2. 不记录完整远程 embedding request。
3. 不记录 secrets。
4. 所有 SQL 参数化。
5. owner 隔离必须有测试覆盖。

---

## 20. 已知风险与防护

### 20.1 语义泛化导致误注入

风险：

```text
Can you help me?
```

可能被 embedding 模型认为和某些 project memory 接近。

防护：

1. generic request filter 在 semantic 之前。
2. injection semantic threshold 高于 tool search。
3. semantic-only result 必须有 substantive match 或 high similarity。

### 20.2 远程 embedding 泄露隐私

风险：

private memory 发给第三方 embedding API。

防护：

1. semantic 默认 disabled。
2. private memory 默认 skip。
3. config 明确开启才调用远程 provider。
4. 日志不打印完整 content。

### 20.3 stale embedding

风险：

更新后旧 version embedding 仍被 current search 命中。

防护：

1. search 必须 join `current_memory_versions`。
2. upsert 删除同 stream 非 current version embeddings。
3. document 禁止使用 stale stream title。
4. regression test 覆盖日料 -> 火锅。

### 20.4 维度或模型切换

风险：

旧 embedding model 维度和新 model 不一致。

防护：

1. unique key 包含 provider/model。
2. search 只使用当前 provider/model。
3. document_hash 包含 provider/model/dim。
4. stats 显示 stale/error count。

### 20.5 过慢

风险：

每轮 prefetch 都调用远程 embedding，拖慢对话。

防护：

1. query embedding in-process LRU。
2. prefetch timeout 短。
3. semantic failure 返回空，不影响 FTS/structured。
4. max_scan 限制。

---

## 21. 后续扩展

本阶段完成后可以继续考虑：

1. `query_embedding_cache` 持久缓存。
2. sqlite-vec / sqlite-vss 支持。
3. 历史版本 semantic search。
4. semantic reranking。
5. LLM query rewriting。
6. 语义相似记忆合并建议。
7. contradiction detection。
8. 按 sensitivity/importance 做检索预算分配。
9. 本地 embedding 模型集成，例如 Ollama embedding endpoint。
10. 多语言 embedding provider 自动选择。

---

## 22. 总结

语义召回的定位不是“让向量决定一切”，而是补齐现有检索栈的最后一块召回能力。

正确的抽象顺序是：

```text
QueryResolver 先确定结构边界
  -> owner / person / relation / category / scope / mode

Structured retrieval 保证可解释和边界正确
FTS5 保证词面召回
Semantic retrieval 补足语义近邻召回
MemoryRetriever 统一融合打分
MemoryInjectionPolicy 控制自动注入噪声
```

核心不变量：

```text
记忆流是事实源
current version 是默认检索对象
person/category/relationship 是硬边界
embedding 是可重建索引
动态注入必须低噪声
```

完成本阶段后，私人助理记忆系统将具备：

```text
结构化人物记忆流
  + FTS5 全文召回
  + alias / relation alias
  + identity-aware 自动记忆
  + query-time 动态注入
  + semantic recall
```

这时它已经从“能存取事实的记忆插件”，升级为一个比较完整的本地私人助理记忆检索架构。
