# 人物别名与关系别名解析 Spec

## 1. 背景

当前 `personal_assistant` 记忆系统已经完成了三层基础能力：

```text
跨会话身份解析
  -> 同一个 owner 跨 session 复用同一个 app_users 和 primary person

结构化记忆流检索
  -> 按 owner / person / relation / category / stream / version 检索

FTS5 全文检索
  -> 在不引入向量的前提下补齐文本召回能力
```

现在的核心数据模型是：

```text
app_users
  -> persons
      -> memory_streams
          -> memory_versions
```

`persons` 是记忆主体，`memory_streams` 是长期记忆主题，`memory_versions` 是某条记忆流随时间变化的版本。

当前系统已经能处理：

```text
我喜欢摄影
  -> primary person

我女朋友喜欢日料
  -> girlfriend person

我和女朋友关系稳定
  -> relationship stream: Owner -> Girlfriend

女朋友喜欢什么
  -> 查询 girlfriend 的 interest memory
```

但是人物引用仍然偏脆弱，主要依赖：

1. `persons.display_name`
2. `persons.nickname`
3. `RELATION_TYPE_MAP`
4. relationship memory 里的 `relation_type`
5. FTS 的 person text

这会导致下面的问题：

```text
已经记录：
  person.display_name = "Emma Chen"
  relation = colleague

用户可能查询：
  Emma 最近在做什么？
  Emma's career 怎么变的？
  小陈的生日是什么？
  我同事喜欢什么？
  和我一起做 memory project 的人是谁？
```

又比如：

```text
已经记录：
  person.display_name = "Girlfriend"
  relation = 女朋友 / romantic_partner

用户可能查询：
  女朋友喜欢什么？
  对象喜欢什么？
  伴侣喜欢什么？
  老婆喜欢什么？
  她喜欢日料吗？
```

如果没有一等的 alias 抽象，系统会出现：

1. 同一个人被重复创建。
2. 同一个关系称谓查不到已有 person。
3. 查询时无法把自然语言称呼稳定映射到 `person_id`。
4. FTS 能召回文本，但结构化检索不知道“这是谁”。
5. 后续 learning 自动抽取和动态记忆注入会放大错人风险。

本阶段目标是在向量检索之前，新增 **人物别名与关系别名解析层**。

---

## 2. 一句话目标

新增一个可解释、可冲突检测、可降级的别名系统：

```text
PersonAlias = owner 下某个 person 的自然语言入口
```

让写入和检索链路都能先把用户表达映射到稳定的 `person_id`：

```text
用户输入 / 查询
  -> AliasResolver
      -> display_name / nickname / relation alias / mention alias
      -> resolved person_id 或 ambiguity
  -> IdentityResolver 或 MemoryQueryResolver
  -> MemoryRetriever
  -> stream-aware results
```

核心原则：

```text
person 是实体
alias 是入口
relationship memory 是关系事实源
alias 不是事实源
```

---

## 3. 非目标

本阶段不做：

1. 向量检索。
2. embedding 生成与存储。
3. LLM query rewriting。
4. 复杂人物图谱。
5. 自动合并同名人物。
6. 跨 owner 的人物共享。
7. 持久化全局代词别名，例如把“她”永久绑定到某个人。
8. 复杂中文分词和拼音搜索。
9. 多人群组关系的完整图查询。

可以预留接口，但 MVP 重点是：

```text
同一个 owner 内，常见称呼和关系称谓稳定解析到正确 person。
```

---

## 4. 核心原则

### 4.1 Alias 不是事实源

`person_aliases` 是派生和辅助数据，不是事实源。

事实源仍然是：

```text
persons
memory_streams
memory_versions
relationship memory
```

如果 alias 表丢失，应能从 `persons` 和 relationship streams 重建基础 aliases。

### 4.2 Alias 必须 owner 隔离

同一个 alias 在不同 owner 下可以指向不同 person。

```text
owner A: "小陈" -> Emma Chen
owner B: "小陈" -> Chen Wei
```

任何 alias 查询都必须带 `owner_user_id`。

### 4.3 不确定时不静默选人

如果同一个 alias 在一个 owner 下可能指向多个人，系统不能静默选择第一个。

```text
alias = "小王"
  -> Wang Li
  -> Wang Qiang

查询“小王喜欢什么？”
  -> needs_clarification
```

### 4.4 关系别名有基数差异

有些关系通常是一对一：

```text
女朋友
男朋友
伴侣
老婆
老公
```

有些关系天然是一对多：

```text
朋友
同事
客户
家人
学生
```

MVP 需要区分这两类。

一对一关系可以直接解析到唯一 person。

一对多关系如果只有关系称谓而没有具体名字，应该：

1. search/list 可以返回这一类关系下的所有 persons 的相关记忆。
2. add/update 写入时需要澄清具体 person，除非 extracted_fact 已经提供了 person_name。

