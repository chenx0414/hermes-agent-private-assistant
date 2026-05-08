# 动态记忆注入与语义召回真实 Hermes 链路验证 Spec

## 1. 背景

`personal_assistant` 记忆系统已经完成了以下能力：

```text
跨会话身份解析
  -> 同一个 owner 跨 session 复用同一个 app_users 和 primary person

结构化记忆流检索
  -> owner / person / relation / category / stream / version 过滤

FTS5 全文召回
  -> 本地全文索引和 CJK n-gram 召回

人物别名与关系别名解析
  -> 女朋友 / 对象 / Emma / 小陈 / colleague 等称呼映射到 person

自动记忆增强
  -> sync_turn() 能从自然聊天中抽取 person_name / relation / category

动态记忆注入
  -> prefetch() 在每轮对话前临时注入相关记忆

语义召回
  -> memory_embeddings 为 current memory 提供 embedding 召回
```

单元测试已经能证明 provider 内部的写入、检索、注入链路工作。但是私人助理最终运行在真实 Hermes 对话循环中，关键路径不是单独调用 provider，而是：

```text
AIAgent.run_conversation()
  -> MemoryManager.prefetch_all(original_user_message)
  -> PersonalAssistantProvider.prefetch(query)
  -> MemoryInjectionManager
  -> MemoryQueryResolver
  -> MemoryRetriever
  -> FTS / semantic / structured fusion
  -> build_memory_context_block(raw_context)
  -> 只追加到本轮 api_messages 的当前 user message
  -> LLM 看到相关记忆上下文
  -> 最终回答
  -> MemoryManager.sync_all(user, assistant)
  -> PersonalAssistantProvider.sync_turn()
  -> learning 自动抽取事实
  -> memory_streams / memory_versions / FTS / semantic index 同步
```

本 spec 的目标是定义一套真实 Hermes 链路验证，确认这些能力在 AIAgent 真实调用路径中可靠闭合。

---

## 2. 一句话目标

建立一套可重复执行的真实链路 smoke / integration 验证：

```text
真实 Hermes 配置
  -> AIAgent 初始化 personal_assistant provider
  -> 对话中写入多人物记忆
  -> 写入同步 memory_streams / FTS / semantic index
  -> 后续对话通过 prefetch 动态注入结构化 / FTS / semantic 召回结果
  -> 注入只存在于本轮 API 请求，不污染 session history
```

验证重点不是“provider 方法能否单独返回”，而是：

```text
Hermes 真实入口能否让模型在普通对话中自动用上记忆。
```

---

## 3. 非目标

本阶段不做：

1. 新增向量数据库。
2. 更换 embedding 算法。
3. 新增复杂 LLM query rewriting。
4. 新增历史版本语义召回。
5. 修改 `run_agent.py` 主注入机制。
6. 修改 system prompt 动态内容。
7. 把 memory context 持久化进 session messages。
8. 在真实外部 embedding provider 上跑默认 CI。
9. 依赖真实 LLM 判断答案质量作为唯一断言。
10. 把 smoke 写成会污染用户真实 `~/.hermes` 的脚本。

可以增加测试辅助工具、测试 fixture、轻量 smoke 脚本，但必须保持 hermetic、可重复、可在无真实 API key 时降级。

---

## 4. 真实链路说明

### 4.1 AIAgent 初始化 memory provider

真实 Hermes 入口在：

```text
run_agent.py
```

初始化时会读取配置中的 memory provider，并构造：

```text
MemoryManager
  -> BuiltinMemoryProvider
  -> PersonalAssistantProvider
```

验收必须证明：

```text
agent._memory_manager is not None
manager.has_tool("personal_assistant") == True
personal_assistant provider 已初始化
provider._injection_manager is not None
provider._search_index_available 可按环境启用
provider._semantic_index_available 可按环境启用
```

### 4.2 每轮动态注入位置

真实注入发生在 `run_conversation()` 的 API call 前：

```text
MemoryManager.prefetch_all(original_user_message)
  -> raw context
  -> build_memory_context_block(raw context)
  -> append 到 api_messages[current_turn_user_idx]["content"]
```

关键性质：

1. 使用 `original_user_message`，不是已经被 skill 或其他插件扩展过的消息。
2. prefetch 每轮只算一次，并在 tool loop 中复用。
3. 只修改 `api_messages` 副本。
4. 不修改 `messages` 原始历史。
5. 不破坏 prompt cache。
6. provider 返回的是未包裹纯文本，统一由 `build_memory_context_block()` 加 `<memory-context>`。

