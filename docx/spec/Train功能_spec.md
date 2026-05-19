# Train 批量记忆训练系统 Spec

## 1. 背景

`personal_assistant` 已经从“人物关系与偏好记忆”扩展为更通用的长期记忆系统。当前已经具备以下基础能力：

```text
记忆流
  -> memory_streams 表示长期主题
  -> memory_versions 表示主题随时间演化

人物与关系解析
  -> persons / person_aliases / relationship memory
  -> IdentityResolver / AliasResolver / QueryResolver

通用主体
  -> memory_subjects 表示 project / tool / environment / workflow 等非人物主体

结构化检索 + FTS5 + 语义召回
  -> owner / person / relation / category / subject / text / semantic 融合召回

动态记忆注入
  -> prefetch() 每轮按 query 临时注入相关记忆

人格系统
  -> 记忆写入不分人格，检索和注入按人格侧重不同
```

目前系统主要通过两种方式获得记忆：

1. 用户在聊天中自然提到信息，由 `sync_turn()` 自动提取。
2. 用户通过 CLI / tool 明确添加人物、事实、项目约定等记忆。

但真实用户已经有大量历史资料：

```text
日记
聊天记录
笔记
项目文档
代码仓库
git 历史
issue / commit message
历史 spec / plan
```

这些资料里包含大量长期有价值的信息，但不能简单“全文导入”。它们需要被转成：

```text
可追溯
有时间边界
能区分当前和历史
能正确识别人物
能合并到已有记忆流
能被 search / prefetch / persona / opportunity 使用
```

因此需要新增 `Train` 功能。

---

## 2. 一句话目标

新增一个批量训练入口：

```text
hermes personal_assistant train <path>
```

它能扫描用户指定路径，提取用户相关信息、人物关系、项目约定、工具习惯、环境配置和历史演进，并生成可审计的写入计划。用户确认后，系统将候选信息写入现有记忆流模型：

```text
memory_streams
memory_versions
persons
person_aliases
memory_subjects
memory_subject_aliases
FTS index
semantic index
```

Train 的本质不是“导入文件”，而是：

```text
把外部资料转成可追溯、有时间边界、能演化、能检索和注入的记忆流。
```

---

## 3. 非目标

本阶段不做：

1. 不把原始文件全文塞进 memory_versions。
2. 不直接让 LLM 对整个目录一次性总结后写入。
3. 不跳过 dry-run 直接批量写入。
4. 不用 Train 替代聊天中的自动记忆。
5. 不把旧日记中的历史事实直接覆盖当前事实。
6. 不把 git 历史中的旧实现当成项目当前状态。
7. 不把 AI thinking、工具日志、错误尝试默认写入长期记忆。
8. 不自动导入 secrets、token、password、私钥、cookie、JWT。
9. 不创建人格私有记忆。
10. 不做跨 owner 共享训练。
11. 不要求一开始支持所有文件格式。
12. 不要求一开始支持远程仓库、Google Drive、Notion、邮件等外部源。

---

## 4. 核心原则

### 4.1 Train 默认 dry-run

Train 默认只生成写入计划，不修改记忆库：

```bash
hermes personal_assistant train ~/Diary --mode diary
```

默认行为等价于：

```bash
hermes personal_assistant train ~/Diary --mode diary --dry-run
```

真正写入必须显式：

```bash
hermes personal_assistant train apply <run_id>
```

或者：

```bash
hermes personal_assistant train ~/Diary --mode diary --apply
```

### 4.2 Train 必须可审计

每条写入的记忆都必须能回答：

```text
它来自哪个文件？
来自哪一行/哪个段落/哪个 commit？
原文证据是什么？
发生时间是什么？
为什么判断为当前事实或历史事实？
为什么复用了这个 person / subject？
为什么新建了这个 person / subject？
为什么跳过某条候选？
```

### 4.3 Train 必须尊重记忆流时间语义

旧资料不能无条件覆盖当前事实。

日记、笔记、git 历史都应该提供时间线信息。Train 写入时必须尽量推断：

```text
source_time   原始资料发生时间
observed_at   系统扫描到该资料的时间
valid_from    记忆从什么时候开始成立
valid_to      记忆到什么时候不再成立
```

例如：

```text
2025-08-01: 我最近喜欢日料
2026-01-10: 最近不太吃日料了，更喜欢火锅
```

应生成同一个偏好 stream 的两个 version：

```text
version 1:
  content: 喜欢日料
  valid_from: 2025-08-01
  valid_to: 2026-01-10

version 2:
  content: 更喜欢火锅
  valid_from: 2026-01-10
  valid_to: null
```

### 4.4 Train 必须正确识别人物

