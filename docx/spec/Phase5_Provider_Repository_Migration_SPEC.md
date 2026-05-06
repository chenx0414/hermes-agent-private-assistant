# Phase 5: Provider 完全迁移到 Repositories 规范

## 概述

将 `PersonalAssistantProvider` 从旧的 `SQLiteStore + UserProfile` 模式完全迁移到新的 `repositories` 模式，使用 `memory_streams` 数据库架构。

## 当前架构（迁移前）

```
Provider
  ├── SQLiteStore (旧) → profiles + facts 表
  ├── UserProfile (内存) → facts 列表
  └── handle_tool_call() → 直接操作 _profile
```

**问题：**
- 存在两套数据库 schema（旧 facts 表 vs 新 memory_streams 表）
- 新 repositories 存在但未被使用
- 数据不同步

## 目标架构（迁移后）

```
Provider
  ├── repositories
  │   ├── PersonRepository → persons 表
  │   ├── MemoryCategoryRepository → memory_categories 表
  │   ├── MemoryStreamRepository → memory_streams 表
  │   └── MemoryVersionRepository → memory_versions 表
  └── handle_tool_call() → 通过 repositories 操作
```

## 核心变更

### 1. Provider 初始化 (`initialize()`)

**当前：**
```python
self._store = SQLiteStore(storage_path)
self._profile = self._store.load()
```

**目标：**
```python
# 使用 repositories 初始化
self._init_repositories()
```

### 2. 工具调用处理 (`handle_tool_call()`)

**当前：**
- `_action_add()` → `_profile.add_fact()` → `_store.save()`
- `_action_list()` → `_profile.get_facts_by_category()`
- `_action_search()` → `_profile.search()`
- `_action_update()` → `_profile.update_fact()` → `_store.save()`
- `_action_remove()` → `_profile.remove_fact()` → `_store.save()`

**目标：**
- `_action_add()` → `MemoryStreamRepository.create()` + `MemoryVersionRepository.add()`
- `_action_list()` → `MemoryStreamRepository.get_current_memories()`
- `_action_search()` → `MemoryVersionRepository.search()` 或 `MemoryStreamRepository.search()`
- `_action_update()` → `MemoryVersionRepository.add()` (新版本)
- `_action_remove()` → `MemoryStreamRepository.delete()`

### 3. 内存演进 (`sync_turn()`)

**当前：**
```python
facts = extract_facts_from_text(...)
for fact_data in facts:
    self._profile, _ = self._profile.add_fact(...)
self._store.save(self._profile)
```

**目标：**
```python
facts = extract_facts_from_text(...)  # 返回 category codes
for fact_data in facts:
    # 使用 repositories 存储
    self._save_fact_via_repositories(fact_data)
```

### 4. Profile 兼容接口 (`get_profile()`)

**保持兼容：** 返回 `UserProfile` 对象，但内部数据来自 repositories
- 构建虚拟 `UserProfile` 从 repositories 数据
- 或标记为 DEPRECATED 并提供迁移路径

## 数据库表结构（memory_streams schema）

```sql
-- 核心表
app_users (id, username, display_name, timezone, created_at, updated_at)
persons (id, owner_user_id, display_name, nickname, avatar_uri, is_primary, notes, created_at, updated_at)
memory_categories (id, code, name, sort_order)
memory_streams (id, owner_user_id, subject_person_id, related_person_id, category_id, stream_key, title, importance, sensitivity, status, created_at, updated_at)
memory_versions (id, stream_id, version_no, valid_from, valid_to, operation, summary, value_json, confidence, source_type, source_ref, observed_at)

-- 视图
current_memory_versions - 当前活跃版本
memory_stream_overview - 流概览

-- 索引
persons: owner_user_id, (owner_user_id, is_primary) UNIQUE
memory_streams: owner_user_id, subject_person_id, category_id, stream_key UNIQUE
memory_versions: stream_id, version_no UNIQUE
```

## 数据映射

| 旧字段 (facts) | 新字段 (memory_streams/versions) |
|----------------|----------------------------------|
| `id` | `memory_versions.id` |
| `content` | `memory_versions.value_json.content` |
| `category` (FactType) | `memory_streams.category_id` → `memory_categories.code` |
| `tags` | `memory_versions.value_json.tags` |
| `trust_score` | `memory_versions.confidence` |
| `is_active` | `memory_streams.status = 'active'` AND `operation != 'delete'` |
| `created_at` | `memory_versions.valid_from` |
| `updated_at` | `memory_versions.updated_at` via trigger |

## API 兼容性

### 工具调用接口（保持不变）

```python
handle_tool_call("memory", {
    "action": "add",
    "content_en": "...",
    "content_zh": "...",
    "category": "preference",  # 旧 FactType 值或新 category code
    "locale": "en"
}) → {"success": true, "fact_id": "..."}

handle_tool_call("memory", {
    "action": "list",
    "category": "preference",
    "locale": "en"
}) → {"facts": [...], "count": N}

handle_tool_call("memory", {
    "action": "search",
    "query": "photography",
    "locale": "en"
}) → {"facts": [...], "count": N}
```

### 内部接口变更

| 方法 | 旧实现 | 新实现 |
|------|--------|--------|
| `get_profile()` | 返回 `UserProfile` | 返回兼容 `UserProfile` 或 `None` |
| `sync_turn()` | 使用 `_profile.add_fact()` | 使用 repositories |
| `_evolve_facts()` | 使用 `_profile` | 使用 repositories |

## 迁移策略

### 阶段 1：添加 repositories 支持

- Provider 初始化时创建 repositories 实例
- 添加 `_get_or_create_person()` 方法
- 添加 `_ensure_category_exists()` 方法

### 阶段 2：迁移 add 操作

- `_action_add()` 使用 repositories 替代 `_profile.add_fact()`
- 生成 `stream_key` 用于唯一标识流

### 阶段 3：迁移 list/search 操作

- `_action_list()` 使用 `MemoryStreamRepository.get_current_memories()`
- `_action_search()` 使用 repository 查询

### 阶段 4：迁移 update/remove 操作

- `_action_update()` 添加新版本
- `_action_remove()` 软删除

### 阶段 5：迁移 sync_turn

- 使用 `extract_facts_from_text()` 结果直接存储

## 测试要求

| 测试类型 | 数量 | 覆盖内容 |
|---------|------|---------|
| Provider 单元测试 | 15+ | 各操作使用 repositories |
| 集成测试 | 5+ | 完整 CRUD 流程 |
| 回归测试 | 现有 | 确保接口兼容 |

## 风险与缓解

| 风险 | 缓解 |
|------|------|
| `get_profile()` 返回不同数据结构 | 保持兼容层，或标记为 DEPRECATED |
| `sync_turn()` 行为变更 | 确保新实现等效于旧实现 |
| 性能下降 | Repositories 使用连接池，批量操作优化 |
