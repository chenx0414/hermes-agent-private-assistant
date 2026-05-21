"""Phase 6.2-6.3: External Data Source Connectors + MCP Ecosystem.

Phase 6.2: Connectors for GitHub, Notion, and Calendar platforms.
Phase 6.3: MCP SDK migration support and resource access protocol.

All connectors follow a common interface: authenticate, fetch, convert to memories.
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================================
# 6.2 External Data Source Connectors
# ============================================================================


class DataSourceConnector(ABC):
    """Abstract base for external data source connectors.

    Each connector authenticates with an external service, fetches data,
    and converts it into memory-compatible dicts for storage.
    """

    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """Check if this connector has valid credentials."""

    @abstractmethod
    def fetch(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Fetch data from the source.

        Returns list of dicts with keys: title, summary, category, recorded_at.
        """

    def convert_to_memories(self, items: list[dict]) -> list[dict]:
        """Convert fetched items to memory-compatible format."""
        memories = []
        for item in items:
            memories.append({
                "title": item.get("title", ""),
                "summary": item.get("summary", ""),
                "category_code": item.get("category", "general"),
                "recorded_at": item.get("recorded_at", datetime.now().isoformat()),
                "source": self.name,
                "source_url": item.get("url", ""),
            })
        return memories


class GitHubConnector(DataSourceConnector):
    """Connector for GitHub activity (commits, issues, PRs, stars).

    Configuration:
        GITHUB_TOKEN: Personal access token
        GITHUB_USERNAME: GitHub username to fetch data for
    """

    name = "github"

    def __init__(self, token: str | None = None, username: str | None = None):
        import os
        self._token = token or os.environ.get("GITHUB_TOKEN", "")
        self._username = username or os.environ.get("GITHUB_USERNAME", "")

    def is_configured(self) -> bool:
        return bool(self._token and self._username)

    def fetch(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Fetch recent GitHub activity.

        When GitHub API is available, fetches events, repos, and contributions.
        Otherwise returns empty list with a configuration hint.
        """
        if not self.is_configured():
            logger.info("GitHub connector not configured. Set GITHUB_TOKEN and GITHUB_USERNAME.")
            return []

        since = kwargs.get("since", "")
        limit = kwargs.get("limit", 20)

        items: list[dict] = []

        # Try real API call
        try:
            import urllib.request
            import urllib.error

            url = f"https://api.github.com/users/{self._username}/events/public?per_page={min(limit, 30)}"
            req = urllib.request.Request(url)
            req.add_header("Authorization", f"Bearer {self._token}")
            req.add_header("Accept", "application/vnd.github+json")
            req.add_header("User-Agent", "Hermes-Memory-System")

            with urllib.request.urlopen(req, timeout=10) as resp:
                events = json.loads(resp.read().decode())

            for event in events[:limit]:
                etype = event.get("type", "UnknownEvent")
                repo = event.get("repo", {}).get("name", "")
                created = event.get("created_at", "")
                items.append({
                    "title": f"GitHub: {etype} on {repo}",
                    "summary": f"GitHub activity: {etype} on {repo}",
                    "category": "project",
                    "recorded_at": created,
                    "url": f"https://github.com/{repo}",
                })
        except Exception as e:
            logger.debug("GitHub API fetch failed: %s", e)

        return items


class CalendarConnector(DataSourceConnector):
    """Connector for calendar data (macOS Calendar via icalbuddy or CalDAV).

    On macOS, uses icalbuddy CLI if available.
    Otherwise, provides a CalDAV-compatible interface.
    """

    name = "calendar"

    def __init__(self, caldav_url: str | None = None):
        self._caldav_url = caldav_url or ""

    def is_configured(self) -> bool:
        """Calendar is always attemptable via system tools."""
        return True

    def fetch(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Fetch upcoming and recent calendar events.

        Tries icalbuddy on macOS first, falls back to empty with instructions.
        """
        limit = kwargs.get("limit", 10)
        items: list[dict] = []

        # Try macOS icalbuddy
        try:
            import subprocess
            result = subprocess.run(
                ["icalbuddy", "-n", str(limit), "events", "today+14"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                events = result.stdout.strip().split("\n\n")
                for event in events[:limit]:
                    lines = event.strip().split("\n")
                    title = lines[0] if lines else "Calendar Event"
                    when = ""
                    for line in lines:
                        if ":" in line and not line.startswith(" "):
                            when = line.strip()
                            break
                    items.append({
                        "title": f"Calendar: {title[:100]}",
                        "summary": f"Calendar event: {title[:100]}. {when}",
                        "category": "temporary_state",
                        "recorded_at": datetime.now().isoformat(),
                    })
        except (FileNotFoundError, subprocess.TimeoutExpired):
            # icalbuddy not available - return empty with instructions
            logger.debug("icalbuddy not found. Install with: brew install ical-buddy")

        return items


class NotionConnector(DataSourceConnector):
    """Connector for Notion pages and databases.

    Configuration:
        NOTION_API_KEY: Notion integration token
        NOTION_DATABASE_ID: Database ID to sync
    """

    name = "notion"

    def __init__(self, api_key: str | None = None, database_id: str | None = None):
        import os
        self._api_key = api_key or os.environ.get("NOTION_API_KEY", "")
        self._database_id = database_id or os.environ.get("NOTION_DATABASE_ID", "")

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def fetch(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Fetch recent pages from Notion database."""
        if not self.is_configured():
            logger.info("Notion connector not configured. Set NOTION_API_KEY.")
            return []

        limit = kwargs.get("limit", 20)
        items: list[dict] = []

        try:
            import urllib.request

            url = f"https://api.notion.com/v1/databases/{self._database_id}/query"
            body = json.dumps({"page_size": min(limit, 20)}).encode()
            req = urllib.request.Request(url, data=body)
            req.add_header("Authorization", f"Bearer {self._api_key}")
            req.add_header("Content-Type", "application/json")
            req.add_header("Notion-Version", "2022-06-28")

            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())

            for page in data.get("results", [])[:limit]:
                props = page.get("properties", {})
                title_parts = []
                for prop_name, prop_value in props.items():
                    title_list = prop_value.get("title", [])
                    if title_list:
                        title_parts.append(
                            "".join(t.get("plain_text", "") for t in title_list)
                        )
                title = " ".join(title_parts) or "Untitled Notion Page"
                created = page.get("created_time", "")
                items.append({
                    "title": f"Notion: {title[:100]}",
                    "summary": f"Notion page: {title[:100]}",
                    "category": "project",
                    "recorded_at": created,
                    "url": page.get("url", ""),
                })
        except Exception as e:
            logger.debug("Notion API fetch failed: %s", e)

        return items


# ============================================================================
# 6.3 MCP Ecosystem
# ============================================================================


def create_mcp_sdk_migration_guide() -> str:
    """Generate migration guide from custom MCP server to official mcp Python SDK.

    The current mcp_server.py uses raw JSON-RPC over stdio.
    The official mcp Python SDK provides a higher-level API with:
    - @server.tool() decorators
    - Automatic input validation
    - Resource and prompt support
    - Better error handling
    """
    return """
MCP SDK Migration Guide
=======================

Current state:
- mcp_server.py: Custom JSON-RPC over stdio (~1700 lines)
- Tools registered manually in TOOLS list with inputSchema dicts
- Handlers dispatched via HANDLERS dict

Migration to official mcp Python SDK:

1. Install: pip install mcp

2. Replace server setup:
   ```python
   from mcp.server import Server, NotificationOptions
   from mcp.server.models import InitializationCapabilities

   server = Server("hermes-memory")

   @server.tool()
   async def memory_add(content_en: str, content_zh: str, category: str) -> str:
       ...
   ```

3. Benefits:
   - Automatic JSON-RPC handling
   - Built-in input validation from type hints
   - Resource protocol: expose memories as MCP resources
   - Prompt templates: reusable assistant prompts
   - Standard error codes and error handling

4. Migration path:
   - Step 1: Keep custom server running in parallel
   - Step 2: Create mcp_sdk_server.py with SDK
   - Step 3: Migrate tools one by one (49 total)
   - Step 4: Add resource protocol for memory access
   - Step 5: Add prompt templates for common scenarios
   - Step 6: Switch clients to new server
   - Step 7: Remove old mcp_server.py

Estimated effort: 3-4 rounds for full migration.
"""


def create_mcp_resources() -> list[dict]:
    """Define MCP resource URIs for memory access protocol.

    These would be implemented when migrating to the official MCP SDK.
    """
    return [
        {
            "uri": "hermes://memories/recent",
            "name": "Recent Memories",
            "description": "Memories from the last 7 days",
        },
        {
            "uri": "hermes://memories/by-person/{person_name}",
            "name": "Person Memories",
            "description": "All memories about a specific person",
        },
        {
            "uri": "hermes://memories/by-category/{category}",
            "name": "Category Memories",
            "description": "Memories filtered by category",
        },
        {
            "uri": "hermes://dream/report",
            "name": "Dream Cycle Report",
            "description": "Latest dream cycle maintenance report",
        },
        {
            "uri": "hermes://health/status",
            "name": "Brain Health Status",
            "description": "Current brain health score and recommendations",
        },
        {
            "uri": "hermes://truths/{entity_type}/{entity_key}",
            "name": "Compiled Truth",
            "description": "Compiled truth for a specific entity",
        },
    ]


def create_mcp_prompts() -> list[dict]:
    """Define MCP prompt templates for common scenarios."""
    return [
        {
            "name": "memory_review",
            "description": "Review recent memories and identify patterns",
            "arguments": [
                {"name": "days", "description": "Number of days to review", "required": False},
            ],
        },
        {
            "name": "person_summary",
            "description": "Summarize everything known about a person",
            "arguments": [
                {"name": "person_name", "description": "Name of the person", "required": True},
            ],
        },
        {
            "name": "dream_cycle_review",
            "description": "Review the latest dream cycle report and suggest actions",
            "arguments": [],
        },
        {
            "name": "contradiction_check",
            "description": "Check for contradictions in stored memories",
            "arguments": [],
        },
    ]


# ============================================================================
# Connector Registry
# ============================================================================


class ConnectorRegistry:
    """Registry for managing and discovering available connectors."""

    def __init__(self):
        self._connectors: dict[str, DataSourceConnector] = {}

    def register(self, connector: DataSourceConnector) -> None:
        self._connectors[connector.name] = connector

    def list_configured(self) -> list[str]:
        return [name for name, conn in self._connectors.items() if conn.is_configured()]

    def list_all(self) -> list[dict]:
        return [
            {"name": conn.name, "configured": conn.is_configured()}
            for conn in self._connectors.values()
        ]

    def fetch_all(self, **kwargs: Any) -> dict[str, list[dict]]:
        results = {}
        for name, conn in self._connectors.items():
            if conn.is_configured():
                results[name] = conn.fetch(**kwargs)
        return results

    @classmethod
    def create_default(cls) -> ConnectorRegistry:
        """Create a registry with all available connectors."""
        registry = cls()
        registry.register(GitHubConnector())
        registry.register(CalendarConnector())
        registry.register(NotionConnector())
        return registry