人物识别是核心能力，不是附属能力。

Train 必须避免：

```text
遗漏真实人物
把同一人重复建档
把不同人误合并
把关系称谓当成人名
把代词当成新人物
把 git author / bot / package maintainer 当成私人关系人物
```

### 4.5 Train 写入不分人格

Train 扫描出来的信息应该统一进入 owner 的共享记忆库。

人格只影响后续：

```text
检索
排序
注入
表达
机会建议
```

不得出现：

```text
AI 伴侣专属记忆库
实习生专属记忆库
生活管家专属记忆库
```

### 4.6 证据优先，抽象谨慎

Train 可以生成两类记忆：

```text
事件型记忆
  某天发生过什么

模式型记忆
  多条证据反复出现后形成的稳定倾向
```

单条日记里的情绪不应直接变成永久人格判断。

例如：

```text
今天很烦，不想见任何人
```

应写成：

```text
[2026-02-10 / emotion] 当天感到烦躁，倾向减少社交
```

只有多次出现时，才建议生成：

```text
[emotion_pattern] 用户在高压工作期容易社交回避
```

---

## 5. 用户体验

### 5.1 日记训练

```bash
hermes personal_assistant train ~/Diary --mode diary --since 2025-01-01
```

输出：

```text
Train run: tr_20260519_001
Source: ~/Diary
Mode: diary

Scanned:
- files: 128
- candidate evidence spans: 412
- candidate memories: 96

Person decisions:
- reused: 12
- new candidates: 3
- ambiguous: 2
- skipped weak references: 18

Memory plan:
- create streams: 21
- update streams: 34
- add historical versions: 17
- needs review: 8
- skipped duplicates: 16

No database changes were written.
Run `hermes personal_assistant train report tr_20260519_001` for details.
Run `hermes personal_assistant train apply tr_20260519_001` to apply safe items.
```

### 5.2 项目训练

```bash
hermes personal_assistant train /Users/xzc/Downloads/hermes-agent --mode project --git
```

输出：

```text
Project detected: hermes-agent

Current-state candidates:
- test command: scripts/run_tests.sh
- personal_assistant database path
- provider architecture

Historical candidates:
- memory schema migration history
- FTS5 introduction
- semantic recall introduction
- persona system introduction

Potential stale facts:
- old direct pytest instructions
- old profile/facts storage path
```

### 5.3 查看报告

```bash
hermes personal_assistant train report tr_20260519_001
```

报告必须包含：

```text
run summary
source summary
person decisions
subject decisions
candidate memory table
write plan
skipped items with reasons
risk warnings
```

### 5.4 应用计划

```bash
hermes personal_assistant train apply tr_20260519_001
```

默认只应用 safe candidates：

```text
resolved person
resolved subject
high confidence
no conflict
no secret risk
clear occurred_at
```

需要人工确认的候选默认不应用，除非：

```bash
hermes personal_assistant train apply tr_20260519_001 --include-review
```

### 5.5 回滚

```bash
hermes personal_assistant train rollback tr_20260519_001
```

回滚本次 run 写入的 streams / versions / aliases / subjects。

如果某条 stream 在 run 之后又被用户手动更新，rollback 不应硬删除最新版本，应进入冲突提示。

---

## 6. CLI / Tool API

### 6.1 CLI 命令

新增：

```bash
hermes personal_assistant train scan <path>
hermes personal_assistant train report <run_id>
hermes personal_assistant train apply <run_id>
hermes personal_assistant train rollback <run_id>
hermes personal_assistant train status [run_id]
hermes personal_assistant train list
```

也支持简写：

```bash
hermes personal_assistant train <path>
```

等价于：

```bash
hermes personal_assistant train scan <path> --dry-run
```

### 6.2 scan 参数

```text
path                    必填，文件或目录
--mode                  auto | diary | notes | project | chat | mixed
--since                 只扫描该日期之后的资料
--until                 只扫描该日期之前的资料
--git                   项目模式下扫描 git history
--max-files             最大文件数
--max-bytes             单文件最大读取字节
--include               glob 白名单
--exclude               glob 黑名单
--dry-run               默认 true
--apply                 扫描后直接应用 safe candidates
--review-threshold      人工确认阈值
--locale                zh | en | auto
--persona-scope         可选，仅影响报告展示，不影响写入
```

### 6.3 provider tool action

在 `PersonalAssistantProvider.handle_tool_call()` 中新增 action：

```text
train_scan
train_report
train_apply
train_rollback
train_status
train_list
```

其中 `train_scan` 返回：

