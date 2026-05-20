"""Train action orchestration - wires scanner, parsers, resolver, extractors, planner, applier.

Per spec section 8: full pipeline from path scanning to memory write execution.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .train_models import MemoryCandidate


def _generate_run_id() -> str:
    from random import randint
    now = datetime.now()
    return f"tr_{now.strftime('%Y%m%d_%H%M%S')}_{randint(1000,9999)}"


def _next_candidate_id_for_run(candidates: list, run_id: str) -> int:
    """Generate the next candidate_id for a given run."""
    existing = [c.candidate_id for c in candidates if hasattr(c, 'candidate_id')]
    return max(existing) + 1 if existing else 1


def _default_owner_id(provider: Any) -> int:
    user = provider._user_repo.get_or_create(username="owner", display_name="Owner")
    return user["id"]


def action_train_scan(provider: Any, args: dict[str, Any]) -> dict[str, Any]:
    path = args.get("path", "")
    mode = args.get("mode", "auto")
    dry_run = args.get("dry_run", True)
    max_files = args.get("max_files", 0)
    git = args.get("git", False)
    since = args.get("since", "")
    until = args.get("until", "")
    project_key = args.get("project_key", "")
    use_llm = args.get("use_llm", False)

    if not path:
        return {"success": False, "error": "path is required"}
    source_path = Path(path).expanduser().resolve()
    if not source_path.exists():
        return {"success": False, "error": f"Path does not exist: {path}"}

    owner_id = _default_owner_id(provider)
    run_id = _generate_run_id()
    source_type = mode if mode != "auto" else "diary"
    config = {"mode": mode, "max_files": max_files, "dry_run": dry_run, "git": git, "project_key": project_key}
    provider._train_run_repo.create(
        run_id=run_id, owner_user_id=owner_id,
        source_path=str(source_path), source_type=source_type,
        config_json=config,
    )
    provider._train_run_repo.update_status(run_id, "scanning")

    from .train_models import MemoryCandidate
    from .train_scanner import TrainScanner
    from .train_parsers import parse_source
    from .train_person_resolver import TrainPersonResolver
    from .train_extractors import DiaryPersonalExtractor, DiaryEmotionExtractor, DiaryRelationshipExtractor
    from .train_diary_extractors import DiaryHighValueExtractor
    from .train_diary_filters import filter_diary_person_candidates
    from .train_diary_policy import DiaryMemoryCandidatePolicy
    from .train_diary_persons import extract_diary_person_references
    from .train_project_extractors import (
        ProjectConventionExtractor, ToolHabitExtractor, EnvironmentConfigExtractor,
        GitDecisionExtractor, TroubleshootingExtractor,
    )
    from .train_planner import TrainPlanner

    max_files_arg = max_files if max_files > 0 else 0
    sources = TrainScanner.scan(str(source_path), max_files=max_files_arg)

    person_resolver = TrainPersonResolver(conn=provider._conn)
    extractors = [DiaryPersonalExtractor(), DiaryEmotionExtractor(), DiaryRelationshipExtractor()]
    diary_policy = DiaryMemoryCandidatePolicy()
    if mode in ("diary", "auto"):
        extractors.insert(0, DiaryHighValueExtractor())
    if mode == "project":
        extractors.extend([
            ProjectConventionExtractor(),
            ToolHabitExtractor(),
            EnvironmentConfigExtractor(),
            GitDecisionExtractor(),
            TroubleshootingExtractor(),
        ])
    total_evidence = 0
    all_candidates: list = []
    all_evidence_records: list = []  # accumulated for optional LLM pass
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
            ev_hash = hashlib.sha256(ev.evidence_text.encode("utf-8")).hexdigest()[:32]
            if provider._train_evidence_repo.exists_hash(ev_hash, run_id):
                continue
            ev_record = provider._train_evidence_repo.create(
                run_id=run_id, source_id=src_record["id"],
                evidence_hash=ev_hash, evidence_text=ev.evidence_text,
                occurred_at=ev.occurred_at, locator_json=ev.locator_json,
                sensitivity=ev.sensitivity,
            )
            total_evidence += 1
            all_evidence_records.append(ev_record)

            # Person resolution per evidence
            person_candidates = person_resolver.extract_references(ev, owner_user_id=owner_id)
            if mode in ("diary", "auto"):
                diary_persons = extract_diary_person_references(ev, owner_user_id=owner_id)
                person_candidates = _dedupe_person_candidates([*person_candidates, *diary_persons])
                person_candidates = filter_diary_person_candidates(person_candidates, ev.evidence_text)
            has_ambiguous_person = False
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
                    has_ambiguous_person = True
                else:
                    person_summary["skipped_weak"] += 1

            # Memory extraction per evidence
            # If any person reference is ambiguous, set memory candidates to needs_review
            for extractor in extractors:
                mem_candidates = extractor.extract(ev)
                for mc in mem_candidates:
                    if mode in ("diary", "auto"):
                        mc = diary_policy.classify(mc)
                    if has_ambiguous_person:
                        mc = MemoryCandidate(
                            category_code=mc.category_code,
                            content_json=mc.content_json,
                            write_action="needs_review",
                            evidence_text=mc.evidence_text,
                            source_uri=mc.source_uri,
                            confidence=0.0,
                            temporal_status=mc.temporal_status,
                            occurred_at=mc.occurred_at,
                            subject_kind=mc.subject_kind,
                            subject_key=mc.subject_key,
                        )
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

    # Git history scanning for project mode
    if git and mode == "project":
        from .train_git import GitHistoryScanner
        git_scanner = GitHistoryScanner()
        commits = git_scanner.scan_commits(str(source_path), since=since, until=until)
        git_source_kind = "git_commit"
        for commit in commits:
            evidence_text = commit.subject + ("\n\n" + commit.body if commit.body else "")
            src_record = provider._train_source_repo.create(
                run_id=run_id, source_uri=f"git://{commit.commit_sha}",
                source_kind=git_source_kind, parser_type="git",
                source_hash=commit.commit_sha[:16], source_mtime=commit.authored_at,
                source_time=commit.authored_at,
                metadata_json={"author_name": commit.author_name},
            )
            ev_hash = hashlib.sha256(evidence_text.encode("utf-8")).hexdigest()[:32]
            if not provider._train_evidence_repo.exists_hash(ev_hash, run_id):
                ev_record = provider._train_evidence_repo.create(
                    run_id=run_id, source_id=src_record["id"],
                    evidence_hash=ev_hash, evidence_text=evidence_text,
                    occurred_at=commit.authored_at,
                    locator_json={"commit_sha": commit.commit_sha, "source": "git"},
                    sensitivity="normal",
                )
                total_evidence += 1

                # Run project extractors on git commit message evidence
                from .train_models import EvidenceSpan
                git_evidence = EvidenceSpan(
                    source_uri=f"git://{commit.commit_sha}",
                    evidence_text=evidence_text,
                    occurred_at=commit.authored_at,
                    locator_json={"commit_sha": commit.commit_sha, "source": "git"},
                    sensitivity="normal",
                )
                for ext in extractors:
                    if isinstance(ext, (
                        ProjectConventionExtractor,
                        ToolHabitExtractor,
                        EnvironmentConfigExtractor,
                        GitDecisionExtractor,
                        TroubleshootingExtractor,
                    )):
                        git_cands = ext.extract(git_evidence)
                        for gc in git_cands:
                            provider._train_memory_candidate_repo.create(
                                run_id=run_id, evidence_id=ev_record["id"],
                                category_code=gc.category_code,
                                content_json=gc.content_json,
                                write_action=gc.write_action,
                                confidence=gc.confidence,
                                temporal_status=gc.temporal_status,
                                occurred_at=gc.occurred_at,
                                subject_kind=gc.subject_kind,
                                subject_key=gc.subject_key,
                                subject_person_id=gc.subject_person_id,
                                memory_subject_id=gc.memory_subject_id,
                                related_person_id=gc.related_person_id,
                                tags_json=list(gc.tags_json) if gc.tags_json else None,
                                risk_flags_json=list(gc.risk_flags_json) if gc.risk_flags_json else None,
                            )
                            all_candidates.append(gc)

                # Also scan git diff for this commit and run extractors on it
                diff_text = git_scanner.scan_diff_for_commit(str(source_path), commit.commit_sha)
                if diff_text:
                    diff_src_record = provider._train_source_repo.create(
                        run_id=run_id, source_uri=f"git://{commit.commit_sha}/diff",
                        source_kind="git_diff", parser_type="git",
                        source_hash=commit.commit_sha[:16], source_mtime=commit.authored_at,
                        source_time=commit.authored_at,
                        metadata_json={"author_name": commit.author_name},
                    )
                    diff_hash = hashlib.sha256(diff_text.encode("utf-8")).hexdigest()[:32]
                    if not provider._train_evidence_repo.exists_hash(diff_hash, run_id):
                        diff_ev_record = provider._train_evidence_repo.create(
                            run_id=run_id, source_id=diff_src_record["id"],
                            evidence_hash=diff_hash, evidence_text=diff_text,
                            occurred_at=commit.authored_at,
                            locator_json={"commit_sha": commit.commit_sha, "source": "git_diff"},
                            sensitivity="normal",
                        )
                        total_evidence += 1

                        diff_evidence = EvidenceSpan(
                            source_uri=f"git://{commit.commit_sha}/diff",
                            evidence_text=diff_text,
                            occurred_at=commit.authored_at,
                            locator_json={"commit_sha": commit.commit_sha, "source": "git_diff"},
                            sensitivity="normal",
                        )
                        for ext in extractors:
                            if isinstance(ext, (
                                ProjectConventionExtractor,
                                ToolHabitExtractor,
                                EnvironmentConfigExtractor,
                                GitDecisionExtractor,
                                TroubleshootingExtractor,
                            )):
                                diff_cands = ext.extract(diff_evidence)
                                for dc in diff_cands:
                                    provider._train_memory_candidate_repo.create(
                                        run_id=run_id, evidence_id=diff_ev_record["id"],
                                        category_code=dc.category_code,
                                        content_json=dc.content_json,
                                        write_action=dc.write_action,
                                        confidence=dc.confidence,
                                        temporal_status=dc.temporal_status,
                                        occurred_at=dc.occurred_at,
                                        subject_kind=dc.subject_kind,
                                        subject_key=dc.subject_key,
                                        subject_person_id=dc.subject_person_id,
                                        memory_subject_id=dc.memory_subject_id,
                                        related_person_id=dc.related_person_id,
                                        tags_json=list(dc.tags_json) if dc.tags_json else None,
                                        risk_flags_json=list(dc.risk_flags_json) if dc.risk_flags_json else None,
                                    )
                                    all_candidates.append(dc)

                if hasattr(provider, "_train_git_commit_repo") and provider._train_git_commit_repo is not None:
                    provider._train_git_commit_repo.create(
                        run_id=run_id,
                        commit_sha=commit.commit_sha,
                        short_sha=commit.short_sha,
                        author_name=commit.author_name,
                        author_email_hash=commit.author_email_hash,
                        authored_at=commit.authored_at,
                        committed_at=commit.committed_at,
                        subject=commit.subject,
                        body=commit.body,
                        files_changed_json=json.dumps(list(commit.files_changed)),
                        stats_json=json.dumps(dict(commit.stats)),
                    )

    # Optional LLM-powered extraction
    if use_llm and hasattr(provider, '_llm_extractor') and provider._llm_extractor is not None:
        import logging as _logging
        _llm_logger = _logging.getLogger(__name__)
        try:
            llm_extractor = provider._llm_extractor
            if llm_extractor.is_available():
                from .train_models import MemoryCandidate
                llm_count = 0
                for ev_record in all_evidence_records[:20]:  # limit LLM calls
                    ev_text = getattr(ev_record, 'evidence_text', '') or str(ev_record)
                    if ev_text and len(ev_text.strip()) > 20:
                        llm_facts = llm_extractor.extract_facts(
                            ev_text, locale="zh", max_facts=3,
                        )
                        for lf in llm_facts:
                            candidate_id = _next_candidate_id_for_run(all_candidates, run_id)
                            all_candidates.append(MemoryCandidate(
                                candidate_id=candidate_id,
                                run_id=run_id,
                                fact_type="llm_extracted",
                                category_code=lf.get("category_code", "personal_basic"),
                                content_zh=lf.get("content_zh", ""),
                                content_en=lf.get("content_en", ""),
                                confidence=lf.get("confidence", 0.5),
                                evidence_text=lf.get("evidence_text", ev_text),
                                decision_status="needs_review",
                            ))
                            llm_count += 1
                if llm_count > 0:
                    _llm_logger.info("LLM extracted %d additional candidates", llm_count)
        except Exception:
            _llm_logger.warning("LLM extraction failed in train scan", exc_info=True)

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


def _dedupe_person_candidates(candidates: list[Any]) -> list[Any]:
    """Dedupe person candidates while preserving the first/highest-signal row."""
    result: list[Any] = []
    seen: set[str] = set()
    for cand in candidates:
        key = cand.raw_reference.strip().lower()
        if not key or key in seen:
            continue
        result.append(cand)
        seen.add(key)
    return result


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
    from .train_planner import TrainPlanner

    # Track (candidate, candidate_id) pairs throughout the pipeline to avoid:
    # - MemoryCandidate is not hashable (dict field content_json), so can't use dict
    # - .index() uses value equality and maps duplicate candidates to wrong ID
    # Each transformation step rebuilds the pair list in the same order.
    cand_pairs: list[tuple[MemoryCandidate, int]] = []

    # Step 1: Load all memory candidates from DB
    cand_rows = provider._train_memory_candidate_repo.list_by_run(run_id)
    for row in cand_rows:
        content = json.loads(row["content_json"]) if isinstance(row["content_json"], str) else row["content_json"]

        evidence_text = ""
        ev_id = row.get("evidence_id", 0) or 0
        if ev_id > 0:
            ev = provider._train_evidence_repo.get_by_id(ev_id)
            if ev:
                evidence_text = ev.get("evidence_text", "") or ""

        cand = MemoryCandidate(
            category_code=row["category_code"],
            content_json=content,
            write_action=row.get("write_action", "create_stream"),
            evidence_text=evidence_text,
            source_uri="",
            subject_person_id=row.get("subject_person_id", 0) or 0,
            related_person_id=row.get("related_person_id", 0) or 0,
            memory_subject_id=row.get("memory_subject_id", 0) or 0,
            subject_kind=row.get("subject_kind", "") or "",
            subject_key=row.get("subject_key", "") or "",
            occurred_at=row.get("occurred_at", "") or "",
            confidence=row.get("confidence", 0.0) or 0.0,
            temporal_status=row.get("temporal_status", "current_candidate") or "current_candidate",
            target_stream_id=row.get("target_stream_id", 0) or 0,
            decision_status=row.get("decision_status", "planned") or "planned",
        )
        cand_pairs.append((cand, row["id"]))

    # Step 1b: Filter by approved_only (keep pairs in sync)
    approved_only = args.get("approved_only", False)
    if approved_only:
        cand_pairs = [(c, cid) for c, cid in cand_pairs
                      if c.decision_status in ("approved", "edited")]

    # Step 1c: Override write_action for approved/edited candidates that need review
    # (MemoryCandidate is frozen, so rebuild pairs explicitly)
    new_pairs: list[tuple[MemoryCandidate, int]] = []
    for cand, cid in cand_pairs:
        new_cand = MemoryCandidate(
            category_code=cand.category_code,
            content_json=cand.content_json,
            write_action="create_stream" if (cand.decision_status in ("approved", "edited") and cand.write_action == "needs_review") else cand.write_action,
            evidence_text=cand.evidence_text,
            source_uri=cand.source_uri,
            subject_person_id=cand.subject_person_id,
            related_person_id=cand.related_person_id,
            memory_subject_id=cand.memory_subject_id,
            subject_kind=cand.subject_kind,
            subject_key=cand.subject_key,
            occurred_at=cand.occurred_at,
            confidence=cand.confidence,
            temporal_status=cand.temporal_status,
            target_stream_id=cand.target_stream_id,
            decision_status=cand.decision_status,
        )
        new_pairs.append((new_cand, cid))
    cand_pairs = new_pairs

    # Step 1d: Run stream matching (project mode only)
    run_config = json.loads(run.get("config_json", "{}")) if run.get("config_json") else {}
    apply_mode = run_config.get("mode", "auto")
    if apply_mode == "project":
        _ACTION_MAP = {
            "new_stream": "create_stream",
            "add_historical": "add_historical_version",
        }
        from .train_stream_matcher import TrainStreamMatcher
        matcher = TrainStreamMatcher(provider._conn)
        matched_pairs: list[tuple[MemoryCandidate, int]] = []
        for cand, cid in cand_pairs:
            if cand.write_action == "create_stream":
                match_result = matcher.match(cand, owner_user_id=owner_id)
                action = _ACTION_MAP.get(match_result.action, match_result.action)
                matched_pairs.append((
                    MemoryCandidate(
                        category_code=cand.category_code,
                        content_json=cand.content_json,
                        write_action=action,
                        evidence_text=cand.evidence_text,
                        source_uri=cand.source_uri,
                        subject_person_id=cand.subject_person_id,
                        related_person_id=cand.related_person_id,
                        memory_subject_id=cand.memory_subject_id,
                        subject_kind=cand.subject_kind,
                        subject_key=cand.subject_key,
                        occurred_at=cand.occurred_at,
                        confidence=cand.confidence,
                        temporal_status=cand.temporal_status,
                        target_stream_id=match_result.target_stream_id,
                        decision_status=cand.decision_status,
                    ),
                    cid,
                ))
            else:
                # needs_review, add_historical_version, etc. - pass through unchanged
                matched_pairs.append((cand, cid))
        cand_pairs = matched_pairs

    # Step 2: Apply planner to filter safe candidates (planner is a filter, no new objects)
    planner_threshold = 0.0 if approved_only else 0.5
    plan = TrainPlanner().plan([c for c, _ in cand_pairs], safe_threshold=planner_threshold)
    # plan.safe_to_apply is the filtered list; use id() set to avoid broken zip logic
    safe_ids = {id(c) for c in plan.safe_to_apply}
    safe_pairs = [(c, cid) for c, cid in cand_pairs if id(c) in safe_ids]

    # Step 3: Resolve person candidates referenced by safe memory candidates
    person_cand_rows = provider._train_person_candidate_repo.list_by_run(run_id)
    name_to_person_id = _resolve_person_candidates(
        provider._conn, run_id, person_cand_rows, [c for c, _ in safe_pairs], owner_id,
    )

    # Step 4: Map person IDs through safe candidates (rebuild with resolved IDs)
    final_pairs: list[tuple[MemoryCandidate, int]] = []
    for cand, cid in safe_pairs:
        spid = cand.subject_person_id
        rpid = cand.related_person_id

        if name_to_person_id and (spid == 0 or rpid == 0):
            content_text = ""
            if isinstance(cand.content_json, dict):
                content_text = cand.content_json.get("zh", cand.content_json.get("en", ""))
            if content_text:
                for ref_name, pid in name_to_person_id.items():
                    if ref_name in content_text:
                        if cand.category_code == "relationship" and rpid == 0:
                            rpid = pid
                        elif spid == 0:
                            spid = pid
                        break

        final_pairs.append((
            MemoryCandidate(
                category_code=cand.category_code,
                content_json=cand.content_json,
                write_action=cand.write_action,
                evidence_text=cand.evidence_text,
                source_uri=cand.source_uri,
                subject_person_id=spid,
                related_person_id=rpid,
                memory_subject_id=cand.memory_subject_id,
                subject_kind=cand.subject_kind,
                subject_key=cand.subject_key,
                occurred_at=cand.occurred_at,
                confidence=cand.confidence,
                temporal_status=cand.temporal_status,
                target_stream_id=cand.target_stream_id,
                decision_status=cand.decision_status,
            ),
            cid,
        ))

    final_candidates = [c for c, _ in final_pairs]
    final_candidate_ids = [cid for _, cid in final_pairs]

    result = TrainApplier(provider._conn).apply_safe(run_id, final_candidates, owner_id, candidate_ids=final_candidate_ids)

    # Step 5: Rebuild search indices (FTS + semantic)
    if provider._search_index_available and provider._search_index is not None:
        try:
            provider._search_index.rebuild_all(owner_id)
        except Exception as e:
            result.setdefault("warnings", []).append(f"FTS rebuild failed: {e}")
    if getattr(provider, '_semantic_index_available', False) and getattr(provider, '_semantic_index', None) is not None:
        try:
            provider._semantic_index.rebuild_all(owner_id)
        except Exception as e:
            result.setdefault("warnings", []).append(f"Semantic rebuild failed: {e}")

    return {
        "success": result.get("success", False),
        "run_id": run_id,
        "applied": result.get("applied", 0),
        "errors": result.get("errors", []),
    }


def _resolve_person_candidates(
    conn: Any, run_id: str,
    person_rows: list[dict[str, Any]],
    safe_candidates: list[MemoryCandidate],
    owner_id: int,
) -> dict[str, int]:
    """Create person records for new_candidate persons referenced by safe memory candidates.

    Only creates persons that are actually needed for memory write, avoiding
    pollution from unresolved or unrelated person candidates.
    """
    # Determine which person references are actually used by safe candidates
    used_refs: set[str] = set()
    safe_texts: list[str] = []
    for cand in safe_candidates:
        content_text = ""
        if isinstance(cand.content_json, dict):
            content_text = cand.content_json.get("zh", cand.content_json.get("en", ""))
        safe_texts.append(content_text)

    for pc in person_rows:
        raw_ref = pc["raw_reference"]
        if pc["resolution_status"] not in ("new_candidate", "resolved"):
            continue
        if pc.get("candidate_type") == "relation_only":
            continue
        if pc.get("resolved_person_id", 0) or 0 > 0:
            # Already resolved, include it
            continue
        # Check if this reference appears in any safe candidate's content
        for text in safe_texts:
            if raw_ref in text:
                used_refs.add(raw_ref)
                break

    name_to_person_id: dict[str, int] = {}

    # Create person records for used new_candidate references
    for pc in person_rows:
        raw_ref = pc["raw_reference"]
        if raw_ref in name_to_person_id:
            continue
        if (
            raw_ref in used_refs
            and pc["resolution_status"] == "new_candidate"
            and pc.get("candidate_type") != "relation_only"
        ):
            existing = conn.execute(
                "SELECT id FROM persons WHERE owner_user_id = ? AND display_name = ? LIMIT 1",
                (owner_id, raw_ref),
            ).fetchone()
            if existing:
                name_to_person_id[raw_ref] = existing["id"]
                continue
            cur = conn.execute(
                "INSERT INTO persons (owner_user_id, display_name) VALUES (?, ?)",
                (owner_id, raw_ref),
            )
            conn.commit()
            new_pid = cur.lastrowid
            name_to_person_id[raw_ref] = new_pid
            # Track created person for rollback
            _mark_person_created_by_train(conn, run_id, raw_ref, new_pid)

    # Also include already-resolved persons
    for pc in person_rows:
        raw_ref = pc["raw_reference"]
        if raw_ref not in name_to_person_id and (pc.get("resolved_person_id", 0) or 0 > 0):
            name_to_person_id[raw_ref] = pc["resolved_person_id"]

    return name_to_person_id


def _mark_person_created_by_train(conn: Any, run_id: str, raw_ref: str, person_id: int) -> None:
    """Track person records created by train for rollback."""
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS memory_train_created_persons ("
        "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "  run_id TEXT NOT NULL,"
        "  raw_reference TEXT NOT NULL,"
        "  person_id INTEGER NOT NULL,"
        "  rollback_status TEXT NOT NULL DEFAULT 'active',"
        "  created_at TEXT NOT NULL DEFAULT (datetime('now'))"
        ")"
    )
    conn.execute(
        "INSERT INTO memory_train_created_persons (run_id, raw_reference, person_id) VALUES (?, ?, ?)",
        (run_id, raw_ref, person_id),
    )
    conn.commit()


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

    # Rollback persons created by this train run
    try:
        table_exists = provider._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='memory_train_created_persons'",
        ).fetchone()
        if table_exists:
            created_persons = provider._conn.execute(
                "SELECT person_id FROM memory_train_created_persons WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            for cp in created_persons:
                provider._conn.execute(
                    "DELETE FROM persons WHERE id = ? AND owner_user_id = ?",
                    (cp["person_id"], owner_id),
                )
            if created_persons:
                provider._conn.execute(
                    "UPDATE memory_train_created_persons SET rollback_status = 'rolled_back' WHERE run_id = ?",
                    (run_id,),
                )
                provider._conn.commit()
    except Exception as e:
        result.setdefault("errors", []).append(f"Person rollback failed: {e}")

    # Rebuild search indices after rollback
    if provider._search_index_available and provider._search_index is not None:
        try:
            provider._search_index.rebuild_all(owner_id)
        except Exception as e:
            result.setdefault("warnings", []).append(f"FTS rebuild failed: {e}")
    if getattr(provider, '_semantic_index_available', False) and getattr(provider, '_semantic_index', None) is not None:
        try:
            provider._semantic_index.rebuild_all(owner_id)
        except Exception as e:
            result.setdefault("warnings", []).append(f"Semantic rebuild failed: {e}")

    return {
        "success": result.get("success", False),
        "run_id": run_id,
        "rolled_back": result.get("rolled_back", 0),
        "errors": result.get("errors", []),
    }
