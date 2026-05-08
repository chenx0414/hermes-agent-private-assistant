# 自动记忆增强 Spec

## 1. 背景

当前 `personal_assistant` 记忆系统已经完成了几层关键基础能力：

```text
跨会话身份解析
  -> 同一个 owner 跨 session 复用同一个 app_users 和 primary person

结构化记忆流检索
  -> 按 owner / person / relation / category / stream / version 检索

FTS5 全文检索
  -> 在不引入向量的情况下补齐文本召回

人物别名与关系别名解析
  -> 自然语言称呼稳定映射到 owner 下的 person_id
```

核心数据模型已经稳定为：

```text
app_users
  -> persons
      -> memory_streams
          -> memory_versions
```

其中：

1. `app_users` 表示记忆 owner。
2. `persons` 表示 owner 视角下的记忆主体。
3. `memory_streams` 表示长期稳定的记忆主题。
4. `memory_versions` 表示一条记忆流随时间演化的版本。
5. `person_aliases` 表示自然语言称呼到 `person_id` 的入口。

现在工具写入路径已经支持：

```json
{
  "action": "add",
  "content_zh": "Emma 在做后端",
  "category": "project",
  "person_name": "Emma",
  "relation": "同事"
}
```

这类显式工具调用可以正确进入：

```text
owner
  -> Emma / colleague
      -> project stream
```

但是自动记忆路径 `sync_turn()` 仍然依赖 `learning.extract_facts_from_text()` 的抽取结果。当前 learning 层主要抽取：

```text
content
category
tags
trust_score
source_turn
```

它还不能稳定抽取：

```text
person_name
relation
identity confidence
relationship edge intent
unsafe pronoun / ambiguous reference
```

因此自然聊天里出现的多人物记忆仍然容易被跳过，或在某些弱抽取场景中缺少足够身份信息。

本阶段目标是增强 **自动记忆 learning 层**，让它成为 `IdentityResolver` / `AliasResolver` 的上游感知层。

---

## 2. 一句话目标

让 `sync_turn()` 能从自然语言用户消息中自动抽取多人物记忆候选：

```text
我女朋友喜欢日料
我同事 Emma 在做后端
我朋友小王最近换工作了
客户 Acme 在评估我们的记忆系统
我和女朋友关系稳定
```

并生成能被现有写入链路消费的结构化事实：

```json
{
  "category": "interest",
  "content": {"zh": "女朋友喜欢日料", "en": "女朋友喜欢日料"},
  "person_name": "女朋友",
  "relation": "女朋友",
  "tags": ["extracted", "identity:auto", "relation:romantic_partner"],
  "trust_score": 0.82,
  "source_turn": 12
}
```

然后继续交给已有路径：

```text
extract_facts_from_text()
  -> Provider.sync_turn()
  -> _save_fact_via_repositories()
  -> IdentityResolver
  -> AliasResolver
  -> repositories / memory_streams / memory_versions
  -> FTS upsert
```

核心原则：

```text
learning 只负责抽取候选
resolver 负责判断这是谁
provider 负责写入或跳过
```

---

## 3. 非目标

本阶段不做：

1. 向量检索。
2. embedding 生成和存储。
3. LLM fact extraction。
4. 跨 turn 的复杂代词消解。
5. 持久化“她/他/TA/her/him”作为 person alias。
6. 自动合并同名人物。
7. 自动修复错误关系。
8. 新增复杂 graph schema。
9. 在 `sync_turn()` 中主动向用户发起澄清对话。
10. 把低置信度事实写到 owner 作为兜底。

可以预留接口，但 MVP 只做高精度规则抽取。

---

## 4. 核心原则

### 4.1 自动记忆宁可少写，不能错写

自动记忆不同于显式 tool 调用。用户没有明确说“请记住”，所以错写成本更高。

禁止下面的兜底：

```text
像是其他人的事实，但身份解析失败
  -> 写入 Owner
```

必须改成：

```text
像是其他人的事实，但身份解析失败
  -> needs_clarification
  -> sync_turn skip
  -> debug log
```

### 4.2 learning 不直接创建 person

`learning.py` 或新增的 learning helper 不应该操作：

```text
persons
person_aliases
memory_streams
memory_versions
```

它只能返回事实候选。

创建 person、复用 alias、关系记忆创建，都必须继续由：

```text
IdentityResolver
PersonAliasResolver
PersonalAssistantProvider._save_fact_via_repositories()
```

负责。

### 4.3 现有写入链路是事实归属的唯一入口

