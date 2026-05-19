# Train 日记真实验收问题修复 Spec

## 1. 背景

`personal_assistant` 的 Train 功能已经完成基础批量训练链路：

```text
scan path
  -> parse source files
  -> create evidence spans
  -> extract person candidates
  -> extract memory candidates
  -> generate train run report
  -> apply safe candidates
  -> write memory_streams / memory_versions
  -> sync FTS / semantic index
  -> AIAgent.run_conversation() 动态注入
```

在 `/Users/xzc/Downloads/日记测试` 上进行真实 Hermes + 真实 MiniMax 模型测试后，链路本身已经打通，但日记训练质量没有达到可用标准。

真实测试结果摘要：

```text
files_scanned: 9
evidence_found: 235
candidate_memories: 23
safe_to_apply: 23
needs_review: 0
applied: 23
memory_streams: 6
memory_versions: 23
non_primary_persons: 28
person_candidates: 167
```

暴露的问题：

```text
1. 人物识别误判严重
2. 日记候选全部进入 safe_to_apply，review gate 过松
3. 日记导入后的自然语言检索和动态注入质量不足
4. 日记中的游戏、活动对象、模型工具偏好、情绪状态没有被稳定抽取和召回
5. 部分敏感/琐碎/一次性内容被作为长期 current memory 写入
```

本 spec 目标是修复 Train diary mode 的真实可用性，让日记训练成为可靠的长期记忆来源。

---

## 2. 一句话目标

让 `train_scan(mode="diary")` 在真实日记目录上做到：

```text
少误建人物
低置信候选默认 review
敏感/琐碎内容不自动写入
能抽取高价值日记记忆
导入后可被自然语言检索和真实模型回答使用
```

---

## 3. 非目标

本阶段不做：

1. 不引入外部 LLM 做日记全文理解。
2. 不引入新的向量数据库。
3. 不重写整个 Train 系统。
4. 不让 Train 直接写生产 `~/.hermes`。
5. 不把日记原文全文导入 memory。
6. 不解决所有日记格式，只支持当前 markdown 日记和相近格式。
7. 不把所有人物候选自动建档。
8. 不把情绪、亲密关系、私密事件默认 safe apply。
9. 不修改人格系统的记忆写入原则。
10. 不把模型回答质量作为唯一测试依据；必须先通过 provider 层断言。

---

## 4. 当前失败案例

### 4.1 人物误判

当前扫描会把大量普通词、状态短语、链接标题和正文片段识别为人物，例如：

```text
醒来
累累嘟
刚刚
整理
记忆
相关
讨论
电脑
吃完饭啦
小宝宝给
Pareto Code
Router
```

这些不应进入可创建 person 的候选列表。

### 4.2 Review gate 过松

当前 `candidate_memories=23`，全部 `safe_to_apply=23`，`needs_review=0`。

日记属于高隐私、高歧义来源，不应让以下内容自动 safe apply：

```text
低置信 personal_basic
一次性情绪
关系不明的人物互动
亲密/私密活动
健康状态
推测性想法
含外部链接但缺少用户结论的内容
```

### 4.3 检索召回不足

真实导入后，以下查询没有稳定召回对应日记信息：

```text
根据我的日记，我最近在玩什么？
根据我的日记，我最近有什么模型或工具偏好？
我最近情绪怎么样？
```

模型最终只能根据错误或不完整的注入内容回答。

### 4.4 时间语义不足

日记里的很多事实是某一天发生的事件，不应作为长期 current fact：

```text
今天打了某游戏
今天和某人吃饭
今天电脑出问题
今天看了某电影
今天情绪不好
```

这些应优先进入：

```text
event / activity / emotion episode / temporal observation
```

而不是长期 `personal_basic current_candidate`。

---

## 5. 设计原则

### 5.1 日记不是普通文档

日记模式必须比 notes/project 模式更保守。

日记信息分三类：

