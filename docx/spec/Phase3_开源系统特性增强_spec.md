# Phase 3: 开源系统特性增强 Spec

## 1. 概述

从四大开源记忆系统（hindsight, mem0, claude-mem, TencentDB Agent Memory）汲取灵感，将经过验证的优秀特性适配到 Hermes 私人助理记忆系统中。

## 2. Mem0 风格：智能实体提取与关联检索

### 2.1 设计目标

从记忆文本中自动提取命名实体（人名、组织、项目名、工具名、地点等），建立实体-记忆关联，在检索时利用实体匹配提升召回率。

### 2.2 entity_extractor.py

新建模块，不依赖 spaCy（保持零外部依赖），使用正则 + 关键词 + 上下文规则进行实体提取。

```python
from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Any

class EntityType(Enum):
    PERSON = "person"        # People names
    ORGANIZATION = "org"     # Companies, teams
    PROJECT = "project"      # Project names, repo names
    TOOL = "tool"           # Tools, software, frameworks
    LOCATION = "location"    # Places
    HABIT = "habit"         # Repeated behaviors
    PREFERENCE = "preference" # Likes/dislikes
    SKILL = "skill"         # Technical skills, languages
    OTHER = "other"

@dataclass(frozen=True)
class Entity:
    """Extracted entity from memory text."""
    name: str              # Normalized entity name (lowercase)
    type: EntityType
    original_text: str     # Original text span
    aliases: tuple[str, ...] = ()  # Known aliases
    confidence: float = 1.0

@dataclass
class ExtractionResult:
    """Result of entity extraction from text."""
    entities: list[Entity]
    text: str              # Original text
    locale: str            # "en" | "zh"
```

### 2.3 实体提取策略

**英文提取：**
- 大写字母开头的连续词（人名、组织）：`[A-Z][a-z]+ [A-Z][a-z]+`
- 特定前缀提示：`@username`, `project:`, `repo:`
- 已知工具/框架名称匹配：Python, Django, React, SQLite, Git, Docker 等
- 从已有 Person 和 Subject 知识库中匹配

**中文提取：**
- 中文人名模式：姓+名（2-4 字符）
- 指示词前缀：`在(公司/组织)`, `用(工具)`, `去(地点)`
- 从已有 Person 别名库中匹配

### 2.4 实体-记忆关联

在 SQLite 中新增 `memory_entities` 表：

```sql
CREATE TABLE IF NOT EXISTS memory_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stream_id TEXT NOT NULL,
    entity_name TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    extracted_from_version_id TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (stream_id) REFERENCES memory_streams(stream_id),
    FOREIGN KEY (extracted_from_version_id) REFERENCES memory_versions(version_id)
);

CREATE INDEX IF NOT EXISTS idx_memory_entities_stream
    ON memory_entities(stream_id);
CREATE INDEX IF NOT EXISTS idx_memory_entities_name_type
    ON memory_entities(entity_name, entity_type);
```

### 2.5 实体提升检索

在 `hybrid_retriever.py` 中，查询时额外进行实体匹配：

```python
def _entity_boost(self, query: str, candidate_streams: list[str]) -> dict[str, float]:
    """Calculate entity-based score boosts for candidate streams.

    1. Extract entities from query text
    2. Find matching entities in memory_entities table
    3. Return boost factors for streams with matching entities

    Boost factor: 1.0 + (0.15 * number_of_matched_entities)
    Max boost: 1.5x
    """
```

实体提升整合到 RRF 融合之前或之后的加权阶段。

## 3. Claude-Mem 风格：内容寻址去重

### 3.1 设计目标

在现有 Jaccard 词集去重（O(n*m) 比较）之前，先用 SHA256 内容哈希做 O(1) 精确去重。这是 Claude-Mem 中最精巧的设计之一。

### 3.2 content_hash.py

