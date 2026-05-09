# 个人助理人物建档 CLI Spec

## 1. 背景

`personal_assistant` 已经具备了比较完整的长期记忆基础：

```text
跨会话 owner 复用
  -> 同一个主用户跨 session 复用同一个 app_users / primary person

记忆流
  -> persons
      -> memory_streams
          -> memory_versions

结构化检索 + FTS5 + 语义召回
  -> 按人物、关系、类别、文本、语义进行融合检索

人物别名与关系别名
  -> 女朋友 / 对象 / Emma / 小陈 / leader 等称呼解析到 person_id

自动记忆
  -> sync_turn() 能从自然聊天中抽取 person_name / relation / category

动态记忆注入
  -> AIAgent.run_conversation() 每轮对话前通过 prefetch() 注入相关记忆
```

但是在真实使用里，当用户第一次提到一个新人物时，完全依赖自然语言自动抽取仍然不够稳定：

```text
段勇是我的 leader，工作在搜狐。
我后续问：段勇是谁？
```

理想行为是：

```text
1. 创建 person: 段勇
2. 建立 Owner -> 段勇 的 relationship memory: relation_type=colleague 或 leader 对应的规范关系
3. 创建 aliases: 段勇 / leader / 领导 / 上司 / 负责人 等
4. 记录人物基本信息: 工作在搜狐
5. 同步 FTS / semantic index
6. 后续 search/prefetch("段勇是谁") 能直接召回并注入
```

当前聊天链路可以逐步增强，但它天然会受到模型意图、工具选择、抽取规则、澄清时机影响。为了让用户能快速、确定地建立一个新人物，需要增加一个专门的 **人物建档 CLI**。

这个 CLI 是个人助理记忆系统的手动校准入口，相当于：

```text
自然语言自动记忆负责日常低摩擦积累
人物建档 CLI 负责高确定性的身份和关系建立
```

---

## 2. 一句话目标

新增一组 CLI 命令，让用户可以明确创建、复用、查看和补充 `personal_assistant` 的人物档案：

```bash
hermes personal_assistant person add --name 段勇 --relation leader --note "工作在搜狐"
hermes personal_assistant person list
hermes personal_assistant person show --name 段勇 --include-memories
```

建档后必须满足：

```text
同一个 owner 下：
  "段勇"
  "leader"
  "领导"
  "我的 leader"
  "段勇是谁"
```

都能稳定指向同一个 `person_id` 或召回该人物的记忆流。

---

## 3. 非目标

本阶段不做：

1. 不新增独立的人物图谱系统。
2. 不引入新的数据库事实源。
3. 不绕过现有 `persons / person_aliases / memory_streams / memory_versions`。
4. 不创建新的 `app_users` 表示其他人。
5. 不做自动网页搜索补全人物信息。
6. 不做复杂 UI/TUI 表单。
7. 不做跨 owner 的人物共享。
8. 不做自动合并同名人物。
9. 不做硬删除人物。
10. 不把代词 `他/她/he/she` 持久写成 alias。

可以为后续预留 `person alias add`、`person relation set`、`person merge` 等命令，但 MVP 只实现建档、列表、查看。

---

## 4. 核心原则

### 4.1 person 是实体，alias 是入口，relationship memory 是关系事实

人物系统的三层含义必须分清：

```text
persons
  -> 这个人是谁

person_aliases
  -> 用户可能怎么称呼这个人

relationship memory stream
  -> 这个人与主用户是什么关系
```

CLI 不能只创建 `persons`，也不能只创建 alias。一个完整建档至少要创建或复用：

```text
person
relationship stream
display_name alias
relation aliases
optional basic info stream
```

### 4.2 其他人永远是 owner 下的 person，不是 app_user

建档对象是主用户认识的人，不是系统使用者。

错误模型：

```text
段勇 -> app_users 新行
```

正确模型：

```text
owner app_user
  -> primary person: Owner
  -> non-primary person: 段勇
```

### 4.3 不确定时失败或澄清，不能静默建错人

如果 alias 已经指向多个人：

```text
小王 -> 王磊
小王 -> 王强
```

执行：

