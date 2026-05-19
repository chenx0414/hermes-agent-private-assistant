# Train 原计划补齐实现规范

## 1. 背景

`personal_assistant` 的 Train 功能已经完成了日记/文档导入 MVP：

- `train scan` 可以扫描路径、生成 `TrainRun`、`TrainSource`、`EvidenceSpan`、人物候选和记忆候选。
- `train apply` 可以将安全候选写入 `memory_streams` / `memory_versions`。
- `train rollback` 可以回滚 Train 写入并重建 FTS / semantic 索引。
- 日记场景已经通过 smoke 验证，例如：
  - `段勇是我的 leader，工作在搜狐` -> `段勇是谁`
  - `我不太吃日料了，更喜欢火锅` -> `我现在喜欢吃什么`

但原计划的 5 阶段还没有完整收口：

1. Train Run 骨架：已完成。
2. 日记/文档路径摄取：基本完成。
3. 写入计划与记忆流合并：基础版完成，但合并策略过浅。
4. 项目 git history 摄取：未完成。
5. 审计、回滚、真实验收：rollback 和 smoke 已有，但候选审查、历史问法、项目问法、persona 注入验收不完整。

本规范的目标是补齐原计划，而不是重写 Train MVP。

## 2. 目标

实现一个可用于真实个人数据和真实项目仓库的 Train 补齐版本：

1. 支持项目路径的 git history 摄取。
2. 支持当前项目文件扫描和 git 历史证据融合。
3. 支持更可靠的记忆流合并计划：
   - new stream
   - update current
   - add historical version
   - skip duplicate
   - needs review
4. 支持候选级审查与确认：
   - list candidates
   - approve
   - reject
   - edit
   - apply approved only
5. 支持时间语义：
   - 旧 commit 和旧日记默认作为历史证据。
   - “现在/目前/最近”查询优先 current version。
   - 旧证据不能无条件覆盖当前记忆。
6. 支持真实验收矩阵：
   - 当前问法
   - 历史问法
   - 项目问法
   - persona 注入问法

## 3. 非目标

本阶段不做以下事情：

1. 不引入新的向量模型或 embedding provider。
2. 不实现图形化 UI。
3. 不做大模型批量总结导入。
4. 不把所有候选自动 apply。
5. 不改变统一记忆原则：记忆写入不区分 persona，只有检索和注入阶段区分 persona。

## 4. 当前缺口

### 4.1 git 参数未接入扫描路径

当前 CLI 暴露了 `train scan --git`，但 provider action 没有读取该参数，scanner 也没有 git history source。

期望：

```text
hermes personal_assistant train scan /path/to/repo --mode project --git --dry-run
```

应产生：

- 当前项目文件 EvidenceSpan
- git commit EvidenceSpan
- git diff EvidenceSpan
- project memory candidates

### 4.2 planner 只按 confidence 过滤

当前 `TrainPlanner` 主要做：

```text
write_action in safe actions && confidence >= threshold -> safe_to_apply
```

缺少：

- 与已有 stream 的匹配
- 内容重复判断
- 新旧时间冲突判断
- 当前记忆覆盖保护
- 历史版本写入策略

### 4.3 stream_key 过粗

当前 `TrainApplier._create_or_get_stream()` 使用：

```python
stream_key = cand.subject_key or cand.category_code
```

问题：

- 多个同类记忆容易落入同一 stream。
- 同一个项目下不同约定不能稳定分流。
- 人物关系、项目约定、工具习惯缺少明确 stream identity。

### 4.4 report 不支持候选审查

当前 report 主要返回计数，不足以支持真实导入前人工判断：

- 看不到每条候选的 evidence。
- 看不到 planner 决策原因。
- 无法 approve/reject/edit 单条候选。
- 无法只 apply 已确认候选。

### 4.5 真实验收矩阵不完整

已有 smoke 主要覆盖日记导入和基础检索。缺少：

- 项目约定查询。
- 历史问法查询。
- persona-aware prefetch。
- 真实 AIAgent 链路。

## 5. 设计原则

### 5.1 Evidence first

Train 不直接“相信抽取结果”，而是保留证据链：

```text
source -> evidence -> candidate -> plan -> import -> stream/version
```

任何写入必须能追溯到原始 evidence。

### 5.2 默认保守

Train 面向真实个人数据，默认宁可 `needs_review`，不要错误写入。

以下情况必须进入 `needs_review`：

