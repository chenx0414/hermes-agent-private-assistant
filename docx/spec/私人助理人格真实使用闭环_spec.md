# 私人助理人格真实使用闭环 Spec

## 1. 背景

`personal_assistant` 已经具备人格系统的核心底座：

```text
共享记忆库
  -> memory_streams / memory_versions
  -> persons / person_aliases
  -> memory_subjects
  -> FTS / semantic index

人格系统
  -> builtin personas: ai_companion / life_manager / intern
  -> default persona
  -> session persona
  -> persona prompt block
  -> persona baseline memory
  -> persona-aware prefetch ranking
  -> persona-aware opportunity wording
```

当前剩余的问题不再是“有没有人格能力”，而是：

```text
用户如何在真实 Hermes 会话里稳定、可见、可控地使用人格。
```

也就是说，下一阶段目标不是继续扩展新人格，而是把人格系统从 provider/plugin 层能力推进到真实 Hermes 使用闭环：

```text
用户在 Hermes 会话中选择人格
  -> 下个 session 或当前 session 生效
  -> system prompt 明确注入人格
  -> memory prefetch 使用人格权重
  -> opportunity suggestion 使用人格权重和语气
  -> 用户能查看当前人格状态
  -> 用户能修改人格风格
  -> 测试能验证真实 AIAgent API messages
```

---

## 2. 一句话目标

为 Hermes 增加人格系统的真实使用入口和端到端验证，使用户可以在真实 CLI/session 中通过 `/persona` 管理当前人格，并确保 `AIAgent.run_conversation()` 的真实 API messages 包含正确的人格 prompt、人格 baseline memory、persona-aware dynamic memory injection，同时不破坏 prompt cache 和历史消息持久化。

---

## 3. 非目标

本阶段不做以下内容：

1. 不新增第四种人格。
2. 不重构记忆 schema。
3. 不改变所有记忆共享一套 `memory_streams / memory_versions` 的设计。
4. 不让不同人格拥有独立数据库。
5. 不让人格切换默认立即改写当前已缓存的 system prompt。
6. 不做 persona-aware learning 的复杂策略增强。
7. 不引入新的向量召回能力。
8. 不让 `/persona` 绕过 provider 的已有 `persona_*` tool action。

本阶段只做：

```text
入口
  + 可见状态
  + cache-aware 生效策略
  + AIAgent 真实链路验证
  + smoke 脚本
  + 文档/skill 提示更新
```

---

## 4. 核心原则

### 4.1 Cache-aware 默认策略

Hermes 明确要求：

```text
Do NOT alter past context mid-conversation.
Do NOT reload memories or rebuild system prompts mid-conversation.
The ONLY time we alter context is during context compression.
```

因此人格切换必须遵循：

```text
默认：
  /persona set intern
    -> 写入 default 或 next-session preference
    -> 下个 session 生效
    -> 不改当前 session 已构造的 system prompt

显式 session：
  /persona set intern --session <session_id>
    -> 设置指定 session persona
    -> 如果该 session 尚未开始，启动时生效
    -> 如果当前 session 已经开始，提示“下轮/下会话生效”，不静默破坏缓存

显式 now：
  /persona set intern --now
    -> MVP 不支持
    -> 返回 cache_unsafe_not_supported
    -> 提示用户开启新 session
```

### 4.2 Provider 是唯一人格状态源

CLI slash command 不直接写数据库。

所有人格状态读写都应通过：

```text
PersonalAssistantProvider.handle_tool_call("memory", {
  "action": "persona_*",
  ...
})
```

这样可以复用：

```text
persona_list
persona_get
persona_set
persona_update_style
persona_preview
```

### 4.3 Slash command 是用户入口，不是第二套人格系统

新增 `/persona` 只是 Hermes CLI 的会话入口，底层仍调用 `personal_assistant` provider。

正确关系：

```text
HermesCLI /persona
  -> MemoryManager
  -> active provider personal_assistant
  -> provider.handle_tool_call("memory", persona action)
```

错误关系：

```text
HermesCLI /persona
  -> 直接 import PersonaRepository
  -> 直接写 SQLite
```

### 4.4 人格状态必须可见