```json
{
  "success": true,
  "run_id": "tr_20260519_001",
  "dry_run": true,
  "summary": {
    "files_scanned": 128,
    "candidate_memories": 96,
    "safe_to_apply": 72,
    "needs_review": 8,
    "skipped": 16
  },
  "person_summary": {
    "reused": 12,
    "new_candidates": 3,
    "ambiguous": 2,
    "skipped_weak": 18
  }
}
```

---

## 7. 数据模型

### 7.1 新增表：memory_train_runs

```sql
CREATE TABLE IF NOT EXISTS memory_train_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    owner_user_id INTEGER NOT NULL,
    source_path TEXT NOT NULL,
    source_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    dry_run INTEGER NOT NULL DEFAULT 1,
    config_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at TEXT,
    finished_at TEXT,
    error_message TEXT,
    FOREIGN KEY (owner_user_id) REFERENCES app_users(id)
);
```

`status` 取值：

```text
draft
scanning
planned
partially_applied
applied
failed
rolled_back
cancelled
```

### 7.2 新增表：memory_train_sources

```sql
CREATE TABLE IF NOT EXISTS memory_train_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    source_uri TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_hash TEXT,
    source_mtime TEXT,
    source_time TEXT,
    parser_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE
);
```

`source_kind` 示例：

```text
file
markdown_entry
json_record
git_commit
git_diff
git_file_snapshot
```

### 7.3 新增表：memory_train_evidence

```sql
CREATE TABLE IF NOT EXISTS memory_train_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    source_id INTEGER NOT NULL,
    evidence_hash TEXT NOT NULL,
    evidence_text TEXT NOT NULL,
    occurred_at TEXT,
    observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    locator_json TEXT NOT NULL DEFAULT '{}',
    sensitivity TEXT NOT NULL DEFAULT 'normal',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES memory_train_sources(id) ON DELETE CASCADE
);
```

`locator_json` 示例：

```json
{
  "path": "/Users/xzc/Diary/2026-01-10.md",
  "line_start": 12,
  "line_end": 18
}
```

git evidence：

```json
{
  "repo": "/Users/xzc/Downloads/hermes-agent",
  "commit": "abc123",
  "file": "plugins/memory/personal_assistant/provider.py",
  "diff_hunk": "@@ -120,6 +120,12 @@ class PersonalAssistantProvider"
}
```

### 7.4 新增表：memory_train_person_candidates

```sql
CREATE TABLE IF NOT EXISTS memory_train_person_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    evidence_id INTEGER NOT NULL,
    raw_reference TEXT NOT NULL,
    normalized_reference TEXT NOT NULL,
    relation_hint TEXT,
    name_hint TEXT,
    pronoun_hint TEXT,
    workplace_hint TEXT,
    role_hint TEXT,
    candidate_type TEXT NOT NULL,
    resolution_status TEXT NOT NULL,
    resolved_person_id INTEGER,
    confidence REAL NOT NULL DEFAULT 0.0,
    decision_reason TEXT NOT NULL DEFAULT '',
    candidates_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (evidence_id) REFERENCES memory_train_evidence(id) ON DELETE CASCADE,
    FOREIGN KEY (resolved_person_id) REFERENCES persons(id)
);
```

`candidate_type`：

```text
explicit_name
relation_name
relation_only
pronoun
alias
project_actor
organization
unknown
```

`resolution_status`：

```text
resolved
new_candidate
ambiguous
insufficient
skipped
```

### 7.5 新增表：memory_train_memory_candidates

```sql
CREATE TABLE IF NOT EXISTS memory_train_memory_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    evidence_id INTEGER NOT NULL,
    subject_kind TEXT NOT NULL,
    subject_key TEXT,
    subject_person_id INTEGER,
    memory_subject_id INTEGER,
    related_person_id INTEGER,
    category_code TEXT NOT NULL,
    content_json TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    occurred_at TEXT,
    valid_from TEXT,
    valid_to TEXT,
    confidence REAL NOT NULL DEFAULT 0.0,
    temporal_status TEXT NOT NULL DEFAULT 'current_candidate',
    write_action TEXT NOT NULL,
    target_stream_id INTEGER,
    decision_status TEXT NOT NULL DEFAULT 'planned',
    decision_reason TEXT NOT NULL DEFAULT '',
    risk_flags_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (evidence_id) REFERENCES memory_train_evidence(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_person_id) REFERENCES persons(id),
    FOREIGN KEY (memory_subject_id) REFERENCES memory_subjects(id),
    FOREIGN KEY (target_stream_id) REFERENCES memory_streams(id)
);
```

`temporal_status`：

```text
current_candidate
historical
stale_candidate
superseded
one_time_event
uncertain
```

`write_action`：

```text
create_stream
update_current
add_historical_version
backfill_relationship
create_person
create_subject
skip_duplicate
skip_low_confidence
needs_review
reject_sensitive
reject_thinking
```

