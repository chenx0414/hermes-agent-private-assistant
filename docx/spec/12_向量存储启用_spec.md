# 向量存储启用 - 功能规范 (Item 12)

## 概述
默认启用语义向量索引，使语义搜索开箱即用。

## 实现
- `HERMES_EMBEDDING_ENABLED` 默认值改为 "true"
- Fake embedding provider 用于默认测试
- 外部 API 通过环境变量配置

## 测试
- `test_personal_assistant_semantic_provider.py` 更新默认值测试
