# P5: 主动助理能力

## 概述

基于现有 opportunities 系统做产品化升级，实现从"被问才查记忆"到"该出现时主动出现"。五个建议生成器按优先级排序：提醒 > 跟进 > 项目下一步 > 回顾 > 习惯。

## 五大建议类型

### 1. 提醒 (priority=1)
- 检测时间敏感关键词: 预约、会议、截止、周二~周一、明天、下周
- 健康类(牙医预约)优先级最高
- 输出: 时间提醒 + 来源记忆

### 2. 跟进 (priority=2)
- 检测进行中关键词: 正在、进行中、未完、待办、in progress、todo
- 输出: 需要跟进的事项 + 来源记忆

### 3. 项目下一步 (priority=3)
- 聚合 project/work/tool_habit/skill 分类的记忆
- 提取项目名和工具
- 输出: 活跃项目列表 + 涉及工具

### 4. 回顾 (priority=4)
- 记忆库>=10条时触发
- 输出: 按类别统计 + 建议定期回顾

### 5. 习惯模式 (priority=5)
- 聚合 habit/preference/tool_habit >=3条时触发
- 输出: 习惯描述列表

## 三大领域优先级

| 领域 | 分类 | 优先级 |
|------|------|--------|
| 项目助理 | project, work, tool_habit, skill | 最高(展示ROI) |
| 生活管家 | health, habit, preference, interest | 中 |
| 关系/陪伴 | relationship, contact | 低 |

## 实现方式

- 纯规则引擎，零LLM依赖
- 逐条扫描记忆事实，关键词匹配生成建议
- 按优先级排序，每种类型独立生成

## 文件变更

- **新增**: `services/proactive_assistant.py` — ProactiveAssistant + ProactiveSuggestion + ProactiveReport
- **新增**: `docx/spec/P5_主动助理能力_spec.md` — 本 spec
- **新增**: `tests/plugins/memory/test_proactive_assistant.py` — 测试

## 最小验收标准

1. 五种建议类型全部分别生成正确
2. 优先级排序正确 (reminder < follow_up < project_next < review < habit)
3. 空数据库返回空报告
4. 领域映射正确 (项目助理/生活管家/关系陪伴)
