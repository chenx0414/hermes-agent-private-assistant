# AGENTS.md — Hermes 私人助理记忆系统

---

## 项目概述

这是 Hermes Agent 的**私人助理记忆系统**插件。它为 AI Agent 提供长期记忆能力，包括自动学习用户事实、跨会话持久存储、智能检索、人设感知记忆注入、LLM 增强语义提取等功能。

**核心价值：** 让任何 AI Agent 都能像老朋友一样了解用户。

---

## 项目结构

```
plugins/memory/personal_assistant/   # 主插件目录（57 个 Python 模块）
├── provider.py                      # 主提供者，MemoryProvider 接口实现（~4200 行）
├── repositories.py                  # SQLite 数据访问层（AppUser/Person/MemoryStream/MemoryVersion）
├── learning.py                      # 正则学习引擎 + LLM 集成入口
├── learning_identity.py             # 身份感知学习（人物提取、归属判断）
├── learning_general.py              # 通用记忆学习（项目、工具习惯等）
├── llm_client.py                    # LLM 客户端抽象（Minimax/DeepSeek/Ollama）
├── llm_extractor.py                 # LLM 语义提取器（结构化事实提取 + 记忆摘要）
├── hybrid_retriever.py              # RAG 混合检索器（FTS5 + 向量 + RRF 融合）
├── search_index.py                  # FTS5 全文搜索索引
├── semantic_index.py                # 向量语义索引（SQLite 内嵌）
├── embeddings.py                    # 嵌入提供者抽象（fake/openai 等）
├── injection.py                     # 动态记忆注入引擎
├── retriever.py                     # 记忆检索器
├── personas.py                      # 人设数据类（PersonaProfile/Policy/Style）
├── persona_repository.py            # 人设数据库存储（CRUD + 偏好 + 会话状态）
├── persona_context.py               # 人设上下文构建器（system prompt 注入）
├── identity_resolver.py             # 身份解析器（人物识别 + 关系推断）
├── alias_resolver.py                # 人物别名解析器
├── subject_resolver.py              # 通用记忆主题解析器
├── query_resolver.py                # 查询解析器
├── cli.py                           # CLI 命令处理器（~1200 行）
├── mcp_server.py                    # MCP stdio JSON-RPC 服务器（7 个工具）
├── dashboard_server.py              # Dashboard Web UI 的 HTTP API 服务器
├── opportunities.py                 # 主动机会发现系统
├── opportunity_*.py                 # 机会模型/检测/动作/仓库（8 个模块）
├── train_actions.py                 # Train 批量训练管道编排
├── train_*.py                       # Train 子系统（扫描/解析/提取/规划/应用等，17 个模块）
├── profile.py                       # 用户画像数据类（Fact/FactType/UserProfile）
├── i18n.py                          # 双语字符串解析 + 系统提示模板
├── category_mapper.py               # 类别映射器
├── general_taxonomy.py              # 通用分类法
├── capabilities.py                  # 工具能力注册表
├── *.sql                            # SQLite 迁移脚本（12 个，001-012）
│
tests/plugins/memory/                # 测试目录（82 个测试文件）
│   ├── test_personal_assistant_provider.py
│   ├── test_personal_assistant_personas.py
│   ├── test_personal_assistant_llm_*.py
│   ├── test_personal_assistant_train_*.py
│   └── ...（79 个更多文件）
│
docx/spec/                           # 规范文档（36 个中文 spec）
│   ├── LLM语义记忆提取_spec.md
│   ├── 人设系统增强_spec.md
│   ├── 02_LLM训练语义提取_spec.md
│   └── ...（33 个更多文件）
│
scripts/                             # 安装和测试脚本
│   ├── install_personal_assistant.sh
│   ├── smoke_real_hermes_test.py
│   └── e2e_hermes_agent_smoke.py
│
docs/                                # 文档和 UI
│   ├── personal-assistant-memory-guide.md  # 完整系统指南
│   ├── dashboard.html                      # Dashboard Web UI
│   └── presentation.html                   # 黑客松展示 PPT
│
implementation-notes.html            # 中文实现笔记
```

---

## 核心数据流

```
用户消息
  ↓
sync_turn() → 存储原始对话（conversation_logs 表）
  ↓
extract_facts_with_llm() → LLM 语义提取 / 正则兜底
  ↓
_save_fact_via_repositories() → 身份解析 → 去重检测（Jaccard 相似度）
  ↓
MemoryStreamRepository → 创建/更新记忆流版本
  ↓
FTS 索引同步 + 语义索引同步
  ↓
system_prompt_block() → <persona-context> + <persona-baseline-memory> + <recent-context>
  ↓
Agent 的 System Prompt
```