- 人物歧义。
- 项目主体不确定。
- 与当前记忆冲突但时间关系不明确。
- commit/diff 内容可能只是尝试或回滚。
- 内容来自 AI 输出、日志、测试快照、临时文件。

### 5.3 旧证据不能覆盖当前状态

旧日记、旧 commit、旧聊天记录默认是 historical evidence。只有当证据明确表示“现在/目前/当前/以后/默认/约定”时，才允许成为 current candidate。

### 5.4 统一记忆，分层检索

Train 写入统一记忆库，不带 persona 偏好。Persona 只影响：

- query resolution
- retrieval weighting
- memory injection formatting

## 6. 数据模型变更

新增 migration：

```text
plugins/memory/personal_assistant/011_memory_train_review.sql
```

### 6.1 扩展 memory_train_memory_candidates

如果已有表缺列，用 `ALTER TABLE` 兼容升级。

新增列：

```sql
ALTER TABLE memory_train_memory_candidates ADD COLUMN decision_status TEXT NOT NULL DEFAULT 'planned';
ALTER TABLE memory_train_memory_candidates ADD COLUMN decision_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE memory_train_memory_candidates ADD COLUMN target_stream_id INTEGER;
ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_content_json TEXT;
ALTER TABLE memory_train_memory_candidates ADD COLUMN edited_category_code TEXT;
ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_at TEXT;
ALTER TABLE memory_train_memory_candidates ADD COLUMN reviewed_by TEXT;
```

`decision_status` 取值：

```text
planned
approved
rejected
edited
applied
skipped
needs_review
```

### 6.2 新增 memory_train_git_commits

```sql
CREATE TABLE IF NOT EXISTS memory_train_git_commits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  commit_sha TEXT NOT NULL,
  short_sha TEXT NOT NULL,
  author_name TEXT,
  author_email_hash TEXT,
  authored_at TEXT,
  committed_at TEXT,
  subject TEXT NOT NULL,
  body TEXT,
  files_changed_json TEXT NOT NULL DEFAULT '[]',
  stats_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(run_id, commit_sha)
);

CREATE INDEX IF NOT EXISTS idx_memory_train_git_commits_run
ON memory_train_git_commits(run_id);
```

注意：

- 不保存原始 author email，只保存 hash。
- commit body 可保存，但必须经过 secret redaction。

### 6.3 新增 memory_train_candidate_decisions

用于记录审查操作历史。

```sql
CREATE TABLE IF NOT EXISTS memory_train_candidate_decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  candidate_id INTEGER NOT NULL,
  action TEXT NOT NULL,
  before_json TEXT NOT NULL DEFAULT '{}',
  after_json TEXT NOT NULL DEFAULT '{}',
  reason TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_memory_train_candidate_decisions_run
ON memory_train_candidate_decisions(run_id);

CREATE INDEX IF NOT EXISTS idx_memory_train_candidate_decisions_candidate
ON memory_train_candidate_decisions(candidate_id);
```

`action` 取值：

```text
approve
reject
edit
reset
apply
skip
```

## 7. 新增/修改文件

### 7.1 新增文件

```text
plugins/memory/personal_assistant/011_memory_train_review.sql
plugins/memory/personal_assistant/train_git.py
plugins/memory/personal_assistant/train_project_extractors.py
plugins/memory/personal_assistant/train_stream_matcher.py
plugins/memory/personal_assistant/train_review.py
tests/plugins/memory/test_personal_assistant_train_git.py
tests/plugins/memory/test_personal_assistant_train_project_extractors.py
tests/plugins/memory/test_personal_assistant_train_stream_matcher.py
tests/plugins/memory/test_personal_assistant_train_review.py
tests/plugins/memory/test_personal_assistant_train_project_integration.py
scripts/smoke_personal_assistant_train_project.py
```

### 7.2 修改文件

```text
plugins/memory/personal_assistant/provider.py
plugins/memory/personal_assistant/cli.py
plugins/memory/personal_assistant/train_actions.py
plugins/memory/personal_assistant/train_applier.py
plugins/memory/personal_assistant/train_models.py
plugins/memory/personal_assistant/train_repository.py
plugins/memory/personal_assistant/train_scanner.py
plugins/memory/personal_assistant/train_parsers.py
plugins/memory/personal_assistant/train_planner.py
scripts/smoke_personal_assistant_train.py
```

## 8. Phase A：Train review schema 与 repository

### 8.1 目标

让 Train candidate 从“只读报告”升级为“可审查、可编辑、可确认”的对象。