### 4.5 代词不是持久 alias

`她`、`他`、`TA`、`they`、`her`、`him` 是上下文指代，不是稳定人物别名。

MVP 不应把它们写进持久 `person_aliases`，除非用户明确说：

```text
以后我说“她”默认指我的女朋友
```

这类全局代词绑定仍然风险高，建议本阶段不实现。

MVP 只允许：

1. 当前 query 中已经出现明确关系或名字时解析。
2. 后续动态记忆注入阶段使用短期会话上下文解析代词。
3. 无上下文时返回 clarification 或不注入相关记忆。

### 4.6 Alias 解析必须进入写入和检索双链路

只在查询链路用 alias 不够。

写入链路也必须用 alias，避免重复创建 person：

```text
已有:
  person: Emma Chen
  alias: Emma
  alias: 小陈

新增:
  小陈喜欢咖啡

结果:
  subject_person_id = Emma Chen.id
  不创建新 person
```

---

## 5. 当前实现边界

当前相关文件：

```text
plugins/memory/personal_assistant/001_init_memory_schema.sql
plugins/memory/personal_assistant/provider.py
plugins/memory/personal_assistant/repositories.py
plugins/memory/personal_assistant/identity_resolver.py
plugins/memory/personal_assistant/query_resolver.py
plugins/memory/personal_assistant/retriever.py
plugins/memory/personal_assistant/search_index.py
plugins/memory/personal_assistant/learning.py
```

当前已有能力：

1. `PersonRepository.find_by_reference()` 支持 `display_name/nickname` exact match。
2. `IdentityResolver._find_person_by_reference()` 支持 relation type fallback。
3. `MemoryQueryResolver` 支持 person_name、relation keyword、primary pronoun、scope。
4. `MemoryStreamRepository.find_persons_by_relation()` 可通过 relationship memory 找 related persons。
5. `MemoryRetriever` 已支持 all persons search/list 和 FTS 融合。
6. `MemorySearchIndexRepository` 可重建 current memory FTS index。

当前缺口：

1. 没有 `person_aliases` 表。
2. 没有 alias normalization。
3. 没有 alias conflict 检测。
4. `display_name/nickname` 和 relation memory 分散在不同逻辑里。
5. QueryResolver 和 IdentityResolver 各自做人物查找，逻辑容易漂移。
6. 新 person 创建后不会系统性补充 aliases。
7. relationship memory 创建后不会系统性补充 relation aliases。
8. FTS person text 不包含完整 alias 集。

---

## 6. 数据模型

### 6.1 新增迁移文件

新增：

```text
plugins/memory/personal_assistant/003_person_aliases.sql
```

如果当前项目中 FTS5 是 `002_memory_search_fts.sql`，则 alias migration 使用 `003`。

### 6.2 新表：`person_aliases`

```sql
CREATE TABLE IF NOT EXISTS person_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    person_id INTEGER NOT NULL,
    alias TEXT NOT NULL,
    alias_norm TEXT NOT NULL,
    alias_type TEXT NOT NULL,
    relation_type TEXT,
    confidence REAL NOT NULL DEFAULT 1.0,
    source_type TEXT,
    source_ref TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (person_id) REFERENCES persons(id) ON DELETE CASCADE,

    CHECK (alias_type IN (
        'display_name',
        'nickname',
        'relation',
        'mention',
        'manual',
        'inferred'
    )),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (is_active IN (0, 1))
);
```

字段含义：

| 字段 | 含义 |
|------|------|
| `owner_user_id` | alias 所属 owner |
| `person_id` | alias 指向的 person |
| `alias` | 用户可见原始称呼 |
| `alias_norm` | 用于匹配的规范化称呼 |
| `alias_type` | alias 来源类型 |
| `relation_type` | 当 alias 是关系称谓时的规范关系类型 |
| `confidence` | 置信度 |
| `source_type` | `system/manual/learning/relationship/import` 等 |
| `source_ref` | 来源引用，例如 stream_id、version_id、turn number |
| `is_active` | 是否参与解析 |

### 6.3 索引

允许同一个 alias 在同一个 owner 下指向多个人，用于冲突检测。

禁止同一个 person 重复插入完全相同 alias。

```sql
CREATE UNIQUE INDEX IF NOT EXISTS ux_person_alias_identity
ON person_aliases (
    owner_user_id,
    person_id,
    alias_norm,
    alias_type,
    COALESCE(relation_type, '')
)
WHERE is_active = 1;

CREATE INDEX IF NOT EXISTS idx_person_alias_lookup
ON person_aliases(owner_user_id, alias_norm, is_active, confidence DESC);

CREATE INDEX IF NOT EXISTS idx_person_alias_person
ON person_aliases(owner_user_id, person_id, is_active);

CREATE INDEX IF NOT EXISTS idx_person_alias_relation
ON person_aliases(owner_user_id, relation_type, is_active);
```

