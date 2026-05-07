# Cross-Session Identity Resolution Spec

## 概述

本规范用于修复私人助理记忆系统中“每新开一个对话都会创建新的 `app_users`”的问题。

目标是让记忆在不同对话之间归属于同一个主用户，并且只在用户明确记录另一个人的信息时，才在同一个 `app_user` 下创建新的 `persons`。

核心原则：

```text
app_users = 记忆库主人 / 主账号
persons   = 记忆主体 / 被记录的人
session   = 临时对话上下文，不参与 owner 身份创建
```

---

## 问题描述

当前行为：

```text
新开对话 A -> 创建 app_user #1
新开对话 B -> 创建 app_user #2
新开对话 C -> 创建 app_user #3
```

这会导致：

1. 主用户记忆被分散到多个 `app_users`。
2. 新对话无法检索旧对话记录的记忆。
3. `persons.is_primary = 1` 的主用户在每个会话下重复创建。
4. 关系记忆无法稳定表达，因为 owner 已经变成多个不同的人。

目标行为：

```text
新开对话 A -> 复用 app_user #1
新开对话 B -> 复用 app_user #1
新开对话 C -> 复用 app_user #1

记录“我喜欢摄影”       -> subject_person = primary person
记录“我女朋友喜欢日料” -> subject_person = girlfriend person
```

---

## 非目标

本规范不处理以下问题：

1. 多设备同步。
2. 多个真实主账号之间的权限隔离。
3. 端到端加密。
4. 自动合并已有重复 `app_users` 的历史迁移。
5. 复杂的人物消歧，例如同名朋友、多人共同昵称。
6. 长期的人物别名系统。MVP 可以先用 `display_name`、`nickname`、关系称谓和轻量查询实现。

---

## 数据模型解释

### `app_users`

`app_users` 表示这套私人记忆库的 owner。

在本地单人私人助理场景下，应长期只有一个默认 owner，例如：

```text
username = "owner"
display_name = "Owner"
timezone = "Asia/Shanghai"
```

新会话不能创建新的 `app_users`。

### `persons`

`persons` 表示 owner 记忆中的人物。

每个 `app_user` 必须有且只有一个 primary person：

```text
owner_user_id = 1
person: myself, is_primary = 1
person: girlfriend, is_primary = 0
person: friend_a, is_primary = 0
```

主用户本人也是一个 `person`，但不是新的 `app_user`。

### `memory_streams`

记忆写入时应使用：

```text
owner_user_id       = 当前固定 owner
subject_person_id   = 这条记忆真正描述的人
related_person_id   = 可选，主要用于关系记忆
```

---

## 身份解析流程

所有记忆写入前必须经过 `IdentityResolver` 或等价逻辑。

```text
用户输入
  -> 识别记忆主体
    -> 主用户本人
       -> 使用 primary person
    -> 已知人物
       -> 复用 existing person
    -> 新人物
       -> 追问基本信息和关系
       -> 创建 person
       -> 创建 relationship memory
    -> 无法判断
       -> 追问主体是谁
```

---

## Owner 解析规则

### 规则 1：启动时必须 get-or-create 默认 owner

Provider 初始化时必须调用：

```python
owner = get_or_create_owner_user()
primary_person = get_or_create_primary_person(owner.id)
```

不得在每次新会话中无条件调用 `createAppUser()`。

### 规则 2：默认 owner 身份来自稳定配置

推荐优先级：

1. 显式配置的 `owner_user_id`。
2. 显式配置的 `owner_username`。
3. 固定默认值 `owner`。

禁止使用以下字段作为 `app_users.username`：

```text
session_id
conversation_id
thread_id
message_id
timestamp
随机 UUID
```

### 规则 3：`app_users.username` 应唯一

建议补充唯一约束或应用层唯一保证：

```sql
CREATE UNIQUE INDEX IF NOT EXISTS ux_app_users_username
ON app_users(username);
```

