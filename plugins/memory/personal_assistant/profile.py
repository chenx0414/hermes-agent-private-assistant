"""User profile data structures with bilingual support."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class FactType(Enum):
    """Fact category with bilingual labels."""

    GENERAL = "general"
    PREFERENCE = "preference"
    PROJECT = "project"
    SKILL = "skill"
    CONTACT = "contact"
    HABIT = "habit"
    GOAL = "goal"
    RELATIONSHIP = "relationship"
    HEALTH = "health"
    CUSTOM = "custom"

    @property
    def label_en(self) -> str:
        return _FACT_TYPE_LABELS_EN.get(self.value, self.value)

    @property
    def label_zh(self) -> str:
        return _FACT_TYPE_LABELS_ZH.get(self.value, self.value)

    def label(self, locale: str) -> str:
        return self.label_zh if locale == "zh" else self.label_en


_FACT_TYPE_LABELS_EN = {
    "general": "General",
    "preference": "Preference",
    "project": "Project",
    "skill": "Skill",
    "contact": "Contact",
    "habit": "Habit",
    "goal": "Goal",
    "relationship": "Relationship",
    "health": "Health",
    "custom": "Custom",
}

_FACT_TYPE_LABELS_ZH = {
    "general": "基本信息",
    "preference": "偏好",
    "project": "项目",
    "skill": "技能",
    "contact": "联系人",
    "habit": "习惯",
    "goal": "目标",
    "relationship": "关系",
    "health": "健康",
    "custom": "自定义",
}


@dataclass
class Fact:
    """A single fact about the user with bilingual content."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    category: FactType = FactType.GENERAL
    content: dict[str, str] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    trust_score: float = 1.0
    source_turn: int = 0
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)
    is_active: bool = True

    def get_content(self, locale: str) -> str:
        """Get content in the specified locale, fallback to first available."""
        if locale in self.content:
            return self.content[locale]
        for lang in ("en", "zh"):
            if lang in self.content:
                return self.content[lang]
        return next(iter(self.content.values()), "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category.value,
            "content": self.content,
            "tags": self.tags,
            "trust_score": self.trust_score,
            "source_turn": self.source_turn,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "metadata": self.metadata,
            "is_active": self.is_active,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Fact:
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            category=FactType(data.get("category", "general")),
            content=data.get("content", {}),
            tags=data.get("tags", []),
            trust_score=data.get("trust_score", 1.0),
            source_turn=data.get("source_turn", 0),
            created_at=datetime.fromisoformat(data["created_at"])
            if "created_at" in data
            else datetime.now(),
            updated_at=datetime.fromisoformat(data["updated_at"])
            if "updated_at" in data
            else datetime.now(),
            metadata=data.get("metadata", {}),
            is_active=data.get("is_active", True),
        )

    def with_updates(self, updates: dict[str, Any]) -> Fact:
        """Create a new Fact with updates applied (immutable pattern)."""
        new_content = dict(self.content)
        if "content" in updates:
            new_content.update(updates["content"])
        new_tags = list(self.tags) if "tags" not in updates else list(updates["tags"])
        return Fact(
            id=self.id,
            category=FactType(updates["category"]) if "category" in updates else self.category,
            content=new_content,
            tags=new_tags,
            trust_score=updates.get("trust_score", self.trust_score),
            source_turn=self.source_turn,
            created_at=self.created_at,
            updated_at=datetime.now(),
            metadata=dict(self.metadata),
            is_active=self.is_active,
        )

    def with_trust_decay(self, decay_amount: float) -> Fact:
        """Create a new Fact with trust score decayed (immutable pattern)."""
        return Fact(
            id=self.id,
            category=self.category,
            content=dict(self.content),
            tags=list(self.tags),
            trust_score=max(0.1, self.trust_score - decay_amount),
            source_turn=self.source_turn,
            created_at=self.created_at,
            updated_at=datetime.now(),
            metadata=dict(self.metadata),
            is_active=self.is_active,
        )

    def archived(self) -> Fact:
        """Create a new archived Fact (immutable pattern)."""
        return Fact(
            id=self.id,
            category=self.category,
            content=dict(self.content),
            tags=list(self.tags),
            trust_score=self.trust_score,
            source_turn=self.source_turn,
            created_at=self.created_at,
            updated_at=datetime.now(),
            metadata=dict(self.metadata),
            is_active=False,
        )