注意：

```text
不要创建 UNIQUE(owner_user_id, alias_norm)
```

因为这会让系统无法表达和检测：

```text
"小王" -> Wang Li
"小王" -> Wang Qiang
```

### 6.4 更新时间触发器

```sql
CREATE TRIGGER IF NOT EXISTS trg_person_aliases_updated_at
AFTER UPDATE ON person_aliases
FOR EACH ROW
BEGIN
    UPDATE person_aliases
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;
```

### 6.5 migration 记录

```sql
INSERT OR IGNORE INTO schema_migrations (version, description)
VALUES (3, '003_person_aliases');
```

如果现有迁移系统不是严格按 version 执行，也必须保证：

1. brand-new database 会创建 alias 表。
2. existing database 会补建 alias 表和索引。
3. migration 可重复运行。
4. migration 不删除现有 persons/memory 数据。

---

## 7. Alias 规范化

新增一个统一函数：

```python
def normalize_alias(alias: str) -> str:
    ...
```

### 7.1 通用规则

1. 去掉首尾空白。
2. 折叠连续空白为一个空格。
3. 统一全角空格为半角空格。
4. 统一智能引号：

```text
’ -> '
‘ -> '
“ -> "
” -> "
```

5. 去掉常见句尾标点：

```text
，。！？,.!?
```

### 7.2 英文规则

1. lowercase。
2. 去掉 possessive：

```text
Emma's -> emma
Emma’s -> emma
James' -> james
```

3. 折叠中间多空格：

```text
Emma   Chen -> emma chen
```

4. 保留字母、数字、空格、连字符和 apostrophe。

### 7.3 中文规则

1. 不 lowercase 影响中文。
2. 保留中文原字形。
3. 去掉语气和结构尾缀只用于 query extraction，不直接改 alias_norm。

示例：

| 输入 | alias_norm |
|------|------------|
| ` Emma's ` | `emma` |
| `Emma’s` | `emma` |
| `Emma Chen` | `emma chen` |
| `小陈。` | `小陈` |
| `女朋友` | `女朋友` |
| `对象` | `对象` |

---

## 8. Relation Alias 规范

### 8.1 关系类型映射

现有 `RELATION_TYPE_MAP` 应继续作为基础映射，但需要扩展表达。

建议新增：

```python
RELATION_ALIAS_MAP = {
    "女朋友": "romantic_partner",
    "男朋友": "romantic_partner",
    "伴侣": "romantic_partner",
    "对象": "romantic_partner",
    "老婆": "romantic_partner",
    "老公": "romantic_partner",
    "先生": "romantic_partner",
    "太太": "romantic_partner",
    "partner": "romantic_partner",
    "girlfriend": "romantic_partner",
    "boyfriend": "romantic_partner",
    "wife": "romantic_partner",
    "husband": "romantic_partner",

    "朋友": "friend",
    "好友": "friend",
    "闺蜜": "friend",
    "friend": "friend",

    "同事": "colleague",
    "同僚": "colleague",
    "队友": "colleague",
    "colleague": "colleague",
    "coworker": "colleague",
    "co-worker": "colleague",

    "老板": "colleague",
    "上司": "colleague",
    "manager": "colleague",
    "boss": "colleague",

    "客户": "client",
    "client": "client",

    "妈妈": "family",
    "爸爸": "family",
    "母亲": "family",
    "父亲": "family",
    "家人": "family",
    "family": "family",

    "导师": "mentor",
    "老师": "mentor",
    "mentor": "mentor",

    "学生": "mentee",
    "徒弟": "mentee",
    "student": "mentee",
}
```

如果继续复用 `RELATION_TYPE_MAP`，也可以先扩展该常量，但建议在 alias 模块中集中管理 relation alias。

### 8.2 关系基数

新增：

```python
RELATION_CARDINALITY = {
    "romantic_partner": "singleton",
    "mentor": "many",
    "mentee": "many",
    "family": "many",
    "friend": "many",
    "colleague": "many",
    "client": "many",
    "acquaintance": "many",
}
```

使用规则：

| cardinality | 写入 | 检索 |
|-------------|------|------|
| `singleton` | 如果已有唯一 person，可以直接复用 | 直接解析到 person |
| `many` | 需要 person_name 或 clarification | 可以返回该 relation 下多个人的记忆 |

### 8.3 relation alias 与 relationship memory 的关系

relationship memory 是事实源：

```text
Owner -> Emma Chen / relationship / colleague
```

relation alias 是索引入口：

```text
alias: 同事 -> Emma Chen / relation_type=colleague
alias: colleague -> Emma Chen / relation_type=colleague
```