### 8.2 Repository 扩展

在 `train_repository.py` 增加：

```python
class TrainMemoryCandidateRepository:
    def list_candidates(
        self,
        run_id: str,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]: ...

    def get_candidate(self, candidate_id: int) -> dict | None: ...

    def update_decision(
        self,
        candidate_id: int,
        decision_status: str,
        decision_reason: str = "",
    ) -> None: ...

    def edit_candidate(
        self,
        candidate_id: int,
        category_code: str | None = None,
        content_json: dict | None = None,
        decision_reason: str = "",
    ) -> None: ...
```

新增：

```python
class TrainCandidateDecisionRepository:
    def create(
        self,
        run_id: str,
        candidate_id: int,
        action: str,
        before_json: dict,
        after_json: dict,
        reason: str = "",
    ) -> dict: ...

    def list_by_candidate(self, candidate_id: int) -> list[dict]: ...
```

### 8.3 Provider actions

新增 tool actions：

```text
train_candidates
train_candidate_approve
train_candidate_reject
train_candidate_edit
train_candidate_reset
```

Payload：

```json
{
  "action": "train_candidates",
  "run_id": "tr_...",
  "status": "needs_review",
  "limit": 50,
  "offset": 0
}
```

```json
{
  "action": "train_candidate_edit",
  "candidate_id": 123,
  "category_code": "project_convention",
  "content": {"zh": "提交前必须运行 scripts/run_tests.sh。"},
  "reason": "人工修正为项目约定"
}
```

### 8.4 CLI

新增命令：

```bash
hermes personal_assistant train candidates <run_id> [--status planned|needs_review|approved|rejected] [--limit 50]
hermes personal_assistant train approve <candidate_id> [--reason "..."]
hermes personal_assistant train reject <candidate_id> [--reason "..."]
hermes personal_assistant train edit <candidate_id> --category project_convention --content-zh "..."
hermes personal_assistant train reset <candidate_id>
```

### 8.5 验收测试

必须新增测试：

- candidate list 返回 evidence、category、content、decision_status。
- approve 后 candidate 进入 `approved`。
- reject 后 apply 不写入。
- edit 后 apply 使用 edited content/category。
- decision history 可查询。

## 9. Phase B：git history 摄取

### 9.1 目标

支持项目路径：

```bash
hermes personal_assistant train scan /path/to/repo --mode project --git --dry-run
```

产生：

- commit evidence
- diff evidence
- 当前文件 evidence
- project convention / tool habit / environment config / workflow preference candidates

### 9.2 train_git.py

新增：

```python
@dataclass(frozen=True)
class GitCommitEvidence:
    commit_sha: str
    short_sha: str
    subject: str
    body: str
    authored_at: str
    committed_at: str
    files_changed: tuple[str, ...]
    stats: dict[str, int]


class GitHistoryScanner:
    def is_git_repo(self, path: str) -> bool: ...

    def scan_commits(
        self,
        path: str,
        since: str = "",
        until: str = "",
        max_commits: int = 200,
    ) -> list[GitCommitEvidence]: ...

    def scan_diff_for_commit(
        self,
        path: str,
        commit_sha: str,
        max_bytes: int = 20000,
    ) -> str: ...
```

实现约束：

- 使用 `subprocess.run([...], cwd=repo, capture_output=True, text=True, timeout=...)`。
- 禁止 shell=True。
- 默认最多 200 commits。
- 单个 diff 默认最多 20KB。
- 跳过 binary diff。
- 跳过 secret-like lines。
- 跳过大文件和 vendored paths。

### 9.3 Git evidence 类型

`TrainSource.source_kind` 增加：

```text
git_commit
git_diff
project_file
```

`EvidenceSpan.locator_json` 示例：

```json
{
  "kind": "git_commit",
  "commit_sha": "abc123...",
  "file": "plugins/memory/personal_assistant/provider.py"
}
```

### 9.4 时间语义

git commit evidence：

```text
occurred_at = committed_at
observed_at = train run time
temporal_status = historical by default
```

但以下内容可作为 current candidate：

- README / docs / AGENTS.md 当前文件中的约定。
- 最近 commit 明确写“default / convention / must / should / always / 约定 / 必须 / 默认”。
- 当前文件扫描中的配置、命令、路径。

旧 commit 中的试错、fix、revert、临时调试默认 `historical` 或 `needs_review`。

### 9.5 验收测试