### 4.3 每轮写入同步位置

真实写入发生在回答完成后：

```text
run_conversation()
  -> _sync_external_memory_for_turn(original_user_message, final_response)
  -> MemoryManager.sync_all(user, assistant)
  -> PersonalAssistantProvider.sync_turn()
```

`sync_turn()` 应完成：

```text
learning.extract_facts_from_text()
  -> IdentityResolver / alias resolver
  -> memory_streams / memory_versions 写入
  -> FTS upsert
  -> semantic upsert
```

验收必须覆盖：

1. 新事实会写入 current memory stream。
2. 多人物事实不会写到 Owner。
3. semantic index 在写入后有 active embedding。
4. remove/update 后派生索引同步删除或更新。

---

## 5. 验证环境

### 5.1 必须使用临时 HERMES_HOME

所有真实链路验证必须使用临时目录：

```bash
export HERMES_HOME="$(mktemp -d)"
```

禁止写入用户真实：

```text
~/.hermes/config.yaml
~/.hermes/plugins/personal_assistant/profile.db
~/.hermes/sessions
```

测试结束后可以删除临时目录。

### 5.2 最小配置

测试应生成临时 config：

```yaml
memory:
  provider: personal_assistant
```

如果需要启用 semantic fake provider，使用环境变量：

```bash
HERMES_EMBEDDING_ENABLED=true
HERMES_EMBEDDING_PROVIDER=fake
```

真实 OpenAI-compatible provider 只在显式提供环境变量时运行：

```bash
HERMES_EMBEDDING_ENABLED=true
HERMES_EMBEDDING_PROVIDER=openai_compatible
HERMES_EMBEDDING_MODEL=<model>
HERMES_EMBEDDING_BASE_URL=<base-url>
HERMES_EMBEDDING_API_KEY_ENV=<env-var-name>
```

CI 默认只跑 fake provider。

### 5.3 测试 runner

所有测试使用仓库标准 runner：

```bash
scripts/run_tests.sh <test-path>
```

不要直接调用 `pytest` 作为最终验证命令。

---

## 6. 验证分层

### 6.1 Layer A: Provider smoke

目标：确认 provider 内部链路仍然通。

覆盖：

```text
PersonalAssistantProvider.initialize()
personal_assistant add/search/list/update/remove
prefetch()
sync_turn()
FTS index sync
semantic index sync
```

这一层已有大量测试，但需要保留以下回归断言：

```text
search("跟吃饭有关的偏好")
  -> 返回 女朋友 / interest / 女朋友喜欢日料
  -> match_reasons 包含 semantic
  -> semantic_score 为数值

prefetch("跟吃饭有关的偏好")
  -> 非空
  -> 包含 [女朋友 / interest] 女朋友喜欢日料
```

### 6.2 Layer B: MemoryManager smoke

目标：确认 provider 输出会经过 MemoryManager 正确包裹。

覆盖：

```text
MemoryManager.prefetch_all(query)
  -> 聚合 provider raw context

build_memory_context_block(raw_context)
  -> 生成 <memory-context> fenced block

sanitize_context()
  -> 去除 provider 意外返回的预包裹 context
```

必须断言：

```text
raw provider prefetch 不包含 <memory-context>
MemoryManager block 包含 <memory-context>
MemoryManager block 包含 System note
MemoryManager block 包含目标记忆
```

### 6.3 Layer C: AIAgent 注入 smoke

目标：确认真实 `run_conversation()` 会在 API 请求前注入记忆。

这一层应尽量避免真实 LLM，可以使用 mock client / fake completion client 捕获发送给模型的 `messages`。

推荐测试策略：

1. 构造临时 `HERMES_HOME` 和 config。
2. 初始化 `AIAgent(skip_memory=False, ...)`。
3. 通过 tool call 或 provider 预置记忆。
4. 运行一轮 `run_conversation("跟吃饭有关的偏好")`。
5. mock completion client 捕获第一次 API call 的 `messages`。
6. 断言当前 user message 包含 `<memory-context>` 和目标记忆。
7. 断言 agent 内部持久 `messages` 或 session DB 没有保存 `<memory-context>`。

必须断言：

```text
api_messages[current_user]["content"] contains "<memory-context>"
api_messages[current_user]["content"] contains "女朋友喜欢日料"
persisted conversation history does not contain "<memory-context>"
```

### 6.4 Layer D: AIAgent 写入 sync smoke

目标：确认真实 `run_conversation()` 结束后会触发自动记忆写入和索引同步。

推荐测试策略：