如果暂不改 migration，也必须在 repository 层使用 `SELECT before INSERT`。

---

## Person 解析规则

### 主用户本人

当记忆主体是以下表达时，使用 primary person：

```text
我
我自己
本人
用户
主用户
owner
myself
me
```

示例：

```text
用户：记住我喜欢摄影。
结果：subject_person_id = primary_person.id
```

### 已知人物

当输入中出现已有人物的 `display_name`、`nickname` 或关系称谓时，复用已有 `persons`。

示例：

```text
已有 person: display_name = "女朋友", nickname = "gf"

用户：我女朋友喜欢日料。
结果：subject_person_id = girlfriend.id
```

### 新人物

只有在以下条件成立时才创建新的 `persons`：

1. 记忆主体不是主用户本人。
2. 当前 owner 下找不到匹配人物。
3. 用户明确表示这是另一个人。
4. 已获得或确认该人物的基本称呼和与主用户的关系。

示例：

```text
用户：记一下，小王现在在做后端。
助手：小王是你什么关系？我会把他作为一个独立人物记录。
用户：同事。
结果：
  create person(display_name="小王", relation_type="colleague")
  create memory: 小王当前工作方向
  create relationship memory: 主用户和小王是同事关系
```

---

## 追问策略

### 什么时候追问

需要追问的情况：

1. 发现新人物，但缺少称呼。
2. 发现新人物，但缺少与主用户的关系。
3. 无法判断这条记忆属于主用户还是别人。
4. 关系称谓可能指向多个已知人物。

### 追问文本

推荐中文提示：

```text
我可以把 TA 作为一个独立人物记录下来。怎么称呼 TA？TA 和你的关系是什么？
```

如果已经知道称呼但不知道关系：

```text
我还不知道“小王”和你的关系。TA 是朋友、同事、家人，还是其他关系？
```

如果主体不明确：

```text
这条信息是关于你本人，还是关于某个具体的人？
```

### 不应追问的情况

以下情况直接记录到 primary person：

```text
记住我喜欢摄影
我最近在做 Hermes Agent
我的职业方向是 AI 应用开发
```

---

## Relationship Memory 写入规则

当创建新的非 primary person 时，应同时创建一条关系记忆。

推荐写入：

```text
category = relationship
subject_person_id = primary_person.id
related_person_id = new_person.id
stream_key = "relationship.<relation_type>.<person_id>"
title = "Relationship with <display_name>"
```

`value_json` 示例：

```json
{
  "relation_type": "colleague",
  "status": "active",
  "notes": "User described this person as a colleague."
}
```

如果用户提供的是“女朋友”“妈妈”“老板”等关系称谓，应映射为规范关系类型：

| 用户表达 | relation_type |
|---|---|
| 女朋友、男朋友、伴侣 | `romantic_partner` |
| 朋友、好友 | `friend` |
| 妈妈、爸爸、家人 | `family` |
| 同事、老板、下属 | `colleague` |
| 导师 | `mentor` |
| 学生、徒弟 | `mentee` |
| 认识的人 | `acquaintance` |
| 其他 | `other` |

---

## Repository API 建议

建议新增或调整以下应用层方法：

```text
get_or_create_owner_user(config) -> AppUser
get_or_create_primary_person(owner_user_id) -> Person
resolve_subject_person(owner_user_id, input_text, extracted_fact) -> IdentityResolution
find_person_by_reference(owner_user_id, reference) -> Person | None
create_related_person(owner_user_id, display_name, relation_type, nickname=None) -> Person
ensure_relationship_memory(owner_user_id, primary_person_id, related_person_id, relation_type) -> stream_id
```

`IdentityResolution` 推荐结构：

```python
@dataclass(frozen=True)
class IdentityResolution:
    owner_user_id: int
    subject_person_id: int | None
    related_person_id: int | None
    needs_clarification: bool
    clarification_prompt: str | None
    relation_type: str | None
    reason: str
```