必须使用临时 git repo：

1. 初始化 repo。
2. 写 README/AGENTS/docs。
3. 提交多次 commit。
4. 跑 `train scan --mode project --git`。
5. 断言：
   - 产生 git commit source。
   - 产生 git diff evidence。
   - commit 时间进入 `occurred_at`。
   - bot/dependabot 不创建 person。
   - secret-like diff 行被过滤。

## 10. Phase C：项目抽取器

### 10.1 目标

从项目文件和 git evidence 抽取通用记忆：

- `project_convention`
- `tool_habit`
- `environment_config`
- `workflow_preference`
- `decision`
- `troubleshooting`
- `implementation_note`

### 10.2 train_project_extractors.py

新增 extractors：

```python
class ProjectConventionExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]: ...

class ToolHabitExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]: ...

class EnvironmentConfigExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]: ...

class GitDecisionExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]: ...

class TroubleshootingExtractor:
    def extract(self, evidence: EvidenceSpan) -> list[MemoryCandidate]: ...
```

### 10.3 抽取规则

#### project_convention

命中示例：

```text
ALWAYS use scripts/run_tests.sh
提交前必须运行 scripts/run_tests.sh
Do not call pytest directly
Use get_hermes_home() for all HERMES_HOME paths
```

生成：

```json
{
  "category_code": "project_convention",
  "subject_kind": "project",
  "subject_key": "hermes-agent",
  "content_json": {
    "zh": "提交前必须运行 scripts/run_tests.sh。",
    "source": "AGENTS.md"
  }
}
```

#### tool_habit

命中示例：

```text
Use rg before grep
Prefer scripts/run_tests.sh
```

#### environment_config

命中示例：

```text
HERMES_HOME=/Users/xzc/.hermes
memory database path: ~/.hermes/plugins/personal_assistant/profile.db
```

必须过滤：

- API keys
- tokens
- passwords
- JWT
- private keys

#### decision

命中示例：

```text
We chose FTS before semantic search.
先结构化检索，再 FTS，再 semantic。
```

#### troubleshooting

命中示例：

```text
If scripts/run_tests.sh fails because pip is missing, run ensurepip.
```

### 10.4 project subject_key 推断

优先级：

1. `--project-key` CLI 参数。
2. git repo root folder name。
3. package metadata，如 `pyproject.toml` / `package.json`。
4. path basename。

新增 CLI 参数：

```bash
--project-key hermes-agent
```

### 10.5 验收测试

必须覆盖：

- AGENTS.md 中测试约定被抽取为 `project_convention`。
- `HERMES_HOME` 路径被抽取为 `environment_config`。
- API key 样式文本被拒绝。
- commit message 中 decision 被抽取为 `decision`。
- old commit 中 implementation note 默认 historical。

## 11. Phase D：记忆流匹配与合并

### 11.1 目标

Train apply 前必须判断候选应该：

- 新建 stream。
- 更新 current version。
- 添加 historical version。
- 跳过重复。
- 进入 needs_review。

### 11.2 train_stream_matcher.py

新增：

```python
@dataclass(frozen=True)
class StreamMatchResult:
    action: str
    target_stream_id: int = 0
    confidence: float = 0.0
    reason: str = ""
    conflict: bool = False


class TrainStreamMatcher:
    def match(self, candidate: MemoryCandidate, owner_user_id: int) -> StreamMatchResult: ...
```

### 11.3 stream identity

候选的 stream identity 使用：

```text
subject kind + subject key + category + normalized content key
```

示例：

```text
project:hermes-agent:project_convention:test_runner
tool:scripts/run_tests.sh:tool_habit:preferred_test_runner
person:段勇:personal_basic:identity
owner:interest:food_preference
```

不要再只用 `category_code` 作为 stream key。

### 11.4 匹配策略

#### skip_duplicate

如果当前版本 summary/content 与 candidate 高度相同：

```text
normalized_text_similarity >= 0.92
```

则 `skip_duplicate`。

#### update_current

如果 candidate 明确 current，并且同一 stream 存在：

```text
我现在更喜欢火锅
当前测试命令是 scripts/run_tests.sh
```

则关闭旧 current version，新增新 current version。

#### add_historical_version

如果 candidate 来自旧 evidence 或 commit：

```text
temporal_status = historical
```

则写入 historical version，不关闭 current version。

#### needs_review

以下情况必须 needs_review：

