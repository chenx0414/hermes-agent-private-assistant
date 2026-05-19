# Hermes 私人助理记忆系统 - 完整指南

## 概述

Hermes 私人助理记忆系统是一个为 AI Agent 设计的长期记忆系统。它能够：

1. **自动学习**：从对话中自动提取关于用户的事实、偏好、关系和习惯
2. **持久存储**：跨会话保存记忆，使用 SQLite 作为存储后端
3. **智能检索**：结合全文搜索(FTS5)、向量语义搜索和类别过滤的混合检索
4. **人设感知**：根据用户选择的人设（AI伴侣/生活管家/实习生）调整记忆的注入方式和行为
5. **LLM 增强**：可选接入外部 LLM API 进行更智能的语义记忆提取

## 快速开始

### 安装

```bash
# 一键安装
bash scripts/install_personal_assistant.sh
```

安装脚本会自动：
- 检查 Python >= 3.11
- 安装依赖
- 初始化数据库
- 创建环境配置模板

### 基本使用

```bash
# 查看所有记忆
hermes personal_assistant list

# 添加记忆
hermes personal_assistant add --en "User likes coffee" --zh "用户喜欢咖啡" --category preference

# 搜索记忆
hermes personal_assistant search --query "coffee"

# 查看统计
hermes personal_assistant stats

# 更新记忆
hermes personal_assistant update --id <fact_id> --en "Updated content"
```

## 核心概念

### 记忆流 (Memory Stream)

每个记忆都是一个"流"，可以包含多个版本：
- 首次记录创建流（set 操作）
- 后续更新添加新版本（update 操作）
- 重复内容通过 Jaccard 相似度检测并合并

### 人设系统 (Persona System)

三款内置人设：

| 人设 | 键 | 风格 | 适用场景 |
|------|-----|------|---------|
| AI 伴侣 | `ai_companion` | 温暖、调皮、情感导向 | 日常聊天、情感陪伴 |
| 生活管家 | `life_manager` | 直接、高效、行动导向 | 日程管理、习惯追踪 |
| 实习生 | `intern` | 严谨、主动、证据导向 | 编程协助、代码审查 |

#### 管理命令

```bash
# 列出可用人设
hermes personal_assistant persona list

# 设置默认人设
hermes personal_assistant persona set ai_companion --default

# 查看人设详情
hermes personal_assistant persona get ai_companion

# 自定义风格
hermes personal_assistant persona style ai_companion --user-address 小马 --tone "温柔俏皮"

# 预览人设效果
hermes personal_assistant persona preview ai_companion

# 恢复出厂设置
hermes personal_assistant persona reset ai_companion

# 创建自定义人设
hermes personal_assistant persona create --key my_role --name "我的角色" --description "自定义" --base-prompt "You are..."

# 删除自定义人设
hermes personal_assistant persona delete my_role
```

### LLM 语义提取

配置外部 LLM 来进行更智能的记忆提取：

```bash
# 使用 Minimax
export LLM_PROVIDER=minimax
export MINIMAX_API_KEY=your-key

# 使用 DeepSeek
export LLM_PROVIDER=deepseek
export DEEPSEEK_API_KEY=your-key

# 使用本地 Ollama
export LLM_PROVIDER=ollama
export LLM_MODEL=qwen2.5:7b
```

### Train 批量训练

从文件/目录中批量提取记忆：

```bash
# 扫描日记目录
hermes personal_assistant train scan ~/Documents/diary --mode diary

# 使用 LLM 增强提取
hermes personal_assistant train scan ~/Documents/diary --mode diary --use-llm

# 查看扫描报告
hermes personal_assistant train report <run_id>

# 应用安全候选项
hermes personal_assistant train apply <run_id> --approved-only

# 回滚
hermes personal_assistant train rollback <run_id>
```

### 向量检索

默认启用向量语义检索（使用 fake provider 进行测试）：

```bash
# 配置外部嵌入模型
export HERMES_EMBEDDING_ENABLED=true
export HERMES_EMBEDDING_PROVIDER=openai
export HERMES_EMBEDDING_MODEL=text-embedding-3-small
export HERMES_EMBEDDING_API_KEY_ENV=OPENAI_API_KEY
```

## 架构

```
plugins/memory/personal_assistant/
  provider.py          - 主提供者（MemoryProvider 实现）
  repositories.py      - SQLite 数据访问层
  learning.py          - 正则学习引擎 + LLM 集成
  llm_client.py        - LLM 客户端抽象（Minimax/DeepSeek/Ollama）
  llm_extractor.py     - LLM 语义提取器
  personas.py          - 人设数据类定义
  persona_repository.py - 人设数据库存储
  persona_context.py   - 人设上下文构建器
  injection.py         - 动态记忆注入引擎
  retriever.py         - 记忆检索器
  search_index.py      - FTS5 全文搜索索引
  semantic_index.py    - 向量语义索引
  embeddings.py        - 嵌入提供者抽象
  identity_resolver.py - 身份解析器
  train_*.py           - Train 批量训练管道
  opportunity_*.py     - 主动机会系统
  *.sql                - SQLite 迁移脚本
```

## 数据流

```
用户消息
  ↓
sync_turn() → 存储原始对话 (conversation_logs)
  ↓
extract_facts_with_llm() → LLM 提取 / 正则兜底
  ↓
_save_fact_via_repositories() → 身份解析 → 去重检测
  ↓
MemoryStreamRepository → 创建/更新记忆流版本
  ↓
FTS 索引同步 + 语义索引同步
  ↓
system_prompt_block() → 人设上下文化 + 最近记忆注入
  ↓
Agent System Prompt
```

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `LLM_PROVIDER` | (空) | LLM 提供商：minimax/deepseek/ollama/none |
| `MINIMAX_API_KEY` | (空) | Minimax API 密钥 |
| `DEEPSEEK_API_KEY` | (空) | DeepSeek API 密钥 |
| `LLM_BASE_URL` | (空) | 自定义 LLM API 地址 |
| `LLM_MODEL` | (空) | 覆盖默认模型名称 |
| `HERMES_EMBEDDING_ENABLED` | true | 启用向量语义索引 |
| `HERMES_EMBEDDING_PROVIDER` | fake | 嵌入提供者 |
| `HERMES_EMBEDDING_MODEL` | fake-model | 嵌入模型名称 |
| `HERMES_HOME` | ~/.hermes | Hermes 数据目录 |

## 测试

```bash
# 运行所有记忆系统测试
python -m pytest tests/plugins/memory/ -x -v

# 按模块运行
python -m pytest tests/plugins/memory/test_personal_assistant_personas.py -v
python -m pytest tests/plugins/memory/test_personal_assistant_llm_client.py -v
python -m pytest tests/plugins/memory/test_personal_assistant_memory_stream.py -v
```