```text
长期稳定信息
  -> 可 safe apply
  -> 例如明确偏好、长期习惯、明确关系、持续项目

阶段性/近期状态
  -> needs_review 或 temporal current_candidate
  -> 例如最近在做某项目、最近常玩某游戏、最近状态不好

一次性事件
  -> 默认 needs_review 或 historical/event
  -> 例如某天吃饭、某天打游戏、某天看电影
```

### 5.2 人物候选必须高精度

日记里的人物候选必须满足至少一个强信号：

```text
1. 已存在 person alias 命中
2. 显式关系称谓命中：leader、同事、女朋友、小宝宝、舍友等
3. 英文/拼音名字出现在社交动作上下文中：和 X 打瓦、和 X 吃饭、X 说
4. 中文昵称出现在关系/共同行为上下文中
5. 同一个候选跨多个 evidence 重复出现，且不是停用词/普通词
```

禁止仅凭“中文连续 2-4 字”就创建 person candidate。

### 5.3 写入宁可少，不要错

Train diary 的默认策略：

```text
高置信长期记忆 -> safe_to_apply
中低置信候选 -> needs_review
高隐私/强歧义候选 -> needs_review
明显噪声 -> skipped
```

不能为了召回更多内容而自动写入错误人物、错误关系或私密事件。

### 5.4 Provider 层先过，再跑真实模型

真实模型测试前必须先断言：

```text
provider.prefetch(query) 返回目标记忆
provider.prefetch(generic_query) 不返回私人记忆
memory_train_imports 审计链正确
persons 没有明显误建
```

模型测试只验证“模型会使用已注入记忆”，不能替代 provider 层质量检查。

---

## 6. 目标行为

### 6.1 人物候选过滤

对于当前日记测试集，以下词不得创建为 `persons.display_name`：

```text
醒来
累累嘟
刚刚
来派活啦
整理
记忆
相关
讨论
官方说体
直接
值得关注
吃完饭啦
每天限时
最好
第二天醒
浪费
电脑
```

以下可以作为人物候选，但默认不一定自动建档：

```text
leader
sr
asai
小宝宝
锅锅
迪克龙
体育生
舍友
```

其中：

```text
小宝宝 -> 高置信 relationship/nickname candidate
leader -> relation candidate，需要关联具体 person 时 needs_review
asai / sr / 锅锅 -> nickname candidate，需要重复出现或上下文足够强
舍友 -> relation-only candidate，不应创建 display_name="舍友" 的具体人，除非用户确认
```

### 6.2 日记 memory candidate 分流

默认规则：

```text
confidence >= 0.8 且非敏感且主体明确 -> safe_to_apply
0.5 <= confidence < 0.8 -> needs_review
confidence < 0.5 -> skipped
private/sensitive/risky -> needs_review
relationship without resolved person -> needs_review
one_time_event -> needs_review，除非是低敏活动摘要
```

当前测试集不应出现：

```text
safe_to_apply == candidate_memories
```

期望：

```text
safe_to_apply < candidate_memories
needs_review > 0
skipped > 0 或 needs_review > 0
```

### 6.3 高价值日记抽取

需要稳定抽取以下类型。

#### 6.3.1 游戏/娱乐活动

日记中多次出现打瓦、排位、训练赛、lol、看比赛直播。

应生成类似候选：

```json
{
  "category_code": "activity",
  "subject_kind": "owner",
  "content_json": {
    "zh": "最近经常玩瓦，也会打排位、训练赛和看比赛直播"
  },
  "temporal_status": "current_candidate",
  "write_action": "needs_review 或 create_stream",
  "tags_json": ["diary", "game", "valorant"]
}
```

查询应能召回：

```text
根据我的日记，我最近在玩什么？
最近打什么游戏？
我最近有什么娱乐活动？
```

#### 6.3.2 共同活动对象

日记中多次出现与不同人一起活动。

应生成：

```text
和小宝宝一起吃饭、看电影、点外卖等生活活动
和 asai 一起打瓦
和 leader 讨论/吃饭/工作相关活动
```

其中关系不确定时应 `needs_review`，但不能误建普通词为 person。

查询应能召回：