`sync_turn()` 现在已经把 `fact_data` 作为 `extracted_fact` 传入 `_save_fact_via_repositories()`。

本阶段应复用这条路径，不新增平行写入实现：

```python
result = self._save_fact_via_repositories(
    content=fact_data["content"],
    category_code=fact_data["category"],
    tags=fact_data["tags"],
    trust_score=fact_data["trust_score"],
    source_turn=fact_data["source_turn"],
    user_id=user_id,
    input_text=user_content,
    extracted_fact=fact_data,
)
```

### 4.4 relationship memory 仍是关系事实源

`person_aliases` 是入口，不是事实源。

自动抽取到：

```text
我同事 Emma ...
```

应该给写入链路提供：

```json
{
  "person_name": "Emma",
  "relation": "同事"
}
```

最终由 provider 创建：

```text
Emma person
Owner -> Emma relationship stream
Emma aliases
Emma memory stream
```

### 4.5 规则抽取必须可解释

每条自动事实需要带上可调试标签：

```text
identity:auto
identity:primary
identity:other_person
identity:relationship_edge
rule:zh_relation_subject
rule:en_my_relation_name
relation:colleague
```

这样后续 review 和测试可以解释“为什么这条事实被认为属于 Emma”。

---

## 5. 当前实现边界

当前相关文件：

```text
plugins/memory/personal_assistant/learning.py
plugins/memory/personal_assistant/provider.py
plugins/memory/personal_assistant/identity_resolver.py
plugins/memory/personal_assistant/alias_resolver.py
plugins/memory/personal_assistant/category_mapper.py
tests/plugins/memory/test_personal_assistant_learning.py
tests/plugins/memory/test_personal_assistant_identity_resolution.py
tests/plugins/memory/test_personal_assistant_provider.py
```

当前事实抽取函数：

```python
extract_facts_from_text(
    text: str,
    turn_number: int = 0,
    locale: str = "en",
) -> list[dict]
```

当前返回字段：

```text
content
category
tags
trust_score
source_turn
```

本阶段新增字段：

```text
person_name
relation
identity_subject
identity_confidence
evidence_text
extraction_rule
```

其中只有 `person_name` 和 `relation` 是写入链路必须消费的字段；其他字段用于测试、调试和未来增强。

---

## 6. 新增数据契约

### 6.1 `ExtractedFact` dict 结构

继续保持 dict，避免一次性重构太大。

建议每条 fact 至少满足：

```python
{
    "content": dict[str, str],
    "category": str,
    "tags": list[str],
    "trust_score": float,
    "source_turn": int,
}
```

新增可选字段：

```python
{
    "person_name": str | None,
    "relation": str | None,
    "identity_subject": "primary" | "other_person" | "relationship_edge" | "unknown",
    "identity_confidence": float,
    "evidence_text": str,
    "extraction_rule": str,
}
```

字段语义：

| 字段 | 说明 |
| --- | --- |
| `person_name` | 自然语言中被提到的记忆主体或关系对象，例如 `Emma`、`小王`、`女朋友` |
| `relation` | 该 person 与 owner 的关系表达，例如 `同事`、`朋友`、`client` |
| `identity_subject` | learning 对主体的粗判断 |
| `identity_confidence` | 只表达抽取置信度，不代表最终身份解析成功 |
| `evidence_text` | 触发抽取的原始片段 |
| `extraction_rule` | 命中的规则名，便于测试和 debug |

### 6.2 向后兼容要求

现有测试和调用方如果只读取：

```text
content
category
tags
trust_score
source_turn
```

必须继续工作。

新增字段不能改变旧字段含义。

---

## 7. 新增模块建议

为了避免 `learning.py` 继续变成巨型规则文件，建议新增一个轻量 helper：

```text
plugins/memory/personal_assistant/learning_identity.py
```

职责：

1. 管理 relation phrase map。
2. 抽取 `person_name` / `relation`。
3. 判断 primary / other-person / relationship-edge。
4. 返回候选 identity hints。

建议数据结构：

```python
from dataclasses import dataclass
from typing import Literal

IdentitySubject = Literal[
    "primary",
    "other_person",
    "relationship_edge",
    "unknown",
]

@dataclass(frozen=True)
class IdentityHint:
    subject: IdentitySubject
    person_name: str | None
    relation: str | None
    confidence: float
    evidence_text: str
    rule_name: str
```

`learning.py` 使用方式：

```python
from .learning_identity import extract_identity_hints, attach_identity_hint
```