```bash
hermes personal_assistant person add --name 小王 --relation friend
```

必须返回歧义候选，不能创建第三个 `小王`。

### 4.4 建档必须幂等

重复执行同一条命令：

```bash
hermes personal_assistant person add --name 段勇 --relation leader --note "工作在搜狐"
```

不得重复创建：

```text
persons
person_aliases
relationship memory stream
相同内容的 basic memory version
```

如果 note 内容变化，可以新增 memory version 或更新已有 stream，但不能产生平行重复 stream。

### 4.5 建档结果必须进入检索和注入

CLI 不是单独的管理工具，建档后必须同步派生索引：

```text
memory_search_fts
memory_embeddings
```

验收不能只查数据库行，还必须覆盖：

```text
search("段勇是谁")
prefetch("段勇是谁")
search("我的 leader 是谁")
prefetch("leader 在哪里工作")
```

---

## 5. 当前实现基础

### 5.1 已存在的 CLI 入口

当前文件：

```text
plugins/memory/personal_assistant/cli.py
```

已有命令：

```text
hermes personal_assistant list
hermes personal_assistant add
hermes personal_assistant remove
hermes personal_assistant stats
hermes personal_assistant suggest
hermes personal_assistant search
hermes personal_assistant evolve
hermes personal_assistant update
```

当前 CLI 通过：

```python
load_memory_provider("personal_assistant")
provider.initialize(...)
provider.handle_tool_call("personal_assistant", args)
```

调用 provider。

### 5.2 已存在的写入链路

当前 provider 已有：

```text
_action_add()
  -> _save_fact_via_repositories()
      -> IdentityResolver.resolve()
      -> _create_related_person()
      -> _ensure_relationship_memory()
      -> _get_or_create_stream()
      -> MemoryVersionRepository.add()
      -> _sync_fts_for_stream()
      -> _sync_semantic_for_stream()
```

已有 `person_name` / `relation` 参数可以触发新人物创建：

```json
{
  "action": "add",
  "content_zh": "工作在搜狐",
  "category": "personal_basic",
  "person_name": "段勇",
  "relation": "leader"
}
```

建档 CLI 应优先复用这条成熟链路，但需要补足更明确的建档语义、幂等、输出和查看能力。

### 5.3 已存在的 alias 能力

当前已有：

```text
PersonAliasResolver
PersonAliasRepository
normalize_alias()
RELATION_ALIAS_MAP
RELATION_CARDINALITY
ensure_default_aliases_for_person()
ensure_relation_aliases()
```

建档 CLI 必须通过这些能力创建和解析 alias，不得自己手写并行规则。

---

## 6. CLI 设计

### 6.1 命令层级

新增二级命令：

```bash
hermes personal_assistant person <subcommand>
```

MVP 子命令：

```text
person add
person list
person show
```

帮助信息：

```bash
hermes personal_assistant person --help
hermes personal_assistant person add --help
```

### 6.2 `person add`

用途：创建或复用一个人物档案，并建立与主用户的关系。

最小命令：

```bash
hermes personal_assistant person add --name 段勇 --relation leader
```

带人物基础信息：

```bash
hermes personal_assistant person add \
  --name 段勇 \
  --relation leader \
  --note "工作在搜狐"
```

带别名：

```bash
hermes personal_assistant person add \
  --name "Emma Chen" \
  --relation colleague \
  --alias Emma \
  --alias 小陈 \
  --note "在做后端开发"
```

参数：

```text
--name / -n
  必填。人物显示名，例如 段勇、Emma Chen。

--relation / -r
  必填。与主用户的关系表达，例如 leader、同事、女朋友、客户。
  需要映射到规范 relation_type。

--alias / -a
  可重复。额外别名，例如 老段、Emma、小陈。

--note
  可选。人物基本信息，会写入该 person 的 personal_basic memory stream。

--locale / -l
  可选，默认从环境或 provider 初始化继承。支持 en/zh。

--json
  可选。输出机器可读 JSON。

--dry-run
  可选。只解析将执行的操作，不写数据库。
```

MVP 不支持：

```text
--relation unknown
--allow-unrelated
--merge
--delete
```

