## Hermes 私人助理记忆系统 — 战略升级路线图
### Context
当前系统有 57 个模块、2136 个测试、82% 覆盖率，基础功能完整但体验停留在 MVP 级别。通过与 10 个开源记忆系统（Mem0、Letta、Hindsight、claude-mem、Supermemory、MemOS、TencentDB-Agent-Memory、GBrain、Neural Memory、MemPalace）的全面对比，识别出关键差距。核心问题是：系统是被动的记忆仓库，不是主动的智能记忆大脑。

---
### 阶段 0: 架构清理（先修路再跑车）
当前最大的障碍是架构腐化——5328 行的 god class、环形依赖、单例反模式，导致任何新功能都难以添加。必须先清理。

#### 0.1 拆分 Provider God Class
将 provider.py 的 45 个 _action_* 方法按领域拆分为独立服务：
```
# 新架构
plugins/memory/personal_assistant/
├── services/
│   ├── memory_service.py      # CRUD + 搜索（从 provider 迁移 ~1200 行）
│   ├── person_service.py      # 人物管理（从 provider 迁移 ~400 行）
│   ├── persona_service.py     # 人设管理（从 provider 迁移 ~500 行）
│   ├── opportunity_service.py # 机会引擎（从 provider 迁移 ~600 行）
│   ├── train_service.py       # 训练管道（从 provider 迁移 ~800 行）
│   ├── injection_service.py   # 注入编排（新建，~300 行）
│   └── diagnostic_service.py  # 系统诊断（从 provider 迁移 ~400 行）
└── provider.py                # 精简为主入口，委托给各 service（~400 行）
```
参考模式：Mem0 的 Memory 类是薄门面，核心逻辑在 core/ 目录下的独立模块。

#### 0.2 解除环形依赖
```python
# 当前：HybridRetriever → Provider.handle_tool_call("search") → HybridRetriever
# 改为：HybridRetriever → 直接查询 Repository 层
class HybridRetriever:
    def __init__(self, search_index: SearchIndex, semantic_index: SemanticIndex,
                 memory_repo: MemoryStreamRepository):
        self._fts = search_index
        self._semantic = semantic_index
        self._repo = memory_repo  # 直接访问数据层，不通过 Provider
```

#### 0.3 统一配置系统
```python
# 新建 config.py — 单一配置入口
@dataclass
class HermesConfig:
    """所有配置的单一数据类，从环境变量/初始化参数/数据库加载"""
    hermes_home: Path
    session_id: str
    locale: str  # "zh" | "en"

    # LLM
    llm_provider: str = "none"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None

    # Embedding
    embedding_enabled: bool = True
    embedding_provider: str = "fake"

    # Injection budget
    max_injection_chars: int = 8000
    max_baseline_memories: int = 20

    # Consolidation
    consolidation_interval_turns: int = 50
    dream_cycle_hour: int = 3  # 凌晨 3 点运行 dream cycle

    @classmethod
    def from_env_and_kwargs(cls,** kwargs) -> "HermesConfig": ...
```

---
### 阶段 1: 记忆智能化 — 让记忆"活"起来
这是最核心的差异化能力，让系统从被动存储变为主动智能。

#### 1.1 Dream Cycle — 夜间记忆维护
灵感来源：GBrain 的 11 阶段夜间梦想周期 + MemOS 的 L1/L2/L3 进化
现有基础：memory_consolidator.py 已有原型，但从未自动触发

**实现计划**
Dream Cycle (每天凌晨 3 点运行，或手动触发):
1. Phase 1: lint         → 检测孤立记忆、断开的引用、损坏的 JSON
2. Phase 2: cluster      → 将相似记忆按主题聚类（使用现有 embedding + cosine 相似度）
3. Phase 3: synthesize   → 对每个聚类调用 LLM 生成高层观察
4. Phase 4: pattern      → 检测跨时间的行为模式
5. Phase 5: contradiction→ 检测矛盾记忆并标记
6. Phase 6: consolidate  → 将同一主题的碎片记忆合并为更稳定的知识
7. Phase 7: expire       → 清理过期的临时记忆（TTF 检查）
8. Phase 8: boost        → 提升高频使用记忆的 importance 分数
9. Phase 9: decay        → 降低长期未使用记忆的 importance
10. Phase 10: crosslink   → 建立新发现的实体间关系
11. Phase 11: report      → 生成可读的夜间报告