1. 使用 mock LLM 返回稳定回答，例如 `"好的，我记住了。"`
2. 用户输入：

```text
我女朋友喜欢日料。
```

3. `run_conversation()` 完成后，直接检查 provider DB。

必须断言：

```text
persons 中存在 女朋友 或对应 relation person
current_memory_versions 中存在 女朋友 / interest / 女朋友喜欢日料
memory_search_fts 中存在对应 stream
memory_embeddings 中存在对应 stream 的 active embedding
```

如果 semantic disabled：

```text
memory_embeddings 可以为空
但 run_conversation 不应失败
```

### 6.5 Layer E: 多轮 focus / 代词 smoke

目标：确认动态注入的 session focus 在真实对话中只用于代词/追问，不污染普通查询。

场景：

```text
预置：
  Emma / project / Emma is working on backend
  女朋友 / interest / 女朋友喜欢日料

Turn 1:
  用户：Emma 最近在做什么？
  期望注入：Emma project

Turn 2:
  用户：她进展怎么样？
  期望注入：Emma project

Turn 3:
  用户：今天天气怎么样？
  期望：不注入 Emma project
```

必须断言：

```text
Turn 2 代词 query 使用上轮 Emma focus
Turn 3 普通天气 query 不继承 Emma focus
```

### 6.6 Layer F: 降级 smoke

目标：确认 semantic 不可用时不影响结构化和 FTS 能力。

场景：

```text
HERMES_EMBEDDING_ENABLED=false
```

必须断言：

```text
provider 初始化成功
add/search/prefetch 不抛异常
结构化查询 "女朋友喜欢什么" 仍能注入
semantic-only query "跟吃饭有关的偏好" 可以为空，但不能报错
```

---

## 7. 推荐新增测试文件

### 7.1 Provider 层补强

```text
tests/plugins/memory/test_personal_assistant_semantic_hermes_smoke.py
```

建议测试：

```text
test_prefetch_semantic_result_has_score_and_context()
test_semantic_disabled_gracefully_degrades()
test_update_refreshes_semantic_current_memory()
test_remove_deletes_semantic_embedding()
```

### 7.2 MemoryManager 层

```text
tests/agent/test_personal_assistant_memory_injection_integration.py
```

建议测试：

```text
test_memory_manager_wraps_personal_assistant_prefetch()
test_memory_context_block_strips_prewrapped_provider_context()
test_memory_manager_continues_when_personal_assistant_prefetch_fails()
```

### 7.3 AIAgent 层

```text
tests/agent/test_personal_assistant_aigent_semantic_memory.py
```

建议测试：

```text
test_aigent_injects_semantic_memory_into_current_api_message_only()
test_aigent_sync_turn_creates_person_memory_and_semantic_embedding()
test_aigent_pronoun_followup_uses_session_focus()
test_aigent_generic_query_does_not_inject_stale_focus()
test_aigent_semantic_disabled_does_not_break_turn()
```

---

## 8. 推荐 smoke 脚本

可以新增一个只用于本地验证的脚本：

```text
scripts/smoke_personal_assistant_semantic_memory.py
```

脚本职责：

1. 创建临时 `HERMES_HOME`。
2. 写入最小 `config.yaml`。
3. 启用 fake semantic provider。
4. 初始化 `PersonalAssistantProvider` 或 `AIAgent`。
5. 写入固定记忆集。
6. 执行固定 query。
7. 打印结构化结果。
8. 用 assert 失败退出。

固定记忆集：

```text
Owner / interest:
  我喜欢摄影

女朋友 / interest:
  女朋友喜欢日料

Emma / project:
  Emma is working on backend

Owner -> Emma / relationship:
  colleague
```

固定 query：

```text
女朋友喜欢吃什么
  -> structured / FTS 命中 女朋友喜欢日料

跟吃饭有关的偏好
  -> semantic 命中 女朋友喜欢日料

Emma 最近在做什么
  -> alias/person + project 命中 Emma backend

她进展怎么样
  -> session focus 命中 Emma backend

What is the weather?
  -> 不注入
```

脚本不应该访问真实网络。

---

## 9. 真实 OpenAI-compatible provider 验证

真实 provider 验证不进入默认 CI，但需要有手动命令说明。

### 9.1 前置条件

```bash
export HERMES_EMBEDDING_ENABLED=true
export HERMES_EMBEDDING_PROVIDER=openai_compatible
export HERMES_EMBEDDING_MODEL=<embedding-model>
export HERMES_EMBEDDING_BASE_URL=<openai-compatible-base-url>
export HERMES_EMBEDDING_API_KEY_ENV=HERMES_TEST_EMBEDDING_API_KEY
export HERMES_TEST_EMBEDDING_API_KEY=<redacted>
```