---

## 关键设计决策

### 1. 仓储模式
所有数据访问通过 `repositories.py` 中的专用仓储类进行，不使用 ORM。
- `AppUserRepository` — 用户管理
- `PersonRepository` — 人物管理
- `MemoryCategoryRepository` — 记忆类别
- `MemoryStreamRepository` — 记忆流（每个流包含多个版本）
- `MemoryVersionRepository` — 记忆版本（带时间戳的更新记录）

### 2. 记忆流版本化
每个记忆是一个"流"，可以有多个版本。更新不修改原始记录，而是追加新版本。重复检测使用 Jaccard 词集相似度（阈值 0.7）。

### 3. LLM 客户端抽象
- `AnthropicCompatibleClient`：Minimax、DeepSeek 通过 Anthropic Messages API
- `OllamaClient`：本地模型通过 Ollama Chat API
- 工厂函数 `create_llm_client()` 根据环境变量选择客户端
- LLM 不可用时自动降级为正则提取

### 4. 人设系统
三人设（AI 伴侣 / 生活管家 / 实习生）+ 用户自定义人设。每个人设有独立的检索策略、记忆权重和风格配置。用户可通过 `/persona style` 自定义称谓、语气等。

### 5. RRF 混合检索
三路融合：FTS5 全文搜索 + 向量语义搜索 + 类别过滤基线。使用 Reciprocal Rank Fusion（k=60）进行结果融合。

### 6. 内存预算保护
`system_prompt_block()` 有 8000 字符硬限制，防止上下文溢出导致人设崩塌。

---

## 开发工作流

### 运行测试
```bash
# 运行所有记忆系统测试
python -m pytest tests/plugins/memory/ -x -v

# 排除已知的集成测试失败
python -m pytest tests/plugins/memory/ \
  --ignore=tests/plugins/memory/test_personal_assistant_opportunity_action_integration.py

# 按模块运行
python -m pytest tests/plugins/memory/test_personal_assistant_personas.py -v
python -m pytest tests/plugins/memory/test_personal_assistant_llm_client.py -v

# 带覆盖率
python -m pytest tests/plugins/memory/ --cov=plugins/memory/personal_assistant --cov-report=term
```

### 运行真实模型测试
```bash
# 使用 Minimax API
MINIMAX_API_KEY="sk-cp-..." python3 scripts/smoke_real_hermes_test.py

# 使用 DeepSeek API
DEEPSEEK_API_KEY="sk-fc..." python3 scripts/smoke_real_hermes_test.py
```

### CLI 快速验证
```bash
# 记忆 CRUD
hermes personal_assistant add --en "User likes Python" --zh "用户喜欢Python" --category skill
hermes personal_assistant list
hermes personal_assistant search --query "Python"
hermes personal_assistant stats

# 人设管理
hermes personal_assistant persona list
hermes personal_assistant persona set ai_companion --default
hermes personal_assistant persona style ai_companion --user-address 小马
hermes personal_assistant persona create --key my_role --name "我的角色"
hermes personal_assistant persona reset ai_companion

# 批量训练
hermes personal_assistant train scan ~/Documents/diary --mode diary --use-llm
```

### 提交规范
项目遵循约定式提交（Conventional Commits）：
- `feat(memory):` — 新功能（记忆系统相关）
- `fix(memory):` — Bug 修复
- `test:` — 测试添加/修改
- `docs:` — 文档更新
- `refactor(memory):` — 重构

---

## 环境变量参考

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `LLM_PROVIDER` | none | LLM 提供商：minimax / deepseek / ollama |
| `MINIMAX_API_KEY` | — | Minimax API 密钥 |
| `DEEPSEEK_API_KEY` | — | DeepSeek API 密钥 |
| `LLM_BASE_URL` | — | 自定义 LLM API 地址 |
| `LLM_MODEL` | — | 覆盖默认模型名称 |
| `HERMES_EMBEDDING_ENABLED` | true | 启用向量语义索引 |
| `HERMES_EMBEDDING_PROVIDER` | fake | 嵌入提供者 |
| `HERMES_HOME` | ~/.hermes | Hermes 数据目录 |

---

## 关键模块协作关系