当 relationship memory 创建、修正或删除时，应同步 alias：

1. 创建 relationship memory 时，创建对应 relation aliases。
2. 删除 relationship memory 时，不立即删除 alias，但可以降低 confidence 或标记 inactive。
3. 关系变化时，新增新关系 alias，旧关系 alias 标记 inactive 或降置信度。

MVP 可以只实现创建时同步，不做复杂关系变更追踪。

---

## 9. 新增模块

### 9.1 `alias_resolver.py`

新增文件：

```text
plugins/memory/personal_assistant/alias_resolver.py
```

职责：

1. alias normalization。
2. alias CRUD repository。
3. alias lookup。
4. conflict detection。
5. relation alias resolution。
6. default alias bootstrap。
7. 为 IdentityResolver 和 QueryResolver 提供统一入口。

建议结构：

```python
from dataclasses import dataclass
from typing import Literal

AliasResolutionStatus = Literal[
    "resolved",
    "not_found",
    "ambiguous",
    "group",
]

@dataclass(frozen=True)
class AliasCandidate:
    person_id: int
    display_name: str
    alias_id: int | None
    alias: str
    alias_norm: str
    alias_type: str
    relation_type: str | None
    confidence: float
    reason: str

@dataclass(frozen=True)
class AliasResolution:
    status: AliasResolutionStatus
    person_id: int | None
    person_ids: tuple[int, ...]
    alias: str | None
    alias_norm: str | None
    relation_type: str | None
    candidates: tuple[AliasCandidate, ...]
    needs_clarification: bool
    clarification_prompt: str | None
    reason: str
```

### 9.2 `PersonAliasRepository`

建议放在 `repositories.py` 或 `alias_resolver.py`。

如果放在 `repositories.py`，便于统一 repository pattern。

建议接口：

```python
class PersonAliasRepository:
    def __init__(self, conn: Any) -> None:
        ...

    def create(
        self,
        owner_user_id: int,
        person_id: int,
        alias: str,
        alias_type: str,
        *,
        relation_type: str | None = None,
        confidence: float = 1.0,
        source_type: str | None = None,
        source_ref: str | None = None,
    ) -> dict:
        ...

    def get_or_create(... ) -> dict:
        ...

    def find_by_alias(
        self,
        owner_user_id: int,
        alias: str,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        ...

    def list_by_person(
        self,
        owner_user_id: int,
        person_id: int,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        ...

    def list_by_relation_type(
        self,
        owner_user_id: int,
        relation_type: str,
        *,
        active_only: bool = True,
    ) -> list[dict]:
        ...

    def deactivate(self, alias_id: int) -> None:
        ...
```

### 9.3 `PersonAliasResolver`

```python
class PersonAliasResolver:
    def __init__(self, conn: Any) -> None:
        ...

    def resolve_reference(
        self,
        owner_user_id: int,
        reference: str,
        *,
        allow_group: bool = False,
    ) -> AliasResolution:
        ...

    def ensure_default_aliases_for_person(
        self,
        owner_user_id: int,
        person_id: int,
        *,
        display_name: str,
        nickname: str | None = None,
        relation_type: str | None = None,
        relation_alias: str | None = None,
        source_type: str = "system",
        source_ref: str | None = None,
    ) -> list[dict]:
        ...

    def ensure_relation_aliases(
        self,
        owner_user_id: int,
        person_id: int,
        relation_type: str,
        *,
        relation_alias: str | None = None,
        source_type: str = "relationship",
        source_ref: str | None = None,
    ) -> list[dict]:
        ...
```

---

## 10. 解析优先级

### 10.1 单个 reference 的解析顺序

`resolve_reference(owner_user_id, reference)` 应按下面顺序：

```text
1. normalize reference
2. primary person exact aliases
3. active person_aliases exact alias_norm
4. persons.display_name exact
5. persons.nickname exact
6. relation alias map
7. relationship memory relation_type fallback
8. not_found
```

说明：

1. `person_aliases` 应成为主入口。
2. `persons.display_name/nickname` 是兼容 fallback。
3. relation memory fallback 是为了兼容旧数据库还没有 alias 的情况。

### 10.2 多候选冲突

如果 alias lookup 返回多个不同 `person_id`：

```text
same alias_norm -> multiple person_id
```

处理：

1. 如果 `allow_group=True` 且这些 candidates 共享同一个 many relation_type，返回 `status="group"`。
2. 否则返回 `status="ambiguous"`。
3. 不允许静默选第一个。

clarification 示例：

```text
"小王" 可能指多个人：
1. 王立，同事
2. 王强，朋友
你想记录/查询哪一位？
```

### 10.3 relation singleton

如果 reference 是 singleton relation：

```text
对象
女朋友
老婆
partner
```

解析流程：

