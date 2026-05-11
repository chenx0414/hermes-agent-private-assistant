"""Category mapping between old FactType and new memory_categories.

This module provides backward compatibility by mapping the old FactType enum
values to the new memory_categories.code values, and supports extended
category codes per 通用记忆系统定位升级_spec.md section 7.3.
"""

from plugins.memory.personal_assistant.profile import FactType


# Extended category codes from general taxonomy
from .general_taxonomy import GENERAL_CATEGORY_CODES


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


# All valid category codes (old + new extended)
ALL_CATEGORY_CODES = set(FACT_TYPE_TO_CATEGORY_CODE.values()) | GENERAL_CATEGORY_CODES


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


def normalize_category(category_str: str) -> str:
    """Normalize a category string to a category code.

    Handles both old FactType values (e.g., 'preference') and new category codes
    (e.g., 'interest', 'project_convention'). Returns the category code string.

    Per spec section 7.3, new category codes pass through directly.

    Args:
        category_str: Category string to normalize

    Returns:
        Normalized category code string
    """
    if not category_str:
        return "personal_basic"

    # First check if it's already a valid category code (old or new extended)
    if category_str in ALL_CATEGORY_CODES:
        return category_str

    # Try as FactType value
    try:
        fact_type = FactType(category_str)
        return fact_type_to_category_code(fact_type)
    except ValueError:
        # Unknown category, return as-is (but validate it's safe)
        # New extended codes should already be caught above
        return category_str