### 7.6 新增表：memory_train_imports

```sql
CREATE TABLE IF NOT EXISTS memory_train_imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    candidate_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    stream_id INTEGER,
    version_id INTEGER,
    person_id INTEGER,
    subject_id INTEGER,
    alias_id INTEGER,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rollback_status TEXT NOT NULL DEFAULT 'active',
    rollback_reason TEXT,
    FOREIGN KEY (run_id) REFERENCES memory_train_runs(run_id) ON DELETE CASCADE,
    FOREIGN KEY (candidate_id) REFERENCES memory_train_memory_candidates(id)
);
```

---

## 8. 模块设计

### 8.1 train_models.py

定义纯数据对象：

```python
TrainRun
TrainConfig
TrainSource
EvidenceSpan
PersonCandidate
PersonResolution
MemoryCandidate
MemoryWritePlan
TrainReport
```

要求：

1. 不直接访问数据库。
2. 不调用 provider。
3. 可被单元测试独立验证。

### 8.2 train_repository.py

封装新增表读写：

```python
TrainRunRepository
TrainSourceRepository
TrainEvidenceRepository
TrainPersonCandidateRepository
TrainMemoryCandidateRepository
TrainImportRepository
```

要求：

1. 所有 SQL 参数化。
2. run_id 唯一。
3. apply/rollback 相关写入需要事务。
4. 支持按 run_id 查询完整报告。

### 8.3 train_scanner.py

负责路径扫描和文件过滤：

```python
TrainScanner.scan(path, config) -> list[TrainSource]
```

默认排除：

```text
.git/objects
node_modules
venv
.venv
__pycache__
dist
build
.next
.cache
coverage
*.png
*.jpg
*.jpeg
*.gif
*.pdf
*.zip
*.db
*.sqlite
*.pem
*.key
*.env
```

支持的 MVP 文件：

```text
.md
.txt
.json
.jsonl
.yaml
.yml
git commit metadata
git diff text
```

### 8.4 train_parsers.py

负责从 source 生成 evidence spans：

```python
MarkdownDiaryParser
PlainTextParser
JsonRecordParser
GitHistoryParser
ProjectCurrentStateParser
```

日记时间推断优先级：

```text
frontmatter date
文件名日期：2026-01-10.md
父目录日期：2026/01/10.md
正文标题日期：# 2026-01-10
文件 mtime
```

项目时间推断：

```text
git commit author date
git commit committer date
file mtime
当前文件扫描时间
```

### 8.5 train_person_resolver.py

Train 专用人物解析器。

输入：

```python
EvidenceSpan
existing persons
existing person_aliases
existing relationship memories
run-level previously resolved candidates
```

输出：

```python
PersonResolution
```

状态：

```text
resolved
new_candidate
ambiguous
insufficient
skipped
```

必须复用：

```text
AliasResolver
IdentityResolver
PersonRepository
PersonAliasRepository
MemoryStreamRepository.find_persons_by_relation
```

但不能只调用现有 resolver。Train 需要跨 evidence 聚合能力。

### 8.6 train_extractors.py

负责从 evidence 中提取 MemoryCandidate。

MVP extractor：

```text
DiaryPersonalExtractor
DiaryEmotionExtractor
DiaryRelationshipExtractor
DiaryGoalExtractor
DiaryHabitExtractor
ProjectConventionExtractor
ProjectEnvironmentExtractor
ProjectWorkflowExtractor
ProjectArchitectureExtractor
```

这些 extractor 应优先基于规则和现有 learning 模块：

```text
learning.py
learning_identity.py
learning_general.py
```

后续可以接入 LLM extraction，但 MVP 不应依赖外部 LLM 才能通过核心测试。

### 8.7 train_planner.py

负责把候选记忆映射到写入计划。

输入：

```python
MemoryCandidate
existing memory streams
current versions
historical versions
person resolutions
subject resolutions
```

输出：

```python
MemoryWritePlan
```

核心判断：

```text
是否已有相同 stream
是否是旧版本
是否是当前版本更新
是否是重复证据
是否存在冲突
是否需要人工确认
是否应拒绝
```

### 8.8 train_applier.py

负责执行写入计划。

写入顺序：

```text
1. create/reuse person
2. create/reuse aliases
3. create/reuse memory_subject
4. create/update memory_stream
5. create memory_version
6. record memory_train_imports
7. sync FTS
8. sync semantic
```

必须事务化：

```text
一个 candidate 写入失败，不应留下半条 person / alias / stream
```

批量 apply 可按 candidate 事务，避免单条失败导致整次 run 全部失败。