- 新旧内容冲突，但 candidate 时间不明确。
- 同一 relation singleton 出现多个对象。
- candidate subject 不确定。
- person ambiguous。
- confidence 低于 safe threshold。

### 11.5 Applier 修改

`TrainApplier._create_or_get_stream()` 必须尊重：

```text
candidate.target_stream_id
candidate.write_action
candidate.subject_kind
candidate.subject_key
```

逻辑：

```text
if write_action == skip_duplicate:
  record import as skipped, no memory write

if target_stream_id:
  use existing stream
else:
  create stream with stable stream_key

if write_action == update_current:
  close current version, add current version

if write_action == add_historical_version:
  add version with valid_to set, do not close current
```

### 11.6 验收测试

必须覆盖：

- 同一候选重复 apply 不产生重复 version。
- “喜欢日料”后“现在喜欢火锅”关闭旧 current。
- 半年前日记“喜欢日料”不覆盖当前“喜欢火锅”。
- 当前项目测试约定更新会追加新 version。
- 旧 commit 的约定写成 historical。

## 12. Phase E：apply approved only

### 12.1 目标

真实数据导入默认走审查确认路径：

```bash
train scan --dry-run
train candidates
train approve/edit/reject
train apply --approved-only
```

### 12.2 CLI

修改：

```bash
hermes personal_assistant train apply <run_id> --approved-only
```

行为：

- 只 apply `decision_status in ('approved', 'edited')` 的候选。
- 不 apply `planned`。
- `--include-review` 不应直接 apply `needs_review`，除非同时指定 `--unsafe-include-review`。

推荐安全策略：

```text
默认 apply：只 apply safe_to_apply 且未被 rejected 的候选。
--approved-only：只 apply approved/edited。
--unsafe-include-review：允许 needs_review，但必须在结果里返回 warning。
```

### 12.3 Provider action

```json
{
  "action": "train_apply",
  "run_id": "tr_...",
  "approved_only": true
}
```

### 12.4 验收测试

- rejected candidate 不写入。
- edited candidate 使用 edited content。
- approved_only 不写 planned。
- unsafe include review 返回 warning。

## 13. Phase F：真实验收矩阵

### 13.1 新 smoke 脚本

新增：

```text
scripts/smoke_personal_assistant_train_project.py
```

该脚本必须：

1. 创建临时 `HERMES_HOME`。
2. 创建临时 git repo。
3. 写入 `AGENTS.md`、README、配置示例。
4. 创建多次 commit。
5. 执行 `train scan --mode project --git`。
6. 执行 candidate review。
7. 执行 apply。
8. 验证 search / prefetch / rollback。

### 13.2 验收查询

必须断言以下问法：

#### 当前问法

```text
这个 repo 怎么跑测试
```

返回：

```text
scripts/run_tests.sh
```

#### 历史问法

```text
这个项目以前为什么先做 FTS
```

返回：

```text
先结构化检索，再 FTS，再 semantic
```

并且结果包含 historical/version 信息。

#### 项目问法

```text
Hermes Agent 的 HERMES_HOME 规则是什么
```

返回：

```text
使用 get_hermes_home()
```

#### persona 注入问法

使用 `intern` persona：

```text
这个 repo 提交前要注意什么
```

`prefetch` 或 AIAgent API messages 中应注入 project/tool/workflow 相关记忆。

使用 `ai_companion` persona：

```text
我最近喜欢吃什么
```

应优先注入生活偏好记忆，不应注入大量项目约定。

### 13.3 AIAgent 链路

新增测试：

```text
tests/agent/test_personal_assistant_train_project_aigent_integration.py
```

覆盖：

- `AIAgent(skip_memory=False)` 自动加载 personal_assistant。
- Train 导入后，`run_conversation()` 的 API messages 包含 `<memory-context>`。
- 注入内容不持久化到 session history。
- persona 切换只影响注入侧重，不影响底层 memory streams。

## 14. 安全要求

### 14.1 Secret redaction

git diff、env、config 文件扫描必须过滤：

```text
api_key
apikey
token
secret
password
passwd
authorization
bearer
private key
BEGIN RSA PRIVATE KEY
BEGIN OPENSSH PRIVATE KEY
```

过滤策略：

- secret-like evidence 不进入 memory candidate。
- train report 可显示 `redacted_count`，不显示原文。
- 测试必须验证不会写入 secret。

### 14.2 路径隐私

默认允许保存项目相对路径，不保存绝对路径。

例外：