### 记忆写入链路
```
同步回合 → learning.extract_facts_with_llm()
  → provider._save_fact_via_repositories()
    → identity_resolver.resolve()     # 谁在说话？
    → provider._get_or_create_stream() # 找/建记忆流
    → provider._check_content_dedup()  # 重复检测
    → version_repo.add()               # 追加版本
    → provider._sync_fts_for_stream()  # 同步全文索引
    → provider._sync_semantic_for_stream() # 同步语义索引
```

### 记忆检索链路
```
用户查询 → provider.prefetch(query)
  → injection.MemoryInjectionManager.build_injection()
    → FTS5 搜索 + 语义搜索 + 基线筛选
    → 结果格式化 → 注入到下一轮系统提示
```

### 人设激活链路
```
Session 启动 → provider.initialize()
  → persona_repo.get_effective_persona()  # 会话 > 默认 > 无
  → personas.get_builtin_profile()        # 获取人设定义
  → persona_repo.get_style_overrides()    # 用户自定义覆盖
  → personas.merge_profile()              # 合并
  → persona_context.build_system_block()  # 构建注入块
```

---

## 安全注意事项

1. **API 密钥**：永远从环境变量读取，不硬编码
2. **数据库路径**：始终使用参数化查询（`?` 占位符），不拼接 SQL
3. **错误消息**：对外接口（MCP/HTTP）返回通用错误，不泄露内部异常
4. **XSS 防护**：Dashboard HTML 使用 `esc()` 函数对用户数据进行转义
5. **CORS**：Dashboard 服务器绑定 127.0.0.1，仅本地访问
6. **输入验证**：人设 key 使用正则 `^[a-z][a-z0-9_]{0,63}$` 验证

---

## 常见问题排查

| 问题 | 检查项 |
|------|--------|
| 记忆未存储 | 确认 `Provider.initialize()` 已调用；检查 `sync_turn()` 是否被调用 |
| LLM 提取不工作 | 检查 `LLM_PROVIDER` 环境变量；查看日志中的警告信息 |
| 人设未生效 | 确认 `persona set` 已执行；检查 `system_prompt_block()` 输出 |
| 语义搜索无结果 | 确认 `HERMES_EMBEDDING_ENABLED=true`；检查语义索引是否已构建 |
| FTS5 搜索不匹配中文 | FTS5 使用字符级分词（无 jieba 依赖），短查询可能匹配较少 |
| 测试失败 | 先运行不含 `-n auto` 的单进程测试；检查是否有孤儿数据库文件 |

---

## 性能特征

- **存储后端**：SQLite（单文件、零配置、支持 WAL 模式）
- **全文搜索**：SQLite FTS5（内置、无需外部服务）
- **向量搜索**：内嵌式（fake 提供者用于测试，可配置外部 API）
- **LLM 调用**：可选、异步、带降级回退
- **内存占用**：<50MB（典型使用）
- **冷启动**：<1 秒（包含 schema 初始化和人设种子数据）

---

## 当前状态（2026-05-20）

- **测试**：1545 通过，0 跳过，0 失败
- **覆盖率**：82%（核心逻辑 90-100%）
- **模块数**：57 个 Python 模块 + 12 个 SQL 迁移
- **规范文档**：36 个中文 spec
- **分支**：`feat/personal-assistant-memory-optimization`
- **远程**：已推送，保持最新


<claude-mem-context>
# Memory Context

# [hermes-agent] recent context, 2026-05-21 10:08am GMT+8

Legend: 🎯session 🔴bugfix 🟣feature 🔄refactor ✅change 🔵discovery ⚖️decision 🚨security_alert 🔐security_note
Format: ID TIME TYPE TITLE
Fetch details: get_observations([IDs]) | Search: mem-search skill

Stats: 50 obs (13,797t read) | 1,808,683t work | 99% savings