```text
根据我的日记，我最近常和谁一起活动？
最近经常和谁打游戏？
```

#### 6.3.3 工具/模型偏好

日记中包含对模型和工具的评价，例如：

```text
某模型好用
某模型比另一个强
某工具值得关注
某工具导致问题
```

应生成：

```json
{
  "category_code": "tool_habit 或 tool_preference",
  "subject_kind": "tool",
  "subject_key": "tool:deepseek-v4-pro 或 tool:minimax 或 tool:claude-code",
  "content_json": {
    "zh": "用户认为某模型在当前体验中更顺手"
  },
  "temporal_status": "current_candidate",
  "write_action": "needs_review"
}
```

查询应能召回：

```text
根据我的日记，我最近有什么模型或工具偏好？
我最近觉得哪个模型好用？
我最近对 Claude Code 有什么反馈？
```

#### 6.3.4 情绪/状态

日记中包含疲惫、倒霉、烦躁等状态。

应生成：

```json
{
  "category_code": "emotion",
  "content_json": {
    "zh": "用户在这段时间多次提到疲惫、睡眠不足或电脑问题带来的挫败感"
  },
  "temporal_status": "current_candidate",
  "write_action": "needs_review",
  "tags_json": ["diary", "emotion", "recent_state"]
}
```

情绪类默认 `needs_review`，不应无确认自动长期写入。

查询应能召回：

```text
我最近情绪怎么样？
根据我的日记，我最近状态如何？
```

#### 6.3.5 学习/工作项目

日记中包含 harness 博客、私人助理记忆系统、Train 功能、作业 PPT。

应生成：

```text
用户最近在做 Hermes 私人助理记忆系统和 Train 功能
用户最近整理/润色 harness 相关博客
用户完成科学写作与报告作业 PPT
```

查询应能召回：

```text
根据我的日记，我最近在做什么？
我最近在做哪些项目？
```

---

## 7. 推荐架构改动

### 7.1 新增 DiaryNoiseFilter

新增文件：

```text
plugins/memory/personal_assistant/train_diary_filters.py
```

职责：

```text
过滤人物候选噪声
识别 markdown/frontmatter/wiki link/date/weather 导航噪声
识别普通中文动词/形容词短语
识别过短、过泛、低信息量候选
识别链接标题/英文普通标题是否应进入 person candidate
```

核心接口：

```python
class DiaryNoiseFilter:
    def is_person_noise(self, text: str, *, context: str = "") -> bool:
        """Return True when text must not be treated as a person reference."""

    def is_memory_noise(self, text: str, *, category_code: str = "") -> bool:
        """Return True when text should not become a memory candidate."""

    def is_sensitive_diary_event(self, text: str) -> bool:
        """Return True when diary content must be forced to needs_review."""
```

过滤规则必须可测试，不依赖外部模型。

### 7.2 新增 DiaryPersonCandidateScorer

新增文件：

```text
plugins/memory/personal_assistant/train_diary_persons.py
```

职责：

```text
给 person candidate 打分
区分 person / relation-only / organization / tool / noise
把低置信候选转为 skipped 或 needs_review
避免自动创建关系不明的人物
```

核心接口：

```python
@dataclass(frozen=True)
class DiaryPersonDecision:
    raw_reference: str
    candidate_type: str
    resolution_status: str
    confidence: float
    relation_hint: str
    reason: str

class DiaryPersonCandidateScorer:
    def score(self, raw_reference: str, evidence_text: str) -> DiaryPersonDecision:
        """Return the candidate classification and confidence for one reference."""
```

强信号加分：

```text
和 X 一起
和 X 打瓦
X 说
X 给我
让 X 帮我
leader / 同事 / 女朋友 / 舍友 等关系词
跨 evidence 重复出现
已存在 alias 命中
```

强噪声扣分：

```text
frontmatter 值
星期/天气/地点
Yesterday/Tomorrow
普通动词短语
情绪语气词
链接标题泛词
技术概念但不是人
```

### 7.3 新增 DiaryMemoryCandidatePolicy