```text
relation_alias -> relation_type=romantic_partner
  -> aliases / relationship memory 找 related persons
  -> 0 个: not_found
  -> 1 个: resolved
  -> 多个: ambiguous
```

### 10.4 relation many

如果 reference 是 many relation：

```text
朋友
同事
客户
```

检索场景：

```text
同事最近在做什么
```

可以返回 `status="group"`：

```python
person_ids=(2, 3, 5)
relation_type="colleague"
```

写入场景：

```text
我同事喜欢咖啡
```

如果没有具体 person_name，应返回 clarification：

```text
你说的“同事”是哪一位？请告诉我名字或称呼。
```

---

## 11. 写入链路集成

### 11.1 IdentityResolver 使用 AliasResolver

当前：

```text
IdentityResolver
  -> PersonRepository.find_by_reference
  -> MemoryStreamRepository.find_persons_by_relation
```

目标：

```text
IdentityResolver
  -> PersonAliasResolver.resolve_reference
  -> resolved / ambiguous / group / not_found
```

写入链路规则：

| 场景 | 结果 |
|------|------|
| primary pronoun | primary person |
| alias 唯一匹配 | 复用该 person |
| singleton relation 唯一匹配 | 复用该 person |
| many relation 无具体 person | clarification |
| alias 多候选 | clarification |
| new person + relation | 创建 person + relationship memory + aliases |
| new person 无 relation | clarification |

### 11.2 新 person 创建后补 aliases

在 `_save_fact_via_repositories()` 创建新 person 后，必须调用：

```python
alias_resolver.ensure_default_aliases_for_person(...)
```

至少创建：

1. `display_name` alias。
2. `nickname` alias，如果有。
3. `relation` alias，如果有 relation。
4. relation_type 对应的常见关系别名，如果是 singleton relation。

示例：

```text
person.display_name = "Girlfriend"
relation = "女朋友"
relation_type = "romantic_partner"
```

创建 aliases：

```text
Girlfriend / display_name
女朋友 / relation / romantic_partner
对象 / relation / romantic_partner
伴侣 / relation / romantic_partner
partner / relation / romantic_partner
```

注意：

```text
老婆 / 老公
```

是否自动创建取决于用户原始 relation。

MVP 建议：

1. 对 `romantic_partner` 自动创建中性 alias：`对象`、`伴侣`、`partner`。
2. 只为用户明确使用过的性别/婚姻称谓创建对应 alias，例如用户说“老婆”才创建“老婆”。

### 11.3 relationship memory 创建后补 relation aliases

`_ensure_relationship_memory()` 成功创建或确认 relationship stream 后：

```python
alias_resolver.ensure_relation_aliases(
    owner_user_id=owner_user_id,
    person_id=related_person_id,
    relation_type=relation_type,
    relation_alias=original_relation_text,
    source_type="relationship",
    source_ref=str(stream_id),
)
```

### 11.4 sync_turn 自动抽取

本阶段不要求重写 `learning.py` 的人名抽取，但 alias 系统要给下一阶段留接口。

如果 `learning.py` 未来抽出：

```json
{
  "person_name": "小陈",
  "relation": "同事",
  "category": "project",
  "content": {"zh": "在做后端"}
}
```

IdentityResolver 应能用 alias 找到已知 person，或在新 person 场景创建 alias。

---

## 12. 检索链路集成

### 12.1 QueryResolver 使用 AliasResolver

当前 `_find_person()` 内部做：

```text
PersonRepository.find_by_reference
relation type fallback
```

目标改为：

```text
PersonAliasResolver.resolve_reference(...)
```

解析结果：

| AliasResolution | MemoryQueryResolution |
|-----------------|-----------------------|
| `resolved` | `subject_person_id` 或 `related_person_id` |
| `group` | `subject_person_ids` 或 `relation_type` group filter |
| `ambiguous` | `needs_clarification=True` |
| `not_found` | 保留 text query，必要时 all scope |

### 12.2 扩展 MemoryQueryResolution

建议新增字段：

```python
subject_person_ids: tuple[int, ...] = ()
needs_clarification: bool = False
clarification_prompt: str | None = None
alias_reference: str | None = None
alias_resolution_status: str | None = None
```

兼容规则：

1. 现有 `subject_person_id` 保持。
2. 单人解析时同时设置 `subject_person_id`。
3. group 解析时设置 `subject_person_ids`，`subject_person_id=None`。
4. 如果暂不支持 group retrieval，group 应返回 clarification 或降级 all scope，但必须可解释。

### 12.3 Retriever 支持多 person 过滤

如果实现 group relation retrieval，`MemoryRetriever.search_current()` 需要支持：

```python
subject_person_ids: tuple[int, ...]
related_person_ids: tuple[int, ...]
```

仓储层可以先用当前 all-person current rows，然后 Python 过滤，也可以新增 SQL。