**关键实现**
```python
# 新建 services/dream_cycle.py
class DreamCycle:
    """Nightly memory maintenance. Runs on schedule or manual trigger."""

    def __init__(self, config: HermesConfig, memory_repo, semantic_index, llm_client):
        self._config = config
        self._repo = memory_repo
        self._semantic = semantic_index
        self._llm = llm_client

    async def run(self, phases: list[str] | None = None) -> DreamCycleReport:
        """Run all or selected phases. Returns a human-readable report."""
        ...

    async def _phase_cluster(self) -> list[MemoryCluster]:
        """Group related memories using embedding similarity + category."""
        ...

    async def _phase_synthesize(self, clusters: list[MemoryCluster]) -> list[Observation]:
        """对每个聚类调用 LLM 生成观察：'用户似乎对...' """
        ...

    async def _phase_contradiction(self) -> list[Contradiction]:
        """Detect pairs of memories that semantically conflict."""
        ...
```
**复用建议**
- GBrain 的 gbrain-ops skill 有完整的 dream cycle 实现，可以直接移植逻辑
- MemOS 的 MemoryEvolution 模块有 L1→L2→L3 进化逻辑

#### 1.2 Compiled Truth + Timeline — 实体页面模式
灵感来源：GBrain 的核心创新——每个实体有一个可重写的"当前事实"块和一个"时间线"追加日志

**数据表设计**
```sql
-- 新表：compiled_truths
CREATE TABLE compiled_truths (
    id INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL,  -- 'person', 'project', 'topic', 'tool'
    entity_key TEXT NOT NULL,   -- 'emma', 'hermes-agent', 'python'
    compiled_truth TEXT NOT NULL,  -- 当前最佳理解（LLM 重写的摘要）
    compiled_at TEXT NOT NULL,
    version INTEGER DEFAULT 1,
    UNIQUE(entity_type, entity_key)
);

-- 新表：truth_timeline
CREATE TABLE truth_timeline (
    id INTEGER PRIMARY KEY,
    truth_id INTEGER NOT NULL REFERENCES compiled_truths(id),
    source_memory_ids TEXT NOT NULL,  -- JSON array of memory IDs
    evidence TEXT NOT NULL,           -- 原始证据
    change_description TEXT NOT NULL, -- "从 '喜欢咖啡' 更新为 '最近改为喝茶'"
    recorded_at TEXT NOT NULL
);
```
效果：Agent 查询实体信息直接读取摘要，无需多段拼接检索。

#### 1.3 自动记忆到期 + 衰减
灵感来源：Supermemory 的自动过期
```python
# 在 learning.py 提取时，增加 expires_at 推断
FACT_TTL_MAP = {
    "deadline": "infer_from_text",     # "下周五之前" → 解析日期
    "temporary_state": "7_days",       # "最近在学 Rust" → 7 天后过期
    "health_status": "30_days",        # "感冒了" → 30 天后过期
    "preference": "90_days",           # "喜欢深度工作" → 90 天后重新确认
    "identity": "permanent",           # "我叫小马" → 永不过期
    "skill": "permanent",
}
```
- Dream cycle phase_expire 自动清理过期记忆
- 热度衰减：last_accessed 超过 90 天的记忆，importance *= 0.8

#### 1.4 实体内存热度面板（Hot Memory）
灵感来源：GBrain 的 gbrain recall — 即时事实面板
```bash
# 新 CLI 命令
hermes hot emma
hermes hot hermes-agent
hermes hot python
```
后端实现为 HotMemoryService，直连数据表查询，50ms 快速响应。

---
### 阶段 2: 检索质量升级 — 找到真正需要的记忆
#### 2.1 多查询扩展（Multi-Query Expansion）
灵感来源：GBrain 使用 Claude Haiku 将查询重写 3 种方式
```python
class QueryExpander:
    """在 embedding 之前，用轻量 LLM 将查询改写为多个变体"""
    async def expand(self, query: str, n: int = 3) -> list[str]:
        """查询生成多维度检索句式"""
```
现有基础：query_resolver.py 已解析查询意图，可直接复用扩展。