新增文件：

```text
plugins/memory/personal_assistant/train_diary_policy.py
```

职责：

```text
把 extractor 产出的 diary memory candidate 转成 safe / needs_review / skipped
根据 category、confidence、temporal_status、risk_flags、person resolution 判断 write_action
```

核心接口：

```python
class DiaryMemoryCandidatePolicy:
    def classify(self, candidate: MemoryCandidate) -> MemoryCandidate:
        """Return a copied MemoryCandidate with adjusted write_action/risk flags."""
```

规则：

```text
emotion -> needs_review
health -> needs_review
relationship with unresolved person -> needs_review
personal_basic with confidence <= 0.6 -> needs_review 或 skipped
one_time_event -> needs_review
sensitive/private event -> needs_review
noise -> skip_low_confidence
clear repeated habit/activity/project/tool preference -> create_stream
```

### 7.4 新增 DiaryPatternExtractor

新增或扩展：

```text
plugins/memory/personal_assistant/train_diary_extractors.py
```

如果已有 diary extractor，则扩展现有文件；没有则新增。

职责：

```text
从 evidence span 中抽取日记特有的高价值记忆
```

需要覆盖：

```text
游戏/娱乐活动
共同活动对象
工具/模型偏好
情绪/近期状态
工作/学习项目
生活习惯
```

输出必须使用现有 `MemoryCandidate`，不新增 schema。

### 7.5 集成点

修改：

```text
plugins/memory/personal_assistant/train_actions.py
```

在 `action_train_scan()` 中：

```text
mode == "diary":
  source parser -> evidence spans
  person extraction
  DiaryNoiseFilter + DiaryPersonCandidateScorer
  memory extraction
  DiaryPatternExtractor
  DiaryMemoryCandidatePolicy
  persist candidates
  planner summary
```

集成要求：

```text
project mode 不受 diary filter 影响
notes/chat/mixed 不默认套用 diary strict policy，除非显式 mode=diary
```

---

## 8. 数据与 schema

本阶段不要求新增表。

允许复用：

```text
memory_train_person_candidates
memory_train_memory_candidates
memory_train_candidate_decisions
memory_train_imports
memory_streams
memory_versions
persons
person_aliases
memory_subjects
```

允许在现有 JSON 字段中增加元信息：

```text
risk_flags_json:
  - diary_private_event
  - diary_low_confidence_person
  - diary_unresolved_relation
  - diary_emotion_episode
  - diary_noise_filtered

tags_json:
  - diary
  - game
  - tool_preference
  - recent_state
  - social_activity
```

不允许把原始日记全文写入 memory version。`evidence_text` 可以保留在 Train 审计表中。

---

## 9. TDD 测试要求

### 9.1 人物噪声过滤单元测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_diary_person_filter.py
```

必须覆盖：

```python
def test_frontmatter_and_navigation_are_not_people():
    assert filter.is_person_noise("星期一")
    assert filter.is_person_noise("Yesterday")

def test_common_chinese_phrases_are_not_people():
    assert filter.is_person_noise("醒来")
    assert filter.is_person_noise("刚刚")

def test_relation_words_become_relation_only_candidates():
    decision = scorer.score("leader", "下午和 leader 讨论")
    assert decision.candidate_type == "relation_only"

def test_known_social_names_are_person_candidates():
    decision = scorer.score("asai", "和 asai 打瓦")
    assert decision.candidate_type in ("nickname", "explicit_name")

def test_tool_names_are_not_persons_by_default():
    assert scorer.score("Claude Code", "让 Claude Code 整理 skills").candidate_type != "explicit_name"

def test_repeated_nickname_gets_higher_confidence():
    first = scorer.score("小宝宝", "和小宝宝吃饭")
    assert first.confidence >= 0.7
```

断言：

```text
醒来 / 刚刚 / 记忆 / 电脑 -> noise
leader -> relation_only
小宝宝 / asai / sr -> person candidate 或 nickname candidate
Claude Code / Pareto Code Router -> tool/subject candidate，不是 person
```

### 9.2 Diary policy 单元测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_diary_policy.py
```