MVP 可以不暴露复杂 public API，但测试应该覆盖 helper。

---

## 8. 关系表达映射

本阶段 relation 表达必须与 `IdentityResolver.RELATION_TYPE_MAP` 和 `AliasResolver.RELATION_ALIAS_MAP` 保持一致。

建议不要在 learning 层维护第三份永久分叉表。

实现方式：

1. 优先复用 `identity_resolver.RELATION_TYPE_MAP`。
2. 如需 learning 专用正则，可只维护 “pattern -> relation expression”，最终 relation 仍传自然语言表达。
3. `relation` 字段传用户原始表达，例如 `同事`、`女朋友`、`client`，不要提前改成 canonical `relation_type`。

原因：

```text
IdentityResolver 负责 relation expression -> relation_type
AliasResolver 负责 relation alias -> person/group
learning 只负责发现表达
```

---

## 9. 抽取规则设计

### 9.1 Primary person 规则

这些输入应该继续写入 primary person：

```text
我喜欢摄影
我正在做 Hermes Agent
I like photography
I am building Hermes Agent
My goal is to improve memory retrieval
```

返回示例：

```json
{
  "category": "interest",
  "content": {"zh": "喜欢摄影", "en": "喜欢摄影"},
  "person_name": "我",
  "relation": null,
  "identity_subject": "primary",
  "identity_confidence": 0.95,
  "tags": ["extracted", "explicit", "identity:primary"]
}
```

注意：

1. `person_name="我"` 是允许的，`IdentityResolver` 会解析为 primary。
2. 不要把 `relation="me"` 当作其他人关系。
3. 中文 `我的客户`、`我的女朋友` 不是 primary 事实，要由其他规则优先处理。

### 9.2 中文关系 + 事实规则

覆盖：

```text
我女朋友喜欢日料
我的女朋友喜欢日料
女朋友喜欢日料
我同事 Emma 在做后端
我的同事 Emma 在做后端
我朋友小王最近换工作了
客户 Acme 在评估我们的记忆系统
我的客户 Acme 在评估我们的记忆系统
```

建议规则：

```text
(我|我的)?{relation}{person_name?}{predicate}
{relation}{person_name?}{predicate}
```

抽取逻辑：

1. 先识别 relation phrase。
2. relation 后面如果有英文名、中文 2-4 字称呼、公司名样式，提取为 `person_name`。
3. 如果没有明确 person name，但 relation 是 singleton，例如 `女朋友`，则 `person_name=relation`。
4. 如果没有明确 person name，且 relation 是 many，例如 `同事`、`朋友`、`客户`，不要自动写入某个人。

示例：

```text
我女朋友喜欢日料
  -> person_name="女朋友"
  -> relation="女朋友"
  -> category="interest"

我同事 Emma 在做后端
  -> person_name="Emma"
  -> relation="同事"
  -> category="project" 或 "career"

客户 Acme 在评估我们的记忆系统
  -> person_name="Acme"
  -> relation="客户"
  -> category="project"

同事在做后端
  -> no concrete person
  -> do not write person memory
```

### 9.3 英文 relation + name 规则

覆盖：

```text
My girlfriend likes sushi
My colleague Emma is working on backend
My friend Wang recently changed jobs
Client Acme is evaluating our memory system
I work with Emma on the memory project
Emma is my colleague
Acme is my client
```

建议规则：

```text
my {relation} {Name} {predicate}
{relation} {Name} {predicate}
I work with {Name} ...
{Name} is my {relation}
```

示例：

```json
{
  "person_name": "Emma",
  "relation": "colleague",
  "identity_subject": "other_person",
  "extraction_rule": "en_my_relation_name"
}
```

英文名称提取要求：

1. 支持单词名：`Emma`。
2. 支持双词名：`Emma Chen`。
3. 支持公司/组织名：`Acme`、`OpenAI`、`Hermes Agent` 只在 relation 为 `client` 等组织关系时宽松处理。
4. 不要把普通句首动词当 name。
5. 不要把 `I`、`My`、`What`、`The` 作为 name。

### 9.4 Relationship edge 规则

这些输入表达的是 owner 与另一个 person 的关系状态，不是对方的普通兴趣/项目：

```text
我和女朋友关系稳定
我和 Emma 是同事
Emma 是我的同事
Acme 是我的客户
I am married to Emma
Emma is my colleague
Acme is my client
```

输出应让 provider 创建或更新 relationship stream。

MVP 推荐两种事实：

#### 方式 A：只输出 relationship fact