#### 2.2 实体增强检索 — 升级为并行搜索信号
灵感来源：Mem0 V3 实体链接
现有基础：entity_booster.py 已有实体提取和修正逻辑
```python
class HybridRetriever:
    async def search(self, query: str, top_k: int = 20) -> list[ScoredMemory]:
        # 四路并行搜索
        semantic_results = await self._semantic_search(query, top_k)
        fts_results = await self._fts_search(query, top_k)
        entity_results = await self._entity_match(query, top_k)    # 新增
        category_results = await self._category_baseline(query, top_k)

        # RRF 融合四路结果
        return self._rrf_fusion([semantic_results, fts_results,
                                  entity_results, category_results], k=60)
```

#### 2.3 可插拔重排序器
灵感来源：Mem0 的 Cohere/HuggingFace/LLM 重排序器
```python
class Reranker(ABC):
    """Post-search reranking of top-N results."""
    @abstractmethod
    async def rerank(self, query: str, candidates: list[ScoredMemory]) -> list[ScoredMemory]: ...

class LLMReranker(Reranker):
    """Use a lightweight LLM to re-rank top-20 results."""

class CrossEncoderReranker(Reranker):
    """Use a local cross-encoder model for zero-API-cost reranking."""
```

#### 2.4 渐进式信息展示（Progressive Disclosure）
灵感来源：claude-mem 的 3 层工作流
- Layer 1: Compact index → 精简基础信息
- Layer 2: Timeline     → 时序上下文
- Layer 3: Full detail   → 完整详情按需加载
实测可节省约10倍Token消耗。

---
### 阶段 3: 交互体验 — 用户看得见、改得了
#### 3.1 记忆纠错机制
```bash
# 新 CLI 命令
hermes correct 142 --en "Emma likes matcha latte" --zh "Emma喜欢抹茶拿铁"
hermes reject 89 --reason "这是从玩笑话中提取的"
```
配套 MCP 工具：`memory_correct`、`memory_reject`、`memory_confirm`

#### 3.2 注入透明度
提示词内标注注入来源与置信度：
```
<injected-memories reason="query matched '女朋友喜欢什么'">
  [memory#142 confidence=0.85] Emma - 喜欢抹茶拿铁
  [memory#203 confidence=0.72] Emma - 最近在学 Rust
</injected-memories>
```
新增接口 `/api/diagnose?query=...` 查看完整检索链路。

#### 3.3 Dashboard 重设计
现有基础：dashboard_server.py (99 行) + dashboard.html
优化方向：
- D3 时间线视图
- 实体关系图谱视图
- WebSocket 实时记忆流
- Dream Cycle 专属报告页
- 系统健康数据面板
可直接移植 claude-mem D3 可视化代码。

#### 3.4 Brain Health 评分
灵感来源：Neural Memory 的 nmem_health 命令
```bash
hermes health
```
输出系统评级、异常项、优化整改建议。

---
### 阶段 4: 主动智能 — 系统主动发现和提醒
#### 4.1 奖励驱动的记忆回路
灵感来源：MemOS 的 L1/L2/L3 + 技能结晶体系
```python
class RewardTracker:
    """Track implicit and explicit feedback on memory usage."""
    def record_usage(self, memory_id: int, outcome: str):
        """记录用户各类反馈行为"""
    def backpropagate(self, memory_id: int, reward: float, depth: int = 2):
        """通过实体关系图反向传播奖励（最多 2 跳）"""
```
内置隐式奖惩反馈规则，自动优化记忆权重。

#### 4.2 机会引擎升级
现有基础：opportunities.py + opportunity_detectors.py
新增能力：冲突提醒、行为里程碑、遗忘事项提醒，搭配多臂老虎机算法智能推送。

#### 4.3 会话预热（Session Warmup）
灵感来源：TencentDB 的 warmup 模式
```python
class SessionWarmup:
    async def build_warmup_block(self, session_id: str) -> str:
        """自动拼接上次会话遗留状态、讨论主题与记忆总结"""
```

---
### 阶段 5: 展示层 — 让人眼前一亮
#### 5.1 全新 Web Dashboard
技术栈：React + D3.js + Tailwind
核心页面：记忆流、实体图谱、时间轴、夜间报告、健康监控

#### 5.2 记忆可视化 Demo 场景
1. 跨越三个月的关怀：长周期事件联动提醒
2. 行为偏好矛盾检测：对比历史喜好与近期行为
3. 个人数字孪生报告：长期使用数据生成成长总结