原因：无关系建档会降低后续检索和澄清质量。用户若不知道关系，应先以 `acquaintance` / `认识的人` 建档。

### 6.3 `person list`

用途：查看当前 owner 下所有非 primary persons。

示例：

```bash
hermes personal_assistant person list
hermes personal_assistant person list --relation colleague
hermes personal_assistant person list --include-aliases
hermes personal_assistant person list --json
```

参数：

```text
--relation / -r
  可选。只列出某类关系下的人物。

--query / -q
  可选。按 display_name / alias 做文本过滤。

--include-aliases
  可选。显示 aliases。

--limit
  可选。默认 50。

--json
  可选。输出 JSON。
```

默认输出应包含：

```text
person_id
display_name
relation_type
relation_aliases
latest_basic_summary
alias_count
memory_count
```

### 6.4 `person show`

用途：查看某个人物档案。

示例：

```bash
hermes personal_assistant person show --name 段勇
hermes personal_assistant person show --id 12 --include-memories
hermes personal_assistant person show --name Emma --json
```

参数：

```text
--name
  通过 display_name / alias / relation reference 解析人物。

--id
  直接指定 person_id。

--include-memories
  可选。显示该 person 的当前记忆流。

--include-history
  可选。与 --include-memories 一起使用时显示版本历史。

--json
  可选。输出 JSON。
```

`--name` 与 `--id` 必须二选一。

如果 `--name` 解析到多人，必须输出候选并退出非 0。

---

## 7. Provider API 设计

虽然这是 CLI 功能，但建议同步扩展 provider action，而不是只在 CLI 里直接操作 repository。

原因：

```text
1. CLI、测试、未来模型工具调用可以复用同一个稳定入口。
2. provider 已经负责 owner 初始化、索引同步、category 映射。
3. 避免 CLI 复制 IdentityResolver / AliasResolver / relationship stream 逻辑。
```

新增 action：

```text
person_add
person_list
person_show
```

`get_tool_schemas()` 的 action enum 增加：

```python
[
  "add",
  "search",
  "list",
  "update",
  "remove",
  "suggest",
  "stats",
  "person_add",
  "person_list",
  "person_show",
]
```

`handle_tool_call()` 增加分发：

```python
elif action == "person_add":
    return self._action_person_add(args, locale)
elif action == "person_list":
    return self._action_person_list(args, locale)
elif action == "person_show":
    return self._action_person_show(args, locale)
```

### 7.1 `person_add` 输入

```json
{
  "action": "person_add",
  "name": "段勇",
  "relation": "leader",
  "aliases": ["老段", "上司"],
  "note": "工作在搜狐",
  "locale": "zh",
  "dry_run": false
}
```

### 7.2 `person_add` 成功输出

```json
{
  "success": true,
  "action": "person_add",
  "person": {
    "id": "12",
    "display_name": "段勇",
    "is_new": true
  },
  "relation": {
    "relation_type": "colleague",
    "relation_alias": "leader",
    "relationship_stream_id": "8",
    "is_new": true
  },
  "aliases": [
    {"alias": "段勇", "alias_type": "display_name"},
    {"alias": "leader", "alias_type": "relation", "relation_type": "colleague"},
    {"alias": "领导", "alias_type": "relation", "relation_type": "colleague"},
    {"alias": "老段", "alias_type": "nickname"}
  ],
  "basic_memory": {
    "stream_id": "13",
    "version_id": "21",
    "is_new": true
  },
  "warnings": []
}
```

### 7.3 `person_add` 歧义输出

```json
{
  "success": false,
  "needs_clarification": true,
  "clarification_prompt": "\"小王\" could refer to multiple people. Which one?",
  "candidates": [
    {"person_id": "4", "display_name": "王磊", "matched_alias": "小王"},
    {"person_id": "7", "display_name": "王强", "matched_alias": "小王"}
  ]
}
```

### 7.4 `person_add` 校验失败输出

```json
{
  "success": false,
  "error": "unknown_relation",
  "message": "Unknown relation: teammate",
  "supported_relations": ["同事", "leader", "friend", "client", "..."]
}
```

### 7.5 `person_list` 输出

