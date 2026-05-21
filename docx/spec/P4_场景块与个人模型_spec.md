# P4: 场景块与个人模型 — L2 Scene Blocks + L3 Persona

## 概述

借 TencentDB Agent Memory 的四层架构，增加 L2 scene_blocks（把零散事实聚成场景）和 L3 persona/profile（生成用户画像）。目标：回答不只是查到一句事实，而是理解"这个人当前处境"。

## 架构

```
L0: 原始对话日志 (conversation_logs)
L1: 记忆事实 (memory_versions) — 已有
L2: 场景块 (scene_blocks) — NEW — 按场景类型和人物聚合事实
L3: 个人画像 (persona/profile) — NEW — 从场景块生成用户模型
```

## L2 场景块类型

| 类型 | 来源分类 | 描述 |
|------|---------|------|
| 关系场景 | relationship, contact | 人物关系、纽带、共享上下文 |
| 项目场景 | project, work, tool_habit, skill | 项目背景、团队、工具、进展 |
| 生活场景 | preference, interest, habit, health, personal_basic | 偏好、习惯、日常模式 |
| 目标场景 | goal | 长期目标、当前状态、里程碑 |

每个场景块包含: scene_id, title, summary, source_stream_ids, fact_count, persons, key_facts, heat

## L3 个人画像维度

| 维度 | 描述 | 来源 |
|------|------|------|
| 偏好 | 食物、技术、生活偏好 | lifestyle场景中的"喜欢"关键词 |
| 工作方式 | 工具、模式、协作 | project/work场景 |
| 关系网络 | 关键人物和关系 | relationship场景 |
| 当前目标 | 活跃目标和项目 | goal场景 |
| 习惯 | 日常规律行为 | lifestyle中的"习惯/总是"关键词 |
| 禁忌 | 需注意的敏感信息 | health数据、过敏等 |

个人画像以 Markdown 格式输出，可直接注入 system prompt。

## 实现方式

- **规则聚合**（无需LLM）：根据 category_code 映射到场景类型，按人物分组，>=2条事实生成场景块
- **场景块ID**: MD5(type:person:min_stream_id) 保证确定性
- **个人画像生成**: 从场景块的 key_facts 中按关键词分类到六个维度
- **集成点**: SceneBlockBuilder 可与 Dream Cycle 的 synthesize/consolidate 阶段集成

## 文件变更

- **新增**: `services/scene_blocks.py` — SceneBlock + PersonaProfile + SceneBlockBuilder
- **新增**: `docx/spec/P4_场景块与个人模型_spec.md` — 本 spec
- **新增**: `tests/plugins/memory/test_scene_blocks.py` — 测试

## 最小验收标准

1. 场景块正确按类型和人物聚合
2. 个人画像从场景块正确生成
3. 画像 Markdown 格式可用于 system prompt 注入
4. 空数据库返回空场景和空画像
5. 与 P3 质量评分系统兼容