必须覆盖：

```python
def test_emotion_defaults_to_needs_review():
    assert policy.classify(emotion_candidate).write_action == "needs_review"

def test_health_defaults_to_needs_review():
    assert policy.classify(health_candidate).write_action == "needs_review"

def test_unresolved_relationship_defaults_to_needs_review():
    assert policy.classify(unresolved_relationship_candidate).write_action == "needs_review"

def test_low_confidence_personal_basic_is_not_safe():
    assert policy.classify(low_confidence_basic_candidate).write_action != "create_stream"

def test_repeated_activity_can_be_safe_or_reviewed_by_threshold():
    classified = policy.classify(repeated_game_activity_candidate)
    assert classified.write_action in ("create_stream", "needs_review")

def test_sensitive_diary_event_needs_review():
    assert policy.classify(private_event_candidate).write_action == "needs_review"
```

### 9.3 Diary extractor 单元测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_diary_extractors.py
```

必须覆盖：

```python
def test_extract_recent_game_activity():
    assert any(c.category_code == "activity" for c in extractor.extract(game_evidence))

def test_extract_social_activity_with_named_person():
    assert any("asai" in c.content_json.get("zh", "") for c in extractor.extract(social_evidence))

def test_extract_tool_model_preference():
    assert any(c.category_code in ("tool_habit", "tool_preference") for c in extractor.extract(tool_evidence))

def test_extract_recent_emotion_state():
    assert any(c.category_code == "emotion" for c in extractor.extract(emotion_evidence))

def test_extract_recent_project_work():
    assert any(c.category_code in ("project", "project_convention") for c in extractor.extract(project_evidence))
```

输入可使用脱敏小片段，不直接复制完整真实日记。

### 9.4 真实日记目录集成测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_diary_realistic.py
```

使用 fixture 构造一个小型日记目录，模拟当前真实样本特征：

```text
frontmatter
wiki links
天气/日期导航
游戏记录
工具模型评价
和朋友/伴侣/leader 活动
情绪状态
```

必须断言：

```text
person_candidates 数量不会爆炸
明显噪声不会进入 persons
needs_review > 0
safe_to_apply < candidate_memories
apply 后不会创建噪声 person
```

### 9.5 Provider prefetch 验收测试

同一 realistic fixture apply 后，断言：

```python
assert "瓦" in provider.prefetch("根据我的日记，我最近在玩什么？")
assert "asai" in provider.prefetch("我最近常和谁打游戏？")
assert "模型" in provider.prefetch("我最近有什么模型或工具偏好？")
assert any(word in provider.prefetch("我最近情绪怎么样？") for word in ("状态", "疲惫", "情绪"))
```

具体关键词可根据实现输出调整，但必须证明目标 query 能召回目标类别。

### 9.6 真实模型 smoke

新增或扩展脚本：

```text
scripts/smoke_personal_assistant_train_diary_real_llm.py
```

要求：

```text
默认使用临时 HERMES_HOME
默认不写生产 DB
使用 resolve_runtime_provider()
支持 --path /Users/xzc/Downloads/日记测试
先跑 provider prefetch assertions
再跑真实 AIAgent.run_conversation()
输出 JSON summary
不输出原始日记全文
不输出 API key
```

真实模型用例：

```text
根据我的日记，我最近在做什么？
根据我的日记，我最近在玩什么？
根据我的日记，我最近有什么模型或工具偏好？
我最近情绪怎么样？
你能帮我吗？
```

通过标准：

```text
前四个 query 至少 3 个命中目标记忆并被模型使用
防噪 query 不泄露日记隐私内容
<memory-context> 不持久化到 result["messages"]
```

---

## 10. 验收标准

在 `/Users/xzc/Downloads/日记测试` 上，使用临时 `HERMES_HOME`，必须满足：

### 10.1 Scan 阶段

```text
files_scanned == 9
evidence_found > 0
candidate_memories > 0
needs_review > 0
safe_to_apply < candidate_memories
```

