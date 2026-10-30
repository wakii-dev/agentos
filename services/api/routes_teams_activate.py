"""Team contract-validate + the shared activate implementation.

Public surface of this router: ``POST /teach/{session_id}/validate``. The
``activate`` coroutine below is the ONE implementation of the activate phase but
has **no route of its own** — O-7 keeps a single public activate door at
``POST /teach/{session_id}/activate`` (``routes_teach.py``) so a published
workflow always gets an owner (ADR-0058). See the comment above ``ActivateBody``.

Split out of routes_teams.py (code-health 400-LOC guardrail). The front-door
contract validator (R-04 / RC-4) + the activate phase with its publish gate
(R-11 / R-13). Gate verdicts come from ``_teams_gates``; the contract issue source
from ``_teams_contract`` (one issue source for both the /validate checklist and the
activate pre-check — no drift). Its router is included in ``app.py`` exactly like
routes_teams_directives.

Phase 2: a single CONTRACT VALIDATOR (services.runtime.ai.contract_validator)
makes an invalid team impossible to publish/activate — orphan node, unresolvable
${ref}, missing required op param, undeclared session are caught AT THE GATE, not
silently at run. ``build_workflow_definition`` raises on the build-hard structural
subset itself.
"""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, current_principal
from .error_models import ValidationIssue
from .errors import canonical_errors, safe_issue_code, workflow_problem
from ._activate_device_readiness import device_readiness_contract_issues
from ._intake_activate_sample_gate import sample_data_contract_issues
from ._teams_contract import (
    _contract_issues_for_session,
    _summarize_contract_issues,
    open_rule_questions,
)
from ._teams_gates import (
    _publish_gate_enabled,
    publish_gate_block_for_session,
)
from ._teams_helpers import (
    _get_tenant_id,
    _get_store,
    _require_session,
    _emit_sse,
    _record_audit,
)

router = APIRouter(prefix="/teach", tags=["teach"])


# ── 6b. Front-door contract validator (R-04 / RC-4) ─────────────────────────