#### 5.3 MemoryBench 集成
```bash
hermes benchmark longmemeval
hermes benchmark locomemo
hermes benchmark convomem
```
接入通用记忆评测基准，量化系统能力。

---
### 阶段 6: 生态集成 — 连接更多系统
#### 6.1 导入/导出适配器
```bash
hermes import mem0 --source ./mem0_data/
hermes import chromadb --source ./chroma_data/
hermes export --format json --output hermes_backup.json
```

#### 6.2 外部数据源连接器
支持对接 GitHub、Notion、日历等平台，自动沉淀外部数据为记忆。

#### 6.3 MCP 生态完善
1. 迁移官方 mcp Python SDK
2. 新增记忆资源访问协议
3. 封装通用场景提示模板

---
### 实施优先级
| 优先级 | 阶段      | 关键交付                          | 预计轮数  |
| --- | ------- | ----------------------------- | ----- |
| P0  | 0.1-0.3 | 架构清理（拆分 Provider、解除循环依赖、统一配置） | 3-4 轮 |
| P0  | 1.1     | Dream Cycle 自动触发              | 2-3 轮 |
| P1  | 1.2     | Compiled Truth + Timeline     | 2 轮   |
| P1  | 2.1-2.2 | 多查询扩展 + 实体并行搜索                | 1-2 轮 |
| P1  | 3.1     | 记忆纠错机制                        | 1 轮   |
| P1  | 3.2     | 注入透明度                         | 0.5 轮 |
| P1  | 3.3-5.1 | 全新 Dashboard                  | 3-4 轮 |
| P2  | 1.3-1.4 | 记忆到期 + Hot Memory             | 1-2 轮 |
| P2  | 2.3-2.4 | 重排序器 + 渐进展示                   | 2 轮   |
| P2  | 3.4     | Brain Health 评分               | 0.5 轮 |
| P2  | 4.1-4.3 | 奖励回路 + 机会升级 + 会话预热            | 3-4 轮 |
| P3  | 5.2-5.3 | Demo 场景 + MemoryBench         | 2-3 轮 |
| P3  | 6.1-6.3 | 导入导出 + 连接器 + MCP SDK          | 3-4 轮 |

---
### 验证方式
1. 单元测试：新增功能测试覆盖率 80%+
2. E2E 测试：完整对话存取注入链路测试
3. 真实对话测试：脚本自动化端到端校验
4. 可视化截图对比验收
5. 人工多轮对话体验实测

---
### 关键参考项目映射
| 想实现的功能 | 主要参考 | 可直接复用的代码 |
| ---- | ---- | ---- |
| Dream Cycle | GBrain gbrain-ops skill, MemOS MemoryEvolution | GBrain 11阶段运行逻辑 |
| 多查询扩展 | GBrain hybrid_retriever.py | 查询重写提示词 |
| 实体增强检索 | Mem0 V3 core/v3/ | 实体提取+并行搜索架构 |
| Compiled Truth | GBrain 页面模型 | 编译真理+时间线数据结构 |
| 渐进式展示 | claude-mem mem-search skill | 三层检索工作流 |
| D3 Timeline | claude-mem web-ui/ | HTML+D3 可视化代码 |
| Dashboard 重设计 | claude-mem + GBrain React | 前端组件布局 |
| 奖励回路 | MemOS memos-local-plugin | 层级进化与奖励回溯逻辑 |
| 记忆过期 | Supermemory profile 系统 | TTL 时效推断规则 |
| Brain Health | Neural Memory nmem health | 健康评分计算规则 |
| MemoryBench | Supermemory MemoryBench | 基准测试运行框架 |
| MCP SDK 迁移 | 官方 mcp Python SDK | 标准协议实现代码 |

---
### 成功后的效果预期
1. 被动记忆仓库 → 自主智能记忆大脑，自动复盘优化记忆
2. 全量盲目检索 → 多信号精准检索，高效匹配核心信息
3. 黑盒静默注入 → 透明可视化注入，支持用户自由修正
4. 纯命令行交互 → 全维度可视化数据面板
5. 固定阈值策略 → 用户反馈驱动动态优化
6. 孤立本地系统 → 全平台生态互通，标准化能力评测