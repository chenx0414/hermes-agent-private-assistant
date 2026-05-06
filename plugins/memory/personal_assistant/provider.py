"""PersonalAssistantProvider - MemoryProvider implementation with bilingual support."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from agent.memory_provider import MemoryProvider
from .i18n import (
    DEFAULT_LOCALE,
    build_system_prompt,
    get_tool_description,
    resolve,
    auto_detect_locale,
)
from .learning import extract_facts_from_text, is_duplicate_content, infer_category_from_keywords
from .profile import FactType, UserProfile
from .sqlite_store import SQLiteStore
from .category_mapper import fact_type_to_category_code, category_code_to_fact_type

logger = logging.getLogger(__name__)


class PersonalAssistantProvider(MemoryProvider):
    """Bilingual personal assistant memory provider.

    Features:
    - Stores facts about the user in Chinese and English
    - Auto-detects locale from environment
    - Provides proactive memory retrieval via prefetch
    - Offers tool-based CRUD operations
    """

    name = "personal_assistant"

    def __init__(self, storage_path: Optional[str] = None, _storage_path: Optional[str] = None):
        self._storage_path = storage_path or _storage_path
        self._store: Optional[SQLiteStore] = None
        self._profile: Optional[UserProfile] = None
        self._lock = threading.RLock()
        self._initialized = False
        self._locale = DEFAULT_LOCALE
        self._turn_count = 0

    @property
    def name(self) -> str:
        return "personal_assistant"

    def get_profile(self) -> Optional[UserProfile]:
        """Get the current profile (public interface for external access)."""
        return self._profile

    def is_available(self) -> bool:
        """Always available - no external dependencies."""
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        """Initialize the provider and load profile."""
        with self._lock:
            if self._initialized:
                return

            hermes_home = Path(kwargs.get("hermes_home", Path.home() / ".hermes"))
            storage_dir = hermes_home / "plugins" / "personal_assistant"

            if self._storage_path:
                storage_path = Path(self._storage_path)
            else:
                storage_path = storage_dir / "profile.db"

            storage_dir.mkdir(parents=True, exist_ok=True)
            self._store = SQLiteStore(storage_path)
            self._profile = self._store.load()
            self._profile.user_id = session_id

            # Locale: explicit kwarg > profile preference > auto-detect
            if "locale" in kwargs:
                self._locale = kwargs["locale"]
            else:
                self._locale = self._detect_locale()
            self._initialized = True
            logger.info(
                "PersonalAssistantProvider initialized at %s (locale: %s)",
                storage_path,
                self._locale,
            )

    def _detect_locale(self) -> str:
        """Detect locale from profile or environment."""
        if self._profile and self._profile.locale_preference != "auto":
            return self._profile.locale_preference
        return auto_detect_locale()

    def on_turn_start(self, turn_number: int, message: str, **kwargs) -> None:
        """Called at the start of each turn."""
        self._turn_count = turn_number
        if self._profile:
            self._profile.total_turns = turn_number

        # Apply trust decay every 10 turns
        if turn_number > 0 and turn_number % 10 == 0:
            self._apply_trust_decay()

    def system_prompt_block(self) -> str:
        """Return bilingual system prompt with memory context."""
        if not self._profile:
            return ""
        return build_system_prompt(
            locale=self._locale,
            fact_count=self._profile.get_active_count(),
        )

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        """Prefetch relevant memories and generate suggestions for the current turn."""
        if not self._profile:
            return ""

        results = self._profile.search(query, locale=self._locale, limit=5)
        suggestions = self._generate_suggestions(query)

        parts = []
        for fact, score in results:
            content = fact.get_content(self._locale)
            parts.append(f"- [{fact.category.label(self._locale)}] {content}")

        if suggestions:
            parts.append("")
            parts.append(f"[Suggestion] {suggestions}")

        return "\n".join(parts)

    def _generate_suggestions(self, query: str) -> str:
        """Generate proactive suggestions based on user profile and query context."""
        if not self._profile:
            return ""

        suggestions_en = []
        suggestions_zh = []

        # Check for habits that might be relevant
        habits = self._profile.get_facts_by_category(FactType.HABIT)
        for habit in habits[:2]:
            content_en = habit.content.get("en", "")
            content_zh = habit.content.get("zh", "")
            suggestions_en.append(f"You mentioned: {content_en}")
            suggestions_zh.append(f"您提到过：{content_zh}")

        # Check for recent projects
        projects = self._profile.get_facts_by_category(FactType.PROJECT)
        if projects and any(kw in query.lower() for kw in ["what", "should", "today", "work", "help", "怎么", "什么", "工作"]):
            project = projects[0]
            suggestions_en.append(f"Active project: {project.content.get('en', '')}")
            suggestions_zh.append(f"进行中的项目：{project.content.get('zh', '')}")

        # Check for preferences relevant to query
        preferences = self._profile.get_facts_by_category(FactType.PREFERENCE)
        for pref in preferences[:2]:
            content_en = pref.content.get("en", "").lower()
            if any(kw in query.lower() for kw in ["like", "prefer", "want", "喜欢", "想要"]):
                suggestions_en.append(f"You prefer: {pref.content.get('en', '')}")

        if self._locale == "zh" and suggestions_zh:
            return suggestions_zh[0]
        return suggestions_en[0] if suggestions_en else ""

    def get_proactive_suggestions(
        self,
        time_of_day: str = "",
        day_of_week: str = "",
    ) -> str:
        """Generate proactive suggestions based on user profile and time patterns."""
        if not self._profile:
            return ""

        active_facts = [f for f in self._profile.facts if f.is_active]
        if not active_facts:
            return ""

        sorted_facts = sorted(active_facts, key=lambda f: (f.trust_score, f.updated_at), reverse=True)
        suggestions_en = []
        suggestions_zh = []

        self._collect_habit_suggestions(sorted_facts, time_of_day, day_of_week, suggestions_en, suggestions_zh)
        self._collect_project_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_preference_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_skill_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_goal_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_contact_suggestions(sorted_facts, suggestions_en, suggestions_zh)
        self._collect_relationship_suggestions(sorted_facts, suggestions_en, suggestions_zh)

        if not suggestions_en:
            habits = [f for f in sorted_facts if f.category == FactType.HABIT]
            if habits:
                suggestions_en.append(f"Your habit: {habits[0].content.get('en', '')}")
                suggestions_zh.append(f"您的习惯：{habits[0].content.get('zh', habits[0].content.get('en', ''))}")

        if self._locale == "zh" and suggestions_zh:
            return suggestions_zh[0]
        return suggestions_en[0] if suggestions_en else ""

    def _collect_habit_suggestions(
        self, sorted_facts: list, time_of_day: str, day_of_week: str,
        suggestions_en: list, suggestions_zh: list
    ) -> None:
        """Collect habit-based suggestions based on time of day."""
        habits = [f for f in sorted_facts if f.category == FactType.HABIT]
        for habit in habits:
            content_en = habit.content.get("en", "").lower()
            content_zh = habit.content.get("zh", "")
            self._add_time_based_habit_suggestions(habit, content_en, content_zh, time_of_day, day_of_week, suggestions_en, suggestions_zh)

    def _add_time_based_habit_suggestions(
        self, habit, content_en: str, content_zh: str, time_of_day: str, day_of_week: str,
        suggestions_en: list, suggestions_zh: list
    ) -> None:
        """Add time-based habit suggestions if they match."""
        if time_of_day == "morning" and any(word in content_en for word in ["morning", "early", "coffee"]):
            suggestions_en.append(f"Good morning! {content_en.title()}")
            suggestions_zh.append(f"早上好！{content_zh}")
        elif time_of_day == "evening" and any(word in content_en for word in ["evening", "night", "bed"]):
            suggestions_en.append(f"Evening routine: {content_en.title()}")
            suggestions_zh.append(f"晚间习惯：{content_zh}")
        if day_of_week and any(day in content_en for day in [day_of_week.lower(), "friday", "monday", "weekend"]):
            suggestions_en.append(f"Reminder: {content_en}")
            suggestions_zh.append(f"提醒：{content_zh}")

    def _collect_project_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect project-based suggestions."""
        projects = [f for f in sorted_facts if f.category == FactType.PROJECT]
        if projects:
            project = projects[0]
            content_en = project.content.get("en", "")
            suggestions_en.append(f"Active project to check: {content_en}")
            suggestions_zh.append(f"进行中的项目：{project.content.get('zh', content_en)}")

    def _collect_preference_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect preference-based suggestions."""
        preferences = [f for f in sorted_facts if f.category == FactType.PREFERENCE]
        if preferences:
            pref = preferences[0]
            suggestions_en.append(f"Based on your preference: {pref.content.get('en', '')}")
            suggestions_zh.append(f"根据您的偏好：{pref.content.get('zh', pref.content.get('en', ''))}")

    def _collect_skill_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect skill-based suggestions."""
        skills = [f for f in sorted_facts if f.category == FactType.SKILL]
        if skills:
            skill = skills[0]
            suggestions_en.append(f"Leverage your skill: {skill.content.get('en', '')}")
            suggestions_zh.append(f"利用您的技能：{skill.content.get('zh', skill.content.get('en', ''))}")

    def _collect_goal_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect goal-based suggestions."""
        goals = [f for f in sorted_facts if f.category == FactType.GOAL]
        if goals:
            goal = goals[0]
            suggestions_en.append(f"Progress on your goal: {goal.content.get('en', '')}")
            suggestions_zh.append(f"推进您的目标：{goal.content.get('zh', goal.content.get('en', ''))}")

    def _collect_contact_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect contact-based suggestions."""
        contacts = [f for f in sorted_facts if f.category == FactType.CONTACT]
        if contacts:
            contact = contacts[0]
            suggestions_en.append(f"Need to reach out? Use: {contact.content.get('en', '')}")
            suggestions_zh.append(f"需要联系？使用：{contact.content.get('zh', contact.content.get('en', ''))}")

    def _collect_relationship_suggestions(self, sorted_facts: list, suggestions_en: list, suggestions_zh: list) -> None:
        """Collect relationship-based suggestions."""
        relationships = [f for f in sorted_facts if f.category == FactType.RELATIONSHIP]
        if relationships:
            rel = relationships[0]
            suggestions_en.append(f"Check in with: {rel.content.get('en', '')}")
            suggestions_zh.append(f"联系一下：{rel.content.get('zh', rel.content.get('en', ''))}")

    def sync_turn(self, user_content: str, assistant_content: str, *, session_id: str = "") -> None:
        """Extract facts from conversation turn and store them."""
        if not self._profile or not user_content:
            return

        # Extract facts from user message
        facts = extract_facts_from_text(user_content, self._turn_count, self._locale)
        for fact_data in facts:
            content_en = fact_data["content"].get("en", "")
            if is_duplicate_content(content_en, self._profile.facts):
                continue

            self._profile, _ = self._profile.add_fact(
                content=fact_data["content"],
                category=fact_data["category"],
                tags=fact_data["tags"],
                trust_score=fact_data["trust_score"],
                source_turn=fact_data["source_turn"],
            )

        if facts:
            self._store.save(self._profile)
            logger.debug("Extracted %d facts from turn %d", len(facts), self._turn_count)

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        """Return tool schemas in bilingual format."""
        return [
            {
                "name": self.name,
                "description": get_tool_description("description", self._locale),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["add", "search", "list", "update", "remove", "suggest", "stats"],
                            "description": get_tool_description(f"action_{{action}}", self._locale)
                            if False
                            else "Action to perform",
                        },
                        "content_en": {
                            "type": "string",
                            "description": get_tool_description("param_content_en", self._locale),
                        },
                        "content_zh": {
                            "type": "string",
                            "description": get_tool_description("param_content_zh", self._locale),
                        },
                        "category": {
                            "type": "string",
                            "enum": [c.value for c in FactType],
                            "description": get_tool_description("param_category", self._locale),
                        },
                        "tags": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": get_tool_description("param_tags", self._locale),
                        },
                        "fact_id": {
                            "type": "string",
                            "description": get_tool_description("param_fact_id", self._locale),
                        },
                        "query": {
                            "type": "string",
                            "description": get_tool_description("param_query", self._locale),
                        },
                        "locale": {
                            "type": "string",
                            "enum": ["en", "zh"],
                            "description": get_tool_description("param_locale", self._locale),
                        },
                        "time_of_day": {
                            "type": "string",
                            "description": "Time of day for context-aware suggestions (morning/afternoon/evening)",
                        },
                        "day_of_week": {
                            "type": "string",
                            "description": "Day of week for context-aware suggestions (monday-sunday)",
                        },
                    },
                    "required": ["action"],
                },
            }
        ]

    def handle_tool_call(self, tool_name: str, args: dict[str, Any], **kwargs) -> str:
        """Handle tool calls for profile operations."""
        if not self._profile:
            return json.dumps({"error": "Provider not initialized"})

        action = args.get("action")
        locale = args.get("locale", self._locale)

        if action == "add":
            return self._action_add(args, locale)
        elif action == "search":
            return self._action_search(args, locale)
        elif action == "list":
            return self._action_list(args, locale)
        elif action == "update":
            return self._action_update(args)
        elif action == "remove":
            return self._action_remove(args)
        elif action == "suggest":
            return self._action_suggest(args, locale)
        elif action == "stats":
            return self._action_stats(args, locale)
        elif action == "evolve":
            return self._action_evolve()
        else:
            return json.dumps({"error": f"Unknown action: {action}"})

    def _action_add(self, args: dict[str, Any], locale: str) -> str:
        from .learning import is_duplicate_content

        content = {}
        if args.get("content_en"):
            content["en"] = args["content_en"]
        if args.get("content_zh"):
            content["zh"] = args["content_zh"]

        if not content:
            return json.dumps({"error": "content_en or content_zh required"})

        # Infer category from keywords if not explicitly provided
        category_str = args.get("category")
        if category_str:
            # Try as FactType value first (backward compat), then as category code
            try:
                category = FactType(category_str)
            except ValueError:
                # Treat as new category code, map to FactType
                category = category_code_to_fact_type(category_str)
        else:
            content_text = content.get(locale, content.get("en", ""))
            inferred = infer_category_from_keywords(content_text.lower())
            category = inferred or FactType.GENERAL

        # Check for duplicate before adding
        content_en = content.get("en", "")
        if is_duplicate_content(content_en, self._profile.facts):
            return json.dumps({"success": False, "error": "Duplicate content", "duplicate": True})

        tags = args.get("tags", [])

        self._profile, fact_id = self._profile.add_fact(
            content=content,
            category=category,
            tags=tags,
        )
        self._store.save(self._profile)

        return json.dumps({"success": True, "fact_id": fact_id})

    def _action_search(self, args: dict[str, Any], locale: str) -> str:
        query = args.get("query", "")
        results = self._profile.search(query, locale=locale, limit=10)

        facts = []
        for fact, score in results:
            facts.append(
                {
                    "id": fact.id,
                    "category": fact.category.value,
                    "content": fact.get_content(locale),
                    "tags": fact.tags,
                    "score": score,
                }
            )

        return json.dumps({"facts": facts, "count": len(facts)})

    def _action_list(self, args: dict[str, Any], locale: str) -> str:
        category_str = args.get("category")
        if category_str:
            try:
                category = FactType(category_str)
            except ValueError:
                category = category_code_to_fact_type(category_str)
            facts = self._profile.get_facts_by_category(category)
        else:
            facts = [f for f in self._profile.facts if f.is_active]

        return json.dumps(
            {
                "facts": [
                    {
                        "id": f.id,
                        "category": f.category.value,
                        "content": f.get_content(locale),
                        "tags": f.tags,
                    }
                    for f in facts
                ],
                "count": len(facts),
            }
        )

    def _action_update(self, args: dict[str, Any]) -> str:
        fact_id = args.get("fact_id")
        if not fact_id:
            return json.dumps({"error": "fact_id required"})

        updates = {}
        if "content_en" in args:
            updates.setdefault("content", {})["en"] = args["content_en"]
        if "content_zh" in args:
            updates.setdefault("content", {})["zh"] = args["content_zh"]
        if "category" in args:
            updates["category"] = args["category"]
        if "tags" in args:
            updates["tags"] = args["tags"]

        self._profile, success = self._profile.update_fact(fact_id, updates)
        if success:
            self._store.save(self._profile)

        return json.dumps({"success": success})

    def _action_remove(self, args: dict[str, Any]) -> str:
        fact_id = args.get("fact_id")
        if not fact_id:
            return json.dumps({"error": "fact_id required"})

        self._profile, success = self._profile.remove_fact(fact_id)
        if success:
            self._store.save(self._profile)

        return json.dumps({"success": success})

    def _action_suggest(self, args: dict[str, Any], locale: str) -> str:
        """Get proactive suggestions via tool call."""
        time_of_day = args.get("time_of_day", "")
        day_of_week = args.get("day_of_week", "")

        suggestion = self.get_proactive_suggestions(
            time_of_day=time_of_day,
            day_of_week=day_of_week,
        )

        return json.dumps({
            "suggestion": suggestion,
            "locale": locale,
        })

    def _action_stats(self, args: dict[str, Any], locale: str) -> str:
        """Get memory statistics via tool call."""
        stats = self.get_memory_stats()
        return json.dumps(stats)

    def _action_evolve(self) -> str:
        """Apply memory evolution - trust decay and archival (immutable)."""
        if not self._profile:
            return json.dumps({"error": "Profile not initialized"})

        new_facts, evolved_count, archived_count, decayed_count = self._evolve_facts(self._profile.facts)

        self._profile = UserProfile(
            user_id=self._profile.user_id,
            facts=new_facts,
            locale_preference=self._profile.locale_preference,
            metadata=dict(self._profile.metadata),
            total_turns=self._profile.total_turns,
            last_updated=datetime.now(),
            _version=self._profile._version + 1,
        )

        if evolved_count > 0 or archived_count > 0:
            self._store.save(self._profile)

        return json.dumps({
            "success": True,
            "evolved_count": evolved_count,
            "archived_count": archived_count,
            "decayed_count": decayed_count,
        })

    def _evolve_facts(self, facts: list) -> tuple:
        """Evolve facts with trust decay and archival. Returns (new_facts, evolved, archived, decayed)."""
        decay_rates = {
            FactType.HEALTH: 0.15,
            FactType.GENERAL: 0.1,
            FactType.HABIT: 0.05,
            FactType.PREFERENCE: 0.05,
            FactType.PROJECT: 0.08,
            FactType.GOAL: 0.06,
            FactType.SKILL: 0.03,
            FactType.CONTACT: 0.02,
            FactType.RELATIONSHIP: 0.04,
            FactType.CUSTOM: 0.1,
        }

        new_facts = []
        evolved_count = 0
        archived_count = 0
        decayed_count = 0

        for fact in facts:
            if not fact.is_active:
                new_facts.append(fact)
                continue

            days_since_update = (datetime.now() - fact.updated_at).days
            result = self._evolve_single_fact(fact, days_since_update, decay_rates)
            new_facts.append(result.fact)
            evolved_count += result.evolved
            archived_count += result.archived
            decayed_count += result.decayed

        return new_facts, evolved_count, archived_count, decayed_count

    def _evolve_single_fact(self, fact, days_since_update: int, decay_rates: dict):
        """Evolve a single fact. Returns named tuple with results."""
        from dataclasses import dataclass

        @dataclass
        class EvolveResult:
            fact: Any
            evolved: int
            archived: int
            decayed: int

        if days_since_update > 60:
            logger.debug("Archived fact %s (%s) - %d days old",
                        fact.id, fact.category.value, days_since_update)
            return EvolveResult(fact.archived(), 1, 1, 0)

        rate = decay_rates.get(fact.category, 0.1)
        if days_since_update > 7:
            decay_amount = rate * (days_since_update / 30)
            decayed_fact = fact.with_trust_decay(decay_amount)
            if decayed_fact.trust_score < 0.2:
                return EvolveResult(decayed_fact.archived(), 1, 1, 1)
            return EvolveResult(decayed_fact, 1, 0, 1)

        return EvolveResult(fact, 0, 0, 0)

    def shutdown(self) -> None:
        """Save profile on shutdown."""
        if self._store and self._store.is_dirty():
            self._store.save(self._profile)
        logger.info("PersonalAssistantProvider shutdown")

    # --- Memory Evolution ---

    def _apply_trust_decay(self) -> None:
        """Apply trust decay to facts based on category and time since update (immutable)."""
        if not self._profile:
            return

        decay_rates = {
            FactType.HEALTH: 0.15,
            FactType.GENERAL: 0.1,
            FactType.HABIT: 0.05,
            FactType.PREFERENCE: 0.05,
            FactType.PROJECT: 0.08,
            FactType.GOAL: 0.06,
            FactType.SKILL: 0.03,
            FactType.CONTACT: 0.02,
            FactType.RELATIONSHIP: 0.04,
            FactType.CUSTOM: 0.1,
        }

        new_facts = []
        for fact in self._profile.facts:
            if not fact.is_active:
                new_facts.append(fact)
                continue

            rate = decay_rates.get(fact.category, 0.1)
            decayed_fact = fact.with_trust_decay(rate)

            if decayed_fact.trust_score < 0.2:
                new_facts.append(decayed_fact.archived())
                logger.debug("Archived fact %s due to low trust", fact.id)
            else:
                new_facts.append(decayed_fact)

        self._profile = UserProfile(
            user_id=self._profile.user_id,
            facts=new_facts,
            locale_preference=self._profile.locale_preference,
            metadata=dict(self._profile.metadata),
            total_turns=self._profile.total_turns,
            last_updated=datetime.now(),
            _version=self._profile._version + 1,
        )
        self._store.save(self._profile)

    def _cleanup_duplicates(self) -> None:
        """Remove duplicate or very similar facts."""
        if not self._profile:
            return

        active_facts = [f for f in self._profile.facts if f.is_active]
        to_remove = []

        for i, fact in enumerate(active_facts):
            for other in active_facts[i + 1:]:
                if is_duplicate_content(
                    fact.content.get("en", ""),
                    [other]
                ) or is_duplicate_content(
                    other.content.get("en", ""),
                    [fact]
                ):
                    # Keep the one with higher trust score
                    if fact.trust_score < other.trust_score:
                        to_remove.append(fact.id)
                    else:
                        to_remove.append(other.id)

        for fact_id in to_remove:
            self._profile.remove_fact(fact_id)

        if to_remove:
            self._store.save(self._profile)
            logger.debug("Cleaned up %d duplicate facts", len(to_remove))

    def get_memory_stats(self) -> dict[str, Any]:
        """Return memory/profile statistics."""
        if not self._profile:
            return {"total": 0, "by_category": {}}

        active = [f for f in self._profile.facts if f.is_active]
        by_category: dict[str, int] = {}
        for fact in active:
            cat = fact.category.value
            by_category[cat] = by_category.get(cat, 0) + 1

        return {
            "total": len(active),
            "total_turns": self._profile.total_turns,
            "by_category": by_category,
            "avg_trust": sum(f.trust_score for f in active) / len(active) if active else 0,
        }
