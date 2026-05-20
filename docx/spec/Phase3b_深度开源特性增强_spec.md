# Phase 3b: 开源记忆系统深度特性增强 Spec

## 1. 概述

从 Hindsight、Mem0、Claude-Mem 三大开源系统深度适配三个高价值特性到 Hermes。

## 2. 特性一：实体增强检索 (Mem0-inspired)

### 2.1 设计目标

利用已写入 value_json 的 `_entities` 字段，在检索时对匹配实体的记忆进行分数提升。

### 2.2 算法 (简化自 Mem0 scoring.py)

```
ENTITY_BOOST(query, candidates):
  1. 从 query 提取实体
  2. 对每个候选记忆：
     a. 从 value_json._entities 读取预存实体
     b. 计算实体重叠度: overlap_count / max(len(query_entities), 1)
     c. boost = min(overlap_count * 0.15, 0.5)  // 最多 +0.5
  3. 将 boost 加到记忆检索分数中
```

### 2.3 实现

- 新增 `entity_booster.py`：`compute_entity_boost(query, candidate_entities) -> float`
- 修改 `retriever.py`：在 `_score_result()` 中调用 entity booster
- 纯 Python 实现，无外部依赖

## 3. 特性二：记忆观察自动整合 (Hindsight-inspired)

### 3.1 设计目标

将同一类别下的多处相关事实自动聚合成高层次"观察"。例如：
- "每天早上喝咖啡" + "每天早上8点起床" → 观察："用户有固定的早晨习惯"
- "喜欢 Python" + "喜欢 Django" + "喜欢 FastAPI" → 观察："用户偏好 Python Web 开发生态"

### 3.2 算法 (简化自 Hindsight consolidation)

```
CONSOLIDATE(stream_id):
  1. 获取 stream 的所有版本
  2. 如果有 < 3 个版本 → 跳过（需要足够数据点）
  3. 按类别分组事实
  4. 对每组：
     a. 检测关键词模式重叠
     b. 如果有 ≥2 个相关事实 → 生成观察
     c. 观察以新流形式存储（category: "observation"）
  5. 返回新生成的观察列表
```

### 3.3 实现

- 新增 `memory_consolidator.py`：`MemoryConsolidator` 类
- 纯规则实现（无 LLM 依赖），使用关键词重合 + 类别共现检测
- 可选 LLM 增强（当 LLM 可用时生成更自然的观察文本）
- CLI: `hermes personal_assistant consolidate`
- MCP: `memory_consolidate`

## 4. 特性三：上下文包 Token 预算管理 (Claude-Mem inspired)

### 4.1 设计目标

替代当前 system_prompt_block() 中的固定 8000 字符硬限制，改为自适应 token 预算。

### 4.2 算法 (简化自 Claude-Mem context-generator.ts)

```
BUILD_CONTEXT_PACK(query, max_tokens):
  1. token_budget = max_tokens * 0.8  // 留 20% 余量
  2. 按重要性排序候选记忆
  3. 贪心填充：逐个添加直到超出预算
  4. 对最后一项截断适配
  5. 返回 context_pack {items, token_count, budget_remaining}
```

### 4.3 实现

- 修改 `provider.py` 的 `system_prompt_block()`
- 新增 `CONTEXT_TOKEN_BUDGET` 配置（默认 4000 tokens，约 8000 字符）
- 添加 token 估算函数（中文字符 ×1.5, 英文单词 ×1.3）

## 5. 验证清单

- [ ] entity_booster 单元测试（空实体、完全匹配、部分匹配、无匹配）
- [ ] memory_consolidator 单元测试（<3版本、关键词重叠、类别共现）
- [ ] 上下文包构建测试（预算精确性、截断、空输入）
- [ ] 端到端：写入 → 实体提取 → 检索提升
- [ ] 端到端：多版本写入 → 整合触发 → 观察生成
- [ ] 真实模型烟雾测试：验证整合功能正常工作