### May 8, 2026
S79 Both P1 memory injection bugs verified fixed in production test (May 8 at 10:34 AM)
S80 P2 memory injection fix complete - all 51 injection tests and 500 memory tests pass (May 8 at 11:56 AM)
S81 E2E Tests for Dynamic Memory Injection and Semantic Recall - Hermes PersonalAssistant (May 8 at 1:28 PM)
### May 9, 2026
S82 E2E smoke tests committed for semantic memory injection (May 9 at 12:11 AM)
S83 Tightened personal_assistant provider test assertion (May 9 at 12:13 AM)
S84 P1 dry-run bug fixed - commits to feat/personal-assistant-memory-optimization (May 9 at 12:41 AM)
S87 Phase 5 and Phase 6 complete - general memory system fully operational (May 9 at 10:57 AM)
### May 11, 2026
888 11:12a 🔴 Schema compatibility guard added for memory_subjects table
889 " 🔵 Schema guard reduced failures from 96 to 62
890 11:13a 🔵 memory_subject_id column missing from memory_streams schema
891 " 🔵 current_memory_versions view missing memory_subject_id in SELECT
892 " 🟣 Migration 006 adds memory_subject_id to current_memory_versions view
893 11:14a 🟣 Provider calls new view column migration during schema init
894 11:38a 🔴 Fixed NOT NULL constraint on subject_person_id for general memories
895 " 🔴 Fixed test fixture access pattern for person memory regression test
896 " 🔴 Fixed workflow memory test query to match stored content
897 " 🟣 Phase 6 integration smoke tests for general memory complete
898 " 🔵 4 unit tests fail in test_personal_assistant_general_memory_write.py
899 11:39a 🔴 Fixed _get_or_create_general_stream to use _get_or_create_primary_person
900 " 🟣 Phase 5 and Phase 6 complete - all 626 tests pass
901 " 🟣 Phase 5 and Phase 6 complete - general memory system fully operational
S88 All 16 phases of general memory subject system completed; 746/746 memory tests pass (May 11 at 11:39 AM)
902 11:40a 🔵 FTS5 search index architecture for memory streams
903 " 🔵 FTS5 index rebuild pulls from current_memory_versions view with person aliases
904 11:41a ✅ FTS person_text extended with subject_kind and subject_key for non-person memories
905 " 🔄 rebuild_all() queries updated with subject_kind/subject_key and LEFT JOIN persons
906 " 🔴 Tests failing: current_memory_versions view lacks subject_kind/subject_key columns
907 11:42a ✅ Test conn fixture updated to run migrations 003, 005, 006 and ALTER TABLE for subject_kind
908 11:44a 🔵 subject_key is in memory_subjects table, not memory_streams
909 11:46a 🔴 Migration 006 updated: current_memory_versions now LEFT JOINs memory_subjects to expose subject_key
910 " 🔴 All 25 FTS search index tests pass after migration fix
911 " ✅ General memory and integration tests: 31/31 pass
912 " ✅ Personal assistant provider tests: 30/30 pass
913 " ✅ Retriever test conn fixture updated with same migrations and ALTER TABLE
914 11:47a 🔴 All 19 retriever tests pass after conn fixture migration fix
915 " 🔴 Full memory plugin test suite: 746/746 pass
916 " 🔴 provider.py _ensure_general_memory_view_columns also missing subject_key LEFT JOIN
917 11:48a 🔴 provider.py inline migration updated with LEFT JOIN for subject_key
918 " 🟣 All 16 phases of general memory subject system completed; 746/746 memory tests pass
S89 All 3 P1 review bugs fixed and committed in single session (May 11 at 11:48 AM)
919 11:56a 🔴 P1: category_code parameter ignored in _action_add
920 " 🔵 Code review found 5 bugs in general memory system
921 " 🔴 P1: _action_search also needs category_code support
922 11:57a 🔴 P1: _action_search category_code fix applied
923 " 🔴 Stale normalization block in _action_search after or-fallback refactor
924 12:07p 🔴 3 P1 bugs in general memory write/query/learning for hermes-agent personal assistant
925 " 🔵 Priority 4 project key fallback skips Chinese words but not tool names
926 " 🔴 P1-3 fixed: removed arbitrary token fallback in _derive_project_key
927 12:08p 🔴 P1-1 fixed: default aliases added for general subjects in provider.py
928 12:09p 🔴 P1-2 fixed: reordered sync_turn to extract general facts before person facts
929 12:10p 🔴 All 3 P1 review bugs fixed and committed in single session
930 12:15p 🔴 P1: Subject alias matching misses CJK natural queries
931 " 🔴 P1: Ambiguous subject aliases silently resolve to first match
932 " ✅ P2: Auto-persisting current-project aliases pollutes global alias table
933 " 🔴 P2 fix: Removed contextual aliases from auto-addition
934 12:16p 🔴 Implemented P1 fixes: CJK alias matching and ambiguous alias detection
935 12:17p 🔴 Syntax error: @dataclass decorator misplaced by edit
936 " 🔴 50 tests fail after P1 changes, 17 in subject_resolver
937 12:19p 🔴 All 746 memory plugin tests pass after P1+P2 fixes
S90 All 746 memory plugin tests pass after P1+P2 fixes (May 11 at 12:19 PM)

Access 1809k tokens of past work via get_observations([IDs]) or mem-search skill.
</claude-mem-context>