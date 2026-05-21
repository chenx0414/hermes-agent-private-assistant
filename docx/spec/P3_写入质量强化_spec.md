# P3: 写入质量强化 — 事实生命周期

## 概述

从"提取事实"升级为"事实生命周期管理"。引入 mem0 memory-dream 思路，为每条记忆添加五维质量评分，支持定期合并重复、删除噪声/凭据、改写模糊记忆、补时间锚点。

## 五维质量评分

### 原子性 (Atomicity) — 权重 0.20
- 高: 短小聚焦，15-80字符，提及1-2个实体
- 低: 过长(>200字符)，提及多个不相关实体
- 算法: 长度评分(0.5) + 实体计数评分(0.5)

### 可检索性 (Retrievability) — 权重 0.25
- 高: 有主体人物、有标题/摘要、有标签
- 低: 无主体、无标题、无分类
- 算法: 基线0.5 + 主体(0.25) + 标题(0.1) + 摘要(0.1) + 标签(0.05)

### 隐私风险 (Privacy Risk) — 权重 -0.15
- 高: 包含email、电话、API Key、身份证号、密码
- 分类提升: health(+0.15), contact(+0.2)
- 算法: 正则匹配 + 分类基线

### 过期风险 (Expiry Risk) — 权重 -0.10
- 高: 含临时关键词、时间久远、短TTL分类
- 低: 耐久关键词(喜欢/习惯/总是)、新近记录
- 算法: 基线0.3 + 年龄占比*0.4 + 临时词命中 - 耐久词减免

### 置信度 (Confidence) — 权重 0.30
- 高: trust_score高、有主体人物、双语内容
- 低: trust_score低、无分类、无语义内容
- 算法: 基线0.5 + trust_score*0.3 + 主体(0.1) + 分类(0.05) + 双语(0.05)

## 综合评分

overall = weighted_mean(atomicity, retrievability, (1-privacy_risk), (1-expiry_risk), confidence)

## Dream Cycle 集成

新增 quality_score 阶段：
- 批量评分所有当前记忆（上限500条）
- 输出统计: scored, avg_overall, low_quality_count, high_risk_count
- 低质量记忆标记（overall < 0.4）→ 供后续清理/改写
- 高风险记忆标记（privacy_risk > 0.5）→ 供安全审计

## 标志检测

- noise: 无意义填充词（好的、收到、ok...）
- too_short: 内容过短（<10字符）
- vague: 无主体且无标题

## 文件变更

- **新增**: `services/memory_quality.py` — MemoryQualityScorer + run_quality_score_phase
- **新增**: `docx/spec/P3_写入质量强化_spec.md` — 本 spec
- **新增**: `tests/plugins/memory/test_memory_quality.py` — 测试

## 最小验收标准

1. 五维评分每维有独立单元测试
2. 隐私风险正则准确匹配 email/phone/api_key
3. 过期风险随年龄单调递增
4. 批量评分可在真实数据库上运行
5. 综合评分区分高质量和低质量记忆
