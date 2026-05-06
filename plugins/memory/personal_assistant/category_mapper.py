"""Category mapping between old FactType and new memory_categories.

This module provides backward compatibility by mapping the old FactType enum
values to the new memory_categories.code values.
"""

from plugins.memory.personal_assistant.profile import FactType


# Mapping from old FactType to new memory_categories.code
FACT_TYPE_TO_CATEGORY_CODE: dict[str, str] = {
    "general": "personal_basic",
    "preference": "interest",
    "project": "project",
    "skill": "career",
    "contact": "personal_basic",
    "habit": "habit",
    "goal": "goal",
    "relationship": "relationship",
    "health": "health",
    "custom": "personal_basic",
}


def fact_type_to_category_code(fact_type: FactType) -> str:
    """Convert a FactType enum value to a memory_categories.code string."""
    return FACT_TYPE_TO_CATEGORY_CODE.get(fact_type.value, "personal_basic")


def category_code_to_fact_type(code: str) -> FactType:
    """Convert a memory_categories.code string to a FactType enum (for backward compatibility)."""
    # Reverse mapping for displaying old category names
    REVERSE_MAPPING: dict[str, FactType] = {
        "personal_basic": FactType.GENERAL,
        "interest": FactType.PREFERENCE,
        "project": FactType.PROJECT,
        "career": FactType.SKILL,
        "habit": FactType.HABIT,
        "goal": FactType.GOAL,
        "relationship": FactType.RELATIONSHIP,
        "health": FactType.HEALTH,
    }
    return REVERSE_MAPPING.get(code, FactType.GENERAL)