@dataclass
class UserProfile:
    """Root container for all user facts."""

    user_id: str = "default"
    facts: list[Fact] = field(default_factory=list)
    locale_preference: str = "en"
    metadata: dict[str, Any] = field(default_factory=dict)
    total_turns: int = 0
    last_updated: datetime = field(default_factory=datetime.now)
    _version: int = 1

    def add_fact(
        self,
        content: dict[str, str],
        category: FactType = FactType.GENERAL,
        tags: Optional[list[str]] = None,
        trust_score: float = 0.8,
        source_turn: int = 0,
    ) -> tuple[UserProfile, str]:
        """Add a fact and return a NEW UserProfile with the fact added (immutable)."""
        fact = Fact(
            category=category,
            content=content,
            tags=tags or [],
            trust_score=trust_score,
            source_turn=source_turn,
        )
        new_profile = UserProfile(
            user_id=self.user_id,
            facts=[*self.facts, fact],
            locale_preference=self.locale_preference,
            metadata=dict(self.metadata),
            total_turns=self.total_turns,
            last_updated=datetime.now(),
            _version=self._version + 1,
        )
        return new_profile, fact.id

    def update_fact(
        self, fact_id: str, updates: dict[str, Any]
    ) -> tuple[UserProfile, bool]:
        """Update a fact and return a NEW UserProfile (immutable)."""
        new_facts = []
        found = False
        for fact in self.facts:
            if fact.id == fact_id:
                new_facts.append(fact.with_updates(updates))
                found = True
            else:
                new_facts.append(fact)
        if not found:
            return UserProfile(
                user_id=self.user_id,
                facts=list(self.facts),
                locale_preference=self.locale_preference,
                metadata=dict(self.metadata),
                total_turns=self.total_turns,
                last_updated=self.last_updated,
                _version=self._version,
            ), False
        return UserProfile(
            user_id=self.user_id,
            facts=new_facts,
            locale_preference=self.locale_preference,
            metadata=dict(self.metadata),
            total_turns=self.total_turns,
            last_updated=datetime.now(),
            _version=self._version + 1,
        ), True

    def remove_fact(self, fact_id: str) -> tuple[UserProfile, bool]:
        """Remove a fact and return a NEW UserProfile (immutable)."""
        new_facts = []
        found = False
        for fact in self.facts:
            if fact.id == fact_id:
                new_facts.append(fact.archived())
                found = True
            else:
                new_facts.append(fact)
        if not found:
            return UserProfile(
                user_id=self.user_id,
                facts=list(self.facts),
                locale_preference=self.locale_preference,
                metadata=dict(self.metadata),
                total_turns=self.total_turns,
                last_updated=self.last_updated,
                _version=self._version,
            ), False
        return UserProfile(
            user_id=self.user_id,
            facts=new_facts,
            locale_preference=self.locale_preference,
            metadata=dict(self.metadata),
            total_turns=self.total_turns,
            last_updated=datetime.now(),
            _version=self._version + 1,
        ), True

    def get_facts_by_category(
        self, category: FactType, include_inactive: bool = False
    ) -> list[Fact]:
        return [
            f
            for f in self.facts
            if f.category == category and (include_inactive or f.is_active)
        ]

    def search(
        self, query: str, locale: str = "en", limit: int = 10
    ) -> list[tuple[Fact, float]]:
        """Simple text search across facts."""
        query_lower = query.lower()
        results = []
        for fact in self.facts:
            if not fact.is_active:
                continue
            content = fact.get_content(locale).lower()
            if query_lower in content:
                score = 1.0 if query_lower in content else 0.0
                results.append((fact, score))
        return sorted(results, key=lambda x: x[1], reverse=True)[:limit]

    def get_active_count(self) -> int:
        return sum(1 for f in self.facts if f.is_active)

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "facts": [f.to_dict() for f in self.facts],
            "locale_preference": self.locale_preference,
            "metadata": self.metadata,
            "total_turns": self.total_turns,
            "last_updated": self.last_updated.isoformat(),
            "_version": self._version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserProfile:
        facts = [Fact.from_dict(f) for f in data.get("facts", [])]
        return cls(
            user_id=data.get("user_id", "default"),
            facts=facts,
            locale_preference=data.get("locale_preference", "en"),
            metadata=data.get("metadata", {}),
            total_turns=data.get("total_turns", 0),
            last_updated=datetime.fromisoformat(data["last_updated"])
            if "last_updated" in data
            else datetime.now(),
            _version=data.get("_version", 1),
        )
