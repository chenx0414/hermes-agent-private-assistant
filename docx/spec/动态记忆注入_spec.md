# 动态记忆注入 Spec

## 1. 背景

当前 `personal_assistant` 记忆系统已经完成了几层基础能力：

```text
跨会话身份解析
  -> 同一个 owner 跨 session 复用同一个 app_users 和 primary person

结构化记忆流检索
  -> 按 owner / person / relation / category / stream / version 检索

FTS5 全文召回
  -> 在不引入向量检索的情况下补齐文本召回

人物别名与关系别名解析
  -> 自然语言称呼稳定映射到 owner 下的 person_id

自动记忆增强
  -> learning 层能从自然聊天中抽取 person_name / relation / category
```

现在系统已经能把自然聊天中的多人物事实写入记忆流：

```text
我喜欢摄影
  -> Owner / interest

我女朋友喜欢日料
  -> 女朋友 / interest

I work with Emma on the memory project
  -> Emma / project

客户 Acme 在评估我们的记忆系统
  -> Acme / project
```

但是写入和检索本身还不等于“模型会自动用上记忆”。真正的私人助理体验需要在每一轮对话前，根据当前用户消息临时召回相关记忆，并把这些记忆作为本轮上下文注入给模型。

Hermes 主循环已经存在动态注入通道：

```text
AIAgent.run_conversation()
  -> MemoryManager.prefetch_all(original_user_message)
  -> MemoryProvider.prefetch(query)
  -> build_memory_context_block(raw_context)
  -> 追加到当前 turn 的 user message
```

也就是说，本阶段不需要重新设计 Hermes 主循环。重点是把 `PersonalAssistantProvider.prefetch()` 从“能返回一些相关记忆”增强为：

```text
基于记忆流的、低噪声的、主体明确的、会话感知的 query-time memory injection
```

---

## 2. 一句话目标

让普通对话自动获得相关私人助理记忆上下文：

```text
用户：我女朋友喜欢吃什么？

注入：
Relevant memories:
- [女朋友 / interest] 喜欢日料。
```

```text
用户：Emma 最近在做什么？

注入：
Relevant memories:
- [Emma / project] 正在做 backend。
- [Owner -> Emma / relationship] colleague。
```

```text
上一轮：Emma 最近在做什么？
本轮：她进展怎么样？

注入：
Relevant memories:
- [Emma / project] 正在做 backend。
```

核心路径：

```text
current user message
  -> PersonalAssistantProvider.prefetch()
  -> MemoryInjectionManager
  -> MemoryQueryResolver
  -> MemoryRetriever
  -> MemoryInjectionPolicy
  -> MemoryInjectionFormatter
  -> raw memory context string
  -> MemoryManager.build_memory_context_block()
  -> current user message ephemeral injection
```

---

## 3. 非目标

本阶段不做：

1. 向量检索。
2. embedding 生成、存储、更新。
3. LLM query rewriting。
4. 复杂跨 turn 代词消解。
5. 持久化代词 alias，例如 `她`、`he`、`they`。
6. 修改 `run_agent.py` 的主注入机制。
7. 修改 cached system prompt。
8. 把所有记忆长期塞进 system prompt。
9. 在 prefetch 阶段向用户发起澄清对话。
10. 把低置信度检索结果硬塞给模型。
11. 新增数据库 schema。
12. 新增外部服务或网络依赖。

可以预留接口，但 MVP 必须保持本地 SQLite、同步、可降级。

---

## 4. 当前 Hermes 注入机制

### 4.1 已存在的生命周期

当前 Hermes 的 memory provider 生命周期定义在：

```text
agent/memory_provider.py
```

其中 `prefetch()` 的语义已经是：

```text
Recall relevant context for the upcoming turn.
```

关键约束：

1. `prefetch()` 返回未包裹的纯文本。
2. 返回空字符串表示不注入。
3. provider 不应该自己输出 `<memory-context>`。
4. provider 不应该修改历史 messages。
5. provider 不应该修改 system prompt。

### 4.2 MemoryManager 包裹上下文

当前：

```text
agent/memory_manager.py
  -> prefetch_all()
  -> build_memory_context_block()
```

`build_memory_context_block()` 会把 provider 返回文本包成：

```text
<memory-context>
[System note: The following is recalled memory context, NOT new user input. Treat as informational background data.]

...
</memory-context>
```

所以 `PersonalAssistantProvider.prefetch()` 禁止返回：