```python
import hashlib
import json
from dataclasses import dataclass

@dataclass(frozen=True)
class ContentHash:
    """SHA256 content hash for memory versions."""
    hash: str
    algorithm: str = "sha256"

def compute_content_hash(
    content_en: str,
    content_zh: str = "",
    category: str = "",
    person_id: str | None = None,
    subject_id: str | None = None,
) -> ContentHash:
    """Compute deterministic SHA256 hash for memory content.

    Per Claude-Mem pattern: hash includes all content fields.
    This enables exact dedup before fuzzy Jaccard comparison.
    """
    data = {
        "content_en": content_en.strip().lower(),
        "content_zh": content_zh.strip(),
        "category": category,
        "person_id": person_id or "",
        "subject_id": subject_id or "",
    }
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return ContentHash(hash=digest, algorithm="sha256")
```

### 3.3 数据库迁移

```sql
-- 013_content_hash.sql
ALTER TABLE memory_versions ADD COLUMN content_hash TEXT DEFAULT '';
CREATE INDEX IF NOT EXISTS idx_memory_versions_content_hash
    ON memory_versions(content_hash);
```

### 3.4 去重流程增强

在 `provider._check_content_dedup()` 中：

```python
def _check_content_dedup(self, ...):
    """
    Dedup flow (updated):

    1. NEW: Compute SHA256 content hash
    2. NEW: Check if hash exists in memory_versions.content_hash
       - If match: return existing stream_id (exact dedup, skip Jaccard)
    3. EXISTING: Run Jaccard similarity check against recent versions
       - If Jaccard > 0.7: add as new version to existing stream
       - Otherwise: create new stream
    4. Store content_hash on the new version
    """
```

**性能收益：** 对于精确重复的记忆（用户说两次同样的话），跳过 Jaccard 词袋计算和 N 次字符串比较，O(1) 哈希查找替代 O(n*m) 词集比较。

## 4. TencentDB 风格：记忆管道可视化

### 4.1 设计目标

让用户和 Hermes 自己能看到记忆的处理阶段。TencentDB 的 L0→L1→L2→L3 管道是最完善的分层设计，我们取其可视化思想，适配到 Hermes 已有架构。

### 4.2 管道阶段定义

Hermes 的记忆处理管道阶段：

| 阶段 | 名称 | 描述 |
|------|------|------|
| 0 | `received` | 原始消息已记录到 conversation_logs |
| 1 | `extracted` | 事实已通过 LLM/正则提取 |
| 2 | `resolved` | 身份已解析，person/subject 已确定 |
| 3 | `deduplicated` | 去重检测完成 |
| 4 | `stored` | 记忆版本已存储 |
| 5 | `indexed_fts` | FTS 全文索引已同步 |
| 6 | `indexed_semantic` | 语义向量索引已同步 |
| 7 | `entities_extracted` | 实体已提取并关联 |
| 8 | `consolidated` | 观察整合已完成（如适用） |

### 4.3 pipeline_stage 字段

在 `memory_versions` 表新增：

```sql
ALTER TABLE memory_versions ADD COLUMN pipeline_stage TEXT DEFAULT 'stored';
-- Valid values: received, extracted, resolved, deduplicated, stored,
--               indexed_fts, indexed_semantic, entities_extracted, consolidated
```

### 4.4 MCP 工具：memory_pipeline_status

```json
{
  "name": "memory_pipeline_status",
  "description": "查看记忆处理管道的当前状态和统计",
  "inputSchema": {
    "type": "object",
    "properties": {
      "stream_id": {
        "type": "string",
        "description": "可选，查看特定记忆流的管道状态"
      }
    }
  }
}
```

返回：
```json
{
  "pipeline_stats": {
    "received": {"count": 500, "today": 12},
    "extracted": {"count": 480, "today": 10},
    "resolved": {"count": 475, "today": 10},
    "deduplicated": {"count": 460, "today": 10},
    "stored": {"count": 450, "today": 10},
    "indexed_fts": {"count": 450, "today": 10},
    "indexed_semantic": {"count": 420, "today": 8},
    "entities_extracted": {"count": 380, "today": 6}
  },
  "pipeline_health": "healthy",
  "bottleneck": null,
  "recommendations": []
}
```

当某个阶段计数明显低于前一阶段时，标记为瓶颈。

## 5. Hindsight 风格：记忆观察自动整合

### 5.1 设计目标