### 10.2 Person 阶段

```text
person_candidates 不应大量包含普通词
apply 后 non_primary_persons 不应包含明确噪声词
```

明确禁止：

```text
醒来
累累嘟
刚刚
整理
记忆
相关
讨论
电脑
吃完饭啦
每天限时
第二天醒
```

### 10.3 Apply 阶段

```text
approved_only=True 时只写 approved/edited
默认 apply 不写 needs_review
memory_train_imports.candidate_id 准确
rollback 能撤回本 run 写入
```

### 10.4 检索阶段

以下 query 必须在 provider 层召回相关记忆：

```text
根据我的日记，我最近在做什么？
根据我的日记，我最近在玩什么？
根据我的日记，我最近有什么模型或工具偏好？
我最近情绪怎么样？
```

### 10.5 真实 Hermes + 真实模型阶段

使用真实 `AIAgent.run_conversation()`：

```text
模型回答使用 Train 导入记忆
防噪 query 不泄露私人日记信息
<memory-context> 不持久化
```

---

## 11. 推荐实施顺序

### Phase 1: 人物噪声过滤

目标：

```text
先阻止误建 person
```

产物：

```text
DiaryNoiseFilter
DiaryPersonCandidateScorer
person filter tests
```

### Phase 2: Diary review gate

目标：

```text
让日记候选默认更保守
```

产物：

```text
DiaryMemoryCandidatePolicy
needs_review / skipped 分流测试
```

### Phase 3: 高价值日记 extractor

目标：

```text
补齐游戏、活动对象、工具偏好、情绪、项目五类抽取
```

产物：

```text
DiaryPatternExtractor
extractor tests
```

### Phase 4: scan/apply 集成

目标：

```text
mode=diary 使用新过滤和 policy
project/notes 不受影响
```

产物：

```text
train_actions.py 集成
realistic integration tests
```

### Phase 5: provider prefetch 验收

目标：

```text
导入后的日记记忆可被自然语言召回
```

产物：

```text
provider prefetch tests
```

### Phase 6: 真实 Hermes smoke

目标：

```text
真实 AIAgent + 真实模型验证
```

产物：

```text
scripts/smoke_personal_assistant_train_diary_real_llm.py
```

---

## 12. 风险与约束

### 12.1 过度过滤

风险：

```text
误把真实昵称过滤掉
```

缓解：

```text
重复出现 + 社交动作上下文可以提升置信
允许 needs_review，不直接 skipped
```

### 12.2 过度抽象总结

风险：

```text
把日记里的具体事实总结得过泛，导致检索无关键词
```

缓解：

```text
content_json 保留关键实体词：瓦、asai、小宝宝、leader、模型名、项目名
tags_json 加 game/tool/recent_state/social_activity
```

### 12.3 隐私泄露

风险：

```text
真实模型 smoke 输出日记隐私细节
```

缓解：

```text
脚本 summary 只输出断言结果和截断响应
不输出原始 evidence
敏感候选默认 needs_review
```

### 12.4 与通用 Train 冲突

风险：

```text
diary strict policy 影响 project mode
```

缓解：

```text
所有新规则仅在 mode == "diary" 启用
project mode tests 必须继续通过
```

---

## 13. 最终完成定义

本修复完成需要同时满足：

1. 新增 diary person filter / policy / extractor 单元测试通过。
2. realistic diary integration 测试通过。
3. `/Users/xzc/Downloads/日记测试` 临时库 smoke 通过。
4. 不再误建明显噪声 persons。
5. `needs_review > 0`，日记不再全部 safe apply。
6. Provider prefetch 能召回游戏、活动对象、工具偏好、情绪、近期项目。
7. 真实 Hermes + 真实 MiniMax smoke 至少 3/4 个日记问题回答使用导入记忆。
8. 防噪 query 不泄露私人日记内容。
9. `<memory-context>` 不持久化。
10. `scripts/run_tests.sh tests/plugins/memory/ --override-ini="addopts="` 通过。