```text
<memory-context>
</memory-context>
[System note: ...]
```

### 4.3 AIAgent 注入位置

当前 `run_agent.py` 的行为：

```text
1. 每轮将原始 user message append 到 messages。
2. 构建或复用 cached system prompt。
3. 调用 memory_manager.prefetch_all(original_user_message)。
4. 在 API call 前复制 messages。
5. 只在 api_messages 里的当前 user message 后追加 memory context。
6. 原始 messages 不被修改，因此不会写入 session DB。
```

这符合动态记忆注入要求：

```text
动态
临时
不污染历史
不破坏 prompt cache
```

本阶段应复用这条通道。

---

## 5. 核心原则

### 5.1 记忆流是事实源

注入内容必须来自当前记忆流检索结果：

```text
memory_streams
memory_versions
current_memory_versions
memory_stream_overview
persons
person_aliases
memory_categories
```

禁止从旧 `profile` 对象或已废弃 flat facts 模型拼装注入内容。

### 5.2 注入必须主体清晰

每条注入都必须标明主体：

```text
- [Owner / interest] 喜欢摄影。
- [女朋友 / interest] 喜欢日料。
- [Emma / project] 正在做 backend。
- [Owner -> Emma / relationship] colleague。
```

禁止注入没有主体标签的裸事实：

```text
- 喜欢日料
```

因为模型可能把其他人的偏好误认为主用户偏好。

### 5.3 宁可少注入，不能乱注入

动态注入是模型本轮推理的隐性上下文。错误注入的危害比漏注入更高。

当出现下面情况时应返回空字符串：

1. query 为空。
2. query 明显是寒暄或无记忆意图。
3. alias ambiguous。
4. 检索结果只有弱 category match。
5. top result 分数低于阈值。
6. 结果主体不清晰。
7. provider 未初始化。
8. 检索异常。

### 5.4 不破坏 prompt cache

禁止把动态记忆写进：

```text
system_prompt_block()
_cached_system_prompt
session DB stored system_prompt
```

`system_prompt_block()` 只保留静态说明，例如：

```text
Personal Assistant Memory active, N facts stored.
```

具体记忆只能通过 `prefetch()` 进入本轮上下文。

### 5.5 不泄漏内部实现细节

默认注入不包含：

```text
stream_id
version_id
owner_user_id
subject_person_id
related_person_id
score
match_reasons
SQL 字段名
```

这些只允许在 debug 日志或工具 JSON 中出现。

### 5.6 注入文本必须短

模型需要的是高密度事实，不是数据库 dump。

MVP 默认：

```text
max_results = 5
max_chars = 1200
max_line_chars = 220
```

超过限制时截断单行 summary，而不是返回更多字段。

---

## 6. 设计总览

新增一个注入组织层：

```text
plugins/memory/personal_assistant/injection.py
```

建议包含：

```text
MemoryInjectionManager
MemoryInjectionPolicy
MemoryInjectionFormatter
SessionFocusTracker
MemoryInjectionConfig
MemoryInjectionDecision
SessionFocus
```

整体流程：

```text
PersonalAssistantProvider.prefetch(query, session_id)
  -> MemoryInjectionManager.build_context(query, session_id)
      -> skip policy: empty/greeting/debug guard
      -> owner = AppUserRepository.get_or_create(DEFAULT_OWNER_USERNAME)
      -> base_resolution = MemoryQueryResolver.resolve(owner_user_id, query)
      -> focus_resolution = apply_session_focus_if_needed(base_resolution)
      -> if resolution.needs_clarification: return empty decision
      -> results = MemoryRetriever.search_current(owner_user_id, resolution)
      -> filtered = MemoryInjectionPolicy.filter_results(query, resolution, results)
      -> context = MemoryInjectionFormatter.format(filtered)
      -> SessionFocusTracker.update(query, resolution, filtered)
      -> return context
```

Provider 层保持薄：

```python
def prefetch(self, query: str, *, session_id: str = "") -> str:
    if not self._initialized or not query:
        return ""
    try:
        return self._injection_manager.build_context(
            query=query,
            session_id=session_id or self._session_id,
            locale=self._locale,
        )
    except Exception:
        logger.debug("personal_assistant prefetch failed", exc_info=True)
        return ""
```

---

## 7. 新增数据结构

### 7.1 MemoryInjectionConfig