用户需要知道当前会话到底是什么人格、为什么注入了某类记忆。

至少提供：

```text
/persona
/persona get
/persona status
```

输出示例：

```text
Current persona: intern
Scope: session
Session id: abc123
Style:
  tone: concise
  initiative: medium
Memory focus:
  project: high
  tool_habit: high
  workflow: high
  emotion: low
Effective next session: true
```

### 4.5 注入块是 ephemeral

人格和记忆注入只能进入本轮 API messages 的 copy，不应写回 session history。

必须继续满足：

```text
api_messages:
  user content contains <memory-context>
  or system message contains <persona-context>

persisted result["messages"]:
  must not contain <memory-context>
  must not contain injected memory block
```

---

## 5. 用户体验设计

### 5.1 `/persona` 命令总览

新增 Hermes slash command：

```text
/persona
/persona list
/persona get [persona_key]
/persona status
/persona set <persona_key> [--default|--session|--next] [--now]
/persona style <persona_key> [--tone ...] [--verbosity ...] [--initiative ...] [--user-address ...] [--closeness ...]
/persona preview <persona_key> [--limit N]
```

推荐语义：

```text
/persona
  -> 等同 /persona status

/persona list
  -> 列出 builtin + custom/overridden personas

/persona get intern
  -> 查看 intern 定义和当前 style override

/persona status
  -> 查看当前 session effective persona

/persona set intern
  -> 设置 default persona，下个 session 生效

/persona set intern --next
  -> 设置 next_session persona，仅下个 session 生效

/persona set intern --session
  -> 设置当前 session persona，但如果当前 session 已开始，提示需要新 session 或 next turn policy

/persona set intern --now
  -> MVP 返回不支持，避免破坏 prompt cache

/persona style ai_companion --tone 温柔 --user-address 阿策
  -> 写入 style override

/persona preview intern
  -> 预览 session start prompt + baseline memories
```

### 5.2 命令输出风格

CLI 输出保持简洁、可复制、非营销化。

成功示例：

```text
Persona updated

persona: intern
scope: default
effective: next session

This does not change the current cached prompt. Start a new session to use it.
```

当前状态示例：

```text
Current persona

persona: ai_companion
source: session
session_id: abc123
effective_now: true

style:
  tone: warm
  verbosity: medium
  initiative: medium
  user_address: 阿策

memory focus:
  emotion: high
  daily_share: high
  preference: high
  project: low
```

错误示例：

```text
Persona not found: coach

Available personas:
- ai_companion
- life_manager
- intern
```

Cache unsafe 示例：

```text
Cannot apply persona immediately in the current session.

Reason: changing persona would alter the active system prompt and break prompt-cache assumptions.

Use:
  /persona set intern --next
  /new
```

---

## 6. 需要改动的文件

### 6.1 `hermes_cli/commands.py`

新增 slash command registry：

```python
CommandDef(
    "persona",
    "Manage personal assistant persona",
    "Configuration",
    aliases=("personality",),
    args_hint="[list|get|status|set|style|preview] ...",
)
```

要求：

1. CLI help 能显示 `/persona`。
2. autocomplete 能识别 `/persona`。
3. gateway known commands 如按 registry 自动生成，则无需单独修改。
4. 若 gateway 不支持该命令，本阶段可标记 `cli_only=True`，避免消息平台误触发。

### 6.2 `cli.py`

在 `HermesCLI.process_command()` 增加：

```python
elif canonical == "persona":
    self._handle_persona_command(cmd_original)
```

新增 handler：

```python
def _handle_persona_command(self, command: str) -> None:
    ...
```

职责：

1. 解析 slash command 参数。
2. 获取 active MemoryManager。
3. 确认 active provider 是 `personal_assistant` 或至少存在 `personal_assistant` tool。
4. 调用 provider `handle_tool_call("memory", ...)`。
5. 将 JSON 结果格式化为 Rich/text 输出。
6. 不直接写数据库。

### 6.3 `agent/memory_manager.py`

如当前没有统一 provider tool-call 入口，需要新增或复用：

```python
def call_provider_tool(self, provider_name: str, tool_name: str, args: dict) -> str:
    ...
```

或更具体：