MVP 推荐：

1. `subject_person_ids` 长度小于等于 20 时，用 SQL `IN` 查询。
2. 否则先按 owner/category 拉取，再 Python 过滤。

### 12.4 list action

当前 `list person_name="..."` 使用 `PersonRepository.find_by_reference()`。

目标：

```text
list person_name="小陈"
  -> AliasResolver
  -> subject_person_id = Emma Chen.id
```

如果 alias ambiguous：

```json
{
  "success": false,
  "needs_clarification": true,
  "clarification_prompt": "...",
  "candidates": [...]
}
```

### 12.5 search action

搜索例子：

```text
对象喜欢什么
```

流程：

```text
QueryResolver
  -> alias "对象"
  -> romantic_partner singleton
  -> Girlfriend.id

Retriever
  -> subject_person_id = Girlfriend.id
  -> category inferred = interest
  -> structured + FTS
```

### 12.6 prefetch

`prefetch(query)` 必须同样经过 AliasResolver。

如果 alias ambiguous：

1. 不注入错误人物记忆。
2. 可以返回空 prefetch。
3. 日志 debug ambiguity。

不要在 system prompt 中注入多候选的猜测结果。

---

## 13. FTS5 集成

### 13.1 person_text 应包含 aliases

当前 FTS index 的 `person_text` 包含：

```text
subject_display_name
subject_nickname
related_display_name
related_nickname
```

目标加入 active aliases：

```text
subject aliases
related aliases
relation aliases
```

例如：

```text
subject_display_name = "Emma Chen"
aliases = ["Emma", "小陈", "同事", "colleague"]
person_text = "Emma Chen Emma 小陈 同事 colleague"
```

这样即使 QueryResolver 未能先解析 alias，FTS 仍可作为文本召回补充。

### 13.2 alias 变更后的索引同步

当 alias 新增或停用时，该 person 相关的 current streams 的 FTS index 可能需要刷新。

MVP 可提供：

```python
MemorySearchIndexRepository.upsert_streams_for_person(owner_user_id, person_id) -> int
```

或在 Provider alias 写入后：

1. 查该 person 作为 subject 的 current streams。
2. 查该 person 作为 related 的 current streams。
3. 对每个 stream 调用 `upsert_current_stream(stream_id)`。

如果暂不实现自动刷新，应提供 `rebuild_all(owner_user_id)` 作为修复入口。

---

## 14. Provider API 变化

### 14.1 MVP 不强制新增用户可见 action

本阶段可以只做内部 alias 自动维护，不新增 tool action。

必须覆盖：

1. add 时新 person 创建 aliases。
2. add/search/list/prefetch 用 aliases 解析 person。
3. relationship memory 创建 relation aliases。

### 14.2 推荐新增可选字段

为了支持显式别名，可在现有 `add` action 中增加可选字段：

```json
{
  "person_aliases": ["Emma", "小陈"],
  "relation_aliases": ["同事", "coworker"]
}
```

使用场景：

```json
{
  "action": "add",
  "content_zh": "小陈在做后端",
  "category": "project",
  "person_name": "Emma Chen",
  "relation": "同事",
  "person_aliases": ["Emma", "小陈"]
}
```

### 14.3 可选新增 alias action

如果要支持手动维护 alias，可新增 action：

```json
{
  "action": "alias",
  "person_name": "Emma Chen",
  "alias": "小陈",
  "alias_type": "nickname"
}
```

MVP 可以不做该 action。

如果实现，必须具备：

1. owner 隔离。
2. alias conflict 检测。
3. 不能把 alias 加到不存在的 person 上。
4. 添加成功后刷新 FTS index。

---

## 15. 冲突处理

### 15.1 写入冲突

输入：

```text
小王喜欢咖啡
```

alias:

```text
小王 -> Wang Li
小王 -> Wang Qiang
```

返回：

```json
{
  "success": false,
  "needs_clarification": true,
  "clarification_prompt": "\"小王\" 可能指多个人。你想记录哪一位？",
  "candidates": [
    {"person_id": 2, "display_name": "Wang Li"},
    {"person_id": 3, "display_name": "Wang Qiang"}
  ]
}
```

### 15.2 检索冲突

搜索：

```text
小王喜欢什么
```

返回：

```json
{
  "facts": [],
  "count": 0,
  "query": "小王喜欢什么",
  "needs_clarification": true,
  "clarification_prompt": "\"小王\" 可能指多个人。你想查询哪一位？",
  "candidates": [...]
}
```

不要返回混合多人的记忆，除非 query 明确是 group 语义：

```text
所有叫小王的人分别喜欢什么？
```

该 group 语义不属于 MVP。

### 15.3 relation many 冲突

搜索：

```text
同事喜欢什么
```

如果 owner 下有多个 colleague：