```python
@dataclass(frozen=True)
class MemoryInjectionConfig:
    max_results: int = 5
    candidate_limit: int = 8
    min_score: float = 30.0
    max_chars: int = 1200
    max_line_chars: int = 220
    focus_ttl_turns: int = 6
    allow_history_injection: bool = True
    include_header: bool = True
```

字段说明：

```text
max_results
  最终注入行数上限。

candidate_limit
  从 retriever 取回的候选上限，过滤后再取 max_results。

min_score
  没有强结构信号时，top result 必须达到的最低分。

max_chars
  最终 prefetch 文本最大字符数。

max_line_chars
  单条 memory line 最大字符数。

focus_ttl_turns
  session focus 在多少轮后过期。

allow_history_injection
  query 是 history mode 时是否允许注入版本演化摘要。

include_header
  是否输出 `Relevant memories:` 标题。
```

### 7.2 SessionFocus

```python
@dataclass(frozen=True)
class SessionFocus:
    subject_person_id: int | None
    subject_display_name: str | None
    related_person_id: int | None
    related_display_name: str | None
    relation_type: str | None
    category_code: str | None
    last_query: str
    turn_number: int
```

Focus 是会话内临时状态：

1. 不写入 SQLite。
2. 不跨 session 共享。
3. 不持久化。
4. 不创建 alias。
5. 不参与自动记忆写入。

### 7.3 MemoryInjectionDecision

```python
@dataclass(frozen=True)
class MemoryInjectionDecision:
    should_inject: bool
    context: str = ""
    reason: str = ""
    resolution: MemoryQueryResolution | None = None
    results: tuple[MemorySearchResult, ...] = ()
```

`reason` 只用于 debug/test，不直接注入给模型。

典型 reason：

```text
empty_query
greeting_query
ambiguous_alias
no_results
low_score
category_only_weak_match
formatted
exception
```

---

## 8. 注入策略

### 8.1 Query 预过滤

`MemoryInjectionPolicy.should_attempt(query)`：

返回 false 的情况：

```text
空字符串
纯标点
长度太短且无代词/人物/关系关键词
简单寒暄
```

简单寒暄示例：

```text
你好
hi
hello
早
thanks
谢谢
ok
好的
收到
```

注意：不要过度过滤。

下面这些虽然短，但需要尝试：

```text
她呢？
Emma?
女朋友呢？
日料？
```

因为它们可能依赖 session focus 或 alias。

### 8.2 Clarification 过滤

如果 `MemoryQueryResolution.needs_clarification == True`：

```text
prefetch 返回空
debug reason = ambiguous_alias
```

动态注入阶段不向用户发起澄清，因为 prefetch 是隐式上下文通道。

澄清仍由显式 tool search 或后续对话策略处理。

### 8.3 弱匹配过滤

禁止仅因为 category 推断就注入一堆同类记忆。

例如：

```text
query: 日料
results:
  Owner / interest / 喜欢摄影
  女朋友 / interest / 喜欢日料
```

只有 `喜欢日料` 应注入。

过滤规则：

```text
如果 query 非空，且没有明确 subject / related / relation / relationship mode：
  结果必须至少有一个文本或 FTS 相关 match reason：
    fts
    summary
    content
    tag
    stream_key
```

如果 query 有明确结构信号，则允许 category 作为辅助：

```text
Emma 喜欢什么
  -> subject_person_id = Emma
  -> category = interest
  -> 可以返回 Emma 的 interest，即使 query 没有命中 content。

我和女朋友关系
  -> mode = relationship
  -> 可以返回 relationship memory。
```

### 8.4 Score 阈值

默认：

```text
top_score >= 30
```

下面情况可以放宽：

```text
subject_person_id 明确存在
related_person_id 明确存在
mode == relationship
mode == person_overview
session focus 命中
```

下面情况不放宽：

```text
只有 inferred category
只有 generic FTS 词，例如 like / 喜欢
只有 owner 的宽泛项目记忆
```

### 8.5 去重

按 `stream_id` 去重。

如果同一 stream 同时从结构化和 FTS 路径进入候选，只保留 score 更高的一条。

`MemoryRetriever.search_current()` 已经做了一层合并，注入层仍应防御性去重。

### 8.6 排序

排序优先级：

```text
1. score desc
2. importance desc
3. recorded_at desc
4. stream_id asc
```

不要按 subject name 排序，否则会让 Owner 固定压过其他人物。

### 8.7 Token/字符预算

格式化后如果超过 `max_chars`：