```python
def call_memory_action(self, provider_name: str, action: str, args: dict) -> dict:
    ...
```

要求：

1. 只调用已加载 provider。
2. provider 不存在时返回明确错误。
3. provider 不支持 tool call 时返回明确错误。
4. 不吞异常；错误信息对用户友好，日志保留细节。

如果已有等价方法，优先复用，不新增重复 API。

### 6.4 `plugins/memory/personal_assistant/provider.py`

检查并补齐以下 action 返回字段：

```text
persona_list
persona_get
persona_set
persona_update_style
persona_preview
persona_status   # 新增，推荐
```

新增 `persona_status`：

输入：

```json
{
  "action": "persona_status",
  "session_id": "abc123",
  "include_weights": true,
  "include_style": true
}
```

输出：

```json
{
  "success": true,
  "persona_key": "intern",
  "source": "session",
  "session_id": "abc123",
  "effective_now": true,
  "style": {
    "tone": "concise",
    "verbosity": "low",
    "initiative": "medium"
  },
  "memory_focus": {
    "project": "high",
    "tool_habit": "high",
    "workflow": "high",
    "emotion": "low"
  },
  "prompt_cache_note": "Persona changes apply next session unless explicitly supported."
}
```

必须继续支持：

```text
persona_scope: default | session | next_session
```

不要重新引入旧字段：

```text
scope: default | session
```

### 6.5 `plugins/memory/personal_assistant/cli.py`

现有 plugin CLI 仍保留：

```text
hermes personal_assistant persona ...
```

本阶段不删除它。

但应保证 slash command 和 plugin CLI 共用相同 action 参数：

```text
persona_scope
session_id
persona_key
style
```

不要出现：

```text
plugin CLI 用 persona_scope
slash command 用 scope
```

### 6.6 `run_agent.py`

需要验证而非一定修改：

1. `AIAgent.__init__` 是否把 `session_id` 正确传给 `MemoryManager`。
2. `AIAgent.run_conversation()` 是否在构造 system prompt 时使用 `MemoryManager.system_prompt_block()`。
3. `run_conversation()` 是否在 per-turn 调用 `MemoryManager.prefetch()`。
4. 注入内容是否只进入 API messages copy。

如现有链路已经满足，则只补测试。

如链路缺口存在，需要最小修改：

```text
AIAgent
  -> MemoryManager(session_id=self.session_id)
  -> system prompt includes memory_manager.system_prompt_block()
  -> before LLM call: build_memory_context_block(prefetch(user_message))
```

### 6.7 `scripts/`

新增：

```text
scripts/smoke_personal_assistant_persona_hermes_flow.py
```

职责：

1. 使用 temp `HERMES_HOME`。
2. 写入 config：

```yaml
memory:
  provider: personal_assistant
```

3. 初始化 AIAgent。
4. 注入几条测试记忆。
5. 设置不同 persona。
6. 捕获 mock completion API messages。
7. 验证人格 prompt 和动态注入。

---

## 7. Slash Command 解析规则

### 7.1 参数解析方式

推荐用 `shlex.split()` 解析 command body：

```text
/persona set intern --next
```

解析为：

```python
["set", "intern", "--next"]
```

避免手写脆弱 split。

### 7.2 子命令映射

```text
no args
  -> status

list
  -> persona_list

get [persona_key]
  -> persona_get

status
  -> persona_status

set <persona_key>
  -> persona_set

style <persona_key> ...
  -> persona_update_style

preview <persona_key>
  -> persona_preview
```

### 7.3 `set` 作用域规则

输入：

```text
/persona set intern
```

行为：

```json
{
  "action": "persona_set",
  "persona_key": "intern",
  "persona_scope": "default",
  "apply_now": false
}
```

输入：

```text
/persona set intern --next
```

行为：

```json
{
  "action": "persona_set",
  "persona_key": "intern",
  "persona_scope": "next_session",
  "apply_now": false
}
```

输入：

```text
/persona set intern --session
```

行为：

```json
{
  "action": "persona_set",
  "persona_key": "intern",
  "persona_scope": "session",
  "session_id": "<current_session_id>",
  "apply_now": false
}
```

输入：

```text
/persona set intern --now
```

MVP 行为：