```json
{
  "success": true,
  "persons": [
    {
      "id": "12",
      "display_name": "段勇",
      "relation_type": "colleague",
      "relation_aliases": ["leader", "领导", "上司"],
      "aliases": ["段勇", "老段"],
      "latest_basic_summary": "工作在搜狐",
      "memory_count": 2
    }
  ],
  "count": 1
}
```

### 7.6 `person_show` 输出

```json
{
  "success": true,
  "person": {
    "id": "12",
    "display_name": "段勇",
    "is_primary": false
  },
  "aliases": [
    {"alias": "段勇", "alias_type": "display_name"},
    {"alias": "leader", "alias_type": "relation", "relation_type": "colleague"}
  ],
  "relationships": [
    {
      "stream_id": "8",
      "subject_person": "Owner",
      "related_person": "段勇",
      "relation_type": "colleague",
      "status": "active"
    }
  ],
  "memories": [
    {
      "stream_id": "13",
      "version_id": "21",
      "category": "personal_basic",
      "content": "工作在搜狐"
    }
  ]
}
```

---

## 8. 数据写入规则

### 8.1 relation 规范化

`--relation` 必须通过现有 relation map 解析为规范 `relation_type`。

优先复用：

```text
identity_resolver.RELATION_TYPE_MAP
alias_resolver.RELATION_ALIAS_MAP
```

如果两边存在重复定义，应收敛到一个共享 helper，避免写入和检索 relation 映射不一致。

验收重点：

```text
leader / lead / manager / boss / 领导 / 上司
  -> colleague

client / 客户
  -> client

girlfriend / 女朋友 / 对象
  -> romantic_partner
```

### 8.2 查找或创建 person

`person_add` 的顺序：

```text
1. get_or_create owner app_user
2. get_or_create primary person
3. 用 AliasResolver.resolve_reference(owner_user_id, name) 查找现有人物
4. 如果 resolved:
     复用 person
5. 如果 ambiguous:
     返回 needs_clarification，不写任何数据
6. 如果 unknown:
     create person(display_name=name, is_primary=false)
```

不能只通过 `persons.display_name` 查找，因为用户可能输入 alias：

```text
--name 小陈
```

如果小陈已是 Emma Chen 的 alias，应复用 Emma Chen。

### 8.3 创建 alias

成功确定 person 后，必须确保：

```text
display_name alias
explicit aliases from --alias
relation aliases from relation_type
original relation alias from --relation
```

别名类型建议：

```text
display_name  -> name 本身
nickname      -> --alias 显式传入的人物称呼
relation      -> relation_type 派生出来的关系称呼
mention       -> 后续自动学习来源
```

`--alias` 应按 repeatable 参数处理：

```bash
--alias 老段 --alias Duan
```

不要使用逗号分隔作为唯一格式，但可以兼容：

```bash
--alias 老段,Duan
```

### 8.4 创建 relationship memory

成功确定 person 后，必须确保 Owner -> person 的关系记忆存在：

```text
subject_person_id = primary person id
related_person_id = target person id
category_code = relationship
value_json = {
  "relation_type": relation_type,
  "status": "active",
  "notes": ""
}
```

如果已存在同一 related_person_id 的 relationship stream：

```text
1. relation_type 相同：复用。
2. relation_type 不同但兼容：新增 version 或更新 relation alias。
3. relation_type 冲突：MVP 返回 warning，不自动覆盖。
```

冲突例子：

```text
已有：Emma relation_type=colleague
新命令：--name Emma --relation client
```

MVP 行为建议：

```json
{
  "success": false,
  "error": "relationship_conflict",
  "message": "Emma already has relation_type=colleague. Use a future relation update command to change it."
}
```

### 8.5 创建 basic memory

如果提供 `--note`：

```text
category_code = personal_basic
subject_person_id = target person id
content = {
  locale: note
}
tags = ["person_profile"]
trust_score = 1.0
source_type = "manual_cli"
```

stream_key 建议稳定：

```text
person_profile.basic.<person_id>
```

如果已有该 stream：

```text
1. 当前内容相同：不新增 version。
2. 当前内容不同：新增 memory_versions version，summary 使用最新 note。
```