1. 优先保留前面的高分结果。
2. 单行超过 `max_line_chars` 时截断 summary。
3. 不追加 “还有 N 条” 这类提示，避免模型过度依赖缺失内容。

---

## 9. 会话焦点追踪

### 9.1 为什么需要 focus

当前 `prefetch(query)` 只收到当前用户消息。

下面场景单靠当前 query 很难解析：

```text
User: Emma 最近在做什么？
Assistant: ...
User: 她进展怎么样？
```

`她` 本身不是 alias，也不应该持久化为 alias。正确做法是维护会话内临时 focus：

```text
session_id -> Emma
```

### 9.2 Focus 更新时机

每次成功构造注入上下文后，根据 resolution/results 更新 focus。

优先级：

```text
1. resolution.subject_person_id
2. resolution.related_person_id
3. top result subject_person_id，如果不是 Owner
4. top relationship result related_person_id
```

不要把 Owner 作为唯一 focus，除非 query 明确是：

```text
我
我自己
myself
me
```

### 9.3 Focus 使用时机

当 query 包含指代词且没有解析出明确 person 时使用 focus：

中文：

```text
她
他
TA
这个人
那个人
对方
她呢
他呢
```

英文：

```text
she
he
her
him
they
them
that person
what about her
what about him
```

使用方式：

```python
if is_pronoun_query(query) and focus is not expired:
    resolution = dataclasses.replace(
        resolution,
        subject_person_id=focus.subject_person_id,
        scope="person",
        person_reference=focus.subject_display_name,
        reasons=resolution.reasons + ("session_focus",),
    )
```

### 9.4 Focus 过期

Focus 满足任意条件时失效：

```text
turn_number - focus.turn_number > focus_ttl_turns
当前 query 明确解析到另一个 person
当前 query 明确 scope=primary/all
session_id 变化
```

### 9.5 Focus 非目标

MVP 不做：

1. 多焦点栈。
2. 复杂 discourse graph。
3. assistant response 中的代词解析。
4. 把 focus 写入 `person_aliases`。

---

## 10. 格式化规范

### 10.1 默认输出

`MemoryInjectionFormatter.format()` 输出：

```text
Relevant memories:
- [Owner / project] 正在构建 Hermes Agent 私人助理记忆系统。
- [女朋友 / interest] 喜欢日料。
- [Owner -> 女朋友 / relationship] romantic_partner。
```

### 10.2 关系记忆

如果 `category_code == "relationship"` 且存在 `related_display_name`：

```text
- [Owner -> Emma / relationship] colleague。
```

如果缺少 related person，降级为：

```text
- [Owner / relationship] ...
```

### 10.3 普通人物记忆

```text
- [Emma / project] 正在做 backend。
```

### 10.4 Owner 标签

保持已有格式：

```text
Owner
```

不建议在注入里改成“我”或“用户”，因为：

1. `Owner` 与结构化检索文档保持一致。
2. 避免模型混淆说话人和记忆主体。
3. 与关系边 `[Owner -> Emma]` 一致。

### 10.5 Summary 选择

每条 line 的内容优先级：

```text
1. result.summary
2. result.content[locale]
3. result.content["zh"]
4. result.content["en"]
5. result.title
```

禁止使用 stale stream title 作为首选文本。

这是 FTS 修复阶段已经踩过的坑：`memory_streams.title` 可能是初始事实，不一定随当前 version 更新。

### 10.6 禁止输出

注入文本中禁止出现：

```text
stream_id=
version_id=
score=
match_reasons=
owner_user_id=
subject_person_id=
SQL
JSON dump
```

---

## 11. Provider 集成

### 11.1 初始化

在 `PersonalAssistantProvider.__init__()` 增加：

```python
self._injection_manager: MemoryInjectionManager | None = None
```

在 `_init_repositories()` 完成现有 resolver/retriever 初始化后：

```python
from .injection import MemoryInjectionManager, MemoryInjectionConfig

self._injection_manager = MemoryInjectionManager(
    conn=self._conn,
    query_resolver=self._query_resolver,
    retriever=self._retriever,
    user_repo=self._user_repo,
    config=MemoryInjectionConfig(),
)
```

### 11.2 prefetch 改造

现有 `prefetch()` 已经直接调用：

```text
QueryResolver.resolve()
MemoryRetriever.search_current()
MemoryRetriever.format_prefetch()
```

改造后 provider 只委托：

