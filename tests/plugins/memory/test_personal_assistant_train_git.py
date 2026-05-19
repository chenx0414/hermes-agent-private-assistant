"""Tests for train_git.py - git history scanning and evidence extraction.

Per spec section 9: git history ingestion with secret redaction.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_git_repo():
    """Create a temporary git repo with some commits for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir) / "test_repo"
        repo_path.mkdir()

        # Initialize git repo
        subprocess.run(["git", "init"], cwd=repo_path, capture_output=True, text=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=repo_path, capture_output=True, text=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test Author"],
            cwd=repo_path, capture_output=True, text=True,
        )

        # Create a README
        (repo_path / "README.md").write_text("# Test Project\n\nUse scripts/run_tests.sh to run tests.\n")
        subprocess.run(["git", "add", "README.md"], cwd=repo_path, capture_output=True, text=True)
        subprocess.run(
            ["git", "commit", "-m", "Initial commit\n\nAdd README with test instructions"],
            cwd=repo_path, capture_output=True, text=True,
        )

        # Create AGENTS.md with convention
        (repo_path / "AGENTS.md").write_text(
            "## Conventions\n\n- Always run scripts/run_tests.sh before commit\n- Use get_hermes_home() for all paths\n"
        )
        subprocess.run(["git", "add", "AGENTS.md"], cwd=repo_path, capture_output=True, text=True)
        subprocess.run(
            ["git", "commit", "-m", "Add AGENTS.md conventions"],
            cwd=repo_path, capture_output=True, text=True,
        )

        # Create a file with secret-like content (should be filtered)
        (repo_path / "config.json").write_text(
            '{\n  "api_key": "sk-secret123456",\n  "token": "ghp_deadbeef"\n}\n'
        )
        subprocess.run(["git", "add", "config.json"], cwd=repo_path, capture_output=True, text=True)
        subprocess.run(
            ["git", "commit", "-m", "Add config with API key"],
            cwd=repo_path, capture_output=True, text=True,
        )

        yield repo_path


class TestGitHistoryScanner:
    def test_is_git_repo_returns_true_for_git_directory(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        assert scanner.is_git_repo(str(temp_git_repo)) is True

    def test_is_git_repo_returns_false_for_non_git_directory(self):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        with tempfile.TemporaryDirectory() as tmpdir:
            assert scanner.is_git_repo(tmpdir) is False

    def test_scan_commits_returns_commit_evidence(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        commits = scanner.scan_commits(str(temp_git_repo), max_commits=10)
        assert len(commits) == 3
        assert commits[0].subject.startswith("Add config")
        assert commits[1].subject == "Add AGENTS.md conventions"
        assert commits[2].subject.startswith("Initial commit")

    def test_scan_commits_hashes_author_email(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        commits = scanner.scan_commits(str(temp_git_repo))
        for c in commits:
            # Email hash should not contain the actual email
            if c.author_email_hash:
                assert "@" not in c.author_email_hash
                assert "test@example.com" != c.author_email_hash

    def test_scan_diff_for_commit_returns_diff_text(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        commits = scanner.scan_commits(str(temp_git_repo))
        last_commit = commits[0]
        diff = scanner.scan_diff_for_commit(str(temp_git_repo), last_commit.commit_sha)
        assert "config.json" in diff or "api_key" in diff.lower() or "sk-" in diff

    def test_scan_diff_redacts_secrets(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        commits = scanner.scan_commits(str(temp_git_repo))
        # The commit that added config.json should have redacted diff
        config_commit = next(c for c in commits if "config" in c.subject)
        diff = scanner.scan_diff_for_commit(str(temp_git_repo), config_commit.commit_sha)
        # The secret should be redacted
        assert "sk-secret123456" not in diff
        assert "ghp_deadbeef" not in diff

    def test_scan_commits_respects_max_commits(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        commits = scanner.scan_commits(str(temp_git_repo), max_commits=2)
        assert len(commits) == 2

    def test_scan_commits_returns_files_changed(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        scanner = GitHistoryScanner()
        commits = scanner.scan_commits(str(temp_git_repo))
        # Last commit (config.json) should list that file
        config_commit = next(c for c in commits if "config" in c.subject)
        assert "config.json" in config_commit.files_changed

    def test_scan_commits_respects_since_until(self, temp_git_repo):
        from plugins.memory.personal_assistant.train_git import GitHistoryScanner
        import datetime
        scanner = GitHistoryScanner()
        # Filter with a date range
        future = (datetime.datetime.now() + datetime.timedelta(days=1)).isoformat()
        commits = scanner.scan_commits(str(temp_git_repo), since=future)
        assert len(commits) == 0


class TestSecretRedaction:
    """Tests for secret redaction in diffs and evidence."""

    def test_redact_secrets_filters_api_keys(self):
        from plugins.memory.personal_assistant.train_git import _redact_secrets
        text = "API_KEY=sk-1234567890abcdef\nBearer token123"
        redacted = _redact_secrets(text)
        # Secret value should be redacted
        assert "sk-1234567890abcdef" not in redacted

    def test_redact_secrets_filters_tokens(self):
        from plugins.memory.personal_assistant.train_git import _redact_secrets
        text = "token = ghp_deadbeef1234567890\npassword = mysecret"
        redacted = _redact_secrets(text)
        assert "ghp_deadbeef" not in redacted
        assert "mysecret" not in redacted

    def test_redact_secrets_filters_private_keys(self):
        from plugins.memory.personal_assistant.train_git import _redact_secrets
        text = "-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJBAL\n-----END RSA PRIVATE KEY-----"
        redacted = _redact_secrets(text)
        # Original key material should be redacted
        assert "MIIBOgIBAAJBAL" not in redacted
        assert "-----BEGIN RSA PRIVATE KEY-----" not in redacted

    def test_redact_secrets_preserves_normal_text(self):
        from plugins.memory.personal_assistant.train_git import _redact_secrets
        text = "Use scripts/run_tests.sh before commit.\nAlways use get_hermes_home()."
        redacted = _redact_secrets(text)
        assert "scripts/run_tests.sh" in redacted
        assert "get_hermes_home()" in redacted
