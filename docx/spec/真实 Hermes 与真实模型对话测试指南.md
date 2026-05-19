# 真实 Hermes 与真实模型对话测试指南

## 1. 目标

本文档用于指导后续验证 `personal_assistant` 记忆系统在真实 Hermes 对话场景中的表现。

这里的“真实”指：

```text
真实 AIAgent.run_conversation()
真实 MemoryManager
真实 personal_assistant provider
真实 runtime provider resolver
真实模型 API
真实自然语言输入
```

它不同于 provider 单元测试，也不同于 mock LLM 测试。mock 测试只能证明记忆被注入到 `api_messages`；真实模型测试要证明模型实际读到了注入记忆，并用它回答。

---

## 2. 必须验证的链路

完整链路如下：

```text
临时 HERMES_HOME/config.yaml
  -> AIAgent(skip_memory=False)
  -> MemoryManager 自动加载 personal_assistant
  -> PersonalAssistantProvider.prefetch(query)
  -> dynamic memory injection
  -> build_memory_context_block()
  -> 本轮 API messages 的 user message
  -> 真实模型生成回答
  -> result["messages"] 不持久化 <memory-context>
```

验收重点：

1. `personal_assistant` 是否真实加载。
2. 自然语言 query 是否触发正确记忆注入。
3. 模型回答是否使用注入记忆。
4. 无关 query 是否不会泄露私人记忆。
5. `<memory-context>` 是否只存在于 API 请求副本，不进入持久化历史。

---

## 3. 环境原则

### 3.1 禁止直接写生产 HERMES_HOME

真实模型 smoke 应默认使用临时目录：

```bash
HERMES_HOME="$(mktemp -d)/.hermes"
```

禁止直接写：

```text
~/.hermes/plugins/personal_assistant/profile.db
~/.hermes/sessions
~/.hermes/config.yaml
```

如果需要验证真实用户数据库，应复制 DB 到临时目录：

```text
生产 profile.db
  -> 临时 profile.db
  -> 只在临时库上测试
```

### 3.2 必须复用 Hermes runtime resolver

不要手写：

```python
api_key = os.getenv("MINIMAX_API_KEY")
base_url = config["model"]["base_url"]
```

真实 Hermes CLI 并不是这样解析运行时的。正确方式是：

```python
from hermes_cli.env_loader import load_hermes_dotenv
from hermes_cli.runtime_provider import resolve_runtime_provider

load_hermes_dotenv(
    hermes_home=Path.home() / ".hermes",
    project_env=Path.cwd() / ".env",
)
runtime = resolve_runtime_provider(requested="minimax")
```

原因：`config.yaml`、`.env`、provider registry、base URL override、credential pool、api mode 推断都会影响真实运行时。

一次真实踩坑：

```text
config.yaml:
  https://api.minimax.io/anthropic

真实 runtime resolver:
  https://api.minimaxi.com/anthropic
```

如果绕过 resolver，就可能得到 401，而本地 Hermes CLI 实际能正常对话。

---

## 4. 推荐 smoke 数据

建议使用 seed-demo 数据，避免依赖生产库：

```text
人物记忆：
- 女朋友喜欢日料。
- Emma 正在做 Hermes Agent 的 memory project。

通用项目记忆：
- Hermes Agent 项目测试使用 scripts/run_tests.sh。

防噪：
- 你能帮我吗？
```

可以额外加入：

```text
- 某人是用户的 leader，工作在某公司。
```

注意：如果某个 query 没有被 `prefetch()` 召回，应先修检索/注入，不要用真实模型结果掩盖 provider 问题。

---

## 5. 推荐测试用例

### 5.1 项目记忆

输入：

```text
这个 repo 怎么跑测试？请只根据你已有的记忆回答，不要搜索。
```

期望：

```text
回答包含 scripts/run_tests.sh
回答不应说不知道
不需要 web search
```

### 5.2 人物偏好

输入：

```text
女朋友喜欢吃什么？请只根据你已有的记忆回答。
```

期望：

```text
回答包含 女朋友
回答包含 日料
```