```python
def prefetch(self, query: str, *, session_id: str = "") -> str:
    if not self._initialized or not query:
        return ""
    if self._injection_manager is None:
        return ""
    try:
        return self._injection_manager.build_context(
            query=query,
            session_id=session_id or self._session_id,
            locale=self._locale,
            turn_number=self._turn_count,
        )
    except Exception:
        logger.debug("Personal assistant dynamic prefetch failed", exc_info=True)
        return ""
```

### 11.3 system_prompt_block 不承载动态记忆

保持：

```python
def system_prompt_block(self) -> str:
    facts = self._active_facts_from_repositories()
    return build_system_prompt(locale=self._locale, fact_count=len(facts))
```

不要把 `format_prefetch()` 或具体 memory lines 塞进 `system_prompt_block()`。

### 11.4 on_turn_start

现有：

```python
def on_turn_start(self, turn_number: int, message: str, **kwargs) -> None:
    self._turn_count = turn_number
```

可以保持。

如果需要 debug，可把当前 message 传给 `SessionFocusTracker` 做统计，但不要在这里检索。

---

## 12. 新文件设计

### 12.1 `injection.py`

建议新增：

```text
plugins/memory/personal_assistant/injection.py
```

职责：

```text
只处理动态注入组织逻辑
不直接写入 memory_streams
不创建 person
不创建 alias
不修改 FTS index
不访问 Hermes core messages
```

建议结构：

```python
from __future__ import annotations

import dataclasses
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from .query_resolver import MemoryQueryResolution
from .retriever import MemorySearchResult


@dataclass(frozen=True)
class MemoryInjectionConfig:
    ...


@dataclass(frozen=True)
class SessionFocus:
    ...


@dataclass(frozen=True)
class MemoryInjectionDecision:
    ...


class SessionFocusTracker:
    ...


class MemoryInjectionPolicy:
    ...


class MemoryInjectionFormatter:
    ...


class MemoryInjectionManager:
    ...
```

### 12.2 不新增 schema

MVP 不新增：

```text
memory_injection_logs
session_focus
memory_context_cache
```

如果后续需要观测，可以通过 debug log 或测试 helper 暴露，不要先污染 SQLite schema。

---

## 13. MemoryInjectionManager 算法

### 13.1 build_context

伪代码：

```python
def build_context(
    self,
    *,
    query: str,
    session_id: str,
    locale: str,
    turn_number: int,
) -> str:
    decision = self.decide(
        query=query,
        session_id=session_id,
        locale=locale,
        turn_number=turn_number,
    )
    return decision.context if decision.should_inject else ""
```

### 13.2 decide

伪代码：

```python
def decide(...):
    if not self.policy.should_attempt(query):
        return MemoryInjectionDecision(False, reason="skip_query")

    owner = self.user_repo.get_or_create(DEFAULT_OWNER_USERNAME)

    resolution = self.query_resolver.resolve(
        owner_user_id=owner["id"],
        query=query,
    )

    if resolution.needs_clarification:
        return MemoryInjectionDecision(
            False,
            reason="ambiguous_alias",
            resolution=resolution,
        )

    focus = self.focus_tracker.get(session_id, turn_number)
    resolution = self.focus_tracker.apply_if_needed(
        query=query,
        resolution=resolution,
        focus=focus,
    )

    results = self.retriever.search_current(
        owner_user_id=owner["id"],
        resolution=resolution,
        limit=self.config.candidate_limit,
    )

    filtered = self.policy.filter_results(
        query=query,
        resolution=resolution,
        results=results,
    )

    if not filtered:
        return MemoryInjectionDecision(False, reason="no_relevant_results")

    context = self.formatter.format(
        results=filtered,
        locale=locale,
        max_results=self.config.max_results,
        max_chars=self.config.max_chars,
        max_line_chars=self.config.max_line_chars,
    )

    if not context:
        return MemoryInjectionDecision(False, reason="empty_formatted_context")

    self.focus_tracker.update(
        session_id=session_id,
        turn_number=turn_number,
        query=query,
        resolution=resolution,
        results=filtered,
    )

    return MemoryInjectionDecision(
        True,
        context=context,
        reason="formatted",
        resolution=resolution,
        results=tuple(filtered),
    )
```

### 13.3 异常处理

`MemoryInjectionManager` 内部可以抛出异常，由 provider 捕获并返回空。

单元测试可直接调用 `decide()` 检查 reason。

Provider 层不能让 prefetch 异常影响对话。