---

## 写入流程

### 主用户记忆

```text
输入：记住我喜欢摄影

1. get_or_create_owner_user() -> owner #1
2. get_or_create_primary_person(owner #1) -> person #1
3. resolve_subject_person() -> person #1
4. create/update memory_stream:
   owner_user_id = 1
   subject_person_id = 1
   category = interest
   stream_key = "interest.photography"
5. add memory_version
```

### 他人记忆

```text
输入：我女朋友喜欢日料

1. get_or_create_owner_user() -> owner #1
2. get_or_create_primary_person(owner #1) -> person #1
3. find_person_by_reference("女朋友")
4. 如果不存在：
   4.1 追问称呼和关系
   4.2 create person
   4.3 ensure_relationship_memory()
5. create/update memory_stream:
   owner_user_id = 1
   subject_person_id = girlfriend.id
   category = interest
   stream_key = "interest.favorite_food"
6. add memory_version
```

---

## 测试要求

测试必须使用 `scripts/run_tests.sh`，不要直接调用 `pytest`。

建议新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_identity_resolution.py
```

### 必测用例

| 测试 | 预期 |
|---|---|
| `test_new_session_reuses_same_app_user` | 多次初始化 provider 只产生一个默认 `app_users` |
| `test_new_session_reuses_primary_person` | 多次初始化 provider 只产生一个 `is_primary = 1` 的 person |
| `test_owner_memory_uses_primary_person` | “我喜欢摄影”写入 primary person |
| `test_other_person_memory_creates_person_once` | “我女朋友喜欢日料”只创建一个 girlfriend person |
| `test_known_person_reference_reuses_person` | 再次提到“女朋友”复用已有 person |
| `test_new_person_requires_relationship_clarification` | 新人物缺少关系时返回 clarification |
| `test_relationship_memory_created_for_new_person` | 新人物创建后同步创建 relationship memory |
| `test_session_id_is_not_used_as_username` | `app_users.username` 不包含 session/thread/conversation ID |
| `test_duplicate_owner_username_is_not_inserted` | 已存在默认 owner 时不会插入重复行 |

---

## 验收标准

完成后应满足：

1. 新开多个对话后，`app_users` 不会随会话增长。
2. 同一个主用户的跨会话记忆可以互相检索。
3. `persons` 只在记录另一个人的信息时创建。
4. 每个 `app_user` 下只有一个 `is_primary = 1` 的 person。
5. 新人物创建前会提示补充基本称呼和与主用户关系。
6. 新人物创建后会记录 relationship memory。
7. 不使用 `session_id`、`thread_id`、随机 UUID 作为 owner username。
8. 所有新增测试通过。

---

## 实施顺序

1. 写测试，复现“新会话重复创建 `app_users`”。
2. 为 `app_users.username` 增加唯一保护，或在 repository 层补充唯一 get-or-create。
3. 修改 provider 初始化逻辑，稳定复用默认 owner。
4. 修改 primary person 初始化逻辑，稳定复用 `is_primary = 1`。
5. 添加 `IdentityResolver`，在记忆写入前解析 subject person。
6. 添加新人物追问分支。
7. 添加新人物创建后的 relationship memory 写入。
8. 跑目标测试和相关 memory provider 测试。

---

## 实现注意事项

1. 不要把 `app_users` 当作对话用户表。
2. 不要把 `conversation_id` 写入 owner 身份字段。
3. `source_ref` 可以记录 session 或 message 信息，但只能作为 provenance，不能作为 owner identity。
4. 默认 owner 的 timezone 应来自配置，缺省为 `Asia/Shanghai`。
5. 如果后续支持真正多主用户，应通过显式配置或登录身份切换，不应由新会话自动触发。
6. 如果已有数据库已经产生多个重复 `app_users`，应另写 migration/repair spec，本规范只约束新写入行为。