MVP 可选两种策略，推荐策略 A。

策略 A：

```text
返回所有 colleague 的相关记忆，并标明主体。
```

策略 B：

```text
返回 clarification。
```

本项目已有 all-person stream-aware retrieval，所以推荐策略 A。

写入：

```text
我同事喜欢咖啡
```

必须 clarification，因为这是在给某个具体 person 写事实。

---

## 16. TDD 实施计划

### Phase 1：Schema 与 Repository

新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_alias_repository.py
```

测试：

| 测试 | 期望 |
|------|------|
| `test_create_person_alias` | 能创建 alias |
| `test_alias_norm_is_stored` | alias_norm 按规则生成 |
| `test_get_or_create_alias_is_idempotent` | 重复创建同 person same alias 不重复 |
| `test_same_alias_can_point_to_multiple_persons` | 支持冲突数据 |
| `test_find_by_alias_is_owner_scoped` | 不跨 owner |
| `test_list_aliases_by_person` | 可列出 person aliases |
| `test_deactivate_alias` | inactive alias 不参与默认查询 |
| `test_relation_alias_lookup` | 可按 relation_type 查 alias |

实现：

1. 新增 `003_person_aliases.sql`。
2. Provider 初始化迁移中运行该 migration。
3. 新增 `PersonAliasRepository`。
4. 新增 `normalize_alias()`。

### Phase 2：AliasResolver

新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_alias_resolver.py
```

测试：

| 测试 | 期望 |
|------|------|
| `test_resolve_display_name_alias` | `Emma Chen` -> Emma person |
| `test_resolve_nickname_alias` | `小陈` -> Emma person |
| `test_resolve_ascii_case_insensitive` | `emma` -> Emma person |
| `test_resolve_ascii_possessive` | `Emma's` / `Emma’s` -> Emma person |
| `test_resolve_relation_singleton_alias` | `对象` -> romantic partner |
| `test_resolve_relation_many_as_group` | `同事` -> group candidates when allow_group |
| `test_ambiguous_alias_requires_clarification` | `小王` 多候选不静默选 |
| `test_unknown_alias_not_found` | 未知 alias 返回 not_found |

实现：

1. 新增 `alias_resolver.py`。
2. 实现 `AliasResolution` 数据结构。
3. 实现 relation alias map 和 cardinality。
4. 实现 conflict prompt。

### Phase 3：写入链路集成

测试文件：

```text
tests/plugins/memory/test_personal_assistant_identity_resolution.py
tests/plugins/memory/test_personal_assistant_provider.py
```

新增测试：

| 测试 | 期望 |
|------|------|
| `test_new_person_creates_display_and_relation_aliases` | 新人创建后 alias 表有 display/relation aliases |
| `test_known_alias_reuses_existing_person_on_add` | `小陈喜欢咖啡` 复用 Emma |
| `test_relation_alias_reuses_singleton_person_on_add` | `对象喜欢日料` 写到 Girlfriend |
| `test_many_relation_write_requires_clarification` | `同事喜欢咖啡` 无具体 person 时 clarification |
| `test_ambiguous_alias_add_requires_clarification` | 冲突 alias 写入不选人 |
| `test_relationship_memory_creates_relation_aliases` | relationship stream 创建后同步 alias |

实现：

1. IdentityResolver 使用 AliasResolver。
2. 新 person 创建后补 aliases。
3. relationship memory 创建后补 relation aliases。
4. clarification JSON 包含 candidates。

### Phase 4：检索链路集成

测试文件：

```text
tests/plugins/memory/test_personal_assistant_query_resolver.py
tests/plugins/memory/test_personal_assistant_retriever.py
tests/plugins/memory/test_personal_assistant_provider.py
```

新增测试：

| 测试 | 期望 |
|------|------|
| `test_search_by_person_alias` | `小陈喜欢什么` 查 Emma |
| `test_search_by_relation_alias` | `对象喜欢什么` 查 Girlfriend |
| `test_search_by_possessive_alias` | `Emma's career` 查 Emma |
| `test_list_by_alias_person_name` | `list person_name=小陈` 返回 Emma memories |
| `test_prefetch_labels_alias_resolved_person` | prefetch 标明真实 subject |
| `test_ambiguous_alias_search_returns_clarification` | 冲突 alias search 不返回错人 |
| `test_relation_many_search_returns_group_results` | `同事在做什么` 返回 colleagues 的 stream-aware results |

实现：

1. QueryResolver 使用 AliasResolver。
2. Provider `_action_list()` 使用 AliasResolver。
3. MemoryQueryResolution 支持 ambiguity 和 group。
4. Retriever 支持 `subject_person_ids` 或 relation group fallback。

### Phase 5：FTS alias text

测试文件：

```text
tests/plugins/memory/test_personal_assistant_search_index.py
```