- 用户明确导入环境配置。
- 路径本身是用户想记住的事实。

### 14.3 git author privacy

不保存 author email 原文。

允许：

```text
author_name
author_email_hash
```

## 15. 兼容性要求

1. 旧 Train runs 仍可 report/list/status。
2. 没有 review 新列的旧数据库初始化后自动 migration。
3. 没有 git 的目录使用 `--git` 应返回清晰 warning，不崩溃。
4. FTS5 不可用时，apply 不失败，只返回 warning。
5. semantic provider disabled 时，apply 不失败。

## 16. 测试计划

必须使用仓库标准测试入口：

```bash
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_models.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_repository.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_review.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_git.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_project_extractors.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_stream_matcher.py
scripts/run_tests.sh tests/plugins/memory/test_personal_assistant_train_project_integration.py
scripts/run_tests.sh tests/agent/test_personal_assistant_train_project_aigent_integration.py
python3 scripts/smoke_personal_assistant_train.py
python3 scripts/smoke_personal_assistant_train_project.py
```

如果 wrapper 运行局部测试有参数问题，按项目既有约定修复环境，不直接改用裸 `pytest` 作为最终验收依据。

## 17. 实施顺序

### Phase 1：Review schema 与候选审查

1. 新增 migration。
2. 扩展 repository。
3. 增加 provider actions。
4. 增加 CLI。
5. 写 review tests。

### Phase 2：git scanner 与 git evidence

1. 实现 `train_git.py`。
2. 接入 `train scan --git`。
3. 保存 `memory_train_git_commits`。
4. 写 git scanner tests。

### Phase 3：项目抽取器

1. 实现 project extractors。
2. 接入 project mode。
3. 写 extractor tests。

### Phase 4：stream matcher

1. 实现 `TrainStreamMatcher`。
2. planner 使用 matcher 决策。
3. applier 尊重 `target_stream_id` 和 write_action。
4. 写 matcher/applier integration tests。

### Phase 5：approved-only apply

1. 实现 candidate decision flow。
2. 修改 apply。
3. 写 apply review tests。

### Phase 6：真实验收

1. 写 project smoke。
2. 写 AIAgent integration。
3. 运行 Train 全量相关测试。
4. 确认真实查询矩阵。

## 18. 最终验收标准

功能完成必须同时满足以下条件：

1. 日记 Train 原有 smoke 继续通过。
2. 项目 git Train smoke 通过。
3. `train scan --mode project --git` 能从临时 git repo 产生 commit/diff evidence。
4. `train candidates` 能列出候选，包含 evidence、category、subject、decision_reason。
5. `train approve/reject/edit` 能改变候选决策，并有 decision history。
6. `train apply --approved-only` 只写 approved/edited 候选。
7. 重复 apply 不产生重复 current memory。
8. 旧 commit 证据不会覆盖 current memory。
9. FTS/semantic 在 apply/rollback 后同步。
10. 查询 `这个 repo 怎么跑测试` 返回项目测试约定。
11. 查询 `这个项目以前为什么先做 FTS` 返回历史/决策记忆。
12. 使用 intern persona 时，项目问法注入项目/工具/工作流记忆。
13. 使用 ai_companion persona 时，生活问法注入生活记忆，不被项目记忆淹没。
14. secret-like 内容不会进入 memory streams、FTS、semantic documents。
15. 所有新增和既有 Train 相关测试通过。

## 19. 风险与规避

| 风险 | 规避 |
|---|---|
| git diff 噪声过大 | 限制 commit 数、diff 字节数、跳过 vendored/binary 文件 |
| secret 泄露 | evidence 入库前 redaction，secret-like 行直接拒绝 |
| 旧 commit 覆盖当前事实 | old evidence 默认 historical，只有明确 current indicator 才 update current |
| stream 合并错误 | matcher 输出 decision_reason，低置信进入 needs_review |
| 审查流程复杂 | 先 CLI JSON/table，暂不做 UI |
| persona 污染写入 | Train 写入不区分 persona，只在 prefetch 阶段加权 |

## 20. 开发注意事项

1. 不要改 core 文件来硬编码 personal_assistant 逻辑。
2. 不要直接写 `~/.hermes`，使用 profile-safe 路径。
3. 测试不得污染真实 `~/.hermes`。
4. 不要把 `AGENTS.md` 的自动上下文改动混入提交。
5. 每个 phase 小提交，使用约定式提交。
6. 每轮修复后先跑目标测试，再跑 smoke。

