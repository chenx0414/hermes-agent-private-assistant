# Phase 0: 架构清理 Spec

## 概述

对 PersonalAssistantProvider (5328行 god class) 进行架构清理，拆分为独立服务模块，解除环形依赖，统一配置系统。

## 0.1 拆分 Provider God Class

### 目标架构

```
plugins/memory/personal_assistant/
├── services/
│   ├── __init__.py
│   ├── diagnostic_service.py   # 系统诊断 (~400行)
│   ├── memory_service.py       # CRUD + 搜索 (~1200行)
│   ├── person_service.py       # 人物管理 (~400行)
│   ├── persona_service.py      # 人设管理 (~500行)
│   ├── opportunity_service.py  # 机会引擎 (~600行)
│   ├── train_service.py        # 训练管道 (~800行)
│   └── injection_service.py    # 注入编排 (新建, ~300行)
└── provider.py                 # 精简为主入口 (~1000行)
```

### 拆分策略

1. **diagnostic_service.py** (最先拆分，最独立)
   - `get_embedding_status()` → `DiagnosticService.get_embedding_status()`
   - `get_llm_status()` → `DiagnosticService.get_llm_status()`
   - `get_opportunity_status()` → `DiagnosticService.get_opportunity_status()`
   - `get_fts_status()` → `DiagnosticService.get_fts_status()`
   - `_diagnose_query()` → `DiagnosticService.diagnose_query()`

2. **person_service.py**
   - `_action_person_add()` → `PersonService.add()`
   - `_action_person_list()` → `PersonService.list()`
   - `_action_person_show()` → `PersonService.show()`
   - `_ensure_person_basic_memory()` → `PersonService.ensure_basic_memory()`
   - `_create_related_person()` → `PersonService.create_related()`
   - `_get_or_create_primary_person()` → `PersonService.get_or_create_primary()`

3. **persona_service.py**
   - `_action_persona_list()` → `PersonaService.list()`
   - `_action_persona_get()` → `PersonaService.get()`
   - `_action_persona_set()` → `PersonaService.set()`
   - `_action_persona_update_style()` → `PersonaService.update_style()`
   - `_action_persona_reset()` → `PersonaService.reset()`
   - `_action_persona_create()` → `PersonaService.create()`
   - `_action_persona_delete()` → `PersonaService.delete()`
   - `_action_persona_preview()` → `PersonaService.preview()`
   - `_action_persona_status()` → `PersonaService.status()`
   - `_check_persona_exists()` → `PersonaService.exists()`

4. **memory_service.py**
   - `_action_add()` → `MemoryService.add()`
   - `_action_search()` → `MemoryService.search()`
   - `_action_list()` → `MemoryService.list()`
   - `_action_update()` → `MemoryService.update()`
   - `_action_remove()` → `MemoryService.remove()`
   - `_action_suggest()` → `MemoryService.suggest()`
   - `_action_stats()` → `MemoryService.stats()`
   - `_action_evolve()` → `MemoryService.evolve()`
   - `_action_consolidate()` → `MemoryService.consolidate()`
   - `_action_experience_eval()` → `MemoryService.experience_eval()`
   - `_save_fact_via_repositories()` → `MemoryService.save_fact()`
   - `_save_general_memory()` → `MemoryService.save_general()`
   - `_check_content_dedup()` → `MemoryService.check_dedup()`
   - `_get_or_create_stream()` → `MemoryService.get_or_create_stream()`

5. **opportunity_service.py**
   - All `_action_opportunity_*()` methods
   - `opportunity_action_plan/list/confirm/execute/cancel()` public methods
   - `_trigger_opportunity_scan()`
   - `_normalize_memory_for_opportunity()`

6. **train_service.py**
   - All `_action_train_*()` methods
   - `_get_train_repos()`
   - `_ensure_train_schema()`

7. **injection_service.py** (新建)
   - `system_prompt_block()` 注入编排逻辑
   - `prefetch()` 检索和注入
   - `_resolve_persona_injection_weights()`
   - 从 injection.py 的 MemoryInjectionManager 协调

### 向后兼容

- Provider 保留所有公开方法，委托给对应 service
- 所有 `_action_*` 方法仍可通过 `handle_tool_call()` 访问
- 内部状态（`_semantic_index`, `_search_index` 等）由 Provider 持有，传给 services
- 测试无需修改

### 测试策略

- 为每个新 service 编写独立单元测试
- 所有现有测试必须继续通过
- 目标：services 模块覆盖率 ≥ 95%