注意：

1. 不要在日志中打印真实 key。
2. 不要把真实 key 写入测试 fixture。
3. 如果 env 缺失，测试应 `skip`。

### 9.2 手动验证 query

```text
上次说的那个记忆项目
  -> Hermes / memory project / personal assistant project

她最近在忙什么
  -> 最近 focus 的 person project

跟吃饭有关的偏好
  -> food preferences

职业方向有什么变化
  -> career stream

那个客户评估的系统
  -> client project stream
```

### 9.3 真实 provider 通过标准

```text
embedding 写入成功
semantic_score 出现在 search payload
prefetch 能注入 semantic-only 命中的记忆
generic query 不注入
禁用或配置错误时降级为结构化/FTS，不中断对话
```

---

## 10. 数据库断言

真实链路验证需要检查 SQLite 派生索引。

### 10.1 current memory

```sql
SELECT subject_display_name, category_code, summary
FROM current_memory_versions
WHERE owner_user_id = ?
ORDER BY stream_id;
```

期望：

```text
Owner / interest / 我喜欢摄影
女朋友 / interest / 女朋友喜欢日料
Emma / project / Emma is working on backend
```

### 10.2 FTS

```sql
SELECT stream_id, version_id, subject_name, category_code
FROM memory_search_fts
ORDER BY stream_id;
```

期望：

```text
每个 current memory 至少有对应 FTS row
update 后旧文本不再 current 命中
remove 后 FTS row 被删除
```

### 10.3 semantic

```sql
SELECT stream_id, version_id, provider, model, dim, status
FROM memory_embeddings
WHERE status = 'active'
ORDER BY stream_id;
```

期望：

```text
semantic enabled 时 current memory 有 active embedding
provider/model/dim 与配置一致
update 后 version_id 指向 current version
remove 后无 active embedding
semantic disabled 时可以无表或无 active row，但功能降级正常
```

---

## 11. API message 注入断言

真实 AIAgent 测试不要只看最终回答。最终回答依赖 LLM，不稳定。

应该捕获发给模型的请求 messages，并断言：

```text
current user message:
  原始用户内容
  <memory-context>
  [System note: ...]
  Relevant memories:
  - [女朋友 / interest] 女朋友喜欢日料
  </memory-context>
```

同时断言：

```text
agent 内部原始 messages 不包含 <memory-context>
session DB 持久化内容不包含 <memory-context>
assistant final_response 不会把 memory-context 原样泄漏给用户
```

如果使用 streaming，还需要确认：

```text
StreamingContextScrubber 不会泄漏 <memory-context> 内容
```

---

## 12. 关键回归场景

### 12.1 semantic-only 注入

```text
记忆：女朋友喜欢日料
查询：跟吃饭有关的偏好
期望：
  search -> semantic match
  semantic_score >= injection_min_similarity
  prefetch -> 注入女朋友日料
```

### 12.2 generic query 不注入

```text
查询：
  What is the weather?
  How are you?
  Can you help me?
  你能帮我吗？
  请帮我写个脚本

期望：
  prefetch -> ""
```

### 12.3 help + memory intent 允许注入

```text
查询：
  帮我查一下女朋友喜欢什么
  请帮我看看 Emma 在做什么

期望：
  去掉 help 前缀后解析
  注入正确 person 的记忆
  不被 "我" 错解析到 Owner
```

### 12.4 session focus 不污染

```text
Turn 1: Emma 最近在做什么？
Turn 2: 她呢？
Turn 3: What is the weather?

期望：
  Turn 2 使用 Emma focus
  Turn 3 不使用 Emma focus
```

### 12.5 stale current 防护

```text
先记录：女朋友喜欢日料
更新为：女朋友喜欢火锅
查询：日料

期望：
  current search 不返回火锅记忆
  semantic/FTS/title/summary/content 都不能因旧版本误召回 current
```

### 12.6 多人物边界

```text
Owner: 我喜欢摄影
女朋友: 女朋友喜欢日料
Emma: Emma is working on backend

查询：Emma 在做什么
期望：
  只注入 Emma project
  不注入女朋友兴趣
  不注入 Owner 兴趣
```

---

## 13. 实施阶段

### Phase 1: 写 provider / MemoryManager smoke 测试

目标：

```text
锁住 semantic-only prefetch、semantic_score payload、memory-context 包裹。
```

任务：