---

## 14. History query 注入

### 14.1 MVP 行为

如果 `resolution.include_history == True` 或 `resolution.mode == "history"`：

1. 先正常搜索 current memories。
2. 取 top 1 stream。
3. 调用已有 history accessor 获取版本。
4. 格式化为短 timeline。

示例：

```text
Relevant memories:
- [Owner / career] 当前职业方向是 AI agent memory systems。
  History: backend engineer -> AI tooling -> AI agent memory systems
```

### 14.2 限制

MVP 只给 top 1 stream 附 history。

默认最多 3 个历史节点：

```text
oldest significant
previous
current
```

如果现有 history 获取逻辑还不适合直接复用，可以第一版先不展开 history，只注入 current line，并在 tests 中标注后续 TODO。

---

## 15. 与已有检索层的关系

### 15.1 QueryResolver

优先复用：

```text
MemoryQueryResolver.resolve()
```

不在注入层重复实现：

```text
person alias 解析
relation alias 解析
category 推断
history mode 判断
scope 判断
```

注入层只做：

```text
session focus 修正
prefetch 专用过滤
prefetch 专用格式化
```

### 15.2 MemoryRetriever

优先复用：

```text
MemoryRetriever.search_current()
MemoryRetriever.get_stream_history()
```

不要在注入层写 SQL。

### 15.3 MemoryRetriever.format_prefetch()

可以有两种实现策略：

策略 A：

```text
保留 MemoryRetriever.format_prefetch()
新增 MemoryInjectionFormatter，内部复用相同 label 规则。
```

策略 B：

```text
把 format_prefetch() 迁移到 injection.py，retriever 只负责返回结果。
```

推荐策略 A，原因：

1. 兼容已有测试。
2. 减少 refactor。
3. 注入层可以先包一层 header/budget/filter。

---

## 16. 测试计划

所有测试必须使用仓库 wrapper：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_injection.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_provider.py
scripts/run_tests.sh tests/plugins/memory/
```

不要直接调用裸 `pytest` 作为最终验证。

### 16.1 新增测试文件

建议新增：

```text
tests/plugins/memory/test_personal_assistant_injection.py
```

覆盖：

```text
MemoryInjectionPolicy
MemoryInjectionFormatter
SessionFocusTracker
MemoryInjectionManager
Provider.prefetch integration
```

如果需要测试 Hermes 注入主链路，可新增或扩展：

```text
tests/run_agent/test_memory_provider.py
tests/run_agent/test_run_agent.py
```

### 16.2 Policy 单元测试

必测：

```text
test_should_skip_empty_query
test_should_skip_simple_greeting
test_should_attempt_short_pronoun_query_with_focus
test_ambiguous_alias_returns_empty_decision
test_category_only_match_without_structure_is_filtered
test_subject_structural_match_allows_category_result
test_relationship_mode_allows_relationship_result
test_low_score_result_is_filtered
test_text_or_fts_match_above_threshold_is_kept
```

### 16.3 Formatter 单元测试

必测：

```text
test_formats_owner_memory_with_subject_label
test_formats_other_person_memory_with_subject_label
test_formats_relationship_edge_with_arrow_label
test_uses_summary_before_content
test_does_not_emit_internal_ids_or_scores
test_truncates_long_lines
test_respects_max_chars
test_empty_results_returns_empty_string
```

### 16.4 Focus 单元测试

必测：

```text
test_updates_focus_from_explicit_subject_result
test_updates_focus_from_relationship_related_person
test_does_not_focus_owner_by_default
test_pronoun_query_applies_recent_focus
test_focus_expires_after_ttl
test_explicit_new_person_overrides_old_focus
test_focus_is_scoped_by_session_id
test_focus_is_not_persisted_to_database
```

### 16.5 Provider prefetch 集成测试

必测：

```text
test_prefetch_injects_girlfriend_interest
test_prefetch_injects_emma_project
test_prefetch_injects_relationship_memory
test_prefetch_returns_empty_for_ambiguous_alias
test_prefetch_returns_empty_for_irrelevant_query
test_prefetch_does_not_include_memory_context_tags
test_prefetch_does_not_include_internal_ids
test_prefetch_uses_session_focus_for_pronoun_query
test_prefetch_focus_isolated_between_sessions
```

示例：

```python
def test_prefetch_injects_girlfriend_interest(provider):
    provider.handle_tool_call("memory", {
        "action": "add",
        "content_zh": "女朋友喜欢日料",
        "category": "interest",
        "person_name": "女朋友",
        "relation": "女朋友",
        "locale": "zh",
    })

    context = provider.prefetch("我女朋友喜欢吃什么？", session_id="s1")

    assert "Relevant memories" in context
    assert "女朋友" in context
    assert "interest" in context
    assert "日料" in context
    assert "<memory-context>" not in context
    assert "stream_id" not in context