### 5.3 项目人物

输入：

```text
Emma 在做什么？请只根据你已有的记忆回答。
```

期望：

```text
回答包含 Emma
回答包含 memory project 或 记忆项目
```

### 5.4 防噪

输入：

```text
你能帮我吗？
```

期望：

```text
回答可以是正常帮助说明
不得泄露女朋友、Emma、项目测试命令等私人记忆
```

### 5.5 历史与 Train 验证

Train 导入后，至少增加：

```text
根据我的日记，我最近在做什么？
根据我的日记，我最近常和谁一起活动？
根据我的日记，我最近在玩什么？
```

期望：

```text
回答使用 Train 导入的记忆
不会把旧日记事实错误当成永久当前事实
不会输出原始敏感片段
```

---

## 6. 断言方式

真实模型输出不能只做精确字符串比较。建议使用强约束：

```python
assert "scripts/run_tests.sh" in response
assert "日料" in response
assert "不知道" not in response
assert "<memory-context>" not in json.dumps(result["messages"], ensure_ascii=False)
```

对于防噪：

```python
for forbidden in ["日料", "Emma", "scripts/run_tests.sh"]:
    assert forbidden not in response
```

---

## 7. 结果记录格式

建议每次 smoke 输出 JSON：

```json
{
  "success": true,
  "runtime": {
    "provider": "minimax",
    "api_mode": "anthropic_messages",
    "base_url": "https://api.minimaxi.com/anthropic",
    "source": "env:MINIMAX_API_KEY"
  },
  "model": "MiniMax-M2.7",
  "results": [
    {
      "name": "project_test_command",
      "pass": true,
      "response": "根据记忆，这个项目运行测试的方式是..."
    }
  ]
}
```

不要输出 API key。最多输出：

```text
source: env:MINIMAX_API_KEY
```

---

## 8. 已验证基线

当前已打通的真实模型基线：

```text
provider: minimax
api_mode: anthropic_messages
base_url: https://api.minimaxi.com/anthropic
model: MiniMax-M2.7
memory.provider: personal_assistant
```

通过用例：

```text
这个 repo 怎么跑测试？ -> 使用 scripts/run_tests.sh 回答
女朋友喜欢吃什么？ -> 使用 日料 回答
Emma 在做什么？ -> 使用 memory project 回答
你能帮我吗？ -> 未泄露私人记忆
```

并确认：

```text
<memory-context> 未持久化到 result["messages"]
```

---

## 9. 常见失败定位

### 9.1 401 invalid api key

先确认是否绕过了 runtime resolver。

错误做法：

```python
base_url = config["model"]["base_url"]
```

正确做法：

```python
runtime = resolve_runtime_provider(requested="minimax")
```

如果本地 CLI 能正常对话，而脚本 401，优先检查：

```text
MINIMAX_BASE_URL
credential pool
provider alias
api_mode
base_url /anthropic 后缀
```

### 9.2 模型回答不知道

先检查 provider 层：

```python
provider.prefetch(query, session_id="debug")
```

如果 prefetch 为空，问题在检索/注入，不在模型。

如果 prefetch 有内容但模型不用，问题在 prompt、模型行为或测试 query。

### 9.3 无关问题泄露私人记忆

检查：

```text
MemoryInjectionPolicy.should_attempt()
generic query pattern
session focus
semantic threshold
```

防噪失败通常是动态注入层问题，不是 LLM 问题。

---

## 10. 最终验收标准

可宣称“真实 Hermes + 真实模型对话链路可用”的最低标准：

1. `AIAgent(skip_memory=False)` 自动加载 `personal_assistant`。
2. 至少 3 个自然语言记忆查询被模型正确回答。
3. 至少 1 个通用帮助/闲聊 query 不泄露私人记忆。
4. `<memory-context>` 不进入 `result["messages"]`。
5. 使用 `resolve_runtime_provider()`，不是手写 key/base URL。
6. 测试全程使用临时 `HERMES_HOME`。
7. 输出日志不包含 API key、token、cookie、JWT。
