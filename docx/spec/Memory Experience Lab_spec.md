# Memory Experience Lab — 体验诊断实验室

## 概述

Memory Experience Lab 是一个 Web 诊断界面，让用户输入真实 query，可视化展示记忆系统的完整决策链路。当 Hermes 回答不满意时，用户不再靠感觉判断，而是能精确定位到写入、索引、解析、召回、过滤、注入、模型回答中哪一层出了问题。

## 核心功能

### 1. 查询诊断面板

输入框 + 诊断按钮，调用 `diagnose_query` API，展示：

- **注入决策**: 是否注入、决策原因（formatted / skip_query / no_relevant_results / empty_formatted_context / ambiguous_alias）
- **上下文预览**: 注入的格式化上下文内容，带字符数统计
- **召回候选列表**: 每条候选记忆的 score、match_reasons、semantic_score、category、subject

### 2. 七层诊断定位

将诊断结果映射到七个管道阶段，每层标注状态：

| 层 | 诊断信号 |
|----|---------|
| 写入 | 记忆是否成功存储？检查 stats 中的 total 和 by_category |
| 索引 | FTS/semantic 索引是否正常？检查 FTS status 和 semantic index count |
| 解析 | 查询是否被正确解析？检查 resolution（subject、alias 解析结果） |
| 召回 | 搜索是否返回候选？检查 result_count 和每个候选的 match_reasons |
| 过滤 | 候选是否被错误过滤？检查 reason 是否为 no_relevant_results 或 empty_formatted_context |
| 注入 | 注入决策是否正确？检查 should_inject 和 reason |
| 回答 | 上下文是否被模型使用？（需结合真实对话验证） |

### 3. 体验评估面板

- 运行内置场景套件（girlfriend_food / project_test_command / generic_help_no_leak）
- 展示每个场景的 passed/failed 状态、score、missing_terms、leaked_terms
- 总体加权分数和可操作建议

### 4. 泄露风险评估

- 对通用查询检查是否注入了私密记忆
- 展示 forbidden_terms 检测结果
- 标注风险等级（无风险 / 低风险 / 高风险）

## API 端点

复用现有 `/api/memory` POST 端点：

- `action: "diagnose_query"` — 查询诊断
- `action: "experience_eval"` — 体验评估（可选 seed_demo: true）
- `action: "stats"` — 记忆统计
- `action: "diagnose"` — 系统健康诊断（component: "health" / "fts" / "embedding"）

## UI 设计

- 深色主题，与现有 dashboard.html 风格一致
- 查询输入区在顶部，结果分区展示
- 七层诊断以水平管道图展示，每层用颜色标注状态（绿/黄/红/灰）
- 召回候选以卡片列表展示，包含分数条和匹配原因标签
- 体验评估以场景卡片展示，通过/失败用图标标注

## 技术实现

### 前端
- 单文件 HTML，内联 CSS/JS，零外部依赖
- 使用 `esc()` 函数进行 XSS 防护
- 通过 `fetch('/api/memory')` 调用后端

### 后端
- 复用 `dashboard_server.py` 的 HTTP API
- 新增路由 `/experience-lab` 或 `/experience-lab.html` 提供页面
- 无需新增 Python 模块

## 文件变更

- **新增**: `docs/experience-lab.html` — Memory Experience Lab 页面
- **修改**: `plugins/memory/personal_assistant/dashboard_server.py` — 添加路由
- **新增**: `docx/spec/Memory Experience Lab_spec.md` — 本 spec
- **新增**: `tests/plugins/memory/test_experience_lab.py` — 测试

## 最小验收标准

1. 用户可在浏览器中输入 query 并查看完整诊断结果
2. 七层诊断每层有明确的状态指示
3. 召回候选展示 score、match_reasons、category
4. 体验评估可运行并展示场景分数
5. 页面可与真实 Hermes 数据库交互
6. 所有测试通过
