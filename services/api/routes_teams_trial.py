"""Team trial run — POST /teach/{session_id}/trial.

Split out of routes_teams.py (code-health 400-LOC guardrail). The honest two-mode
trial (R-11 / R-13) + its helpers. Shared session/SSE/audit helpers come from
``_teams_helpers``; the publish-gate flag from ``_teams_gates``. Its router is
included in ``app.py`` exactly like routes_teams_directives.

R-11 / R-13 (Phase 1): the trial executes for REAL (no false-green) through the
trial-backend's ``run_real_trial`` entry, with two modes:
  • Mode A ("sample") — fast logic check of the op-chain on real input frames
    (the user's uploaded sample when present, else synthesized via
    ``generate_spec_fixtures``). No browser fetch → a recording-backed skill is
    honestly "simulated". Replaces the old D1 dead-branch that always mocked.
  • Mode B ("real")  — the definitive end-to-end check: resolves the configured Fetch
    source (upload/URL/API/live/recording) through its production boundary and feeds
    the real value to the interpreter. Only this can satisfy the publish gate.

Per-skill {status, mode} is persisted so the FE and activate gate read an HONEST verdict. A "simulated" result
NEVER counts as a real green.
"""
from __future__ import annotations

import asyncio
import logging
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, current_principal
from .errors import canonical_errors, workflow_problem
from ._teams_gates import _publish_gate_enabled
from ._teams_trial_fixtures import (
    SampleFixtureResolutionError,
    _inject_intake_sample_fixtures,  # noqa: F401 - compatibility import for callers/tests
    prepare_trial_sample_fixtures,
    sample_resolution_not_ready,
)
from ._teams_trial_session_map import _build_session_worker_map
from ._teams_helpers import (
    _get_tenant_id,
    _get_store,
    _require_session,
    _emit_sse,
    _record_audit,
)
from .teams_trial_state import StaleTrialError

logger = logging.getLogger("agentos.api.routes_teams")

router = APIRouter(prefix="/teach", tags=["teach"])


def _trial_readiness_block(sess: dict, tenant_id: str, *, source_store=None) -> dict | None:
    """R-1 (spec intake-branch-wiring-trial-gate): the SAME readiness gate activate runs,
    evaluated BEFORE a real (Mode B) trial executes — so a not-yet-ready team fails LOUD at
    the true root (unresolved source / phantom column) instead of running the op-chain and
    surfacing a misleading mid-chain op error that the runtime name-wiring heuristic can mask.

    Reuses activate's contract-issue source plus intake ``unresolved[]`` markers.
    Returns a structured verdict when not ready, else ``None``. Read-only; never raises.
    A validation failure fails CLOSED with a structured blocking verdict: Mode B must not
    execute when the readiness state itself could not be established.
    """
    try:
        from ._teams_contract import _contract_issues_for_session, _summarize_contract_issues

        intake_spec = sess.get("intake_spec") if isinstance(sess.get("intake_spec"), dict) else {}
        unresolved = intake_spec.get("unresolved") or []
        issues, definition = _contract_issues_for_session(
            sess, tenant_id,
            **({"source_store": source_store} if source_store is not None else {}),
        )
        summary = _summarize_contract_issues(issues, definition)
        if not unresolved and summary["ok"]:
            return None  # ready — proceed to the real trial
        return {
            "overall_status": "not_ready",
            "not_ready": True,
            "mode": "real_end_to_end",
            "real_pass": False,
            "any_simulated": False,
            "unresolved": list(unresolved),
            "blocking": summary["blocking"],
            "results": [],
        }
    except Exception:  # noqa: BLE001 - route boundary converts unknown validation failures to a safe verdict
        logger.exception("trial readiness pre-check failed for tenant %s — blocking real trial", tenant_id)
        return {
            "overall_status": "not_ready",
            "not_ready": True,
            "mode": "real_end_to_end",
            "real_pass": False,
            "any_simulated": False,
            "unresolved": [],
            "blocking": [{
                "code": "READINESS_CHECK_FAILED",
                "severity": "error",
                "where": "trial.readiness",
                "message": "Không thể xác minh trạng thái sẵn sàng; vui lòng thử lại.",
            }],
            "results": [],
        }