### 8.9 train_reporter.py

负责生成 CLI 和 JSON 报告。

报告必须包含：

```text
summary
person decisions
subject decisions
memory candidates
write plan
risk flags
skipped reasons
apply result
rollback result
```

---

## 9. 人物识别与消歧

### 9.1 人物候选类型

Train 必须识别：

```text
显式姓名：
  Emma、Emma Chen、段勇、小陈、王明

关系称谓：
  女朋友、leader、同事、客户、导师、朋友

组合称谓：
  我同事 Emma、leader 段勇、客户 Acme 的张经理

别名：
  老段、勇哥、Duan、dy、小王

代词：
  她、他、ta、they、her、him

组织/客户：
  搜狐、Acme、OpenAI、某某团队

项目 actor：
  git author、reviewer、issue assignee、bot
```

### 9.2 禁止自动建人的场景

以下场景不得自动创建 person：

```text
只有“同事说明天再看方案”
只有“她说这个设计不错”
只有“客户反馈接口太慢”
只有 git author = dependabot
只有 package maintainer
只有组织名：搜狐 / Acme / OpenAI
只有角色名：leader / manager / reviewer
```

这些应进入：

```text
insufficient
skipped
organization subject
project_actor metadata
needs_review
```

### 9.3 可自动复用 person 的场景

```text
display_name 精确匹配
active alias 精确匹配
relation alias 唯一匹配
同一 run 中已确认 alias
“小陈（Emma Chen）”这类括号共现
“Emma Chen 又叫小陈”这类明确 alias 语句
```

### 9.4 可自动建议新建 person 的场景

必须同时满足：

```text
有明确姓名或稳定称呼
有 relation_hint 或上下文身份
没有命中已有 person/alias
没有命中 ambiguous
不是组织/项目/bot
不是纯代词
证据置信度 >= new_person_threshold
```

例：

```text
段勇是我的 leader，工作在搜狐。
```

可生成：

```text
new person: 段勇
relation: leader
basic: 工作在搜狐
```

例：

```text
今天和同事 Emma 聊了论文。
```

可生成：

```text
new person: Emma
relation: colleague
memory: Emma 和用户聊过论文
```

### 9.5 ambiguous 必须阻断写入

如果已有两个人都有 alias：

```text
小王 -> 王明
小王 -> 王强
```

Train 遇到：

```text
小王喜欢摄影
```

不得写入任何一个人，也不得新建第三个“小王”。

必须生成：

```text
resolution_status: ambiguous
candidates:
  - 王明
  - 王强
write_action: needs_review
```

### 9.6 同名不同人不得误合并

以下证据应保持区分：

```text
同事小王在做后端
朋友小王喜欢摄影
```

如果没有更多证据证明是同一个人，应进入 ambiguous 或 new candidates review。

### 9.7 同一人多别名不得重复建档

以下证据应合并或进入确认，不得自动建 3 人：

```text
Emma 在做后端
Emma Chen 今天发了方案
小陈说 API 需要改
```

如果系统已有：

```text
Emma Chen alias: 小陈, Emma
```

必须复用同一个 person。

### 9.8 项目 actor 与私人 person 区分

项目训练时：

```text
git author: dependabot
```

不得创建 person。

```text
commit author: Emma
```

也不得默认创建私人 person，除非 evidence 中出现用户关系：

```text
我同事 Emma 提交了 provider migration。
Emma 是我的同事，她在做 backend。
```

项目 actor 可以作为：

```text
metadata_json.actor
```

或后续扩展为：

```text
memory_subjects subject_kind=project_actor
```

MVP 不要求建 project_actor subject。

### 9.9 dry-run 人物报告

report 必须展示：

```text
Person decisions:

Reused:
- 段勇 -> person_id=8
  reason: display_name exact match
  evidence: "段勇是我的 leader，工作在搜狐"

New candidates:
- Emma
  relation_hint: colleague
  evidence_count: 3

Ambiguous:
- 小王
  candidates: 王明, 王强
  action: needs_review

Skipped:
- 她
  reason: pronoun without resolvable antecedent
- 同事
  reason: relation-only reference
- dependabot
  reason: bot/project actor
```

---

## 10. 时间语义

### 10.1 时间字段定义

```text
source_time
  原始资料的时间。日记日期、commit date、聊天消息时间。

occurred_at
  evidence 描述的事件发生时间。通常等于 source_time，但正文可能另有时间表达。

observed_at
  Train 扫描到资料的时间。

valid_from
  记忆从什么时候开始成立。

valid_to
  记忆到什么时候不再成立。
```

### 10.2 时间表达解析

支持 MVP：