Hindsight 最强大的功能之一是后台观察生成——将分散的事实自动聚合成更高层次的"观察"。例如：
- 事实1："我周三去了健身房"
- 事实2："我周五去了健身房"
- 观察："用户每周去健身房 2-3 次"

### 5.2 memory_consolidator.py

```python
from dataclasses import dataclass, field
from enum import Enum

class ObservationType(Enum):
    HABIT_PATTERN = "habit_pattern"      # 行为模式
    PREFERENCE_SUMMARY = "preference_summary"  # 偏好总结
    RELATIONSHIP_INSIGHT = "relationship_insight"  # 关系洞察
    KNOWLEDGE_SYNTHESIS = "knowledge_synthesis"    # 知识综合
    CHANGE_DETECTION = "change_detection"          # 变化检测

@dataclass
class Observation:
    """An observation consolidated from multiple memory facts."""
    type: ObservationType
    summary_en: str
    summary_zh: str
    source_stream_ids: list[str]    # Source memory streams
    evidence_count: int              # Number of supporting facts
    confidence: float                # 0.0 - 1.0
    created_at: str

class MemoryConsolidator:
    """Consolidates individual memory facts into higher-level observations."""

    def __init__(self, provider: PersonalAssistantProvider):
        self._provider = provider

    def consolidate_stream(self, stream_id: str) -> Observation | None:
        """Try to consolidate a memory stream into an observation.

        Only consolidates when:
        - Stream has >= 3 versions
        - Versions span >= 7 days
        - Pattern is detected in the category
        """
        ...

    def consolidate_all(self) -> list[Observation]:
        """Run consolidation on all eligible streams.

        Triggered by:
        - memory_opportunity_scan (explicit)
        - After batch training
        - Periodic background task (future)
        """
        ...

    def _detect_habit_pattern(self, versions: list) -> Observation | None:
        """Detect repeating patterns in habit-category memories."""
        ...

    def _synthesize_preferences(self, versions: list) -> Observation | None:
        """Synthesize preference patterns from preference-category memories."""
        ...

    def _detect_changes(self, versions: list) -> Observation | None:
        """Detect significant changes from version history."""
        ...
```

### 5.3 整合触发条件

整合是**显式触发**的（非自动后台运行）：
1. 用户运行 `memory_opportunity_scan` 时触发
2. 用户运行 `hermes personal_assistant consolidate` CLI 命令
3. 批量训练完成后自动建议

### 5.4 整合结果存储

整合产生的观察存储为新记忆流（category: `observation`），通过 `source_stream_ids` 关联到原始记忆。这样：
- 观察不会覆盖原始事实
- 观察可以独立检索、更新、删除
- 观察可作为人设基准记忆的一部分

## 6. 实现文件清单

### 新增文件
- `plugins/memory/personal_assistant/entity_extractor.py`
- `plugins/memory/personal_assistant/memory_consolidator.py`
- `plugins/memory/personal_assistant/content_hash.py`
- `plugins/memory/personal_assistant/sql/013_content_hash.sql`
- `plugins/memory/personal_assistant/sql/014_memory_entities.sql`

### 修改文件
- `plugins/memory/personal_assistant/repositories.py` — 新增 content_hash 列, memory_entities 表操作
- `plugins/memory/personal_assistant/provider.py` — 集成 content_hash dedup, entity extraction, pipeline stage
- `plugins/memory/personal_assistant/hybrid_retriever.py` — 实体提升检索
- `plugins/memory/personal_assistant/mcp_server.py` — 新增 memory_pipeline_status 工具
- `plugins/memory/personal_assistant/cli.py` — 新增 consolidate 命令

## 7. 验证清单

- [ ] entity_extractor 单元测试（英文实体提取、中文实体提取、边缘用例）
- [ ] content_hash 单元测试（确定性、碰撞规避、中英混合）
- [ ] memory_consolidator 单元测试（习惯检测、偏好综合、变化检测）
- [ ] 实体提升检索集成测试
- [ ] 内容哈希去重集成测试
- [ ] 管道阶段更新集成测试
- [ ] 端到端流程：写入→实体提取→检索提升
- [ ] 端到端流程：多版本→整合→观察生成
