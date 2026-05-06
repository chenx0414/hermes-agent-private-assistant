"""JSON file persistence for user profiles."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Optional

from .profile import UserProfile

logger = logging.getLogger(__name__)

CURRENT_VERSION = 1


class ProfileStore:
    """Thread-safe JSON file storage for UserProfile."""

    def __init__(self, storage_path: Path):
        self.storage_path = Path(storage_path)
        self._lock = threading.RLock()
        self._dirty = False

    def load(self) -> UserProfile:
        """Load profile from JSON file.

        Returns:
            UserProfile instance, or empty profile if file not found.
        """
        with self._lock:
            if not self.storage_path.exists():
                logger.debug("No profile file at %s, returning empty profile", self.storage_path)
                return UserProfile()

            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    data = json.load(f)

                version = data.get("_version", 0)
                if version > CURRENT_VERSION:
                    logger.warning("Profile version %d > current %d, may need migration", version, CURRENT_VERSION)

                profile = UserProfile.from_dict(data)
                logger.info("Loaded profile with %d facts", len(profile.facts))
                return profile

            except (json.JSONDecodeError, KeyError, ValueError) as e:
                logger.error("Failed to parse profile file: %s", e)
                return UserProfile()

    def save(self, profile: UserProfile) -> None:
        """Save profile to JSON file atomically.

        Uses write-to-temp + rename pattern for crash safety.
        """
        with self._lock:
            data = profile.to_dict()
            data["_version"] = CURRENT_VERSION

            temp_path = self.storage_path.with_suffix(".tmp")
            try:
                with open(temp_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                temp_path.replace(self.storage_path)
                self._dirty = False
                logger.debug("Profile saved to %s", self.storage_path)
            except OSError as e:
                logger.error("Failed to save profile: %s", e)
                if temp_path.exists():
                    temp_path.unlink()
                raise

    def is_dirty(self) -> bool:
        return self._dirty

    def mark_dirty(self) -> None:
        self._dirty = True