```json
{
  "category": "relationship",
  "content": {
    "zh": "我和 Emma 是同事",
    "en": "我和 Emma 是同事"
  },
  "person_name": "Emma",
  "relation": "同事",
  "identity_subject": "relationship_edge"
}
```

#### 方式 B：relationship fact + 普通 fact

仅当句子同时包含明确业务事实时才拆两条。

```text
我同事 Emma 在做后端
```

可以生成：

```text
relationship: Owner -> Emma / colleague
project: Emma 在做后端
```

MVP 建议先使用方式 A 或单条业务 fact，让 `_save_fact_via_repositories()` 现有创建关系记忆逻辑自动保证 relationship stream 存在。不要一开始拆太多事实，避免重复。

### 9.5 Alias reference 规则

如果用户输入：

```text
小陈喜欢咖啡
小王最近换工作了
Emma's career direction changed
```

learning 可以抽出：

```json
{
  "person_name": "小陈",
  "relation": null
}
```

然后交给 `IdentityResolver`：

1. 如果 `小陈` 是已知 alias，写入对应 person。
2. 如果 `小王` 是 ambiguous alias，provider 返回 clarification，`sync_turn()` skip。
3. 如果 `小王` 完全未知且没有 relation，provider 返回 clarification，`sync_turn()` skip。

重点：

```text
已知 alias 可以自动写
未知 name 无 relation 不能自动建人
ambiguous alias 不能静默选人
```

### 9.6 Pronoun unsafe 规则

这些输入不应自动写入其他人记忆：

```text
她喜欢咖啡
他最近换工作了
TA 在做后端
she likes sushi
he changed jobs
they are working on backend
```

除非同一句中出现明确 anchor：

```text
我女朋友她喜欢日料
my girlfriend, she likes sushi
```

否则：

1. `extract_facts_from_text()` 可以不返回 fact。
2. 或返回 `identity_subject="unknown"` 且 `tags` 含 `identity:unsafe_pronoun`，但 `sync_turn()` 必须跳过。

MVP 推荐不返回 fact，减少 provider 负担。

---

## 10. 分类推断增强

自动记忆不仅要抽身份，还要把事实放进合适 category。

当前 category code：

```text
personal_basic
interest
project
habit
goal
relationship
health
career
```

推荐增强顺序：

### 10.1 relation 句优先

如果句子主要表达关系：

```text
我和 Emma 是同事
Emma is my colleague
Acme is my client
```

category 应为：

```text
relationship
```

### 10.2 偏好词

```text
喜欢
爱吃
偏好
讨厌
like
prefer
favorite
love
hate
```

category：

```text
interest
```

### 10.3 项目/工作活动

```text
在做
开发
评估
构建
working on
building
evaluating
implementing
```

category：

```text
project
```

### 10.4 职业变化

```text
换工作
入职
离职
升职
岗位
career
job
changed jobs
joined
left
promoted
```

category：

```text
career
```

### 10.5 不确定类别

如果无法稳定判断，但身份明确，MVP 可以写入：

```text
personal_basic
```

但如果内容是短句、代词或闲聊，不应写入。

---

## 11. Provider 接入要求

### 11.1 `sync_turn()` 保持当前入口

`sync_turn()` 不需要大改。

它现在已经传入：

```text
input_text=user_content
extracted_fact=fact_data
```

这正是需要的接口。

### 11.2 clarification 处理

自动记忆遇到 clarification 时，不主动返回给用户。

当前行为：

```python
if result.get("needs_clarification"):
    logger.debug("Skipping unresolved other-person memory: %s", result["clarification_prompt"])
```

MVP 可以保持。

但建议增强 debug 信息：

```text
Skipping unresolved auto memory:
  prompt=...
  evidence_text=...
  extraction_rule=...
  candidates=...
```

注意日志不能包含敏感信息过多。默认 debug 即可。

### 11.3 不新增 pending 表

本阶段不需要新增 `pending_memory_clarifications` 表。

原因：

1. sync_turn 没有用户交互通道。
2. pending 生命周期和 UI 设计还未明确。
3. 本阶段目标是避免错写，而不是保证每条信息都保存。

可在后续阶段设计 pending clarification。

---

## 12. 去重策略

自动抽取增强后更容易生成重复事实。

MVP 去重原则：

1. 同一句话内，不生成完全相同的 `(category, person_name, relation, content)`。
2. 如果 relationship 句已经被业务事实触发关系创建，不额外生成同内容 relationship fact。
3. 不在 learning 层查询数据库做跨历史去重。
4. 现有 stream 写入和 version 机制负责长期演化。

