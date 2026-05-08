**修复 Plan**

目标：让 `_save_fact_via_repositories()` 不再无条件写入 primary person，而是统一经过 `IdentityResolver` 决定 `subject_person_id`。

**1. 先改测试**

把现在 skipped 的 3 个测试拆成可执行用例：

- `test_other_person_memory_creates_person_once`
- `test_known_person_reference_reuses_person`
- `test_relationship_memory_created_for_new_person`

新增两个关键测试：

- `test_action_add_returns_clarification_for_new_person_without_relation`
- `test_sync_turn_does_not_store_unresolved_other_person_as_owner`

这些测试应该先失败，尤其要证明“女朋友/小王”不会落到 primary person。

**2. 扩展 IdentityResolution**

现在 resolver 返回新人物时没有足够信息让 provider 创建 person。建议给 `IdentityResolution` 增加：

```python
person_name: str | None
person_reference: str | None
```

这样 provider 可以在 `subject_person_id is None` 但 `relation_type` 存在时创建新 `persons`。

**3. Provider 初始化 resolver**

在 `PersonalAssistantProvider.__init__` 增加：

```python
self._identity_resolver = None
```

在 `_init_repositories()` 后创建：

```python
self._identity_resolver = IdentityResolver(self._conn)
```

**4. 改 `_save_fact_via_repositories` 返回结构**

现在返回 `str fact_id` 不够，因为可能需要 clarification。建议改为内部结果对象或 dict：

```python
{
  "success": True,
  "fact_id": "...",
}
```

或：

```python
{
  "success": False,
  "needs_clarification": True,
  "clarification_prompt": "...",
}
```

`_action_add()` 直接把这个 dict JSON 化；`sync_turn()` 遇到 clarification 时跳过写入并 debug log，不要默认写到 owner。

**5. 给写入路径传入 identity hints**

修改 `_save_fact_via_repositories()` 签名：

```python
def _save_fact_via_repositories(
    ...,
    user_id: str,
    input_text: str,
    extracted_fact: dict | None = None,
) -> dict:
```

来源：

- `_action_add()`：用 `content_en/content_zh` 拼出 `input_text`，并接受可选参数 `person_name`、`relation`
- `sync_turn()`：把 `user_content` 作为 `input_text`，把 `fact_data` 作为 `extracted_fact`

**6. 接入 resolver**

核心逻辑：

```python
user = self._get_or_create_user(user_id)

resolution = self._identity_resolver.resolve(
    owner_user_id=user["id"],
    input_text=input_text,
    extracted_fact=extracted_fact,
)

if resolution.needs_clarification:
    return {
        "success": False,
        "needs_clarification": True,
        "clarification_prompt": resolution.clarification_prompt,
    }

if resolution.subject_person_id:
    subject_person_id = resolution.subject_person_id
elif resolution.person_name and resolution.relation_type:
    person = self._create_related_person(...)
    self._ensure_relationship_memory(...)
    subject_person_id = person["id"]
else:
    subject_person_id = self._get_or_create_primary_person(user_id)["id"]
```

注意：最后 fallback 只能用于“没有检测到其他人物”的情况，不能吞掉 resolver 明确要求 clarification 的情况。

**7. 新增两个 helper**

```python
_create_related_person(owner_user_id, display_name, relation_type) -> dict
```

创建非 primary `persons`。

```python
_ensure_relationship_memory(owner_user_id, primary_person_id, related_person_id, relation_type) -> dict
```

写入 `category = relationship`，`related_person_id = new_person.id`。

**8. 更新 tool schema**

给 memory tool 增加可选字段：

```text
person_name
relation
```

这样模型在工具调用时可以显式传：

```json
{
  "action": "add",
  "content_zh": "喜欢日料",
  "category": "interest",
  "person_name": "女朋友",
  "relation": "女朋友"
}
```

**9. 验证命令**

先跑目标测试：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_identity_resolution.py
```

再跑相关回归：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_repositories.py tests/plugins/memory/test_personal_assistant_schema.py
```

**验收标准**

- “我喜欢摄影”写入 primary person
- “我女朋友喜欢日料”不会写入 primary person
- 新人物有关系时创建 `persons`
- 新人物缺关系时返回 clarification
- 已有关系人物再次出现时复用同一个 person
- 创建新人物时同步写入 relationship memory
- `sync_turn()` 不把 unresolved other-person memory 错写到 owner