新增测试：

| 测试 | 期望 |
|------|------|
| `test_fts_person_text_includes_aliases` | person_text 包含 active aliases |
| `test_fts_search_can_recall_by_alias` | FTS query `小陈` 可召回 Emma stream |
| `test_alias_update_refreshes_related_streams` | 新 alias 后相关 stream FTS 更新 |
| `test_inactive_alias_not_indexed` | inactive alias 不进入 FTS |

实现：

1. SearchIndex 构建 document 时查询 active aliases。
2. alias 新增后刷新相关 streams。
3. rebuild_all 可恢复 alias text。

### Phase 6：兼容与回归

回归测试：

| 测试 | 期望 |
|------|------|
| `test_existing_display_name_lookup_still_works_without_alias_table_rows` | 旧库 fallback 不坏 |
| `test_primary_person_still_resolves_cross_session` | primary 不受 alias 影响 |
| `test_relationship_search_still_works` | 关系检索不退化 |
| `test_fts_search_still_ranks_specific_cjk_match` | FTS5 回归不破坏 |
| `test_no_duplicate_person_created_for_alias` | alias 写入不重复建人 |

---

## 17. 验收场景

### 17.1 Girlfriend aliases

准备：

```text
add:
  content_zh = "女朋友喜欢日料"
  person_name = "Girlfriend"
  relation = "女朋友"
```

期望 aliases：

```text
Girlfriend -> person #2
女朋友 -> person #2
对象 -> person #2
伴侣 -> person #2
partner -> person #2
```

查询：

```text
女朋友喜欢什么
对象喜欢什么
伴侣喜欢什么
```

都返回：

```text
[Girlfriend / interest] 女朋友喜欢日料
```

### 17.2 Emma aliases

准备：

```text
person.display_name = "Emma Chen"
aliases = ["Emma", "小陈"]
relation = "同事"
```

查询：

```text
Emma 在做什么
Emma's career 怎么变的
小陈喜欢什么
```

都解析到 Emma Chen。

### 17.3 alias conflict

准备：

```text
person #2 = Wang Li
alias = 小王

person #3 = Wang Qiang
alias = 小王
```

查询：

```text
小王喜欢什么
```

返回 clarification，不返回任意一个人的记忆。

### 17.4 many relation group

准备：

```text
Emma relation_type=colleague
Bob relation_type=colleague
```

查询：

```text
同事在做什么
```

推荐返回：

```text
- [Emma / project] ...
- [Bob / project] ...
```

写入：

```text
我同事喜欢咖啡
```

返回 clarification：

```text
你说的是哪位同事？
```

### 17.5 pronoun safety

准备：

```text
Girlfriend exists
Emma exists
```

查询：

```text
她喜欢什么
```

如果没有本轮或近期上下文明确指向某个人，MVP 不应静默选择 Girlfriend。

返回：

```text
needs_clarification
```

或 prefetch 返回空。

---

## 18. 实现顺序建议

推荐提交粒度：

```text
1. feat(memory): add person_aliases schema and repository
2. feat(memory): add PersonAliasResolver
3. feat(memory): wire aliases into identity write path
4. feat(memory): wire aliases into query/list/prefetch retrieval
5. feat(memory): index aliases in FTS person_text
6. fix(memory): regression fixes from review
```

每个阶段都应先写测试再实现。

---

## 19. 成功标准

本阶段完成后，应满足：

1. 同一个 owner 下，`display_name/nickname/relation aliases` 都能解析到稳定 person。
2. 新 person 创建时自动生成基础 aliases。
3. relationship memory 创建时自动生成 relation aliases。
4. 写入时 alias 能复用已有 person，不重复创建。
5. 查询时 alias 能作为结构化 person filter，而不是只靠 FTS。
6. alias 冲突时返回 clarification，不静默选人。
7. many relation 查询可以返回 group results，写入时需要具体 person。
8. FTS person_text 包含 active aliases。
9. 旧的 display_name/nickname/relation memory fallback 仍可用。
10. 全部 memory 测试通过。

---

## 20. 后续阶段衔接

Alias 阶段完成后，再进入：

```text
learning 自动抽取 person_name/relation
  -> 利用 alias resolver 识别自然语言里的已知人物

动态记忆注入
  -> prefetch 根据当前用户消息解析 alias 并注入 top memories

语义/向量检索
  -> 在结构化 person/category/relation 约束下补语义召回
```

不要在 alias 系统稳定前直接引入向量检索。

原因：

```text
向量能解决“语义相近”
但不能解决“她是谁”
也不能解决“这条记忆属于谁”
更不能替代 owner/person/relation 的结构化约束
```

本阶段的抽象目标是：

```text
先把自然语言称呼稳定落到 person_id，
再让 FTS 和未来向量检索在正确的人物边界内工作。
```