```json
{
  "success": false,
  "error": "unsupported_apply_now",
  "message": "Apply-now not supported in MVP. Start a new session."
}
```

### 7.4 `style` 参数规则

支持：

```text
--tone
--verbosity
--initiative
--user-address
--closeness
```

示例：

```text
/persona style ai_companion --tone 温柔 --user-address 阿策 --closeness high
```

行为：

```json
{
  "action": "persona_update_style",
  "persona_key": "ai_companion",
  "style": {
    "tone": "温柔",
    "user_address": "阿策",
    "closeness": "high"
  }
}
```

不支持的字段返回明确错误，不默默忽略。

---

## 8. 数据流

### 8.1 查看当前人格

```text
User:
  /persona

HermesCLI:
  process_command()
  -> _handle_persona_command()
  -> memory_manager.call_memory_action(
       provider_name="personal_assistant",
       action="persona_status",
       args={"session_id": current_session_id}
     )

PersonalAssistantProvider:
  _action_persona_status()
  -> owner_user_id
  -> session persona
  -> default persona
  -> style override
  -> profile policy weights

HermesCLI:
  render status
```

### 8.2 设置下个 session 人格

```text
User:
  /persona set intern --next

HermesCLI:
  parse args
  -> provider persona_set(persona_scope="next_session")

Provider:
  validate persona exists
  -> write session/default preference according to scope
  -> return success + effective note

HermesCLI:
  print "effective next session"
```

### 8.3 Session start prompt

```text
AIAgent init:
  session_id = ...
  memory_manager = MemoryManager(..., session_id=session_id)

run_conversation first turn:
  memory_manager.system_prompt_block()
    -> personal_assistant.system_prompt_block()
      -> resolve effective persona
      -> build <persona-context>
      -> build <persona-baseline-memory>

API messages:
  system message includes persona block
```

### 8.4 Per-turn dynamic injection

```text
User:
  "这个 repo 怎么跑测试"

AIAgent:
  memory_manager.prefetch(query, session_id)

PersonalAssistantProvider:
  resolve effective persona = intern
  -> prefetch(query)
  -> MemoryInjectionManager.configure_for_persona(...)
  -> retriever results weighted toward project/tool/workflow
  -> opportunity suggestion wording uses intern

MemoryManager:
  build_memory_context_block(raw_context)

API messages:
  user message copy includes <memory-context>

Persisted history:
  no memory-context
```

---

## 9. Testing Plan

必须使用：

```bash
scripts/run_tests.sh <test paths>
```

不要直接调用 `pytest`。

### 9.1 Unit tests: slash command parsing

新增：

```text
tests/hermes_cli/test_persona_slash_command.py
```

覆盖：

1. `/persona` -> status
2. `/persona status` -> persona_status
3. `/persona list` -> persona_list
4. `/persona get intern` -> persona_get
5. `/persona set intern` -> persona_set + `persona_scope=default`
6. `/persona set intern --next` -> `persona_scope=next_session`
7. `/persona set intern --session` -> `persona_scope=session`
8. `/persona set intern --now` -> `apply_now=true`
9. `/persona style ai_companion --tone 温柔 --user-address 阿策`
10. `/persona preview intern --limit 5`
11. unknown subcommand returns friendly error
12. missing persona key returns friendly error

断言重点：

```text
必须使用 persona_scope
不得使用 scope
```

### 9.2 Unit tests: provider `persona_status`

新增或扩展：

```text
tests/plugins/memory/test_personal_assistant_persona_provider.py
```

覆盖：

1. no session override -> returns default persona.
2. session override -> returns session persona.
3. style override -> included in status.
4. include weights -> returns memory_focus.
5. invalid session id -> falls back safely.
6. persona repo unavailable -> returns `persona_not_available`.

### 9.3 Integration tests: MemoryManager bridge

新增：

```text
tests/agent/test_memory_manager_persona_actions.py
```

覆盖：

1. MemoryManager can call active personal_assistant persona action.
2. inactive provider returns clear error.
3. provider exception does not crash CLI handler.
4. result JSON is preserved.

如果已有通用 provider tool bridge，则覆盖该桥。

### 9.4 CLI integration tests

新增：

