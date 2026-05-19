"""Train action orchestration - wires scanner, parsers, resolver, extractors, planner, applier.

Per spec section 8: full pipeline from path scanning to memory write execution.
"""

from __future__ import annotations

import hashlib
import json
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
    max_files = args.get("max_files", 0)

    if not path:
        return {"success": False, "error": "path is required"}
    source_path = Path(path).expanduser().resolve()
    if not source_path.exists():
        return {"success": False, "error": f"Path does not exist: {path}"}

    owner_id = _default_owner_id(provider)
    run_id = _generate_run_id()
    source_type = mode if mode != "auto" else "diary"
    config = {"mode": mode, "max_files": max_files, "dry_run": dry_run}
    provider._train_run_repo.create(
        run_id=run_id, owner_user_id=owner_id,
        source_path=str(source_path), source_type=source_type,
        config_json=config,
    )
    provider._train_run_repo.update_status(run_id, "scanning")

    from .train_scanner import TrainScanner
    from .train_parsers import parse_source
    from .train_person_resolver import TrainPersonResolver
    from .train_extractors import DiaryPersonalExtractor, DiaryEmotionExtractor, DiaryRelationshipExtractor
    from .train_planner import TrainPlanner

    max_files_arg = max_files if max_files > 0 else 0
    sources = TrainScanner.scan(str(source_path), max_files=max_files_arg)

    person_resolver = TrainPersonResolver(conn=provider._conn)
    extractors = [DiaryPersonalExtractor(), DiaryEmotionExtractor(), DiaryRelationshipExtractor()]
    total_evidence = 0
    all_candidates: list = []
    person_summary = {"reused": 0, "new_candidates": 0, "ambiguous": 0, "skipped_weak": 0}

    for src in sources:
        src_record = provider._train_source_repo.create(
            run_id=run_id, source_uri=src.source_uri,
            source_kind=src.source_kind, parser_type=src.parser_type,
            source_hash=src.source_hash, source_mtime=src.source_mtime,
            source_time=src.source_time, metadata_json=src.metadata_json,
        )
        evidence_list = parse_source(src)
        for ev in evidence_list:
            ev_hash = hashlib.sha256(ev.evidence_text.encode("utf-8")).hexdigest()[:16]
            if provider._train_evidence_repo.exists_hash(ev_hash, run_id):
                continue
            ev_record = provider._train_evidence_repo.create(
                run_id=run_id, source_id=src_record["id"],
                evidence_hash=ev_hash, evidence_text=ev.evidence_text,
                occurred_at=ev.occurred_at, locator_json=ev.locator_json,
                sensitivity=ev.sensitivity,
            )
            total_evidence += 1

            # Person resolution per evidence
            person_candidates = person_resolver.extract_references(ev, owner_user_id=owner_id)
            for pc in person_candidates:
                provider._train_person_candidate_repo.create(
                    run_id=run_id, evidence_id=ev_record["id"],
                    raw_reference=pc.raw_reference,
                    normalized_reference=pc.normalized_reference,
                    candidate_type=pc.candidate_type,
                    resolution_status=pc.resolution_status,
                    resolved_person_id=pc.resolved_person_id,
                    confidence=pc.confidence,
                    decision_reason=pc.decision_reason,
                    relation_hint=pc.relation_hint,
                    name_hint=pc.name_hint,
                    pronoun_hint=pc.pronoun_hint,
                    workplace_hint=pc.workplace_hint,
                    role_hint=pc.role_hint,
                    candidates_json=list(pc.candidates_json) if pc.candidates_json else None,
                )
                rs = pc.resolution_status
                if rs == "resolved":
                    person_summary["reused"] += 1
                elif rs == "new_candidate":
                    person_summary["new_candidates"] += 1
                elif rs == "ambiguous":
                    person_summary["ambiguous"] += 1
                else:
                    person_summary["skipped_weak"] += 1

            # Memory extraction per evidence
            for extractor in extractors:
                mem_candidates = extractor.extract(ev)
                for mc in mem_candidates:
                    provider._train_memory_candidate_repo.create(
                        run_id=run_id, evidence_id=ev_record["id"],
                        category_code=mc.category_code,
                        content_json=mc.content_json,
                        write_action=mc.write_action,
                        confidence=mc.confidence,
                        temporal_status=mc.temporal_status,
                        occurred_at=mc.occurred_at,
                        subject_kind=mc.subject_kind,
                        subject_key=mc.subject_key,
                        subject_person_id=mc.subject_person_id,
                        memory_subject_id=mc.memory_subject_id,
                        related_person_id=mc.related_person_id,
                        tags_json=list(mc.tags_json) if mc.tags_json else None,
                        risk_flags_json=list(mc.risk_flags_json) if mc.risk_flags_json else None,
                    )
                    all_candidates.append(mc)

    # Planning
    plan = TrainPlanner().plan(all_candidates)
    summary = {
        "files_scanned": len(sources),
        "evidence_found": total_evidence,
        "candidate_memories": len(all_candidates),
        "safe_to_apply": len(plan.safe_to_apply),
        "needs_review": len(plan.needs_review),
        "skipped": len(plan.skipped),
    }
    provider._train_run_repo.update_summary(run_id, summary)
    provider._train_run_repo.update_status(run_id, "planned")

    return {
        "success": True, "run_id": run_id, "dry_run": dry_run,
        "summary": summary, "person_summary": person_summary,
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
    person_candidates = provider._train_person_candidate_repo.list_by_run(run_id)
    memory_candidates = provider._train_memory_candidate_repo.list_by_run(run_id)
    imports = provider._train_import_repo.list_by_run(run_id)
    return {
        "success": True,
        "run": {k: str(v) for k, v in run.items()},
        "sources": sources,
        "evidence_count": len(evidence_list),
        "person_candidates": len(person_candidates),
        "memory_candidates": len(memory_candidates),
        "imports_count": len(imports),
    }


def action_train_apply(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    run_id = args.get("run_id", "")
    if not run_id:
        return {"success": False, "error": "run_id is required"}
    run = provider._train_run_repo.get_by_run_id(run_id)
    if not run:
        return {"success": False, "error": f"Run not found: {run_id}"}

    owner_id = run["owner_user_id"]

    from .train_models import MemoryCandidate
    from .train_applier import TrainApplier

    # Step 1: Resolve person candidates - create person records for new_candidate
    person_cand_rows = provider._train_person_candidate_repo.list_by_run(run_id)
    name_to_person_id: dict[str, int] = {}
    for pc in person_cand_rows:
        raw_ref = pc["raw_reference"]
        if pc["resolution_status"] == "new_candidate":
            cur = provider._conn.execute(
                "INSERT INTO persons (owner_user_id, display_name) VALUES (?, ?)",
                (owner_id, raw_ref),
            )
            provider._conn.commit()
            new_pid = cur.lastrowid
            name_to_person_id[raw_ref] = new_pid
            provider._train_person_candidate_repo.update_resolution(
                pc["id"], "resolved", new_pid, 0.95,
                "Auto-created person record during apply",
            )
        elif pc.get("resolved_person_id", 0) or 0 > 0:
            name_to_person_id[raw_ref] = pc["resolved_person_id"]

    # Step 2: Load and prepare memory candidates
    _SKIP_ACTIONS = frozenset({
        "skip_duplicate", "skip_low_confidence", "reject_sensitive", "reject_thinking",
    })

    cand_rows = provider._train_memory_candidate_repo.list_by_run(run_id)
    candidates = []
    for row in cand_rows:
        write_action = row.get("write_action", "create_stream")
        if write_action in _SKIP_ACTIONS or write_action == "needs_review":
            continue

        content = json.loads(row["content_json"]) if isinstance(row["content_json"], str) else row["content_json"]
        subject_person_id = row.get("subject_person_id", 0) or 0
        related_person_id = row.get("related_person_id", 0) or 0

        # Try to link person references from person resolution
        if name_to_person_id and (subject_person_id == 0 or related_person_id == 0):
            content_text = ""
            if isinstance(content, dict):
                content_text = content.get("zh", content.get("en", ""))
            if content_text:
                for ref_name, pid in name_to_person_id.items():
                    if ref_name in content_text:
                        if row.get("category_code") == "relationship" and related_person_id == 0:
                            related_person_id = pid
                        elif subject_person_id == 0:
                            subject_person_id = pid
                        break

        # Load evidence text from linked evidence record
        evidence_text = ""
        ev_id = row.get("evidence_id", 0) or 0
        if ev_id > 0:
            ev = provider._train_evidence_repo.get_by_id(ev_id)
            if ev:
                evidence_text = ev.get("evidence_text", "") or ""

        candidates.append(MemoryCandidate(
            category_code=row["category_code"],
            content_json=content,
            write_action=write_action,
            evidence_text=evidence_text,
            source_uri="",
            subject_person_id=subject_person_id,
            related_person_id=related_person_id,
            memory_subject_id=row.get("memory_subject_id", 0) or 0,
            subject_kind=row.get("subject_kind", "") or "",
            subject_key=row.get("subject_key", "") or "",
            occurred_at=row.get("occurred_at", "") or "",
            confidence=row.get("confidence", 0.0) or 0.0,
            temporal_status=row.get("temporal_status", "current_candidate") or "current_candidate",
            target_stream_id=row.get("target_stream_id", 0) or 0,
        ))

    result = TrainApplier(provider._conn).apply_safe(run_id, candidates, owner_id)

    # Step 3: Rebuild FTS search index
    if provider._search_index_available and provider._search_index is not None:
        try:
            provider._search_index.rebuild_all(owner_id)
        except Exception as e:
            result.setdefault("warnings", []).append(f"FTS rebuild failed: {e}")

    return {
        "success": result.get("success", False),
        "run_id": run_id,
        "applied": result.get("applied", 0),
        "errors": result.get("errors", []),
    }


def action_train_rollback(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    run_id = args.get("run_id", "")
    if not run_id:
        return {"success": False, "error": "run_id is required"}
    run = provider._train_run_repo.get_by_run_id(run_id)
    if not run:
        return {"success": False, "error": f"Run not found: {run_id}"}

    owner_id = run["owner_user_id"]

    from .train_applier import TrainApplier
    result = TrainApplier(provider._conn).rollback_run(run_id)

    # Rebuild FTS after rollback
    if provider._search_index_available and provider._search_index is not None:
        try:
            provider._search_index.rebuild_all(owner_id)
        except Exception as e:
            result.setdefault("warnings", []).append(f"FTS rebuild failed: {e}")

    return {
        "success": result.get("success", False),
        "run_id": run_id,
        "rolled_back": result.get("rolled_back", 0),
        "errors": result.get("errors", []),
    }
