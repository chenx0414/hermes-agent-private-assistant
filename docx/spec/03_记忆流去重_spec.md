# 记忆流去重 - 功能规范 (Item 3)

## 概述
使用 Jaccard 词集相似度检测重复记忆，以带时间戳的版本流方式更新而非创建重复条目。

## 实现
- `provider.py:_check_content_dedup()` — Jaccard 相似度比较（阈值 0.7）
- 子串包含检测（完全匹配时相似度 1.0）
- 重复时创建 `operation="update"` 版本，标记 `is_dedup_update: true`
- 取最近 10 个版本进行比较

## 测试
- `test_personal_assistant_memory_stream.py::TestContentDedup`
- `test_personal_assistant_final_coverage.py::test_dedup_check`