```text
今天
昨天
明天
上周
下周
上个月
半年前
最近
现在
以前
后来
不再
已经
计划
打算
```

相对时间必须基于 `source_time`，不能基于当前扫描时间。

例如日记日期是 `2025-10-01`：

```text
下周开始健身
```

应解析为：

```text
valid_from: 2025-10-08 左右
```

而不是 2026 年当前日期的下周。

### 10.3 当前事实与历史事实

判断规则：

```text
当前文件 / HEAD 附近证据
  -> 当前事实权重高

旧日记 / 旧 commit
  -> 默认 historical 或 stale_candidate

含“现在/目前/当前”
  -> current_candidate

含“以前/当时/曾经”
  -> historical

含“不再/已经改成/后来换成”
  -> superseded signal

含“计划/打算/想要”
  -> goal/intent，不等于已完成事实
```

### 10.4 版本合并

当同一 stream 出现新旧事实：

```text
旧事实: 喜欢日料
新事实: 更喜欢火锅
```

应：

```text
关闭旧版本 valid_to
新增当前版本
```

当旧证据比当前版本更旧：

```text
只补历史版本
不得覆盖 current version
```

### 10.5 项目 git 历史

项目模式下：

```text
HEAD 当前文件
  -> 当前事实

git log 旧 commit
  -> 历史演进证据

旧 commit 中的实现方式
  -> historical unless still present in current files

旧 commit 删除的方案
  -> superseded
```

例如：

```text
旧 commit: provider uses sqlite_store/profile facts
新 commit: provider migrated to repositories memory_streams/memory_versions
```

应记录：

```text
[hermes-agent / architecture_history] 早期 personal_assistant 使用 sqlite_store/profile facts。
[hermes-agent / architecture] 当前 personal_assistant 使用 repository-backed memory_streams/memory_versions。
```

---

## 11. 信息抽取

### 11.1 日记抽取类别

MVP 支持：

```text
personal_basic
interest
habit
goal
health
career
relationship
emotion
emotion_pattern
life_event
schedule
preference
```

示例：

```text
我最近睡眠不好。
```

候选：

```text
category: health
content: 最近睡眠不好
temporal_status: current_candidate
```

```text
今天和女朋友吵架了。
```

候选：

```text
category: relationship
subject: Owner
related_person: 女朋友
content: 当天与女朋友发生争执
temporal_status: one_time_event
```

### 11.2 项目抽取类别

MVP 支持：

```text
project_convention
tool_habit
environment_config
workflow_preference
architecture_decision
testing_contract
debugging_note
runbook
deprecated_approach
```

示例：

```text
ALWAYS use scripts/run_tests.sh.
```

候选：

```text
subject_kind: project
subject_key: hermes-agent
category: testing_contract
content: 测试必须使用 scripts/run_tests.sh。
```

### 11.3 拒绝规则

必须拒绝或 needs_review：

```text
LLM thinking
assistant 自我推理
工具原始日志
异常堆栈，除非形成稳定排障规则
临时 todo，除非用户明确希望长期追踪
secrets
token
password
private key
cookie
JWT
完整 API key
```

### 11.4 敏感信息处理

Train 必须扫描 evidence_text 和 candidate content。

发现敏感信息：

```text
reject_sensitive
```

不得写入原文。

报告中只显示：

```text
[REDACTED_SECRET]
```

---

## 12. 写入计划

### 12.1 safe candidate

可自动 apply 的条件：

```text
人物/主体已 resolved，或是高置信 new subject/person
无 ambiguous
无 secret risk
非 thinking/tool-log
category 明确
occurred_at 或 valid_from 可确定
与已有 stream 不冲突
confidence >= safe_threshold
```

### 12.2 needs_review candidate

必须人工确认：

```text
ambiguous person
同名不同人
中置信新人物
中置信 alias 合并
可能覆盖 current memory
可能是情绪模式抽象
可能是项目历史事实但当前状态不确定
```

### 12.3 skip candidate

跳过：

```text
重复 evidence
低置信
无主体
无类别
纯代词无上下文
纯关系词无姓名
项目 bot actor
已被当前版本覆盖的旧事实且无历史价值
```

### 12.4 conflict candidate

冲突：

```text
singleton relation 冲突
同一 person 的互斥 basic 信息
同一 project 当前测试命令冲突
同一 env config 路径冲突
```

默认：

```text
needs_review
```

不得自动覆盖。

---

## 13. 与现有系统集成

### 13.1 provider.py

新增：

```python
_action_train_scan()
_action_train_report()
_action_train_apply()
_action_train_rollback()
_action_train_status()
_action_train_list()
```

并注册到 tool schema。

### 13.2 cli.py

新增：

```text
train scan
train report
train apply
train rollback
train status
train list
```

