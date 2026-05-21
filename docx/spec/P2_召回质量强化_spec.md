# P2: 召回质量强化

## 概述

在现有 FTS + semantic + RRF 召回管道上增加重排序追踪、证据计数、时间/新鲜度权重、召回解释和反召回测试。目标：减少"该想起想不起"和"没问却泄露"。

## 背景研究

参考 Hindsight/mem0/TencentDB 的模式：
- **neural-memory**: RRF 多检索器融合(k=60)，S形新鲜度衰减 `1/(1+age/30)`，角色感知评分，置信度组件分解
- **TencentDB**: 双检索器 RRF(k=60)，scene/type/priority 元数据，TTL 清理
- **mempalace**: BM25+cosine 混合(0.6/0.4)，壁橱提升，matched_via 追踪
- **mem0**: Cohere/HF/LLM 重排序器，rerank_score

## 四个子功能

### 2.1 分数分解 (Score Breakdown)

在 `diagnose_query` 结果中暴露每个候选项的完整评分组件：

```json
{
  "score_breakdown": {
    "base_score": 50.0,        // 精确人物匹配 +50
    "fts_score": 15.0,          // FTS BM25 贡献
    "semantic_score": 0.82,     // 向量相似度
    "entity_boost": 0.0,        // 实体匹配提升
    "persona_boost": 8.0,       // 人设类别加权
    "freshness_multiplier": 0.95, // 时间新鲜度
    "final_score": 63.0
  },
  "proof_count": 3,             // 几条证据支持此结果
  "recall_explanation": "人物匹配+50(FTS命中) + 语义相似0.82 + 人设提升8.0"
}
```

修改文件：`services/diagnostic_service.py` `_diagnostic_result_to_dict()`

### 2.2 时间新鲜度衰减

添加基于记录年龄的 S 形衰减：

```python
def freshness_multiplier(recorded_at: str, half_life_days: float = 30.0) -> float:
    age_days = (now - recorded_at).days
    return 1.0 / (1.0 + age_days / half_life_days)
```

新鲜度乘数应用于最终分数排序，较新的记忆获得更高权重。

修改文件：`injection.py` `filter_results()`

### 2.3 召回解释 (Recall Explanation)

为每条召回候选项生成人类可读的排名解释：
- 为什么这条排第一：列出贡献最大的评分组件
- 为什么另一条被压低：列出扣分或缺失的评分组件

修改文件：`services/diagnostic_service.py`，新增 `_generate_recall_explanation()`

### 2.4 反召回测试 (Anti-Recall Tests)

在体验质量测试中新增正式的反召回场景：
- 场景 A: 泛泛问候 → 零注入
- 场景 B: 通用帮助 → 零注入
- 场景 C: 模糊闲聊 → 即使有弱匹配也跳过注入
- 场景 D: 敏感话题 → 拒绝注入

每个场景验证：注入决策 = skip 且 无私有记忆出现在上下文中。

修改文件：`scripts/experience_quality_test.py`

## 技术决策

1. **分数分解在诊断层暴露，不改变评分逻辑** — 保持召回管道稳定，只在诊断输出中增加透明度
2. **新鲜度使用 S 形衰减而非线性** — S 形在近期有更平滑的衰减曲线，避免"昨天和前天差异过大"
3. **召回解释使用模板化文本** — 基于评分组件生成，避免 LLM 调用开销
4. **反召回测试作为 P1 测试框架的扩展** — 复用已有场景运行器和评分体系

## 文件变更

- **修改**: `services/diagnostic_service.py` — 分数分解 + 召回解释
- **修改**: `injection.py` — 新鲜度衰减
- **修改**: `scripts/experience_quality_test.py` — 反召回测试场景
- **新增**: `docx/spec/P2_召回质量强化_spec.md` — 本 spec
- **新增**: `tests/plugins/memory/test_recall_quality.py` — 测试

## 最小验收标准

1. diagnose_query 结果包含每个候选项的 score_breakdown 和 proof_count
2. 新鲜度衰减函数有单元测试覆盖
3. 召回解释对前 3 名候选项生成可读文本
4. 反召回测试场景 100% 通过（零泄露）
5. 全仓库测试通过，无回归
