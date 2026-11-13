"""Team proposal — POST /teach/{session_id}/propose.

Split out of routes_teams.py (code-health 400-LOC guardrail). The propose phase
+ its two helpers (``_analysis_input_hash`` idempotency key, ``_ensure_and_attach_specs``
spec-heal). Shared session/SSE helpers come from ``_teams_helpers`` (same as
routes_teams). Its router is included in ``app.py`` exactly like routes_teams_directives.

teams-wizard-coherence P2a/P2b (preserved here byte-for-byte):
* P2a convergence guard — an INTAKE-built proposal (``source == "intake"``) is
  AUTHORITATIVE: /propose returns it WITHOUT recomposing, regardless of hash drift.
* P2b single-composer path — the classic lane is UNIFIED onto the ONE op→skill
  composer ``compose_team_from_analysis`` (no ``propose_team`` LLM decomposition).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging

from fastapi import APIRouter, Depends, Request

from services.runtime.ai.process_ir import version as compose_version

from .auth import Principal, current_principal
from .error_models import ValidationIssue
from .errors import canonical_errors, safe_issue_code, workflow_problem
from ._teams_helpers import (
    _get_tenant_id,
    _get_store,
    _require_session,
    _emit_sse,
)

logger = logging.getLogger("agentos.api.routes_teams")

router = APIRouter(prefix="/teach", tags=["teach"])


def _analysis_input_hash(analysis: dict | None) -> str | None:
    """Stable SHA-256 of the analysis blob — the propose input.

    Stored on the session as TEXT (``proposal_input_hash``); /propose compares it
    against the live analysis hash to decide cached-vs-regenerate (idempotency,
    defence-in-depth for the FE proposeStale flag). Returns None when there is no
    analysis to hash, or when the blob is not JSON-serializable — both force the
    RECOMPUTE branch (fail toward regenerate on any doubt). Never store an int/bool
    here: Postgres stores the session as JSONB, and downstream readers treat this as
    an opaque hash string; keeping it TEXT avoids the recurring int-into-typed-column
    class of bug and keeps the value identical across Postgres and the in-memory store.
    """
    if not isinstance(analysis, dict):
        return None
    try:
        canonical = json.dumps(analysis, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _ensure_and_attach_specs(
    store, session_id: str, sess: dict, team_proposal: dict,
    *, tenant_id: str, locale: str,
) -> list[dict]:
    """R-1: guarantee every proposal card carries its ``skill_spec`` (root fix).

    Two responsibilities, both idempotent + best-effort (never fatal to /propose):

    1. If ``sess.skill_specs`` is empty/None, run the SAME spec-generation step a
       fresh propose runs (``generate_skill_specs`` over the EXISTING cached proposal
       skills) and persist it. This fills specs WITHOUT re-running the LLM team
       proposal — the proposed team is unchanged (idempotency of the propose cache
       is preserved; only the missing SPEC sub-step runs).
    2. ALWAYS attach each generated spec to its proposal-card skill (matching the raw
       skill id OR its canonical slug ``slug_skill_id(id, "skill")``) and persist the
       updated ``team_proposal``. So every propose response — cached or fresh —
       returns skills that embed ``skill_spec`` and the session's ``skill_specs`` is
       populated, which is what unblocks GET/PATCH /{session}/workers/{id}/spec.

    A spec-generation failure is logged at WARNING (NOT swallowed silently) and the
    function returns whatever specs already exist (possibly empty) — the activate/run
    gate then fails loud rather than letting a stepless workflow silently no-op.

    Returns the (possibly newly generated) flat ``skill_specs`` list.
    """
    from services.runtime.specs.ids import slug_skill_id
    from services.runtime.ai.spec_generator import _NON_OP_SKILL_TYPES

    specs = sess.get("skill_specs") or []
    # Regenerate when the spec list is empty OR INCOMPLETE — a proposal skill that
    # should have a spec (i.e. NOT a non-op approval/notify/orchestrate skill_type) whose
    # id (raw or canonical slug) is absent from skill_specs is missing its spec (e.g. a
    # transform/form_upload skill the first propose rejected). Healing only the
    # all-empty case left such sessions permanently broken — the skill's Đặc tả tab
    # 404'd and "Tạo lại đặc tả" was a no-op because this short-circuited.
    _have = {s["skill_id"] for s in specs if isinstance(s, dict) and s.get("skill_id")}
    _missing = any(
        (a.get("skill_type") or "").lower() not in _NON_OP_SKILL_TYPES
        and a.get("id") not in _have
        and slug_skill_id(a.get("id") or "", "skill") not in _have
        for a in (team_proposal.get("skills") or [])
    )
    if not specs or _missing:
        try:
            from services.runtime.ai.spec_generator import generate_skill_specs
            spec_result = await asyncio.to_thread(
                generate_skill_specs, sess.get("analysis") or {}, team_proposal,
                tenant_id=tenant_id, session_id=session_id, locale=locale,
            )
            if spec_result.get("ok"):
                specs = spec_result["data"]["skill_specs"]
            else:
                logger.warning(
                    "Worker-spec generation produced no valid specs for session %s "
                    "(cached propose path); rejected=%s",
                    session_id, spec_result.get("rejected"),
                )
        except Exception as exc:  # noqa: BLE001 — spec-gen must never 500 /propose
            logger.warning(
                "Worker-spec generation failed (non-fatal) for session %s: %s",
                session_id, exc,
            )

    # ALWAYS (re)attach embedded specs to the proposal cards, even when the flat
    # list already existed — a resumed/cached proposal may have lost its embedded
    # skill_spec while sess.skill_specs survived. Match raw id OR canonical slug.
    if specs:
        by_id = {s["skill_id"]: s for s in specs if isinstance(s, dict) and s.get("skill_id")}
        attached = False
        for a in team_proposal.get("skills", []) or []:
            aid = a.get("id")
            spec = by_id.get(aid) or by_id.get(slug_skill_id(aid, "skill"))
            if spec is not None and a.get("skill_spec") is not spec:
                a["skill_spec"] = spec
                attached = True
        # Persist when we generated specs OR re-attached an embedded spec — keeps the
        # session SoT (flat list + embedded cards) consistent for the spec endpoints.
        if attached or not (sess.get("skill_specs") or []):
            store.update(session_id, team_proposal=team_proposal, skill_specs=specs)

    return specs


async def _propose_v2(sess: dict, session_id: str, tenant_id: str, request: Request) -> dict:
    """The v2 door (D-20): ``propose_v2`` owns IR, compile and persistence. A version this
    image cannot compose is refused (``COMPOSE_VERSION_UNSUPPORTED``), never sent to v1."""
    try:
        propose_v2 = compose_version.v2_propose_for(sess)
    except compose_version.ComposeVersionUnsupported as exc:
        raise workflow_problem(
            "CONFIGURATION_REQUIRED",
            detail="Bản nháp này dùng bộ soạn quy trình mà hệ thống hiện tại chưa hỗ trợ.",
            detail_en="This draft uses a composer version the running system does not support.",
            resolution="Báo quản trị kiểm tra bản triển khai và cờ teach.compose_v2.",
            resolution_en="Ask an administrator to check the deployment and teach.compose_v2.",
            scope="team_creation", phase="propose", phase_label="Đề xuất đội",
            phase_label_en="Propose team", resource_id=session_id,
            errors=[ValidationIssue(code=compose_version.REFUSAL_CODE, detail=exc.reason)],
            extensions={"compose_version": exc.version},
        ) from exc
    locale = request.headers.get("accept-language", "")[:2] or "vi"
    _emit_sse(session_id, "phase_start", {"phase": "propose", "session_id": session_id})
    data = await asyncio.to_thread(propose_v2, sess, tenant_id=tenant_id, locale=locale)
    _emit_sse(session_id, "phase_complete", {"phase": "propose", "session_id": session_id})
    return {"ok": True, "data": data}


# ── 2. POST /{session_id}/propose ───────────────────────────────────────────

@router.post("/{session_id}/propose")
@canonical_errors("WORKFLOW_CONTRACT_INVALID")
async def propose(session_id: str, request: Request, p: Principal = Depends(current_principal)) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    # teach-compose-v2 R-14 / D-13: the session's STAMPED version picks the composer; a v2
    # (or unknown-version) session never reaches the v1 composer below.
    if not compose_version.is_v1(sess):
        return await _propose_v2(sess, session_id, tenant_id, request)

    if not sess.get("analysis"):
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Chưa có kết quả phân tích để đề xuất đội.",
            detail_en="Analysis is required before proposing a team.",
            resolution="Hoàn tất hoặc chạy lại bước Phân tích yêu cầu trước khi đề xuất đội.",
            resolution_en="Complete or rerun analysis before proposing the team.",
            scope="team_creation", phase="propose", phase_label="Đề xuất đội",
            phase_label_en="Propose team", step_name="Bước 2", step_name_en="Step 2",
            step_task="Tạo đội từ kết quả phân tích.",
            step_task_en="Create a team from the analysis.", resource_id=session_id,
        )

    # Task 2.2 (defence in depth): idempotent propose. If a proposal already exists
    # AND its stored input hash matches the current analysis hash, the proposal is
    # current — return the cached {skills, new_types_needed, orchestration} WITHOUT
    # invoking any LLM (propose_team / design_orchestration / generate_skill_specs).
    # This stops a re-entered recruit + "Tiếp" from overwriting directive edits even
    # if the FE proposeStale guard is bypassed. Fail toward RECOMPUTE on any doubt:
    # a missing/garbled hash, or a hash that no longer matches, falls through to the
    # full (re)generation path below.
    # A ``map_fold`` proposal the person accepts is written onto the analysis (one
    # mutate_draft); the changed hash then recomposes below — never a silent fold.
    from ._teach_bound_fold import accept_map_folds, requested_folds
    accepted = await requested_folds(request, session_id)
    if accepted:
        accept_map_folds(store, session_id, tenant_id, sess, accepted)
        sess = _require_session(session_id, tenant_id, store, actor=p.username)
    current_hash = _analysis_input_hash(sess.get("analysis"))
    cached_proposal = sess.get("team_proposal")
    stored_hash = sess.get("proposal_input_hash")
    # Convergence guard (teams-wizard-coherence P2a/P2b): BOTH lanes now compose
    # op→skill teams DETERMINISTICALLY (op-derived, role-named via resolve_persona) — the
    # structured intake via build_from_mapped, the classic analysis via
    # compose_team_from_analysis. An INTAKE-built team is AUTHORITATIVE: /propose must
    # NEVER overwrite it, REGARDLESS of proposal_input_hash drift (the hash is keyed on
    # `analysis`, which an intake team may not share / may have changed independently of
    # the built op-chain) — this fixes the reported overwrite bug. The hash-match path
    # below is the CLASSIC idempotency cache (a same-analysis re-propose returns the cached
    # op-derived team without recomposing); P2b unified the two composers onto ONE op→skill
    # builder, so the only branch is the op-SOURCE selection here at ingestion.
    _is_intake_built = bool(
        cached_proposal
        and cached_proposal.get("skills")
        and cached_proposal.get("source") == "intake"
    )
    _hash_cache_hit = bool(
        cached_proposal
        and cached_proposal.get("skills")
        and isinstance(stored_hash, str)
        and current_hash is not None
        and stored_hash == current_hash
    )
    if _is_intake_built or _hash_cache_hit:
        from ._teams_trial_binding import bind_recordings_into_proposal
        bind_recordings_into_proposal(cached_proposal, team_session_id=session_id,
                                      tenant_id=tenant_id)
        # R-1 root fix: the short-circuit MUST NOT re-run the team proposal (idempotency
        # — a prior fix), but it MUST still guarantee specs are present. Ensure-and-attach
        # over the EXISTING cached skills fills sess.skill_specs when it was missing (the
        # latent bug that 404'd every skill's spec tab) and re-embeds each spec onto its
        # card — WITHOUT changing the proposed team. For an INTAKE team the specs already
        # exist (built deterministically), so this is idempotent (never invokes the LLM).
        locale = request.headers.get("accept-language", "")[:2] or "vi"
        await _ensure_and_attach_specs(
            store, session_id, sess, cached_proposal,
            tenant_id=tenant_id, locale=locale,
        )
        cached_graph = sess.get("current_graph") or {}
        orchestration = {
            "edges": cached_graph.get("edges", []),
            "parallel_groups": cached_graph.get("parallel_groups", []),
        }
        return {"ok": True, "data": {
            "skills": cached_proposal["skills"],
            "new_types_needed": cached_proposal.get("new_types_needed", []),
            "orchestration": orchestration,
            "fold_proposals": cached_proposal.get("fold_proposals") or [],
        }}

    _emit_sse(session_id, "phase_start", {"phase": "propose", "session_id": session_id})

    # teams-wizard-coherence P2b: the classic propose path is UNIFIED onto the ONE
    # op→skill composer (Option A). ``compose_team_from_analysis`` deterministically turns
    # the analysis into a BUILDABLE canonical op-chain → op-derived, role-named skills
    # (resolve_persona — the ONE naming SoT), provenance ``entry_mode='analysis'``, the SAME
    # source/report factories + runnable-definition gate the structured intake uses. This
    # RETIRES propose_team (LLM decomposition + random naming) + the synthesize
    # skill-attachment for this path (no second composition path; no LLM here). The op-SOURCE
    # is the ONLY branch (intake.transforms vs analysis); there is no ``if intake else
    # classic`` downstream.
    from services.runtime.ai.sample_source_binding import read_uploaded_samples
    from services.runtime.ai.team_compose import compose_team_from_analysis
    locale = request.headers.get("accept-language", "")[:2] or "vi"
    result = await asyncio.to_thread(
        compose_team_from_analysis, sess["analysis"],
        tenant_id=tenant_id, name=sess.get("name") or "", locale=locale,
        # AD-5: compose against the files the user already uploaded, exactly as the chat
        # ``build_team`` tool does — one behaviour for both build entries, so a team
        # proposed here joins on a real column too.
        samples=read_uploaded_samples(sess),
    )
    if not result.get("ok"):
        # The runnable-definition builder + contract gate REFUSED — surface the friendly
        # issues (never ship a broken/empty team). Include per-issue detail where the
        # composer provides it so the FE can show what/where/fix per contract violation.
        # The composer reports a refusal as plain sentences or as {code, message, where}
        # dicts — both shapes reach the person (a sentence is its own message).
        raw_issues = [i if isinstance(i, dict) else {"message": str(i)}
                      for i in (result.get("issues") or [])]
        errors = [
            ValidationIssue(
                code=safe_issue_code(issue.get("code"), "WORKFLOW_ISSUE"),
                detail=str(issue.get("message") or "Quy trình chưa hợp lệ."),
                pointer=str(issue.get("where") or "") or None,
                location={
                    "scope": "team_creation", "phase": "propose",
                    "resource_id": session_id,
                    "json_pointer": str(issue.get("where") or "") or None,
                },
            )
            for issue in raw_issues
        ] or None
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Không thể tạo đội vì cấu hình quy trình chưa hợp lệ.",
            detail_en="The team cannot be proposed because the workflow configuration is invalid.",
            resolution="Kiểm tra cấu hình yêu cầu và quy trình, rồi đề xuất lại.",
            resolution_en="Correct the requirement or workflow configuration, then propose again.",
            scope="team_creation", phase="propose", phase_label="Đề xuất đội",
            phase_label_en="Propose team", step_name="Bước 2", step_name_en="Step 2",
            step_task="Tạo đội từ kết quả phân tích.",
            step_task_en="Create a team from the analysis.", resource_id=session_id,
            errors=errors,
        )

    data = result["data"]
    current_graph = data["current_graph"]
    orchestration = {
        "edges": current_graph.get("edges", []),
        "parallel_groups": current_graph.get("parallel_groups", []),
    }
    team_proposal = {
        "skills": data["skills"],
        "new_types_needed": data["new_types_needed"],
        "orchestration": orchestration,
        # R-9: rules the composer held back as questions (asked, never made into an op).
        "rule_questions": data.get("rule_questions") or [],
    }
    from ._teams_trial_binding import bind_recordings_into_proposal
    bind_recordings_into_proposal(team_proposal, team_session_id=session_id,
                                  tenant_id=tenant_id)
    # Persist the op-derived team AS-BUILT: the proposal (skills embed their skill_spec),
    # the flat skill_specs SoT, the graph, and a reset trial_status (a freshly composed
    # team invalidates any prior trial verdict). The idempotency hash keys on the analysis
    # (the canonical chain is DERIVED from it deterministically), so a re-propose with the
    # same analysis short-circuits to this cached team.
    from .teams_draft_mutations import (
        DraftInvariantError, assert_membership_coherent, mutate_draft,
    )
    expected_analysis_hash = _analysis_input_hash(sess.get("analysis"))

    class _AnalysisChanged(DraftInvariantError):
        """The analysis moved under the composer (a concurrent chat turn)."""

    def build_patch(fresh: dict) -> tuple[dict, list[str]]:
        if _analysis_input_hash(fresh.get("analysis")) != expected_analysis_hash:
            raise _AnalysisChanged("analysis changed while the team was being proposed")
        assert_membership_coherent(current_graph, data["skill_specs"], team_proposal)
        return {
            "team_proposal": team_proposal,
            "skill_specs": data["skill_specs"],
            "current_graph": current_graph,
            "proposal_input_hash": expected_analysis_hash,
        }, ["team_proposal", "skill_specs", "current_graph"]

    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="propose_team", target="team",
            build_patch=build_patch, invalidate_trial=True,
        )
    except _AnalysisChanged as exc:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail="Phân tích đã đổi trong lúc dựng đội.",
            detail_en="The analysis changed while the team was being proposed.",
            resolution="Đề xuất lại đội từ bản phân tích mới nhất.",
            resolution_en="Propose the team again from the latest analysis.",
            scope="team_creation", phase="propose", phase_label="Đề xuất đội",
            phase_label_en="Propose team", resource_id=session_id,
        ) from exc
    except DraftInvariantError as exc:
        # Any OTHER invariant is a composer defect, not a race: say which one (the
        # invariant's own reason — node/spec ids only, no user text) instead of telling
        # the person to retry something retrying cannot fix.
        logger.warning("propose: draft invariant refused for %s: %s", session_id, exc)
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Đội đề xuất chưa nhất quán nên chưa lưu được.",
            detail_en="The proposed team is not internally consistent and was not saved.",
            resolution="Báo lỗi này cho quản trị kèm mã tra cứu; đề xuất lại sẽ cho cùng kết quả.",
            resolution_en="Report this with the trace id; proposing again gives the same result.",
            scope="team_creation", phase="propose", phase_label="Đề xuất đội",
            phase_label_en="Propose team", resource_id=session_id,
            errors=[ValidationIssue(code=safe_issue_code(getattr(exc, "code", None),
                                                         "DRAFT_INVARIANT_INVALID"),
                                    detail=str(exc)[:500])],
        ) from exc
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id,
    })

    _emit_sse(session_id, "phase_complete", {"phase": "propose", "session_id": session_id})

    return {"ok": True, "data": {
        "skills": team_proposal["skills"],
        "new_types_needed": team_proposal["new_types_needed"],
        "orchestration": orchestration,
        "fold_proposals": team_proposal.get("fold_proposals") or [],
    }}