必须走真实 plugin CLI 注册路径。

### 13.3 repositories.py

可以不把 Train repository 塞入现有大文件。推荐新增：

```text
train_repository.py
```

避免 `repositories.py` 继续膨胀。

### 13.4 search_index.py / semantic_index.py

apply 写入 memory stream/version 后必须同步：

```text
FTS upsert_current_stream
semantic upsert_current_stream
```

如果 semantic 不可用，不得影响 Train apply。

### 13.5 opportunities.py

Train 写入后可触发机会发现，但不作为 MVP 必须同步执行。

后续可增加：

```text
train-derived stale goal
  -> 遗忘提醒机会

train-derived repeated habit
  -> 自动化建议机会

train-derived missing tool setup
  -> 工具配置建议机会
```

---

## 14. 测试计划

必须使用：

```bash
scripts/run_tests.sh
```

不得直接调用 pytest。

### 14.1 单元测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_models.py
tests/plugins/memory/test_personal_assistant_train_scanner.py
tests/plugins/memory/test_personal_assistant_train_parsers.py
tests/plugins/memory/test_personal_assistant_train_person_resolver.py
tests/plugins/memory/test_personal_assistant_train_planner.py
tests/plugins/memory/test_personal_assistant_train_repository.py
```

覆盖：

```text
路径扫描 exclude
日期推断
evidence hash 去重
person candidate extraction
alias reuse
ambiguous blocking
pronoun skip
relation-only skip
project actor skip
temporal status inference
write_action planning
secret rejection
```

### 14.2 集成测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_integration.py
```

覆盖：

```text
diary dry-run does not write DB
diary apply writes memory streams
old diary adds historical version
new diary updates current version
ambiguous person blocks write
new relation+name creates person and relationship
project train creates project subject memories
git history records architecture_history not current stale fact
rollback removes train-applied writes
FTS/semantic sync after apply
```

### 14.3 CLI 测试

新增：

```text
tests/plugins/memory/test_personal_assistant_train_cli.py
```

覆盖：

```text
register_cli真实路径
train scan default dry-run
train report output
train apply run_id
train rollback run_id
invalid path error
invalid mode error
limit/max-files 参数类型
```

### 14.4 Hermes 真实链路 smoke

新增：

```text
scripts/smoke_personal_assistant_train.py
```

流程：

```text
1. 创建 temp HERMES_HOME
2. 写入日记目录：
   - 2025-08-01: 我最近喜欢日料
   - 2026-01-10: 我不太吃日料了，更喜欢火锅
   - 2026-02-01: 段勇是我的 leader，工作在搜狐
3. train scan diary dry-run
4. assert no memory written
5. train apply
6. search "我现在喜欢吃什么" -> 火锅
7. search "去年我喜欢吃什么" or history -> 日料历史版本
8. search "段勇是谁" -> leader + 搜狐
9. prefetch "段勇是谁" -> 注入段勇记忆
10. rollback
11. search 不再返回本次导入记忆
```

项目 smoke：

```text
1. 创建 temp git repo
2. commit old docs: use pytest directly
3. commit new docs: use scripts/run_tests.sh
4. train --mode project --git
5. apply
6. search "这个项目怎么跑测试" -> scripts/run_tests.sh
7. history/search old -> pytest 作为 historical/deprecated，不是 current
```

---

## 15. 分阶段实施

### Phase 1：Schema + Repository + Run 骨架

目标：

```text
train_run 可以创建、查询、列出
scan 可以生成空 report
dry-run 不写 memory
```

文件：

```text
010_memory_train.sql
train_models.py
train_repository.py
provider.py
cli.py
tests/plugins/memory/test_personal_assistant_train_repository.py
tests/plugins/memory/test_personal_assistant_train_cli.py
```

验收：

```text
train scan <path> 生成 run_id
train report <run_id> 可查看
没有写入 memory_streams
```

### Phase 2：Scanner + Parser + Evidence

目标：

```text
扫描 markdown/txt/json/jsonl
推断 source_time
生成 evidence spans
去重
```

验收：

```text
日记文件名日期能成为 occurred_at
frontmatter date 优先
exclude 生效
secret 文件不扫描
```

### Phase 3：TrainPersonResolver

目标：

```text
识别人物候选
复用已有 person/alias
阻断 ambiguous
跳过 pronoun/relation-only/project actor
生成 person decision report
```

验收：

```text
Emma / 小陈 复用
两个小王 ambiguous
同事不建人
她不建人
dependabot 不建人
leader 段勇建议新建 person + relationship
```

### Phase 4：Memory Candidate + Planner

目标：

