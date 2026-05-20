# FTS5 中文搜索增强 - 功能规范 (Item 5)

## 概述
当前 FTS5 中文搜索使用字符级 n-gram 分词，对于中文短词查询匹配效果不佳。需要增强中文搜索能力，确保常见中文查询能够准确匹配。

## 现状问题
1. **字符级分词局限性**：FTS5 unicode61 分词器将每个 CJK 字符视为独立 token，依赖 n-gram 扩展来匹配词组
2. **短查询匹配差**：如"日料"、"火锅"等 2 字词，仅靠 bigram 匹配精度有限
3. **无 jieba 依赖**：未使用分词库，纯靠字符 n-gram

## 改进方案

### 1. 增强 CJK n-gram 生成
- 加入 1-grams（单字）以确保极短词可匹配
- 优化 n-gram 权重排序（长匹配优先）
- 保留原始词组作为额外 token

### 2. 添加 LIKE 回退搜索
- 当 FTS5 查询无结果时，自动回退到 SQL LIKE 查询
- LIKE 搜索直接匹配 content_text 中的中文字符
- 结果按创建时间降序排列

### 3. 改进搜索查询构建
- 减少停用词，仅保留最无意义的词
- 对中文查询保留原始词作为精确匹配 token
- 混合 FTS5 n-gram 搜索 + LIKE 子串搜索

### 4. 添加搜索诊断工具
- `memory_fts_status` MCP 工具显示 FTS5 索引状态
- 显示索引文档数和最近索引时间

## 实现文件
- `plugins/memory/personal_assistant/search_index.py` — 增强搜索逻辑
- `plugins/memory/personal_assistant/hybrid_retriever.py` — 可能修改
- `plugins/memory/personal_assistant/mcp_server.py` — 新增 fts_status 工具
- `tests/plugins/memory/test_personal_assistant_search.py` — 新增搜索测试

## 验收标准
1. 中文短词搜索（如"日料"、"Python"、"火锅"）能返回相关结果
2. FTS5 无结果时自动回退到 LIKE 搜索
3. 搜索诊断工具显示索引状态
4. 现有测试全部通过