不要把 `--note` 写入 Owner。

### 8.6 索引同步

所有新增或更新的 stream 必须同步：

```text
_sync_fts_for_stream(stream_id)
_sync_semantic_for_stream(stream_id)
```

包含：

```text
relationship stream
personal_basic stream
```

如果 semantic provider 不可用，应降级为 no-op，不影响建档成功。

---

## 9. CLI 输出规范

### 9.1 默认人类可读输出

`person add` 成功：

```text
Created person profile

Person:
  id: 12
  name: 段勇

Relationship:
  relation: leader -> colleague
  stream_id: 8

Aliases:
  段勇
  leader
  领导
  上司

Basic memory:
  stream_id: 13
  工作在搜狐
```

如果是复用：

```text
Updated existing person profile

Person:
  id: 12
  name: 段勇

Relationship:
  already exists: colleague

Aliases:
  added: 老段
  existing: 段勇, leader
```

### 9.2 JSON 输出

`--json` 必须原样输出 provider JSON，便于测试和脚本使用。

### 9.3 错误退出码

建议：

```text
0  成功
1  普通失败
2  参数错误
3  歧义需要澄清
4  数据冲突
```

MVP 可以先统一使用 `sys.exit(1)`，但测试中要至少断言错误不会写数据库。

---

## 10. 文件改动范围

### 10.1 `plugins/memory/personal_assistant/cli.py`

新增：

```text
person subparser
_handle_person()
_handle_person_add()
_handle_person_list()
_handle_person_show()
```

`personal_assistant_command()` 增加：

```python
elif action == "person":
    _handle_person(provider, args)
```

注意：argparse 的 nested subparser 需要独立 dest，例如：

```python
person_cmd = sub.add_parser("person", help="Manage person profiles")
person_sub = person_cmd.add_subparsers(dest="person_command")
```

### 10.2 `plugins/memory/personal_assistant/provider.py`

新增：

```text
_action_person_add()
_action_person_list()
_action_person_show()
_resolve_relation_type()
_resolve_person_for_onboarding()
_ensure_person_aliases()
_ensure_person_basic_memory()
```

优先复用已有 helper：

```text
_create_related_person()
_ensure_relationship_memory()
_sync_fts_for_stream()
_sync_semantic_for_stream()
```

如果复用 `_save_fact_via_repositories()`，需要确保幂等和返回信息足够；如果不够，建议为建档新增专用 helper，但仍复用底层 repository 和 alias resolver。

### 10.3 `plugins/memory/personal_assistant/repositories.py`

可能需要新增：

```text
PersonRepository.list_by_owner(owner_user_id, include_primary=False)
PersonRepository.get_by_id_for_owner(owner_user_id, person_id)
MemoryStreamRepository.count_current_memories_by_person(...)
```

如果已有等价能力，优先复用。

### 10.4 `plugins/memory/personal_assistant/alias_resolver.py`

尽量不改。

如发现 `RELATION_ALIAS_MAP` 与 `RELATION_TYPE_MAP` 不一致，应新增共享 helper 或补齐映射，并加回归测试。

### 10.5 `plugins/memory/personal_assistant/i18n.py`

如果 tool schema 描述需要本地化，可补充：

```text
action_person_add
action_person_list
action_person_show
param_person_name
param_relation
param_aliases
param_note
```

MVP 可先使用英文描述，但不应影响 CLI。

---

## 11. TDD 实施顺序

### Phase 1: Provider person_add 红灯测试

