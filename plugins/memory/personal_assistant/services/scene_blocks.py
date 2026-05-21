"""Scene Blocks (L2) — aggregated fact groups for contextual understanding.

Groups scattered facts into coherent scene blocks:
  - relationship: person + bonds + shared context
  - project: project + team + progress + tools
  - lifestyle: habits + preferences + daily patterns
  - goal: long-term goals + current status + milestones

Inspired by TencentDB Agent Memory's L2 scene_blocks/ design.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# ---------------------------------------------------------------------------
# Scene type enum
# ---------------------------------------------------------------------------


class SceneType:
    RELATIONSHIP = "relationship"
    PROJECT = "project"
    LIFESTYLE = "lifestyle"
    GOAL = "goal"


SCENE_TYPE_LABELS = {
    SceneType.RELATIONSHIP: "关系场景",
    SceneType.PROJECT: "项目场景",
    SceneType.LIFESTYLE: "生活习惯场景",
    SceneType.GOAL: "长期目标场景",
}

# Category to scene type mapping
CATEGORY_SCENE_MAP = {
    "relationship": SceneType.RELATIONSHIP,
    "preference": SceneType.LIFESTYLE,
    "interest": SceneType.LIFESTYLE,
    "habit": SceneType.LIFESTYLE,
    "health": SceneType.LIFESTYLE,
    "health_status": SceneType.LIFESTYLE,
    "project": SceneType.PROJECT,
    "work": SceneType.PROJECT,
    "tool_habit": SceneType.PROJECT,
    "skill": SceneType.PROJECT,
    "goal": SceneType.GOAL,
    "personal_basic": SceneType.LIFESTYLE,
    "contact": SceneType.RELATIONSHIP,
}

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SceneBlock:
    """A coherent group of related facts forming a scene."""

    scene_id: str
    scene_type: str                        # relationship / project / lifestyle / goal
    title: str                             # Human-readable scene title
    summary: str                           # 1-2 sentence scene summary
    source_stream_ids: list[int] = field(default_factory=list)
    fact_count: int = 0
    persons: list[str] = field(default_factory=list)  # People in this scene
    key_facts: list[str] = field(default_factory=list)  # Top 3-5 representative facts
    heat: int = 1                          # Update counter
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "scene_type": self.scene_type,
            "scene_type_label": SCENE_TYPE_LABELS.get(self.scene_type, self.scene_type),
            "title": self.title,
            "summary": self.summary,
            "source_stream_ids": self.source_stream_ids,
            "fact_count": self.fact_count,
            "persons": self.persons,
            "key_facts": self.key_facts,
            "heat": self.heat,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class PersonaProfile:
    """L3 user profile generated from scene blocks.

    Represents the user as a whole person, not just a collection of facts.
    """

    preferences: list[str] = field(default_factory=list)       # Food, tech, lifestyle preferences
    work_style: list[str] = field(default_factory=list)        # How they work, tools, patterns
    relationship_network: list[str] = field(default_factory=list)  # Key people and relationships
    current_goals: list[str] = field(default_factory=list)     # Active goals and projects
    habits: list[str] = field(default_factory=list)            # Regular habits and routines
    taboos: list[str] = field(default_factory=list)            # Things to avoid or be careful about
    archetype: str = ""                                        # One-line user definition
    scene_ids: list[str] = field(default_factory=list)         # Source scene block IDs
    updated_at: str = ""
    version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "preferences": self.preferences,
            "work_style": self.work_style,
            "relationship_network": self.relationship_network,
            "current_goals": self.current_goals,
            "habits": self.habits,
            "taboos": self.taboos,
            "archetype": self.archetype,
            "scene_ids": self.scene_ids,
            "updated_at": self.updated_at,
            "version": self.version,
        }

    def to_markdown(self) -> str:
        """Render persona as a structured Markdown document for system prompt injection."""
        lines: list[str] = []
        if self.archetype:
            lines.append(f"> **核心原型**: {self.archetype}")
            lines.append("")

        if self.preferences:
            lines.append("## 偏好")
            for item in self.preferences:
                lines.append(f"- {item}")
            lines.append("")

        if self.work_style:
            lines.append("## 工作方式")
            for item in self.work_style:
                lines.append(f"- {item}")
            lines.append("")

        if self.relationship_network:
            lines.append("## 关系网络")
            for item in self.relationship_network:
                lines.append(f"- {item}")
            lines.append("")

        if self.current_goals:
            lines.append("## 当前目标")
            for item in self.current_goals:
                lines.append(f"- {item}")
            lines.append("")

        if self.habits:
            lines.append("## 习惯")
            for item in self.habits:
                lines.append(f"- {item}")
            lines.append("")

        if self.taboos:
            lines.append("## 禁忌与注意事项")
            for item in self.taboos:
                lines.append(f"- {item}")
            lines.append("")

        return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Scene block builder
# ---------------------------------------------------------------------------


class SceneBlockBuilder:
    """Builds L2 scene blocks from memory facts and L3 persona from scenes.

    Uses rules-based aggregation (no LLM required). For LLM-enhanced scene
    generation, the existing Dream Cycle synthesize phase or train pipeline
    can be invoked separately.
    """

    def __init__(self, conn: Any):
        self._conn = conn

    # ---- Scene block building ----

    def build_scenes(self) -> list[SceneBlock]:
        """Build scene blocks from current memory facts.

        Groups facts by scene type (derived from category), then by person,
        and creates a scene block for each group with >= 2 facts.
        """
        facts = self._fetch_all_facts()
        if not facts:
            return []

        # Group by scene type
        by_scene_type: dict[str, list[dict]] = {}
        for f in facts:
            st = CATEGORY_SCENE_MAP.get(f["category_code"], SceneType.LIFESTYLE)
            by_scene_type.setdefault(st, []).append(f)

        scenes: list[SceneBlock] = []
        now = datetime.now(timezone.utc).isoformat()

        for scene_type, scene_facts in by_scene_type.items():
            # Group within scene type by person
            by_person: dict[str, list[dict]] = {}
            for f in scene_facts:
                person = f.get("person_name", "") or "_general"
                by_person.setdefault(person, []).append(f)

            for person, pfacts in by_person.items():
                if len(pfacts) < 2:
                    continue  # Need at least 2 facts to form a scene

                stream_ids = [f["stream_id"] for f in pfacts]
                contents = [f.get("content_zh", f.get("content_en", "")) for f in pfacts]
                persons = list(set(f.get("person_name", "") for f in pfacts if f.get("person_name")))
                categories = list(set(f["category_code"] for f in pfacts))

                scene_id = self._make_scene_id(scene_type, person, stream_ids)
                title = self._make_scene_title(scene_type, person, categories)
                summary = self._make_scene_summary(scene_type, person, pfacts)

                scenes.append(SceneBlock(
                    scene_id=scene_id,
                    scene_type=scene_type,
                    title=title,
                    summary=summary,
                    source_stream_ids=stream_ids,
                    fact_count=len(pfacts),
                    persons=persons,
                    key_facts=contents[:5],
                    heat=1,
                    created_at=now,
                    updated_at=now,
                ))

        return scenes

    # ---- Persona building ----

    def build_persona(self, scenes: list[SceneBlock] | None = None) -> PersonaProfile:
        """Build L3 persona profile from scene blocks.

        If scenes are not provided, builds them first.
        """
        if scenes is None:
            scenes = self.build_scenes()

        preferences: list[str] = []
        work_style: list[str] = []
        relationships: list[str] = []
        goals: list[str] = []
        habits: list[str] = []
        taboos: list[str] = []

        for scene in scenes:
            key_facts = scene.key_facts

            if scene.scene_type == SceneType.RELATIONSHIP:
                for f in key_facts:
                    relationships.append(f)
                if scene.persons:
                    relationships.append(f"与 {', '.join(scene.persons)} 有密切联系")

            elif scene.scene_type == SceneType.PROJECT:
                for f in key_facts:
                    work_style.append(f)
                if scene.persons:
                    work_style.append(f"与 {', '.join(scene.persons)} 协作")

            elif scene.scene_type == SceneType.LIFESTYLE:
                for f in key_facts:
                    # Categorize lifestyle facts
                    lower = f.lower()
                    if any(kw in lower for kw in ["喜欢", "偏好", "prefer", "like", "love"]):
                        preferences.append(f)
                    elif any(kw in lower for kw in ["习惯", "总是", "经常", "每天", "always", "usually", "every"]):
                        habits.append(f)
                    elif any(kw in lower for kw in ["过敏", "禁忌", "讨厌", "hate", "allerg", "avoid"]):
                        taboos.append(f)
                    elif any(kw in lower for kw in ["健康", "health", "医生", "doctor"]):
                        taboos.append(f)  # Health info is sensitive
                    else:
                        preferences.append(f)

            elif scene.scene_type == SceneType.GOAL:
                for f in key_facts:
                    goals.append(f)

        # Generate archetype
        archetype = self._generate_archetype(scenes, preferences, work_style)

        return PersonaProfile(
            preferences=preferences[:10],
            work_style=work_style[:10],
            relationship_network=relationships[:10],
            current_goals=goals[:8],
            habits=habits[:8],
            taboos=taboos[:5],
            archetype=archetype,
            scene_ids=[s.scene_id for s in scenes],
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    # ---- Helpers ----

    def _fetch_all_facts(self) -> list[dict[str, Any]]:
        """Fetch all current facts with person info."""
        cursor = self._conn.execute(
            """
            SELECT
                m.stream_id, m.version_id, m.title, m.summary, m.value_json,
                m.subject_person_id, m.related_person_id,
                c.code AS category_code, c.name AS category_name,
                sp.display_name AS person_name
            FROM current_memory_versions m
            JOIN memory_categories c ON c.id = m.category_id
            LEFT JOIN persons sp ON sp.id = m.subject_person_id
            WHERE m.category_id IS NOT NULL
            ORDER BY m.recorded_at DESC
            LIMIT 500
            """
        )
        columns = [desc[0] for desc in cursor.description]
        facts: list[dict[str, Any]] = []
        for row in cursor.fetchall():
            d = dict(zip(columns, row))
            # Extract content text
            value_json = d.get("value_json")
            if isinstance(value_json, str):
                try:
                    value_json = json.loads(value_json)
                except (json.JSONDecodeError, TypeError):
                    value_json = {}
            if isinstance(value_json, dict):
                content = value_json.get("content", {})
                if isinstance(content, dict):
                    d["content_zh"] = content.get("zh", "")
                    d["content_en"] = content.get("en", "")
                elif isinstance(content, str):
                    d["content_zh"] = content
            facts.append(d)
        return facts

    @staticmethod
    def _make_scene_id(scene_type: str, person: str, stream_ids: list[int]) -> str:
        """Generate a stable scene ID."""
        # Use a simple hash of type + person + first stream
        import hashlib
        raw = f"{scene_type}:{person}:{min(stream_ids)}"
        return hashlib.md5(raw.encode()).hexdigest()[:12]

    @staticmethod
    def _make_scene_title(scene_type: str, person: str, categories: list[str]) -> str:
        """Generate a human-readable scene title."""
        label = SCENE_TYPE_LABELS.get(scene_type, scene_type)
        if person and person != "_general":
            return f"{label} — {person}"
        if categories:
            cat_names = ", ".join(categories[:2])
            return f"{label} — {cat_names}"
        return label

    @staticmethod
    def _make_scene_summary(scene_type: str, person: str, facts: list[dict]) -> str:
        """Generate a concise scene summary."""
        count = len(facts)
        contents = [f.get("content_zh", f.get("content_en", "")) for f in facts[:3]]
        preview = "；".join(c[:40] for c in contents if c)
        if person and person != "_general":
            return f"关于 {person} 的 {count} 条记忆: {preview}"
        return f"{count} 条相关记忆: {preview}"

    @staticmethod
    def _generate_archetype(
        scenes: list[SceneBlock],
        preferences: list[str],
        work_style: list[str],
    ) -> str:
        """Generate a one-line user archetype from available data."""
        parts: list[str] = []

        # Work identity
        if work_style:
            parts.append("技术工作者")

        # Key preference signal
        pref_keywords: set[str] = set()
        for p in preferences:
            lower = p.lower()
            for kw in ["python", "coffee", "咖啡", "茶", "tea", "日料", "sushi"]:
                if kw in lower:
                    pref_keywords.add(kw)

        if pref_keywords:
            parts.append(f"偏好 {', '.join(sorted(pref_keywords)[:3])}")

        # Relationship signal
        rel_scenes = [s for s in scenes if s.scene_type == SceneType.RELATIONSHIP]
        if rel_scenes:
            persons: list[str] = []
            for s in rel_scenes:
                persons.extend(s.persons)
            if persons:
                parts.append(f"与 {', '.join(persons[:3])} 有关系")

        if not parts:
            return ""
        if len(parts) == 1 and parts[0] == "用户":
            return ""  # No real data, don't generate a meaningless archetype

        return "、".join(parts) + "。"