```text
从 evidence 抽取候选记忆
判断 create/update/history/skip/needs_review
处理时间语义
```

验收：

```text
旧日料 + 新火锅 合并成同一 stream 的两个 version plan
旧 git pytest 不覆盖当前 scripts/run_tests.sh
情绪单次记录为 event，不抽象成长期模式
```

### Phase 5：Apply + Index Sync + Rollback

目标：

```text
应用 safe candidates
事务写入
记录 imports
同步 FTS/semantic
支持 rollback
```

验收：

```text
apply 后 search/prefetch 可查
rollback 后不再返回
semantic disabled 不影响 apply
```

### Phase 6：项目 git history

目标：

```text
扫描 git log / diff / current files
提取项目约定、架构演进、测试命令、环境配置
区分 current 和 historical/deprecated
```

验收：

```text
HEAD 文档优先作为当前事实
旧 commit 只作为历史事实
删除或替换方案标记 deprecated
```

### Phase 7：真实 Hermes 链路验收

目标：

```text
通过 CLI 和 provider 工具真实执行 Train
验证 search / prefetch / persona 注入 / opportunity 后续兼容
```

验收：

```text
smoke_personal_assistant_train.py 全绿
目标测试集全绿
无 ~/.hermes 污染
无 AGENTS.md 等无关文件提交
```

---

## 16. 最终验收标准

### 16.1 功能验收

给定一个日记目录：

```text
2025-08-01.md: 我最近喜欢日料。
2026-01-10.md: 我不太吃日料了，更喜欢火锅。
2026-02-01.md: 段勇是我的 leader，工作在搜狐。
2026-02-02.md: 她说这个方案不错。
2026-02-03.md: 今天和同事聊了项目。
```

系统必须：

```text
dry-run 不写入 DB
apply 后写入：
  - 用户饮食偏好 stream，含日料历史版本和火锅当前版本
  - 段勇 person
  - Owner -> 段勇 relationship=leader
  - 段勇 basic/career/workplace 记忆
不创建：
  - display_name=她
  - display_name=同事
search "我现在喜欢吃什么" 返回火锅
history/时间查询能看到日料
search/prefetch "段勇是谁" 返回 leader + 搜狐
```

给定一个项目 git repo：

```text
old commit: use pytest directly
new commit: use scripts/run_tests.sh
```

系统必须：

```text
创建 project subject
当前测试方式为 scripts/run_tests.sh
pytest direct 只能作为 historical/deprecated
search "这个项目怎么跑测试" 返回 scripts/run_tests.sh
```

### 16.2 人物验收

必须通过：

```text
同一人多别名不重复建档
同名不同人不误合并
纯关系词不建人
纯代词不建人
relation + name 可建档
项目 actor 不污染私人 person
dry-run 报告展示 person decision
ambiguous 阻断写入
```

### 16.3 安全验收

必须通过：

```text
.env / private key / token 文件默认不扫描
正文 secret pattern 被拒绝写入
报告中 secret 脱敏
所有路径限制在用户指定目录下
SQL 全部参数化
rollback 不删除非本 run 写入内容
```

### 16.4 测试验收

至少运行：

```bash
scripts/run_tests.sh \
  tests/plugins/memory/test_personal_assistant_train_models.py \
  tests/plugins/memory/test_personal_assistant_train_scanner.py \
  tests/plugins/memory/test_personal_assistant_train_parsers.py \
  tests/plugins/memory/test_personal_assistant_train_person_resolver.py \
  tests/plugins/memory/test_personal_assistant_train_planner.py \
  tests/plugins/memory/test_personal_assistant_train_repository.py \
  tests/plugins/memory/test_personal_assistant_train_integration.py \
  tests/plugins/memory/test_personal_assistant_train_cli.py
```

并运行：

```bash
python3 scripts/smoke_personal_assistant_train.py
```

最终相关 memory suite 必须通过：

```bash
scripts/run_tests.sh tests/plugins/memory/
```

---

## 17. 实施注意事项

1. 不要把 Train 实现堆进 `provider.py`。provider 只负责编排 action。
2. 不要让 Train 直接调用 CLI handler；CLI 调 provider/tool action。
3. 不要绕过现有 repository 直接手写 memory_streams 插入逻辑，除非封装在新 repository 中。
4. 不要跳过 FTS/semantic sync。
5. 不要在测试中写真实 `~/.hermes`。
6. 不要把 AGENTS.md、临时报告、真实用户日记内容提交进仓库。
7. 不要把 `dry_run=True` 的路径写入 person/alias/stream。
8. 不要把 ambiguous 当 unknown new person。
9. 不要把旧资料当 current fact 覆盖当前版本。
10. 不要让项目 actor 默认成为私人 person。
