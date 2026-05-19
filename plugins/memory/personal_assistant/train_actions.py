"""Train action orchestration functions called by provider.py action handlers."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any


def _generate_run_id() -> str:
    now = datetime.now()
    return f"tr_{now.strftime('%Y%m%d_%H%M%S')}"


def _default_owner_id(provider: Any) -> int:
    user = provider._user_repo.get_or_create(username="owner", display_name="Owner")
    return user["id"]


def action_train_scan(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    path = args.get("path", "")
    mode = args.get("mode", "auto")
    dry_run = args.get("dry_run", True)
    since = args.get("since", "")
    until = args.get("until", "")
    max_files = args.get("max_files", 0)
    source_type = mode if mode != "auto" else "diary"

    if not path:
        return {"success": False, "error": "path is required"}
    source_path = Path(path).expanduser().resolve()
    if not source_path.exists():
        return {"success": False, "error": f"Path does not exist: {path}"}

    owner_id = _default_owner_id(provider)
    run_id = _generate_run_id()
    config = {"mode": mode, "since": since, "until": until, "max_files": max_files, "dry_run": dry_run}
    provider._train_run_repo.create(
        run_id=run_id, owner_user_id=owner_id,
        source_path=str(source_path), source_type=source_type,
        config_json=config,
    )
    provider._train_run_repo.update_status(run_id, "planned")
    summary = {"files_scanned": 0, "candidate_memories": 0, "safe_to_apply": 0, "needs_review": 0, "skipped": 0}
    provider._train_run_repo.update_summary(run_id, summary)
    return {
        "success": True, "run_id": run_id, "dry_run": dry_run, "summary": summary,
        "person_summary": {"reused": 0, "new_candidates": 0, "ambiguous": 0, "skipped_weak": 0},
    }


def action_train_report(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    run_id = args.get("run_id", "")
    if not run_id:
        return {"success": False, "error": "run_id is required"}
    run = provider._train_run_repo.get_by_run_id(run_id)
    if not run:
        return {"success": False, "error": f"Run not found: {run_id}"}
    sources = provider._train_source_repo.list_by_run(run_id)
    evidence_list = provider._train_evidence_repo.list_by_run(run_id)
    return {
        "success": True,
        "run": {k: str(v) for k, v in run.items()},
        "sources": sources,
        "evidence_count": len(evidence_list),
    }


def action_train_apply(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    run_id = args.get("run_id", "")
    if not run_id:
        return {"success": False, "error": "run_id is required"}
    run = provider._train_run_repo.get_by_run_id(run_id)
    if not run:
        return {"success": False, "error": f"Run not found: {run_id}"}
    return {"success": True, "run_id": run_id, "applied": 0, "skipped": 0, "errors": []}


def action_train_rollback(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    run_id = args.get("run_id", "")
    if not run_id:
        return {"success": False, "error": "run_id is required"}
    run = provider._train_run_repo.get_by_run_id(run_id)
    if not run:
        return {"success": False, "error": f"Run not found: {run_id}"}
    return {"success": True, "run_id": run_id, "rolled_back": 0, "errors": []}
