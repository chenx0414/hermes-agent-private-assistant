# Phase 5: Provider Repository Migration Plan

## 目标
将 `PersonalAssistantProvider` 从 `SQLiteStore + UserProfile` 完全迁移到使用 `repositories` 模块。

## 前置条件
- [x] `001_init_memory_schema.sql` 已创建
- [x] `repositories.py` 已实现（39 个测试通过）
- [x] `category_mapper.py` 已实现
- [x] Learning 模块返回 category codes

## 实现步骤

### Step 1: Provider 添加 repositories 支持

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
1. 添加 imports：
   ```python
   from .repositories import (
       AppUserRepository,
       PersonRepository,
       MemoryCategoryRepository,
       MemoryStreamRepository,
       MemoryVersionRepository,
   )
   ```
2. 添加属性：
   ```python
   self._user_repo: Optional[AppUserRepository] = None
   self._person_repo: Optional[PersonRepository] = None
   self._category_repo: Optional[MemoryCategoryRepository] = None
   self._stream_repo: Optional[MemoryStreamRepository] = None
   self._version_repo: Optional[MemoryVersionRepository] = None
   ```
3. 添加 `_init_repositories()` 方法
4. 添加 `_get_or_create_user()` 方法
5. 添加 `_get_or_create_person()` 方法
6. 修改 `initialize()` 调用 `_init_repositories()`

**验收标准：**
- Provider 初始化时创建所有 repositories
- `_init_repositories()` 被调用

---

### Step 2: 创建 `_ensure_category()` 方法

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
添加 `_ensure_category()` 方法，根据 category code 获取或处理 category_id

**验收标准：**
- 支持 "personal_basic", "interest", "project" 等 category codes
- 未知 category 默认到 "personal_basic"

---

### Step 3: 创建 `_save_fact_via_repositories()` 方法

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
添加 `_save_fact_via_repositories()` 方法：
```python
def _save_fact_via_repositories(
    self,
    content: dict,
    category_code: str,
    tags: list,
    trust_score: float,
    source_turn: int,
    session_id: str,
) -> str:  # returns fact_id
```

**逻辑：**
1. 获取或创建 user (via user_id)
2. 获取或创建 person (owner_user_id + display_name)
3. 获取 category_id via category_code
4. 创建或更新 memory_stream
5. 添加 memory_version
6. 返回 version id 作为 fact_id

**验收标准：**
- 返回可用的 fact_id
- 数据正确存储到 memory_streams/memory_versions 表

---

### Step 4: 迁移 `_action_add()` 使用 repositories

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
修改 `_action_add()` 调用 `_save_fact_via_repositories()` 而不是 `_profile.add_fact()`

**验收标准：**
- add 操作创建 memory_stream 和 memory_version
- 返回正确的 fact_id
- 不再依赖 `_profile` 和 `_store`

---

### Step 5: 迁移 `_action_list()` 使用 repositories

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
修改 `_action_list()` 使用 `MemoryStreamRepository.get_current_memories()` 和 `MemoryVersionRepository.get_current()`

**验收标准：**
- 返回与旧实现相同格式的 facts
- 支持 category 过滤
- 支持 locale 返回

---

### Step 6: 迁移 `_action_update()` 使用 repositories

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
修改 `_action_update()` 使用 `MemoryVersionRepository.add()` 创建新版本

**验收标准：**
- update 操作创建新版本，关闭旧版本
- 支持更新 content 和 category
- 返回 success

---

### Step 7: 迁移 `_action_remove()` 使用 repositories

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
修改 `_action_remove()` 使用 `MemoryStreamRepository.delete()` 软删除

**验收标准：**
- remove 操作软删除（status='deleted', operation='delete'）
- 返回 success

---

### Step 8: 迁移 `_action_search()` 使用 repositories

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
修改 `_action_search()` 使用 repository 查询

**验收标准：**
- 支持 query 搜索
- 返回匹配结果

---

### Step 9: 迁移 `sync_turn()` 使用 repositories

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
修改 `sync_turn()` 调用 `_save_fact_via_repositories()` 而不是 `_profile.add_fact()`

**验收标准：**
- 从 learning 模块提取的 facts 直接存储
- 不再依赖 `_profile` 和 `_store`

---

### Step 10: 清理旧代码

**文件：** `plugins/memory/personal_assistant/provider.py`

**变更：**
- 移除 `_profile` 属性
- 移除 `_store` 属性
- 移除 `get_profile()` 或标记为 DEPRECATED
- 移除 `sqlite_store` import

**验收标准：**
- Provider 不再依赖 SQLiteStore 和 UserProfile
- 仅使用 repositories

---

## 测试计划

### TDD 流程

1. **RED**: 编写失败的测试
2. **GREEN**: 实现最小代码使测试通过
3. **REFACTOR**: 改进代码

### 测试文件
`tests/plugins/memory/test_personal_assistant_provider_repositories.py` (新建)

### 测试用例

| 测试 | 描述 |
|------|------|
| `test_provider_initializes_repositories` | Provider 初始化创建 repositories |
| `test_action_add_creates_memory_stream` | add 创建 stream 和 version |
| `test_action_add_uses_category_code` | add 使用规范化 category code |
| `test_action_list_queries_repositories` | list 从 repositories 查询 |
| `test_action_update_creates_new_version` | update 添加新版本 |
| `test_action_remove_soft_deletes` | remove 软删除 stream |
| `test_action_search_queries_memories` | search 查询 memories |
| `test_sync_turn_stores_via_repositories` | sync_turn 使用 repositories |
| `test_get_stats_from_repositories` | stats 从 repositories 聚合 |

---

## 回归测试

确保现有接口兼容：
- `handle_tool_call("memory", {...})` 返回格式不变
- category 参数接受旧 FactType 值
- 返回的 category 仍为旧格式（便于显示）

---

## Git 提交计划

```
feat(provider): add repository initialization to provider
feat(provider): add _save_fact_via_repositories method
feat(provider): migrate _action_add to use repositories
feat(provider): migrate _action_list to use repositories
feat(provider): migrate _action_update to use repositories
feat(provider): migrate _action_remove to use repositories
feat(provider): migrate _action_search to use repositories
feat(provider): migrate sync_turn to use repositories
refactor(provider): remove SQLiteStore dependency
```

---

## 风险缓解

| 风险 | 缓解 |
|------|------|
| 测试破坏现有功能 | 保持接口兼容，逐步迁移 |
| 数据迁移丢失 | 不删除旧 SQLiteStore 代码，标记 DEPRECATED |
| 性能下降 | 使用现有连接池，必要时优化 |