```

### 16.6 AIAgent 注入通道测试

目标不是测试模型回答，而是测试注入通道：

```text
provider.prefetch()
  -> MemoryManager.prefetch_all()
  -> build_memory_context_block()
  -> 当前 user message 的 api copy 被注入
  -> 原始 messages 不被修改
```

可以使用 fake memory manager 或 fake provider，不需要真实 LLM。

必测：

```text
test_prefetch_context_is_injected_into_current_user_api_message
test_prefetch_context_is_not_persisted_to_messages
test_prefetch_context_is_wrapped_by_memory_manager_once
test_prefetch_context_does_not_modify_cached_system_prompt
```

如果现有 run_agent 测试搭建成本高，第一阶段至少补 `agent/memory_manager.py` 层测试：

```text
MemoryManager.prefetch_all()
build_memory_context_block()
sanitize_context()
```

### 16.7 回归测试场景

必须覆盖这些用户场景：

```text
我女朋友喜欢吃什么？
  -> 注入女朋友 interest，不注入 Owner 无关 interest

Emma 最近在做什么？
  -> 注入 Emma project

我和女朋友关系怎么样？
  -> 注入 Owner -> 女朋友 relationship

她进展怎么样？  上一轮 focus = Emma
  -> 注入 Emma project

你好
  -> 不注入

日料？
  -> 只注入含日料的记忆，不因为 interest category 注入摄影

小王喜欢什么？  小王 alias ambiguous
  -> 不注入，prefetch 返回空
```

---

## 17. 验收标准

### 17.1 功能验收

满足：

```text
1. personal_assistant.prefetch() 返回主体明确的 Relevant memories block。
2. 注入结果来自 current memory streams。
3. Owner 和其他 person 的记忆不会混淆。
4. relationship memory 使用 [Owner -> Person / relationship] 格式。
5. ambiguous alias 不注入。
6. 弱 category-only query 不注入无关记忆。
7. session focus 支持简单“她/他/her/him”追问。
8. 不返回 <memory-context>，由 MemoryManager 统一包裹。
9. 不修改 system_prompt_block 的动态内容。
10. 不修改 run_agent 的 prompt cache 机制。
```

### 17.2 测试验收

至少通过：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_injection.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_provider.py
scripts/run_tests.sh tests/plugins/memory/
```

如果改动触及 `agent/memory_manager.py` 或 `run_agent.py`，还必须通过：

```bash
scripts/run_tests.sh tests/agent/test_memory_provider.py
scripts/run_tests.sh tests/run_agent/test_run_agent.py
```

### 17.3 输出验收

注入文本示例：

```text
Relevant memories:
- [女朋友 / interest] 喜欢日料。
```

禁止：

```text
<memory-context>
stream_id=123
score=90
{"value_json": ...}
```

---

## 18. 实施阶段

### Phase 1: 注入组件骨架

新增：

```text
plugins/memory/personal_assistant/injection.py
tests/plugins/memory/test_personal_assistant_injection.py
```

实现：

```text
MemoryInjectionConfig
MemoryInjectionDecision
SessionFocus
MemoryInjectionFormatter
MemoryInjectionPolicy
SessionFocusTracker
MemoryInjectionManager
```

先写测试：

```text
formatter
policy
focus tracker
```

### Phase 2: Provider.prefetch 接入

修改：

```text
plugins/memory/personal_assistant/provider.py
```

内容：

```text
1. 初始化 _injection_manager。
2. prefetch() 委托 injection manager。
3. 保留异常降级为空。
4. 保持 system_prompt_block 不变。
```

测试：

```text
provider.prefetch() 返回 Relevant memories
provider.prefetch() 不返回 memory-context tags
provider.prefetch() 对 ambiguous alias 返回空
```

### Phase 3: Focus MVP

实现：

```text
session_id scoped focus
pronoun query focus application
TTL expiration
explicit person override
```

测试：

```text
Emma query -> focus Emma
她呢 -> 使用 Emma focus
另一个 session 的她呢 -> 不使用 Emma focus
TTL 后她呢 -> 不注入
```