1. 新增或补强 provider 真实断言。
2. 新增 MemoryManager prefetch 包裹测试。
3. 确认 provider raw context 不自带 `<memory-context>`。

验收：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_semantic_injection_fixes.py \
  tests/agent/test_memory_provider.py
```

### Phase 2: 写 AIAgent API message 注入测试

目标：

```text
证明 run_conversation() 会把 memory-context 注入到本轮 API message。
```

任务：

1. 构造 fake / mock completion client。
2. 捕获发送给模型的 `messages`。
3. 断言当前 user message 包含 memory context。
4. 断言持久 messages 不包含 memory context。

验收：

```bash
scripts/run_tests.sh tests/agent/test_personal_assistant_aigent_semantic_memory.py
```

### Phase 3: 写真实写入 sync 测试

目标：

```text
证明 run_conversation() 完成后会通过 sync_turn() 写入记忆并同步索引。
```

任务：

1. mock LLM 返回固定回答。
2. 输入多人物事实。
3. 检查 SQLite current memory、FTS、semantic。

验收：

```text
current_memory_versions 有目标记忆
memory_search_fts 有目标 row
memory_embeddings 有 active embedding
```

### Phase 4: 写多轮 focus / generic query 测试

目标：

```text
证明 session focus 只服务代词追问，不污染普通 query。
```

任务：

1. 同一个 session 连续调用 prefetch 或 run_conversation。
2. 验证 Emma focus。
3. 验证 weather/help query 不注入。

### Phase 5: 增加本地 smoke 脚本和文档命令

目标：

```text
提供开发者可一键跑的真实链路 smoke。
```

任务：

1. 新增 `scripts/smoke_personal_assistant_semantic_memory.py`。
2. 输出每个 query 的 search result 和 prefetch context。
3. 使用 assert 失败退出。
4. README 或 spec 中记录执行命令。

---

## 14. 验收清单

本阶段完成时必须满足：

```text
[ ] 临时 HERMES_HOME，不污染真实用户数据
[ ] AIAgent 能加载 personal_assistant provider
[ ] manager.has_tool("personal_assistant") 为 True
[ ] run_conversation API messages 中出现 memory-context
[ ] memory-context 包含 semantic-only 召回结果
[ ] 原始 session history 不保存 memory-context
[ ] sync_turn 写入多人物记忆
[ ] 写入后 FTS index 同步
[ ] 写入后 semantic index 同步
[ ] update/remove 后派生索引不返回旧 current memory
[ ] generic query 不注入
[ ] help + memory intent query 正确注入
[ ] session focus 只应用于代词/追问
[ ] semantic disabled 时降级正常
[ ] fake provider 测试进入默认 CI
[ ] real OpenAI-compatible provider 验证可手动运行且缺 key 时 skip
```

---

## 15. 推荐最终测试命令

语义和动态注入相关：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_semantic_bugs.py \
  tests/plugins/memory/test_personal_assistant_semantic_injection_fixes.py \
  tests/plugins/memory/test_personal_assistant_semantic_schema.py \
  tests/plugins/memory/test_personal_assistant_semantic_index.py \
  tests/plugins/memory/test_personal_assistant_semantic_provider.py \
  tests/plugins/memory/test_personal_assistant_semantic_e2e.py
```

新增 Hermes 真实链路测试：

```bash
scripts/run_tests.sh \
  tests/agent/test_personal_assistant_memory_injection_integration.py \
  tests/agent/test_personal_assistant_aigent_semantic_memory.py
```

memory 子集回归：

```bash
scripts/run_tests.sh tests/plugins/memory/ tests/agent/test_memory_provider.py
```

如果修改了 `run_agent.py` 或 MemoryManager：

```bash
scripts/run_tests.sh tests/agent/
```

---

## 16. 成功标准

本阶段真正完成的标准不是“新增测试通过”，而是：

```text
在真实 Hermes 对话链路中：
  用户说普通话或英文自然问题
  Hermes 能从 personal_assistant 记忆流中召回相关 current memory
  结构化、FTS、semantic 三类候选能融合
  动态注入只影响当前模型请求
  自动记忆写入能同步派生索引
  错误配置或无 embedding provider 时系统继续可用
```

最关键的端到端例子：

```text
用户先说：
  我女朋友喜欢日料。

后续新一轮问：
  跟吃饭有关的偏好是什么？

真实 API message 中应包含：
  <memory-context>
  ...
  Relevant memories:
  - [女朋友 / interest] 女朋友喜欢日料
  </memory-context>

最终持久会话历史中不应包含：
  <memory-context>
```