def _trial_mode_to_runner(mode: str) -> str:
    """Map the API trial mode ('sample' | 'real') → the runner's ('A' | 'B').

    Accepts the legacy ``ai_generated``/``sample_data_mode`` aliases as Mode A so an
    older FE keeps working. Anything unrecognized is treated as Mode A (the cheap,
    fetch-free logic check) — never silently promoted to the real publish-eligible run."""
    return "B" if str(mode).strip().lower() in ("real", "b", "end_to_end") else "A"


def _summarize_trial(data: dict) -> dict:
    """Distill a ``run_real_trial`` result into the gate-relevant fields persisted on
    the session: overall_status, mode, real_pass, any_simulated + the per-skill
    {skill_id, status, mode} pairs the gate + FE read. Pure, store-safe (JSON only)."""
    results = data.get("results") or []
    return {
        "overall_status": data.get("overall_status"),
        "mode": data.get("mode"),
        "real_pass": bool(data.get("real_pass")),
        "any_simulated": bool(data.get("any_simulated")),
        # R-4 / OQ-4: the output comparison + ≤5-row preview persist with the verdict.
        **{k: data[k] for k in ("output_check", "output_preview") if k in data},
        "skills": [
            {"skill_id": r.get("skill_id"), "status": r.get("status"), "mode": r.get("mode")}
            for r in results
        ],
    }


class TrialBody(BaseModel):
    # 'sample' = Mode A (logic on sample), 'real' = Mode B (real end-to-end). An absent or
    # unrecognized mode → Mode A (never silently promoted to the real publish-eligible run).
    # TD-0102: the dead ``sample_data_mode`` field (declared here but never read — the lane
    # is ``body.mode`` alone via ``_trial_mode_to_runner``) was dropped. ``BaseModel`` ignores
    # unknown keys, so an older client still sending ``sample_data_mode`` is accepted unchanged;
    # the legacy ``mode='ai_generated'`` alias still maps to Mode A.
    mode: str = "sample"