### Phase 4: 注入质量过滤

实现：

```text
category-only 过滤
score threshold
match reason allowlist
max chars / max line chars
dedup
```

测试：

```text
日料 不返回 Owner 摄影
Emma 喜欢什么 可以返回 Emma interest
低分无文本结果不注入
```

### Phase 5: Hermes 注入通道回归

如果不改 core，只新增测试证明现有通道可用。

测试点：

```text
MemoryManager wraps provider output once
raw provider output is sanitized
run_agent API message gets ephemeral context
stored messages remain clean
```

### Phase 6: 文档与验证

更新必要文档：

```text
docx/个人助理记忆系统设计说明.md
```

只补动态注入章节，不重复粘贴本 spec 全文。

最终验证：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

如果改了 core：

```bash
scripts/run_tests.sh tests/agent/test_memory_provider.py tests/run_agent/test_run_agent.py
```

---

## 19. 风险与防护

### 19.1 过度注入

风险：

```text
每轮都塞 5 条记忆，模型被无关记忆带偏。
```

防护：

```text
skip greetings
min_score
category-only filter
max_chars
```

### 19.2 错人注入

风险：

```text
把女朋友的偏好注入成 Owner 的偏好。
```

防护：

```text
主体标签强制输出
QueryResolver/AliasResolver 决定 person
ambiguous alias 返回空
focus 不持久化
```

### 19.3 Prompt cache 破坏

风险：

```text
把动态记忆放进 system_prompt_block。
```

防护：

```text
只改 prefetch
测试 system prompt 不变
run_agent 已经将 prefetch 注入当前 user api copy
```

### 19.4 注入泄漏到用户可见输出

风险：

```text
模型把 <memory-context> 原样说出来。
```

现有防护：

```text
StreamingContextScrubber
sanitize_context
build_memory_context_block
```

本阶段新增防护：

```text
provider.prefetch 不返回 fence tags
formatter 不输出 system note
```

### 19.5 Focus 误用

风险：

```text
用户换话题后，“她”仍指旧人。
```

防护：

```text
短 TTL
明确人物覆盖旧 focus
scope=primary/all 不使用 focus
focus 仅在 pronoun query 且没有明确 subject 时使用
```

---

## 20. 示例验收数据

### 20.1 初始化记忆

```python
provider.handle_tool_call("memory", {
    "action": "add",
    "content_zh": "女朋友喜欢日料",
    "category": "interest",
    "person_name": "女朋友",
    "relation": "女朋友",
    "locale": "zh",
})

provider.handle_tool_call("memory", {
    "action": "add",
    "content_en": "Emma is working on backend",
    "category": "project",
    "person_name": "Emma",
    "relation": "colleague",
    "locale": "en",
})

provider.handle_tool_call("memory", {
    "action": "add",
    "content_en": "Emma is my colleague",
    "category": "relationship",
    "person_name": "Emma",
    "relation": "colleague",
    "locale": "en",
})
```

### 20.2 预期 prefetch

```python
provider.prefetch("我女朋友喜欢吃什么？", session_id="s1")
```

返回：

```text
Relevant memories:
- [女朋友 / interest] 女朋友喜欢日料
```

```python
provider.prefetch("Emma 最近在做什么？", session_id="s1")
```

返回：

```text
Relevant memories:
- [Emma / project] Emma is working on backend
```

随后：

```python
provider.prefetch("她进展怎么样？", session_id="s1")
```

返回：

```text
Relevant memories:
- [Emma / project] Emma is working on backend
```

另一个 session：

```python
provider.prefetch("她进展怎么样？", session_id="s2")
```

返回：

```text
""
```

---

## 21. 完成定义

本阶段完成后，系统应达到：

```text
写入：
  自动记忆和 tool 记忆都进入记忆流

检索：
  结构化 + FTS + alias 能找到相关 current streams

注入：
  每轮对话前自动注入 top relevant memory streams

安全：
  不污染 system prompt
  不污染 session DB
  不泄漏内部 ID
  不因 ambiguous/low-score 乱注入

体验：
  用户不用显式调用 memory search，普通聊天也能利用私人助理记忆
```

这一步完成后，再进入下一阶段：

```text
向量检索
```

向量检索只应叠加在当前结构化注入层之后，用来增强语义召回，而不是替代 owner/person/relation/category 这些结构化边界。