```text
tests/hermes_cli/test_persona_command_integration.py
```

覆盖：

1. `CommandDef("persona")` exists in registry.
2. `resolve_command("persona") == "persona"`.
3. alias `personality` works.
4. `HermesCLI.process_command("/persona status")` calls handler.
5. handler renders current persona without crashing.
6. handler uses active MemoryManager/provider, not direct SQLite repository.

可使用 fake MemoryManager 捕获 action args。

### 9.5 AIAgent E2E tests

新增：

```text
tests/agent/test_personal_assistant_persona_hermes_flow.py
```

覆盖真实链路：

#### Test 1: config auto-load

```text
temp HERMES_HOME/config.yaml
memory.provider: personal_assistant

AIAgent(skip_memory=False)
  -> _memory_manager exists
  -> has provider personal_assistant
```

断言：

```python
any(p.name == "personal_assistant" for p in agent._memory_manager.providers)
```

#### Test 2: system prompt includes persona

设置 default persona = intern。

调用 `run_conversation()`，mock completion client 捕获 `api_messages`。

断言：

```text
system messages contain <persona-context>
system messages contain intern
system messages contain <persona-baseline-memory>
```

#### Test 3: dynamic injection uses persona focus

写入：

```text
[project] Hermes 使用 scripts/run_tests.sh
[emotion] 最近有点疲惫
```

设置 persona = intern。

用户问：

```text
这个 repo 怎么跑测试
```

断言 API user message 包含：

```text
scripts/run_tests.sh
```

不要求一定不包含 emotion，但 project 应排在前面或至少被注入。

#### Test 4: companion focus

设置 persona = ai_companion。

用户问：

```text
我最近状态怎么样
```

断言注入情绪/生活相关记忆。

#### Test 5: persisted messages not polluted

断言 `result["messages"]` 不包含：

```text
<memory-context>
<persona-baseline-memory>
```

如 system prompt 持久化结构包含 persona block，需要明确区分：

```text
system prompt may include persona
conversation history must not persist per-turn memory-context
```

### 9.6 Smoke script

新增：

```text
scripts/smoke_personal_assistant_persona_hermes_flow.py
```

必须输出：

```text
Personal Assistant Persona Hermes Flow Smoke

[1] config auto-load
[2] default persona status
[3] set intern persona
[4] system prompt contains intern
[5] intern injects project memory
[6] set ai_companion persona
[7] companion injects emotion/life memory
[8] style override appears in prompt
[9] no memory-context persisted
[10] cache unsafe --now rejected

Smoke Test Results: 10/10 passed
```

脚本必须：

1. 使用 temp `HERMES_HOME`。
2. 不写入真实 `~/.hermes`。
3. 不依赖真实 API key。
4. 使用 mock completion client。
5. 失败时打印具体断言。

---

## 10. 验收标准

本阶段完成必须满足以下标准。

### 10.1 功能验收

1. `/persona` 在 Hermes CLI 中可用。
2. `/persona list` 能列出 `ai_companion / life_manager / intern`。
3. `/persona status` 能显示当前 effective persona、来源、session id、style、memory focus。
4. `/persona set intern` 使用 `persona_scope=default`，不再使用旧 `scope`。
5. `/persona set intern --next` 使用 `persona_scope=next_session`。
6. `/persona set intern --session` 使用当前 session id。
7. `/persona set intern --now` 在 MVP 中明确拒绝，不破坏 prompt cache。
8. `/persona style ai_companion --tone ... --user-address ...` 能写入 style override。
9. `/persona preview intern` 能展示 persona prompt 预览和 baseline memory。
10. 不启用 `personal_assistant` provider 时，`/persona` 返回明确错误，不崩溃。

### 10.2 真实链路验收

1. `AIAgent(skip_memory=False)` 能从 `HERMES_HOME/config.yaml` 自动加载 `personal_assistant`。
2. `run_conversation()` 的 API system messages 包含 `<persona-context>`。
3. `run_conversation()` 的 API system messages 包含当前 persona key。
4. `run_conversation()` 的 API system messages 包含 `<persona-baseline-memory>`。
5. `run_conversation()` 的 API user message copy 可包含 `<memory-context>`。
6. `result["messages"]` 不持久化 per-turn `<memory-context>`。
7. intern persona 查询项目/测试问题时优先注入 project/tool/workflow 记忆。
8. ai_companion persona 查询生活/状态问题时优先注入 emotion/daily/preference 记忆。
9. life_manager persona 查询安排/习惯/提醒时优先注入 schedule/habit/task 记忆。
10. opportunity suggestion 文案随 persona 改变。