@router.post("/{session_id}/trial")
@canonical_errors(
    "WORKFLOW_CONTRACT_INVALID", "DEPENDENCY_UNAVAILABLE",
    "SESSION_EXPIRED", "SESSION_NOT_READY", "PERMISSION_DENIED",
)
async def trial_run(session_id: str, body: TrialBody, p: Principal = Depends(current_principal)) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    from services.api.app import get_store as _get_app_store
    source_store = _get_app_store()
    team = sess.get("team_proposal") or {}
    current_graph = sess.get("current_graph") or {}

    if not team or not team.get("skills"):
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Chưa có đội để chạy thử.", detail_en="A team proposal is required before running a trial.",
            resolution="Hoàn tất bước Đề xuất đội trước khi chạy thử.",
            resolution_en="Complete the Propose team step before running a trial.",
            scope="team_creation", phase="trial", phase_label="Chạy thử",
            phase_label_en="Trial", step_name="Bước 4", step_name_en="Step 4",
            step_task="Kiểm tra đội và quy trình bằng dữ liệu thử.",
            step_task_en="Check the team and workflow with trial data.", resource_id=session_id,
        )

    runner_mode = _trial_mode_to_runner(body.mode)
    if runner_mode == "B":
        from ._dataset_read_access import assert_team_trial_raw_dataset_access
        assert_team_trial_raw_dataset_access(p, sess, current_graph)
    from services.runtime.ai.report_output_validation import unsupported_report_format_issues
    output_format_blocked = bool(unsupported_report_format_issues(sess))

    # R-1 (spec intake-branch-wiring-trial-gate): Mode B is the publish-eligible REAL run —
    # gate it on the SAME readiness activate enforces (contract/column gate + intake
    # ``unresolved[]``) BEFORE executing, so a not-yet-ready team fails LOUD at the true root
    # instead of running the op-chain and surfacing a misleading mid-chain error (the runtime
    # name-wiring heuristic can otherwise mask the wrong-source wiring → false signal). OQ-1:
    # Mode A (sample logic check) is NOT gated — the user may still exercise resolved-branch
    # logic — so the block applies to Mode B only.
    if runner_mode == "B" or output_format_blocked:
        not_ready = _trial_readiness_block(sess, tenant_id, source_store=source_store)
        if not_ready is not None:
            _emit_sse(session_id, "phase_complete", {
                "phase": "trial", "session_id": session_id,
                "real_pass": False, "not_ready": True,
            })
            _record_audit(tenant_id, session_id, p, "trial", "trial", after_state=not_ready)
            # Package 3B: the NAMED not-ready transition. One PostgreSQL transaction
            # bumps ``trial_generation``, drops ``active_trial_run_id``, REPLACES
            # ``trial_status`` with this refusal only (so a previously green ``mode_b``
            # can no longer satisfy the publish gate for this proposal revision) and
            # empties ``trial_results`` — there is no window where the rows and the
            # verdict disagree. Before 3B this wrote ``trial_status`` alone and left
            # both the stale rows and the stale green in place.
            store.record_trial_not_ready(session_id, tenant_id, latest={
                "overall_status": "not_ready", "mode": "real_end_to_end",
                "real_pass": False, "any_simulated": False, "not_ready": True, "skills": [],
            })
            # Attach canonical_issues so the FE presenter can render what/where/fix
            # consistently with activate — without changing the HTTP 200 status
            # (not_ready is a normal readiness verdict, not an HTTP error).
            blocking = not_ready.get("blocking") or []
            canonical_issues = [
                {
                    "code": str(issue.get("code") or "WORKFLOW_CONTRACT_INVALID"),
                    "detail": str(issue.get("message") or "Quy trình chưa sẵn sàng."),
                    "pointer": str(issue.get("where") or "") or None,
                }
                for issue in blocking
            ]
            return {"ok": True, "data": {**not_ready, "canonical_issues": canonical_issues}}

    # Mode B resolves the taught recording and canonical portal before replay.
    if runner_mode == "B":
        from ._teams_trial_binding import bind_recording_context
        await asyncio.to_thread(
            bind_recording_context, team, current_graph,
            store=source_store,
            tenant_id=tenant_id,
            team_session_id=session_id,
        )

    _emit_sse(session_id, "phase_start",
              {"phase": "trial", "session_id": session_id, "mode": runner_mode})

    from services.runtime.ai.trial_runner import run_real_trial
    from services.runtime.ai.trial_activity import run_trial_with_optional_sandbox

    # Real INPUT fixtures so the real interpreter runs (D1 fix): the user's uploaded
    # sample if present, else synthesized real DataFrames keyed by skill_id. STOP
    # using generate_sample_data() (its singular "input" sketch left the real branch
    # dead → blanket mock "pass"). generate_pipeline_fixtures returns the plural
    # {skill_id: {"inputs": {name: DataFrame}}} the interpreter consumes.
    skill_specs = list(sess.get("skill_specs") or [])
    if not skill_specs:
        for a in team.get("skills") or []:
            spec = a.get("skill_spec")
            if isinstance(spec, dict):
                skill_specs.append(spec)
    try:
        sample_fixtures, sample_available, template_files = await prepare_trial_sample_fixtures(
            skill_specs, sess, tenant_id=tenant_id, session_id=session_id,
        )
    except SampleFixtureResolutionError as exc:
        verdict = sample_resolution_not_ready(
            exc, mode="sample" if runner_mode == "A" else "real_end_to_end"
        )
        _emit_sse(session_id, "phase_complete", {
            "phase": "trial", "session_id": session_id, "real_pass": False, "not_ready": True,
        })
        _record_audit(tenant_id, session_id, p, "trial", "trial", after_state=verdict)
        canonical_issues = [
            {"code": b["code"], "detail": b["message"], "pointer": b.get("where") or None}
            for b in verdict["blocking"]
        ]
        return {"ok": True, "data": {**verdict, "canonical_issues": canonical_issues}}

    # Mode B run context: the live store, tenant, and capture-bound session map so the
    # recording replay reads the right login session. An unbound skill → simulated.
    run_kwargs: dict = {}
    if runner_mode == "B":
        # Same store door config_flags uses — never the private module global.
        from services.api.app import get_store as _get_app_store
        _app_store = _get_app_store()
        session_worker_map = await asyncio.to_thread(
            _build_session_worker_map, _app_store, team, skill_specs, tenant_id
        )
        from ._teams_trial_session_gate import assert_trial_sessions_live
        from services.runtime.session_vault import SessionVault

        await assert_trial_sessions_live(
            SessionVault(), session_worker_map, tenant_id=tenant_id, session_id=session_id
        )
        from services.runtime.ai.trial_fetch_inputs import (
            TrialFetchInputMissing, resolve_trial_fetch_inputs,
        )
        from ._source_sample_resolver import trial_scalar_bindings
        try:
            real_inputs, fetch_data_by_skill = await resolve_trial_fetch_inputs(
                skill_specs, upload_bindings=sess.get("upload_bindings"),
                test_input_bindings=trial_scalar_bindings(sess.get("intake_spec")),
                run_id=f"trial_{session_id}", tenant_id=tenant_id, store=_app_store,
            )
        except TrialFetchInputMissing as exc:
            from ._teams_trial_fetch_gate import refuse_missing_fetch_input
            return refuse_missing_fetch_input(
                exc, store=store, session_id=session_id, tenant_id=tenant_id,
                principal=p, emit_sse=_emit_sse, record_audit=_record_audit,
            )
        run_kwargs = {
            "run_id": f"trial_{session_id}",
            "tenant_id": tenant_id,
            "session_worker_map": session_worker_map,
            "store": _app_store,
            "real_inputs_by_skill": real_inputs,
            "fetch_data_by_skill": fetch_data_by_skill,
            "teach_session_id": session_id,  # R-10: machine steps read their test-replay evidence
        }

    def _progress(skill_id: str, result: dict) -> None:
        _emit_sse(session_id, "progress", {
            "phase": "trial", "skill_id": skill_id,
            "status": result["status"], "skill_mode": result.get("mode"),
        })

    # Claim the latest-start-wins token only after every refusal gate.
    trial_token = store.begin_trial(session_id, tenant_id)
    # R-4 (teach-unpivot-honest-build): an ``output`` sample's header is the expected shape.
    from services.runtime.ai.sample_source_binding import read_uploaded_samples

    trial_result = await asyncio.to_thread(
        run_trial_with_optional_sandbox, run_real_trial, team, current_graph,
        mode=runner_mode, sample_fixtures=sample_fixtures, template_files=template_files,
        progress_callback=_progress, uploaded_samples=read_uploaded_samples(sess), **run_kwargs,
    )
    if not trial_result.get("ok"):
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Không thể hoàn tất chạy thử vì dịch vụ thực thi tạm thời không phản hồi.",
            detail_en="The trial could not complete because an execution dependency is temporarily unavailable.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, cung cấp mã tra cứu cho bộ phận hỗ trợ.",
            resolution_en="Try again later. If the problem continues, provide the reference code to support.",
            scope="team_creation", phase="trial", phase_label="Chạy thử",
            phase_label_en="Trial", step_name="Bước 4", step_name_en="Step 4",
            step_task="Kiểm tra đội và quy trình bằng dữ liệu thử.",
            step_task_en="Check the team and workflow with trial data.", resource_id=session_id,
        )

    data = trial_result["data"]
    # HONEST sample signal: synthesized fixtures are not a user sample; persisted
    # intake row_sample fixtures are.
    data["sample_available"] = sample_available
    # R-13: arm the FE gate mid-flow (fresh sessions never call GET detail) with the
    # SAME per-tenant enforcement bit activate reads.
    data["publish_gate_enabled"] = _publish_gate_enabled(tenant_id)
    _emit_sse(session_id, "phase_complete",
              {"phase": "trial", "session_id": session_id, "real_pass": data.get("real_pass")})
    _record_audit(tenant_id, session_id, p, "trial", "trial", after_state=data)

    # Persist per-skill {status, mode} so the FE + the publish gate read an HONEST
    # verdict on resume. Keep the latest A and B runs separately: the gate needs the
    # most recent REAL (Mode B) result and, when a sample run happened, a green Mode A.
    #
    # Package 3B — COMPLETION transition: a compare-and-set on tenant + session +
    # the generation and active run id this request claimed at ``begin_trial``. The
    # per-mode map is merged onto the status read UNDER THE ROW LOCK (not onto the
    # request-start snapshot), so a sibling mode written meanwhile is not lost. If an
    # invalidation or a newer start moved the authority while this run executed the
    # CAS matches no row and ``StaleTrialError`` is raised — NOTHING is written, and
    # the response carries ``trial_stale`` so no consumer can bank a stale green.
    summary = _summarize_trial(data)
    summary["had_sample"] = data["sample_available"]
    try:
        store.complete_trial(
            session_id, tenant_id,
            generation=trial_token.generation, run_id=trial_token.run_id,
            summary=summary, mode_key="mode_a" if runner_mode == "A" else "mode_b",
            results=data.get("results", []),
        )
    except StaleTrialError:
        logger.warning(
            "trial completion for session %s (generation %s) is stale — a newer start "
            "or an invalidation superseded it; verdict not persisted",
            session_id, trial_token.generation,
        )
        data["trial_stale"] = True

    return {"ok": True, "data": data}