新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_person_onboarding_provider.py
```

测试：

```text
test_person_add_creates_non_primary_person
test_person_add_creates_relationship_memory
test_person_add_creates_display_name_and_relation_aliases
test_person_add_with_note_creates_personal_basic_stream
test_person_add_syncs_fts_and_semantic_when_available
test_person_add_repeated_is_idempotent
test_person_add_reuses_existing_alias_person
test_person_add_ambiguous_alias_returns_clarification_without_creating_person
test_person_add_unknown_relation_fails_without_creating_person
test_person_add_does_not_create_app_user_for_other_person
```

先写断言，再实现 `_action_person_add()`。

### Phase 2: Provider person_list / person_show

测试：

```text
test_person_list_returns_non_primary_persons
test_person_list_filters_by_relation
test_person_list_includes_aliases_when_requested
test_person_show_by_name_resolves_alias
test_person_show_by_id_returns_relationship_and_memories
test_person_show_ambiguous_name_returns_clarification
```

实现 `_action_person_list()`、`_action_person_show()`。

### Phase 3: CLI parser and handlers

新增测试文件：

```text
tests/plugins/memory/test_personal_assistant_person_cli.py
```

优先直接测试 handler，不依赖完整 CLI 进程：

```text
test_register_cli_adds_person_subcommands
test_handle_person_add_calls_provider_action
test_handle_person_add_prints_human_summary
test_handle_person_add_json_prints_raw_payload
test_handle_person_add_exits_nonzero_on_ambiguity
test_handle_person_list_outputs_people
test_handle_person_show_outputs_aliases_and_memories
```

### Phase 4: 检索和注入回归

新增或扩展 integration 测试：

```text
tests/plugins/memory/test_personal_assistant_person_onboarding_retrieval.py
```

测试：

```text
test_person_add_then_search_who_is_person
test_person_add_then_search_relation_alias
test_person_add_then_prefetch_who_is_person
test_person_add_then_prefetch_relation_query
test_person_add_then_pronoun_focus_after_explicit_person_query
```

重点场景：

```text
person_add: 段勇 / leader / 工作在搜狐
search: 段勇是谁
search: 我的 leader 是谁
prefetch: 段勇是谁
prefetch: leader 在哪里工作
```

### Phase 5: 真实 CLI smoke

新增脚本可选：

```text
scripts/smoke_personal_assistant_person_cli.py
```

使用临时 `HERMES_HOME`：

```bash
HERMES_HOME="$(mktemp -d)" \
python scripts/smoke_personal_assistant_person_cli.py
```

验证：

```text
1. hermes personal_assistant person add --name 段勇 --relation leader --note 工作在搜狐
2. hermes personal_assistant person list
3. hermes personal_assistant person show --name 段勇 --include-memories
4. provider.search("段勇是谁") 命中
5. provider.prefetch("段勇是谁") 注入
```

---

## 12. 验收标准

### 12.1 建档成功

执行：

```bash
hermes personal_assistant person add --name 段勇 --relation leader --note "工作在搜狐"
```

必须满足：

```text
persons 中新增或复用 段勇
is_primary = 0
app_users 未新增“段勇”
person_aliases 中存在 段勇
person_aliases 中存在 leader/领导/上司 等 relation alias
memory_streams 中存在 Owner -> 段勇 的 relationship stream
memory_streams 中存在 段勇 的 personal_basic stream
FTS index 可搜索 段勇 / 搜狐 / leader
semantic index 可选同步成功或 graceful no-op
```

### 12.2 检索成功

建档后：

```bash
hermes personal_assistant search --query "段勇是谁" --locale zh
```

或 provider 层：

```python
provider.handle_tool_call("personal_assistant", {
    "action": "search",
    "query": "段勇是谁",
    "locale": "zh",
})
```

必须返回包含：

```text
段勇
工作在搜狐
leader 或 colleague relationship context
```

### 12.3 动态注入成功

建档后：

```python
provider.prefetch("段勇是谁", session_id="smoke")
```

必须返回非空，并包含：

```text
[段勇 / personal_basic] 工作在搜狐
```

或等价格式。

### 12.4 幂等成功

重复执行同一建档命令两次：

```text
persons count 不增加
relationship stream count 不增加
alias count 不重复增加
相同 note 不新增重复 version
```

### 12.5 歧义安全

如果两个 person 都有 alias `小王`：

```bash
hermes personal_assistant person add --name 小王 --relation friend
```

必须：

```text
返回 candidates
不创建第三个 person
不创建 relationship stream
不创建 note memory
```

---

## 13. 关键边界场景

### 13.1 已有人物，新增 alias

```bash
hermes personal_assistant person add --name "Emma Chen" --relation colleague --alias 小陈
```

如果 Emma Chen 已存在：

```text
复用 person
新增 alias 小陈
不新增重复 relationship stream
```

### 13.2 用 alias 建档

已有：

```text
Emma Chen alias=小陈
```

执行：

```bash
hermes personal_assistant person add --name 小陈 --relation colleague --note "在做后端"
```

必须复用 Emma Chen，不创建名为小陈的新 person。

### 13.3 singleton relation 冲突

`romantic_partner` 是 singleton。

如果已有：

```text
Girlfriend relation_type=romantic_partner
```

再执行：

```bash
hermes personal_assistant person add --name Alice --relation 女朋友
```

MVP 建议返回冲突，而不是自动改绑：

```json
{
  "success": false,
  "error": "singleton_relation_conflict",
  "message": "romantic_partner already points to Girlfriend"
}
```

后续可以设计 `--replace` 或 `person relation set`。

### 13.4 many relation group

`colleague`、`friend`、`client` 是 many。

允许：

```text
段勇 relation=leader/colleague
Emma relation=colleague
Bob relation=colleague
```

查询：

```text
同事在做什么
```

可以返回 group 结果；但写入：

```text
同事喜欢日料
```

仍需要具体 person。

### 13.5 relation 英中文一致性

必须避免：

```text
write path: 客户 -> colleague
query path: 客户 -> client
```

所有 relation 映射要加回归测试。

### 13.6 note 不应污染 Owner

```bash
hermes personal_assistant person add --name 段勇 --relation leader --note "工作在搜狐"
```

不能生成：

```text
Owner / personal_basic: 工作在搜狐
```

必须生成：

```text
段勇 / personal_basic: 工作在搜狐
```

---

## 14. 手动 smoke 建议

使用临时 home，避免污染真实数据库：

```bash
tmp_home="$(mktemp -d)"
HERMES_HOME="$tmp_home" hermes personal_assistant person add \
  --name 段勇 \
  --relation leader \
  --note "工作在搜狐"