### 10.3 测试验收

必须通过：

```bash
scripts/run_tests.sh \
  tests/hermes_cli/test_persona_slash_command.py \
  tests/hermes_cli/test_persona_command_integration.py \
  tests/agent/test_memory_manager_persona_actions.py \
  tests/agent/test_personal_assistant_persona_hermes_flow.py \
  tests/plugins/memory/test_personal_assistant_persona_provider.py \
  tests/plugins/memory/test_personal_assistant_persona_injection.py \
  tests/plugins/memory/test_personal_assistant_persona_opportunities.py
```

必须通过：

```bash
python3 scripts/smoke_personal_assistant_persona_hermes_flow.py
```

建议额外跑：

```bash
scripts/run_tests.sh tests/agent/test_memory_provider.py
scripts/run_tests.sh tests/plugins/memory/
```

### 10.4 安全与隔离验收

1. 测试不得写入真实 `~/.hermes`。
2. smoke 使用 temp `HERMES_HOME`。
3. 不需要真实 API key。
4. 不输出敏感环境变量。
5. 不硬编码 `~/.hermes`，使用 `get_hermes_home()`。
6. slash command 不直接写 SQLite。

### 10.5 回归防线

必须防止以下历史问题回归：

1. `persona_set` schema 不得再次复用 `scope`，必须使用 `persona_scope`。
2. session persona 不得误写成 default persona。
3. invalid persona 不得被接受。
4. opportunity persona weighting 必须发生在选择 contextual suggestion 前。
5. persona subject_kind/category weights 必须影响 injection sorting。
6. dynamic memory injection 不得污染 persisted messages。
7. generic query 不得因为 persona focus 注入无关记忆。
8. smoke 测试不得使用旧字段导致假绿。
9. 排序测试不得用 `if len(results) >= 2` 静默跳过关键断言。
10. `/persona --now` 不得静默破坏 prompt cache。

---

## 11. 推荐实现顺序

### Phase 1: Provider status action

1. 新增 `persona_status` action。
2. 补 provider tests。
3. 确认输出 effective persona / source / style / memory_focus。

### Phase 2: MemoryManager action bridge

1. 新增或复用 provider action bridge。
2. 补 MemoryManager tests。
3. 保证 CLI 不直接访问 provider 私有字段。

### Phase 3: Hermes slash command

1. 注册 `/persona`。
2. 实现 parser + handler。
3. 补 command registry / handler tests。
4. 验证 `persona_scope` 参数。

### Phase 4: AIAgent real flow tests

1. 补 config auto-load test。
2. 补 `run_conversation()` API message capture。
3. 验证 persona prompt / dynamic injection / no persisted pollution。

### Phase 5: Smoke script

1. 新增真实链路 smoke。
2. 用 temp `HERMES_HOME`。
3. 覆盖 10 个关键断言。

### Phase 6: Documentation and skill update

1. 更新 personal assistant skill，指导 Hermes 优先使用 `/persona` 和 memory provider。
2. 更新相关 README 或 docx 说明。
3. 不重复大段 spec，只写用户使用入口和注意事项。

---

## 12. 最终完成定义

当以下全部成立时，本阶段完成：

```text
用户可以在真实 Hermes CLI 中输入 /persona status
  -> 看到当前人格

用户可以输入 /persona set intern
  -> 下个 session 生效
  -> 当前 session prompt cache 不被破坏

新 session 启动后
  -> AIAgent API system messages 包含 intern persona context

用户问项目问题
  -> intern persona 注入项目/工具/工作流记忆

用户切回 ai_companion
  -> 后续 session 更偏向生活/情绪/偏好记忆

所有测试和 smoke 通过
  -> 没有写真实 ~/.hermes
  -> 没有旧 scope 字段
  -> 没有静默跳过的排序断言
```

