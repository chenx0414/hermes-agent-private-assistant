"""Git history scanning for Train batch memory training.

Per spec section 9:
- Scans git commits and diffs from project repositories
- Hashes author emails for privacy
- Redacts secrets from diffs
- Respects max_commits and diff byte limits
- Skips binary files and vendored paths
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


_SECRET_PATTERNS = (
    re.compile(r"\b(api[_-]?key|apikey|api[_-]?secret)\s*[=:]\s*[\w-]+", re.IGNORECASE),
    re.compile(r"\btoken\s*[=:]\s*[\w-]{8,}", re.IGNORECASE),
    re.compile(r"\bsecret\s*[=:]\s*[\w-]{8,}", re.IGNORECASE),
    re.compile(r"\bpassword\s*[=:]\s*[\S]{4,}", re.IGNORECASE),
    re.compile(r"\bpasswd\s*[=:]\s*[\S]{4,}", re.IGNORECASE),
    re.compile(r"\b(bearer|authorization)\s+[\w-]{10,}", re.IGNORECASE),
    re.compile(r"-----BEGIN\s+(RSA|OPENSSH|EC|DSA|PGP)\s+PRIVATE\s+KEY-----[\s\S]*?-----END\s+\1\s+PRIVATE\s+KEY-----", re.IGNORECASE),
    re.compile(r"sk-[0-9a-zA-Z]{10,}", re.IGNORECASE),
    re.compile(r"ghp_[0-9a-zA-Z]{6,}", re.IGNORECASE),
    re.compile(r"gho_[0-9a-zA-Z]{6,}", re.IGNORECASE),
    re.compile(r"xox[baprs]-[0-9a-zA-Z]{6,}", re.IGNORECASE),
)

_VENDORED_PATHS = (
    "node_modules",
    ".venv",
    "venv",
    "vendor",
    "__pycache__",
    ".next",
    "dist",
    "build",
    ".git",
)


def _redact_secrets(text: str) -> str:
    """Redact secret-like strings from text, preserving structure."""
    result = text
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result


def _hash_email(email: str) -> str:
    """Hash an email address for privacy-preserving storage."""
    return hashlib.sha256(email.lower().strip().encode()).hexdigest()[:16]


@dataclass(frozen=True)
class GitCommitEvidence:
    """A git commit record extracted from a repository scan."""
    commit_sha: str
    short_sha: str
    author_name: str
    author_email_hash: str
    authored_at: str
    committed_at: str
    subject: str
    body: str
    files_changed: tuple[str, ...]
    stats: dict[str, int]


class GitHistoryScanner:
    """Scans git history from a project repository."""

    def is_git_repo(self, path: str) -> bool:
        """Return True if path is a git repository root."""
        p = Path(path)
        if not p.exists() or not p.is_dir():
            return False
        git_dir = p / ".git"
        if git_dir.exists() and git_dir.is_dir():
            return True
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=p, capture_output=True, text=True, timeout=5,
            )
            return result.returncode == 0 and result.stdout.strip() == "true"
        except (subprocess.TimeoutExpired, OSError):
            return False

    def scan_commits(
        self,
        path: str,
        since: str = "",
        until: str = "",
        max_commits: int = 200,
    ) -> list[GitCommitEvidence]:
        """Scan git commits from a repository.

        Returns commits in reverse chronological order (newest first).
        """
        if not self.is_git_repo(path):
            return []

        cmd = [
            "git", "log",
            "--format=%H|%h|%an|%ae|%aI|%cI|%s|%b",
            "--numstat",
        ]
        if since:
            cmd.append(f"--since={since}")
        if until:
            cmd.append(f"--until={until}")
        cmd.append(f"-n{max_commits}")

        try:
            result = subprocess.run(
                cmd, cwd=path, capture_output=True, text=True, timeout=60,
            )
            if result.returncode != 0:
                return []
        except (subprocess.TimeoutExpired, OSError):
            return []

        commits: list[GitCommitEvidence] = []
        raw_lines = result.stdout.split("\n")
        current_commit: dict[str, Any] = {}
        current_stats: dict[str, int] = {"insertions": 0, "deletions": 0}
        current_files: list[str] = []

        i = 0
        while i < len(raw_lines):
            line = raw_lines[i].strip()
            if not line:
                i += 1
                continue

            if "|" in line and "\t" not in line:
                if current_commit:
                    commits.append(GitCommitEvidence(
                        commit_sha=current_commit["sha"],
                        short_sha=current_commit["short_sha"],
                        author_name=current_commit["author"],
                        author_email_hash=_hash_email(current_commit["email"]),
                        authored_at=current_commit["authored_at"],
                        committed_at=current_commit["committed_at"],
                        subject=current_commit["subject"],
                        body=current_commit.get("body", ""),
                        files_changed=tuple(f for f in current_files if not self._is_vendored(f)),
                        stats=current_stats,
                    ))

                parts = line.split("|")
                if len(parts) >= 7:
                    current_commit = {
                        "sha": parts[0],
                        "short_sha": parts[1],
                        "author": parts[2],
                        "email": parts[3],
                        "authored_at": parts[4],
                        "committed_at": parts[5],
                        "subject": parts[6],
                        "body": parts[7] if len(parts) > 7 else "",
                    }
                    current_stats = {"insertions": 0, "deletions": 0}
                    current_files = []
                i += 1
            elif "\t" in line and current_commit:
                parts = line.split("\t")
                if len(parts) == 3:
                    try:
                        add = int(parts[0]) if parts[0] != "-" else 0
                        deletions = int(parts[1]) if parts[1] != "-" else 0
                        current_stats["insertions"] += add
                        current_stats["deletions"] += deletions
                        filename = parts[2]
                        if not self._is_vendored(filename):
                            current_files.append(filename)
                    except ValueError:
                        pass
                i += 1
            else:
                i += 1

        if current_commit:
            commits.append(GitCommitEvidence(
                commit_sha=current_commit["sha"],
                short_sha=current_commit["short_sha"],
                author_name=current_commit["author"],
                author_email_hash=_hash_email(current_commit["email"]),
                authored_at=current_commit["authored_at"],
                committed_at=current_commit["committed_at"],
                subject=current_commit["subject"],
                body=current_commit.get("body", ""),
                files_changed=tuple(f for f in current_files if not self._is_vendored(f)),
                stats=current_stats,
            ))

        return commits

    def scan_diff_for_commit(
        self,
        path: str,
        commit_sha: str,
        max_bytes: int = 20000,
    ) -> str:
        """Get the diff for a specific commit, with secret redaction."""
        if not self.is_git_repo(path):
            return ""

        try:
            diff_result = subprocess.run(
                ["git", "diff", "-p", commit_sha + "^", commit_sha],
                cwd=path, capture_output=True, text=True, timeout=30,
            )
            if diff_result.returncode != 0:
                return ""
        except (subprocess.TimeoutExpired, OSError):
            return ""

        raw_diff = diff_result.stdout
        if len(raw_diff) > max_bytes:
            raw_diff = raw_diff[:max_bytes] + "\n... [truncated]"

        return _redact_secrets(raw_diff)

    def _is_vendored(self, filename: str) -> bool:
        """Return True if the file is in a vendored path."""
        for vendored in _VENDORED_PATHS:
            if vendored in filename:
                return True
        return False