建议 helper：

```python
def dedupe_extracted_facts(facts: list[dict]) -> list[dict]:
    ...
```

key：

```text
category
content.en/content.zh
person_name
relation
```

---

## 13. 安全边界

### 13.1 禁止错写 owner

下列场景不能写 owner：

```text
她喜欢咖啡
小王喜欢火锅，但小王未知且无 relation
同事在做后端，但没有具体 person
friend likes sushi，但没有 name
```

### 13.2 禁止静默解决 ambiguous alias

如果 alias resolver 返回 ambiguous：

```text
小王 -> Wang Li
小王 -> Wang Qiang
```

自动记忆必须 skip，不得取第一个。

### 13.3 禁止把 relation group 当作单人写入

```text
同事喜欢咖啡
friends like sushi
clients are evaluating the product
```

这些都是 group-level 句子。

MVP 不支持 group memory 写入，应 skip。

### 13.4 禁止过度抽取 assistant 内容

本阶段只从 `user_content` 抽取。

不要从 `assistant_content` 自动写事实，避免模型自己生成的内容污染记忆。

---

## 14. 推荐实施阶段

### Phase 1：数据契约和测试骨架

新增或扩展测试：

```text
tests/plugins/memory/test_personal_assistant_learning_identity.py
tests/plugins/memory/test_personal_assistant_learning.py
```

先写失败测试：

1. `extract_facts_from_text("我喜欢摄影", locale="zh")`
   - `person_name == "我"` 或 `identity_subject == "primary"`
   - `category == "interest"`
2. `extract_facts_from_text("我女朋友喜欢日料", locale="zh")`
   - `person_name == "女朋友"`
   - `relation == "女朋友"`
   - `category == "interest"`
3. `extract_facts_from_text("我同事 Emma 在做后端", locale="zh")`
   - `person_name == "Emma"`
   - `relation == "同事"`
   - `category == "project"`
4. `extract_facts_from_text("Client Acme is evaluating the memory system", locale="en")`
   - `person_name == "Acme"`
   - `relation == "client"`
   - `category == "project"`
5. `extract_facts_from_text("她喜欢咖啡", locale="zh")`
   - 返回空列表，或返回 `identity_subject="unknown"` 且后续 sync skip。

### Phase 2：新增 `learning_identity.py`

实现：

```text
IdentityHint
extract_identity_hints()
extract_primary_hint()
extract_relation_name_hint()
extract_relationship_edge_hint()
is_unsafe_pronoun_only()
```

建议先写纯函数测试，不连接 SQLite。

### Phase 3：整合 `extract_facts_from_text()`

修改 `learning.py`：

1. 先执行高精度 identity-aware patterns。
2. 再执行现有 category patterns。
3. 对现有 pattern 结果补 primary hint。
4. 去重。
5. 保持旧返回字段兼容。

重要顺序：

```text
unsafe pronoun guard
  -> relationship edge patterns
  -> relation + person fact patterns
  -> primary explicit patterns
  -> existing category patterns
  -> keyword inference
```

### Phase 4：Provider sync_turn 集成测试