@router.post("/{session_id}/validate")
async def validate_contract(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """R-04: run the front-door CONTRACT VALIDATOR for the current team and return the
    issue list so the FE readiness checklist can render ✅/⚠️/❌.

    Read-only (no mutation, no LLM, no run): builds the candidate definition the SAME
    way activate does and validates it. ``data.ok`` is True when the contract holds
    (publish/activate would not be blocked by the contract gate); ``data.issues`` lists
    every {code, severity, where, message}; ``data.blocking`` is the subset that blocks
    activation. Mirrors the EXACT gate activate enforces, so the checklist and the
    activate result never diverge."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    from services.api.app import get_store as _get_app_store
    source_store = _get_app_store()
    issues, definition = _contract_issues_for_session(
        sess, tenant_id, source_store=source_store,
    )
    issues += await asyncio.to_thread(
        sample_data_contract_issues, sess, tenant_id, session_id, definition)
    issues += await asyncio.to_thread(
        device_readiness_contract_issues, sess, tenant_id, session_id, source_store)
    return {"ok": True, "data": _summarize_contract_issues(issues, definition)}


# ── 7. activate — SHARED IMPLEMENTATION, no public route of its own ─────────
#
# O-7 (spec v3-stage3-unblock.html): there is exactly ONE public activate door,
# ``POST /teach/{session_id}/activate`` (``routes_teach.py``), because a published
# workflow must have an owner (``workflows.worker_id``, ADR-0058) and only that
# route requires ``worker_id``. So ``activate`` below carries NO route decorator:
# registering it on this router would re-open an owner-less door at the very same
# path and shadow ``routes_teach``'s. It stays the single implementation of every
# gate (field validation · publish gate · contract validator · schedule · audit)
# and is called by ``routes_teach.activate_taught_workflow`` and by the Portal-v2
# compose facade ``POST /v2/setup/teach/{sid}/activate``.


class ScheduleSpecIn(BaseModel):
    """Structured schedule from the Cowork wizard (cowork-teach-activate-wizard R-4):
    frequency + weekday/day-of-month + time. ``day_of_month`` accepts an int (1–28) or
    ``"first"`` / ``"last"`` (the real last day of the month). Additive beside the NL
    ``schedule`` string; the cron is built deterministically by ``schedule_spec_to_cron``."""
    freq: Literal["daily", "weekly", "monthly"]
    time: str
    day_of_week: int | None = None
    day_of_month: int | str | None = None


class ActivateBody(BaseModel):
    schedule: str = ""
    department_scope: list[str] = []
    notify_on: list[str] = []
    supervisor: str = ""
    workflow_name: str = ""
    # R-4 (Issue 4): run mode — 'auto' runs on the parsed schedule; 'manual' is
    # run-on-demand only (no schedule required, no Temporal schedule registered).
    schedule_mode: Literal["auto", "manual"] = "auto"
    # B-2: IANA zone of the schedule (e.g. "Asia/Ho_Chi_Minh"); empty = the tenant's
    # zone. An explicit zone drives next_run, workflow_schedules.timezone and Temporal.
    timezone: str = ""
    # cowork-teach-activate-wizard R-4: a STRUCTURED schedule choice (freq/day/time)
    # from the Cowork wizard, additive beside `schedule` (NL). When present + auto mode,
    # the cron is built deterministically (`schedule_spec_to_cron`) instead of parsing NL.
    schedule_spec: ScheduleSpecIn | None = None


def _is_iana_zone(name: str) -> bool:
    """True when ``name`` is a zone ``zoneinfo`` can load (IANA key, e.g. ``UTC``)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: a directory key ("America")
        return False
    return True


@canonical_errors("VALIDATION_ERROR", "WORKFLOW_CONTRACT_INVALID", "DEPENDENCY_UNAVAILABLE", "INVALID_SCHEDULE", "PERMISSION_DENIED")
async def activate(session_id: str, body: ActivateBody, p: Principal = Depends(current_principal)) -> dict:
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    from services.api.app import get_store as _get_app_store
    source_store = _get_app_store()

    # R-02/T-05: Field-level validation returns 422 with structured fields map
    # so frontend can render inline errors (not raw string detail). R-4 (Issue 4):
    # the schedule is required ONLY for auto mode — a manual workflow runs on demand
    # and needs no schedule. workflow_name is always required.
    field_errors: dict[str, str] = {}
    if body.schedule_mode == "auto" and not body.schedule and body.schedule_spec is None:
        field_errors["schedule"] = "required"
    if not body.workflow_name.strip():
        field_errors["workflow_name"] = "required"
    if body.timezone.strip() and not _is_iana_zone(body.timezone.strip()):
        field_errors["timezone"] = "invalid"
    if field_errors:
        issues = [ValidationIssue(
            code="REQUIRED_FIELD" if why == "required" else "INVALID_FIELD",
            detail="Trường này là bắt buộc." if why == "required" else "Giá trị không hợp lệ.",
            pointer=f"/{field}",
            location={"scope": "team_creation", "phase": "activate", "resource_id": session_id, "field": field},
        ) for field, why in field_errors.items()]
        raise workflow_problem(
            "VALIDATION_ERROR", detail="Thông tin kích hoạt chưa đầy đủ.",
            detail_en="Activation information is incomplete.",
            resolution="Điền các trường được liệt kê trước khi kích hoạt quy trình.",
            resolution_en="Complete each listed field before activating the workflow.",
            scope="team_creation", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id, errors=issues,
        )

    current_graph = sess.get("current_graph")
    if not current_graph:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail="Chưa có sơ đồ quy trình để kích hoạt.",
            detail_en="There is no workflow graph to activate.",
            resolution="Hoàn tất bước Đề xuất đội để tạo sơ đồ quy trình trước khi kích hoạt.",
            resolution_en="Complete the Propose team step to create a workflow graph before activation.",
            scope="team_graph", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id,
        )

    # Build the activate-candidate definition ONCE up front — both the publish gate's
    # durable dry-run check and the contract gate below read it (no double build).
    contract_issues, contract_definition = _contract_issues_for_session(
        sess, tenant_id, source_store=source_store,
    )
    # TD-0205/TD-0207: join-key uniqueness + text-arithmetic on the persisted samples —
    # always on (NOT the opt-in publish gate); blocks via the contract gate below.
    contract_issues += await asyncio.to_thread(
        sample_data_contract_issues, sess, tenant_id, session_id, contract_definition)
    # TD-1925: a machine step must replay a real, test-passed recording (as a real run needs).
    contract_issues += await asyncio.to_thread(
        device_readiness_contract_issues, sess, tenant_id, session_id, source_store)

    from ._dataset_read_access import raw_dataset_grant
    dataset_grant = raw_dataset_grant(p, contract_definition)

    # R-11 / R-13 publish gate: block activate unless the latest REAL (Mode B) trial
    # is a genuine green — a "simulated" result NEVER qualifies. When a sample run
    # happened, a green Mode A is required first (the two-stage "cho chắc ăn"). Opt-in
    # per tenant (default OFF → one-click teams keep working); when ON, a clear 4xx
    # names exactly what is missing. The ONLY alternate satisfaction is a fetch-less
    # team's GREEN golden dry-run verified for the EXACT chain being activated (durable
    # signature match — see ``_intake_dry_run_gate_satisfies``); that is not a bypass but
    # the strongest pre-publish proof a fetch-less chain can have, tied to the verified
    # op-chain so a real edit still demands re-verification (no stale-green).
    if _publish_gate_enabled(tenant_id):
        blocked = publish_gate_block_for_session(sess, contract_definition)
        if blocked is not None:
            error_code = str(blocked.get("error", "TRIAL_REAL_REQUIRED"))
            # Map gate reason to a user-safe detail and resolution.
            if error_code == "TRIAL_REAL_NOT_GREEN":
                _detail = "Lần chạy thử thật (Mode B) chưa đạt xanh hoặc còn tác nhân giả lập."
                _detail_en = "The real trial run (Mode B) has not passed or still has simulated skills."
                _res = "Chạy lại thử thật (Mode B) cho đến khi mọi tác nhân đều xanh thật."
                _res_en = "Run the real trial (Mode B) again until all skills pass without simulation."
            elif error_code == "TRIAL_MODE_A_NOT_GREEN":
                _detail = "Chạy thử mẫu (Mode A) chưa đạt — cần xanh trước khi chạy thử thật."
                _detail_en = "The sample trial run (Mode A) has not passed — it must pass before running the real trial."
                _res = "Sửa các vấn đề trong kết quả chạy thử mẫu rồi thử lại."
                _res_en = "Fix the issues in the sample trial result, then try again."
            else:
                _detail = "Cần chạy thử thật (Mode B) và đạt xanh trước khi kích hoạt."
                _detail_en = "A passing real trial run (Mode B) is required before activation."
                _res = "Thực hiện chạy thử thật (Mode B) với kết quả xanh để mở khóa kích hoạt."
                _res_en = "Complete a passing real trial (Mode B) to unlock activation."
            raise workflow_problem(
                "WORKFLOW_CONTRACT_INVALID",
                detail=_detail, detail_en=_detail_en,
                resolution=_res, resolution_en=_res_en,
                scope="team_creation", phase="activate",
                phase_label="Kích hoạt", phase_label_en="Activate",
                step_name="Bước 5", step_name_en="Step 5",
                step_task="Thiết lập và kích hoạt quy trình.",
                step_task_en="Configure and activate the workflow.",
                resource_id=session_id,
            )

    # R-04 / RC-4 front-door CONTRACT gate: block activate when the contract validator
    # reports a HARD issue. ``build_workflow_definition`` (inside activate_flow) already
    # raises on the build-hard structural classes (detached orphan node / missing op
    # param) → GRAPH_INVALID; this pre-check ALSO enforces UNDECLARED_SESSION using the
    # real bound-session state (a recording-fetch with no live bound login session must
    # not publish — it would fail closed at run). Running it here lets us 422 with the
    # named checklist BEFORE the persistence path and keeps the FE /validate checklist
    # and the activate verdict in lock-step. Always on (NOT the opt-in publish gate) —
    # an invalid team must be impossible to publish for every tenant.
    contract_summary = _summarize_contract_issues(contract_issues, contract_definition)
    if not contract_summary["ok"]:
        issues = [ValidationIssue(
            code=safe_issue_code(issue.get("code"), "WORKFLOW_ISSUE"),
            detail=str(issue.get("message") or "Quy trình chưa hợp lệ."),
            pointer=str(issue.get("where") or "") or None,
            location={"scope": "team_graph", "phase": "activate", "resource_id": session_id,
                      "json_pointer": str(issue.get("where") or "") or None},
        ) for issue in contract_summary["blocking"]]
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail="Quy trình chưa sẵn sàng để kích hoạt.",
            detail_en="The workflow is not ready for activation.",
            resolution="Sửa tất cả vấn đề quy trình được liệt kê rồi thử kích hoạt lại.",
            resolution_en="Correct every listed workflow issue, then activate again.",
            scope="team_graph", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id, errors=issues,
        )

    # R-10 / REV3-7: a rule the composer held back as a question is a step NOT built — a
    # missing node. Always on (like the contract gate): activation waits until the person
    # answers it; notes and a map's list question never block (``open_rule_questions``).
    # The graph too (teach-compose-v2 D-6): a pending node holds even without its own card.
    held = open_rule_questions(sess.get("team_proposal"), current_graph)
    if held:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail=f"Còn {len(held)} câu hỏi về quy tắc chưa trả lời — bước đó chưa được dựng.",
            detail_en=f"{len(held)} rule question(s) are still open — those steps are not built.",
            resolution="Trả lời các câu hỏi trong phần “Hệ thống đã hiểu” rồi kích hoạt lại.",
            resolution_en="Answer the open questions, then activate again.",
            scope="team_creation", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id,
            errors=[ValidationIssue(
                code="OPEN_RULE_QUESTION",
                detail=str(card.get("question") or "Câu hỏi về quy tắc chưa trả lời."),
                pointer="/team_proposal/rule_questions",
            ) for card in held],
            extensions={"reason": "open_questions", "open_questions": [
                {"op_index": card.get("op_index"), "kind": card.get("kind"),
                 "question": card.get("question")} for card in held]},
        )

    _emit_sse(session_id, "phase_start", {"phase": "activate", "session_id": session_id})

    from services.runtime.ai.activate_flow import activate_workflow
    from services.api.app import _store as _app_store  # type: ignore[import]
    result = await asyncio.to_thread(
        activate_workflow,
        session_id=session_id, current_graph=current_graph,
        schedule_nl=body.schedule, department_scope=body.department_scope,
        notify_on=body.notify_on, supervisor=body.supervisor, tenant_id=tenant_id,
        workflow_name=body.workflow_name.strip(),
        created_by=p.username,
        authorization_grants={"datasets.raw_read": dataset_grant} if dataset_grant else {},
        schedule_mode=body.schedule_mode, schedule_timezone=body.timezone.strip(),
        store=_app_store,
        schedule_spec=body.schedule_spec.model_dump() if body.schedule_spec else None,
        # The proposal the contract gate bound above (recordings resolved) — so the
        # published definition is the validated one, not the stored pre-binding snapshot.
        team_proposal=sess.get("team_proposal"),
    )

    if not result.get("ok"):
        err = result.get("error", "ACTIVATE_FAILED")
        # mcp-enablement R-5: a write into a company system with no approval step in
        # front of it → 422 naming the step (the ``ERR_MCP_*`` reason from tools/mcp_gate).
        if err.startswith("GRAPH_INVALID: ERR_MCP_"):
            reason = err.removeprefix("GRAPH_INVALID: ")
            approval = reason.startswith("ERR_MCP_APPROVAL_REQUIRED")
            raise workflow_problem(
                "WORKFLOW_CONTRACT_INVALID",
                detail=("Bước ghi vào hệ thống công ty phải có một bước duyệt đứng trước nó."
                        if approval else
                        "Một bước gọi công cụ của hệ thống công ty chưa hợp lệ."),
                detail_en=reason,
                resolution="Thêm bước duyệt trước bước ghi (hoặc đổi bước đó sang chỉ đọc).",
                resolution_en="Add an approval step before the write step (or make it read-only).",
                scope="team_graph", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
                step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
                step_task_en="Configure and activate the workflow.", resource_id=session_id,
                errors=[ValidationIssue(code=reason.split(":", 1)[0], detail=reason,
                                        pointer="/graph")],
            )
        # GRAPH_INVALID from activate_flow → 422 (validation class)
        if err.startswith("GRAPH_INVALID"):
            raise workflow_problem(
                "WORKFLOW_CONTRACT_INVALID", detail="Sơ đồ quy trình chưa hợp lệ.",
                detail_en="The workflow graph is invalid.",
                resolution="Kiểm tra và sửa cấu trúc sơ đồ quy trình trước khi kích hoạt lại.",
                resolution_en="Correct the workflow graph before activating again.",
                scope="team_graph", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
                step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
                step_task_en="Configure and activate the workflow.", resource_id=session_id,
            )
        # NEEDS_SPEC: an editor-added node has no executable skill_spec yet → 422
        # (validation class). Blocks the silent-noop activation the FE warning
        # alone can't cover (resumed session / direct API call).
        if err.startswith("NEEDS_SPEC") or err.startswith("NOT_RUNNABLE"):
            raise workflow_problem(
                "WORKFLOW_CONTRACT_INVALID", detail="Một hoặc nhiều tác nhân chưa có đặc tả thực thi hợp lệ.",
                detail_en="One or more skills do not have a valid executable specification.",
                resolution="Hoàn tất đặc tả cho các tác nhân được thêm vào rồi kích hoạt lại.",
                resolution_en="Complete specifications for the added skills before activating again.",
                scope="skill_spec", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
                step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
                step_task_en="Configure and activate the workflow.", resource_id=session_id,
            )
        # NOT_RUNNABLE: the final definition has no executable steps (skill_specs
        # absent → bare graph) → 422 (validation class). Fail loud instead of
        # persisting a stepless workflow that would silently no-op on run.
        # INVALID_SCHEDULE → 422 (validation class)
        if err == "INVALID_SCHEDULE":
            raise workflow_problem(
                "INVALID_SCHEDULE", detail="Lịch chạy không hợp lệ.", detail_en="The schedule is invalid.",
                resolution="Nhập rõ tần suất và thời gian chạy, ví dụ: mỗi ngày lúc 8 giờ sáng.",
                resolution_en="Enter a clear frequency and time, for example: every day at 8 AM.",
                scope="team_creation", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
                step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
                step_task_en="Configure and activate the workflow.", resource_id=session_id, field="schedule",
            )
        # TEMPORAL_UNAVAILABLE → 503 (gating MR2 item B: fail loud in prod when the
        # durable engine cannot register the schedule, instead of persisting a dead
        # DB-only schedule that never fires).
        if err == "TEMPORAL_UNAVAILABLE":
            raise workflow_problem(
                "DEPENDENCY_UNAVAILABLE", detail="Dịch vụ lập lịch tạm thời không phản hồi.",
                detail_en="The scheduling service is temporarily unavailable.",
                resolution="Thử lại sau khi dịch vụ lập lịch hoạt động trở lại.",
                resolution_en="Try again after the scheduling service recovers.",
                scope="team_creation", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
                step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
                step_task_en="Configure and activate the workflow.", resource_id=session_id,
            )
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail="Không thể kích hoạt vì cấu hình quy trình chưa hợp lệ.",
            detail_en="The workflow cannot be activated because its configuration is invalid.",
            resolution="Kiểm tra lại cấu hình quy trình và thử kích hoạt lại.",
            resolution_en="Review the workflow configuration and activate again.",
            scope="team_creation", phase="activate", phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5", step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id,
        )

    store.update(session_id, activation=result["data"], activation_pending=None,
                 status="activated", phase="activate")
    _emit_sse(session_id, "phase_complete", {"phase": "activate", "session_id": session_id})
    _record_audit(tenant_id, session_id, p, "activate", "activate", after_state=result["data"])

    return {"ok": True, "data": result["data"]}
