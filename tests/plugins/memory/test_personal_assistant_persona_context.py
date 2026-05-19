"""TDD Tests for Persona context builder per spec Phase 3.

Tests cover:
1. build_persona_block outputs <persona-context>
2. build_baseline_memory_block outputs <persona-baseline-memory>
3. Intern baseline prioritizes project/tool/workflow memories
4. ai_companion baseline prioritizes emotion/relationship/life_event
5. life_manager baseline prioritizes schedule/habit/goal
6. Baseline limit enforcement
7. Sensitive/private memories excluded from baseline
8. Rendered output contains proper XML-like tags
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_db():
    """Provide a temporary database with full memory schema."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_context.db"
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS app_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT,
                timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO app_users (username) VALUES ('test_owner');

            CREATE TABLE IF NOT EXISTS persons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                display_name_zh TEXT,
                is_primary INTEGER NOT NULL DEFAULT 0,
                nickname TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS memory_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                name_zh TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS memory_streams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                subject_person_id INTEGER,
                related_person_id INTEGER,
                category_id INTEGER NOT NULL,
                memory_subject_id INTEGER,
                subject_kind TEXT NOT NULL DEFAULT 'person',
                stream_key TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                importance REAL NOT NULL DEFAULT 0.5,
                sensitivity TEXT NOT NULL DEFAULT 'normal',
                confidence REAL NOT NULL DEFAULT 0.5,
                context_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS memory_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stream_id INTEGER NOT NULL,
                version_no INTEGER NOT NULL DEFAULT 1,
                summary TEXT NOT NULL,
                value_json TEXT NOT NULL DEFAULT '{}',
                valid_from TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                valid_to TEXT,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                operation TEXT NOT NULL DEFAULT 'create',
                source_type TEXT DEFAULT 'conversation',
                source_ref TEXT DEFAULT '',
                confidence REAL NOT NULL DEFAULT 0.5,
                FOREIGN KEY(stream_id) REFERENCES memory_streams(id)
            );

            CREATE VIEW IF NOT EXISTS current_memory_versions AS
            SELECT
                s.id AS stream_id,
                s.owner_user_id,
                s.subject_person_id,
                s.related_person_id,
                s.category_id,
                s.stream_key,
                s.title,
                s.description,
                s.status AS stream_status,
                s.importance,
                s.sensitivity,
                s.confidence,
                v.id AS version_id,
                v.version_no,
                v.valid_from,
                v.valid_to,
                v.recorded_at,
                v.observed_at,
                v.operation,
                v.summary,
                v.value_json,
                v.source_type,
                v.source_ref,
                s.subject_kind,
                s.memory_subject_id,
                s.context_json
            FROM memory_streams s
            JOIN memory_versions v ON v.stream_id = s.id
            WHERE s.status = 'active' AND v.valid_to IS NULL AND v.operation != 'delete';
        """)
        conn.commit()

        yield conn
        conn.close()


@pytest.fixture
def populated_db(temp_db):
    """Add test categories and memories to the database."""
    conn = temp_db
    cursor = conn.execute("SELECT id FROM app_users LIMIT 1")
    owner_id = cursor.fetchone()["id"]

    categories = {
        "emotion": ("Emotion", "情绪"),
        "life_event": ("Life Event", "生活事件"),
        "relationship": ("Relationship", "关系"),
        "project": ("Project", "项目"),
        "tool_habit": ("Tool Habit", "工具习惯"),
        "workflow_preference": ("Workflow", "工作流"),
        "habit": ("Habit", "习惯"),
        "schedule": ("Schedule", "日程"),
        "goal": ("Goal", "目标"),
        "personal_basic": ("Personal Basic", "个人基本信息"),
        "interest": ("Interest", "兴趣"),
        "communication": ("Communication", "沟通"),
        "test_command": ("Test Command", "测试命令"),
        "environment_config": ("Environment", "环境配置"),
        "health": ("Health", "健康"),
    }
    cat_ids = {}
    for code, (name, name_zh) in categories.items():
        conn.execute(
            "INSERT OR IGNORE INTO memory_categories (code, name, name_zh) VALUES (?, ?, ?)",
            (code, name, name_zh),
        )
        cursor = conn.execute("SELECT id FROM memory_categories WHERE code = ?", (code,))
        cat_ids[code] = cursor.fetchone()["id"]

    conn.execute(
        "INSERT INTO persons (owner_user_id, display_name, is_primary) VALUES (?, 'Test User', 1)",
        (owner_id,),
    )
    cursor = conn.execute("SELECT id FROM persons WHERE owner_user_id = ?", (owner_id,))
    person_id = cursor.fetchone()["id"]

    memories_to_add = [
        ("emotion", "今天有点难过", '{"content": {"zh": "今天有点难过", "en": "Feeling sad today"}}', 0.6, "normal"),
        ("emotion", "完成功能很开心", '{"content": {"zh": "完成功能很开心", "en": "Happy about finishing feature"}}', 0.7, "normal"),
        ("life_event", "周末和朋友聚餐", '{"content": {"zh": "周末和朋友聚餐", "en": "Dinner with friends on weekend"}}', 0.5, "normal"),
        ("relationship", "女朋友喜欢日料", '{"content": {"zh": "女朋友喜欢日料", "en": "Girlfriend likes Japanese food"}}', 0.8, "normal"),
        ("interest", "喜欢摄影", '{"content": {"zh": "喜欢摄影", "en": "Like photography"}}', 0.7, "normal"),
        ("communication", "用户喜欢中文回答", '{"content": {"zh": "用户喜欢中文回答", "en": "User prefers Chinese responses"}}', 0.9, "normal"),
        ("project", "正在改 Hermes 记忆系统", '{"content": {"zh": "正在改 Hermes 记忆系统", "en": "Working on Hermes memory system"}}', 0.8, "normal"),
        ("project", "需要完成 spec 文档", '{"content": {"zh": "需要完成 spec 文档", "en": "Need to finish spec documents"}}', 0.6, "normal"),
        ("tool_habit", "使用 scripts/run_tests.sh", '{"content": {"zh": "使用 scripts/run_tests.sh 运行测试", "en": "Use scripts/run_tests.sh"}}', 0.9, "normal"),
        ("workflow_preference", "先写 spec 再 TDD 构建", '{"content": {"zh": "先写 spec，再 TDD 构建", "en": "Write spec first, then TDD"}}', 0.85, "normal"),
        ("environment_config", "Python 3.12 + macOS", '{"content": {"zh": "Python 3.12 + macOS 环境", "en": "Python 3.12 + macOS"}}', 0.7, "normal"),
        ("test_command", "使用 pytest 运行测试", '{"content": {"zh": "使用 pytest 运行测试", "en": "Run tests with pytest"}}', 0.8, "normal"),
        ("habit", "周日晚写周记", '{"content": {"zh": "周日晚写周记", "en": "Write journal Sunday evening"}}', 0.85, "normal"),
        ("schedule", "明天上午十点有会议", '{"content": {"zh": "明天上午十点有会议", "en": "Meeting at 10am tomorrow"}}', 0.7, "normal"),
        ("goal", "想开始健身计划", '{"content": {"zh": "想开始健身计划", "en": "Want to start fitness plan"}}', 0.6, "normal"),
        ("health", "最近睡得比较晚", '{"content": {"zh": "最近睡得比较晚", "en": "Been sleeping late recently"}}', 0.5, "normal"),
        ("personal_basic", "私人银行卡号信息", '{"content": {"zh": "银行卡号信息", "en": "Bank card info"}}', 0.5, "sensitive"),
    ]

    for i, (cat_code, summary, value_json, confidence, sensitivity) in enumerate(memories_to_add):
        cat_id = cat_ids[cat_code]
        stream_key = f"test:stream:{i}"
        title = summary[:80]
        conn.execute(
            """
            INSERT INTO memory_streams
                (owner_user_id, subject_person_id, category_id, stream_key, title,
                 description, status, importance, sensitivity, confidence)
            VALUES (?, ?, ?, ?, ?, 'test', 'active', ?, ?, ?)
            """,
            (owner_id, person_id, cat_id, stream_key, title, confidence, sensitivity, confidence),
        )
        cursor = conn.execute("SELECT last_insert_rowid()")
        stream_id = cursor.fetchone()[0]
        conn.execute(
            """
            INSERT INTO memory_versions
                (stream_id, version_no, summary, value_json, confidence)
            VALUES (?, 1, ?, ?, ?)
            """,
            (stream_id, summary, value_json, confidence),
        )

    conn.commit()
    return conn, owner_id


@pytest.fixture
def builder():
    """Provide a PersonaContextBuilder instance."""
    from plugins.memory.personal_assistant.persona_context import PersonaContextBuilder
    return PersonaContextBuilder()


class TestPersonaContextBuilder:
    """Tests for PersonaContextBuilder."""

    def test_build_persona_block_contains_tags(self, builder):
        """build_persona_block should output <persona-context> tags."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("intern")
        block = builder.build_persona_block(profile)

        assert "<persona-context>" in block
        assert "</persona-context>" in block

    def test_build_persona_block_intern_style(self, builder):
        """Intern block should contain intern-specific style info."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("intern")
        block = builder.build_persona_block(profile)

        assert "Intern" in block or "实习生" in block

    def test_build_persona_block_ai_companion_style(self, builder):
        """AI companion block should contain companion style info."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("ai_companion")
        block = builder.build_persona_block(profile)

        assert "Companion" in block or "伴侣" in block

    def test_build_persona_block_life_manager_style(self, builder):
        """Life manager block should contain manager style info."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("life_manager")
        block = builder.build_persona_block(profile)

        assert "Manager" in block or "管家" in block

    def test_build_baseline_memory_block_contains_tag(self, builder, populated_db):
        """build_baseline_memory_block should output <persona-baseline-memory>."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("intern")

        block = builder.build_baseline_memory_block(owner_id, profile, conn)
        assert "<persona-baseline-memory>" in block

    def test_intern_baseline_prioritizes_project(self, builder, populated_db):
        """Intern baseline should include project/tool memories."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("intern")
        block = builder.build_baseline_memory_block(owner_id, profile, conn)

        assert any(kw in block for kw in ("Hermes", "测试", "run_tests", "spec"))

    def test_ai_companion_baseline_prioritizes_emotion(self, builder, populated_db):
        """AI companion baseline should include emotion/relationship memories."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("ai_companion")
        block = builder.build_baseline_memory_block(owner_id, profile, conn)

        assert any(kw in block for kw in ("难过", "开心", "女朋友", "摄影"))

    def test_life_manager_baseline_prioritizes_habit(self, builder, populated_db):
        """Life manager baseline should include habit/schedule memories."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("life_manager")
        block = builder.build_baseline_memory_block(owner_id, profile, conn)

        assert any(kw in block for kw in ("周记", "会议", "健身"))

    def test_baseline_limit_enforced(self, builder, populated_db):
        """Baseline should not exceed the configured limit."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("intern")
        block = builder.build_baseline_memory_block(owner_id, profile, conn, limit=4)

        import re
        entries = re.findall(r"- \[", block)
        assert len(entries) <= 4

    def test_sensitive_memories_excluded(self, builder, populated_db):
        """Sensitive memories should not appear in baseline."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("ai_companion")
        block = builder.build_baseline_memory_block(owner_id, profile, conn)

        assert "银行卡" not in block

    def test_empty_baseline_when_no_memories(self, builder):
        """With empty DB, baseline should handle gracefully."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("intern")
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row

        block = builder.build_baseline_memory_block(1, profile, conn)
        assert "<persona-baseline-memory>" in block

    def test_build_system_block_combines_both(self, builder, populated_db):
        """build_system_block should combine persona and baseline blocks."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("intern")

        block = builder.build_system_block(owner_id, profile, conn)
        assert "<persona-context>" in block
        assert "<persona-baseline-memory>" in block

    def test_build_system_block_no_memories(self, builder):
        """build_system_block with no memories should still work."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("intern")
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row

        block = builder.build_system_block(1, profile, conn)
        assert "<persona-context>" in block
        assert "<persona-baseline-memory>" in block

    def test_persona_block_locale_zh(self, builder):
        """build_persona_block should support Chinese locale."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        profile = get_builtin_profile("ai_companion")
        block = builder.build_persona_block(profile, locale="zh")

        assert "persona-context" in block
        assert "AI 伴侣" in block

    def test_baseline_diversity(self, builder, populated_db):
        """Baseline should not be dominated by a single category."""
        from plugins.memory.personal_assistant.personas import get_builtin_profile
        conn, owner_id = populated_db
        profile = get_builtin_profile("intern")

        block = builder.build_baseline_memory_block(owner_id, profile, conn, limit=10)
        import re
        lines = re.findall(r"- \[([^\]]+)\]", block)
        categories = set(lines)
        assert len(categories) >= 2, f"Expected diverse categories, got: {categories}"

    def test_user_address_injection_when_non_default(self, builder):
        """When user_address is not '你', the block should include CRITICAL instruction."""
        from plugins.memory.personal_assistant.personas import (
            PersonaProfile,
            PersonaStyle,
            PersonaPolicy,
        )
        profile = PersonaProfile(
            key="ai_companion",
            display_name="AI 伴侣",
            description="测试人设",
            base_prompt="You are a test persona.",
            style=PersonaStyle(
                tone="测试语气",
                user_address="小马",
                closeness="close",
            ),
            policy=PersonaPolicy(),
            safety_boundaries=("不假装真实人类伴侣关系",),
        )
        block = builder.build_persona_block(profile, locale="zh")

        assert "CRITICAL" in block
        assert '小马' in block
        assert 'address the user as "小马"' in block

    def test_user_address_no_injection_when_default(self, builder):
        """When user_address is '你' (default), no CRITICAL instruction should appear."""
        from plugins.memory.personal_assistant.personas import (
            PersonaProfile,
            PersonaStyle,
            PersonaPolicy,
        )
        profile = PersonaProfile(
            key="ai_companion",
            display_name="AI 伴侣",
            description="测试人设",
            base_prompt="You are a test persona.",
            style=PersonaStyle(
                tone="测试语气",
                user_address="你",
                closeness="close",
            ),
            policy=PersonaPolicy(),
            safety_boundaries=("不假装真实人类伴侣关系",),
        )
        block = builder.build_persona_block(profile, locale="zh")

        assert "CRITICAL" not in block