HERMES_HOME="$tmp_home" hermes personal_assistant person list --include-aliases

HERMES_HOME="$tmp_home" hermes personal_assistant person show \
  --name 段勇 \
  --include-memories

HERMES_HOME="$tmp_home" hermes personal_assistant search \
  --query "段勇是谁" \
  --locale zh
```

真实用户数据库验证需要显式确认后再执行：

```text
/Users/xzc/.hermes/plugins/personal_assistant/profile.db
```

默认测试和 smoke 不得写入该路径。

---

## 15. 与聊天链路的关系

人物建档 CLI 解决的是“确定性建档”问题，不取代聊天链路。

建档后，聊天链路应该自然受益：

```text
用户：段勇是谁？
  -> dynamic prefetch("段勇是谁")
  -> 注入 段勇 / personal_basic + Owner -> 段勇 / relationship
  -> 模型回答本地记忆，不应优先 web search
```

因此如果建档后真实 Hermes 仍然选择 web search，需要继续检查：

```text
1. AIAgent 是否启用了 personal_assistant provider
2. prefetch 是否返回段勇相关上下文
3. memory-context 是否进入 API messages
4. system prompt 是否明确要求优先使用 personal_assistant 本地记忆
5. tool choice 是否被 memory context 弱化
```

这属于动态注入稳定化，不属于 CLI 建档本身。

---

## 16. 推荐实现顺序总结

```text
Phase 1
  Provider: person_add
  TDD: 创建/复用 person、relationship、alias、basic memory、索引同步

Phase 2
  Provider: person_list / person_show
  TDD: 列表、详情、歧义解析、relation 过滤

Phase 3
  CLI: hermes personal_assistant person add/list/show
  TDD: handler 级测试 + argparse 注册测试

Phase 4
  Retrieval integration
  TDD: person_add 后 search/prefetch 能召回

Phase 5
  Smoke
  临时 HERMES_HOME 真实命令验证
```

完成后，该阶段的成功标准是：

```text
用户可以用一条 CLI 命令可靠建立新人物；
系统不会重复建人；
关系和别名能被结构化检索、FTS、语义召回、动态注入共同使用；
后续普通对话能围绕该人物继续积累记忆。
```