新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_auto_memory.py
```

覆盖真实 provider 写入：

1. `sync_turn("我喜欢摄影", "", session_id="s1")`
   - 写入 Owner / interest。
2. `sync_turn("我女朋友喜欢日料", "", session_id="s1")`
   - 创建/复用 romantic partner person。
   - 写入 partner / interest。
   - 创建 Owner -> partner relationship memory。
3. `sync_turn("我同事 Emma 在做后端", "", session_id="s1")`
   - 创建/复用 Emma。
   - relation 为 colleague。
   - 写入 Emma / project。
4. `sync_turn("客户 Acme 在评估我们的记忆系统", "", session_id="s1")`
   - 创建/复用 Acme。
   - relation 为 client。
   - 写入 Acme / project。
5. `sync_turn("她喜欢咖啡", "", session_id="s1")`
   - 不写入 Owner。
   - 不创建新 person。
6. ambiguous alias：
   - 已有两个 person alias 都是 `小王`。
   - `sync_turn("小王喜欢火锅", "", session_id="s1")`
   - 不写入、不新建 person。

### Phase 5：回归测试

确保旧行为不回归：

1. 旧 `test_personal_assistant_learning.py` 全部通过。
2. `extract_facts_from_text("I like coffee")` 仍返回 interest。
3. `extract_facts_from_text("I am building Hermes Agent")` 仍返回 project。
4. `sync_turn()` 不因新增字段报错。
5. `scripts/run_tests.sh tests/plugins/memory/` 通过。

---

## 15. 详细验收用例

### 15.1 Primary memory

输入：

```text
我喜欢摄影
```

期望：

```text
subject_person = Owner
category = interest
content contains 摄影
```

### 15.2 Singleton relation without explicit name

输入：

```text
我女朋友喜欢日料
```

期望：

```text
person_name = 女朋友
relation = 女朋友
subject_person != Owner
category = interest
relationship memory exists: Owner -> 女朋友 / romantic_partner
```

### 15.3 Relation + explicit English name

输入：

```text
我同事 Emma 在做后端
```

期望：

```text
person_name = Emma
relation = 同事
category = project
Emma person exists
Emma aliases include Emma and colleague aliases
```

### 15.4 English relation + explicit name

输入：

```text
My colleague Emma is working on backend
```

期望：

```text
person_name = Emma
relation = colleague
category = project
```

### 15.5 Client relation

输入：

```text
客户 Acme 在评估我们的记忆系统
```

期望：

```text
person_name = Acme
relation = 客户
relation_type = client
category = project
```

### 15.6 Relationship edge

输入：

```text
Emma 是我的同事
```

期望：

```text
category = relationship
person_name = Emma
relation = 同事
Owner -> Emma relationship memory exists
```

### 15.7 Known alias

前置：

```text
小陈 -> Emma Chen
```

输入：

```text
小陈喜欢咖啡
```

期望：

```text
写入 Emma Chen / interest
不创建 小陈 person
```

### 15.8 Ambiguous alias

前置：

```text
小王 -> Wang Li
小王 -> Wang Qiang
```

输入：

```text
小王喜欢火锅
```

期望：

```text
sync_turn skip
不写入 Owner
不创建 小王 person
debug log contains needs_clarification
```

### 15.9 Unsafe pronoun

输入：

```text
她喜欢咖啡
```

期望：

```text
不写入
不创建 person
不写入 Owner
```

---

## 16. 推荐测试命令

开发期间先跑小范围：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_learning.py \
  tests/plugins/memory/test_personal_assistant_learning_identity.py \
  tests/plugins/memory/test_personal_assistant_auto_memory.py
```

完成后跑 memory 子系统：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

不要直接调用 `pytest`，项目规范要求使用 `scripts/run_tests.sh` 以保持 CI 环境一致。

---

## 17. 实现注意事项

### 17.1 不要把 content 过度改写

对于其他人的事实，content 可以保留原句主体：

```text
Emma 在做后端
女朋友喜欢日料
```

不要求强行改成：

```text
在做后端
喜欢日料
```

原因是：

1. FTS 更容易召回。
2. 人类查看记忆更清楚。
3. stream subject 已经提供结构化主体，不怕重复。

### 17.2 trust_score 建议

建议初始值：

| 场景 | trust_score |
| --- | --- |
| primary explicit pattern | 0.85 - 0.9 |
| relation + explicit name | 0.8 - 0.88 |
| singleton relation without name | 0.75 - 0.85 |
| relationship edge | 0.8 - 0.9 |
| keyword-only inferred | 0.45 - 0.55 |

低于 `0.6` 且涉及 other-person 的事实，建议不写入。

### 17.3 tags 建议

示例：

```text
extracted
explicit
identity:auto
identity:primary
identity:other_person
identity:relationship_edge
relation:colleague
rule:zh_relation_name_fact
```

### 17.4 日志建议

`sync_turn()` skip 时 debug 日志建议包括：

```text
reason
clarification_prompt
extraction_rule
evidence_text
person_name
relation
```

但不要 info/warn 级别刷屏。

---

## 18. 成功标准

本阶段完成后，系统应满足：

1. 自然聊天中明确的 owner 事实仍写入 Owner。
2. 自然聊天中明确的其他人事实写入对应 person。
3. 新 person 带 relation 时自动创建 person、alias 和 relationship memory。
4. 已知 alias 自动复用已有 person。
5. ambiguous alias 自动记忆不写入、不新建 person。
6. unsafe pronoun 不写入 Owner。
7. relation group 不被当作单人写入。
8. `search/list/prefetch` 能检索自动写入的多人物记忆。
9. 所有 memory 测试通过。

一句话验收：

```text
自动记忆能识别“这条记忆属于谁”，但不确定时宁可不写，也绝不写错人。
```
