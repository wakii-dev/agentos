"""Run-start service — the pre-dispatch gate chain for ``POST /runs``.

Split out of ``routes_runs.py`` (code-health 400-LOC route guardrail, MR394 package
2A.1). Behaviour-preserving move: each function is the verbatim body of one gate that
used to be inlined in ``start_run``, in the SAME order, raising the SAME canonical
problems with the SAME wording, and emitting the SAME log lines. The endpoint still
owns the ordering (it calls these in sequence) and still owns the durable dispatch,
so nothing about the wire contract or side-effect ordering changes.

Gate order (unchanged):
  1. ``resolve_workflow_for_run``      → WORKFLOW_NOT_FOUND (tenant-scoped lookup)
                                       → PERMISSION_DENIED  (worker assignment, O-3)
  2. ``parse_definition``              → definition_json decode
  3. ``typed_inputs`` (422, #1916), ``assert_workflow_runnable`` → RUN_NOT_RUNNABLE
     ``assert_credentials_ready``      → RESOURCE_CONFLICT (owner credential, R-13)
  4. ``assert_input_date_ranges``      → INVALID_DATE_RANGE
     ``assert_recording_params``       → 422 param_invalid / param_missing (R-5)
     ``assert_input_object_keys_in_tenant`` → PERMISSION_DENIED (TD-0198)
  5. ``assert_sessions_live``          → SESSION_EXPIRED / SESSION_NOT_READY (typed
                                         keyed probe; owned by ``_run_session_gate``)
  6. ``bind_run_sessions``             → owner-authorized session→worker binding
  7. ``assert_required_sessions_bound``→ SESSION_REQUIRED
  8. ``build_run_inputs``              → server-authoritative chain + binding wiring

Dispatch-side helpers (S3 source persistence, the prod fail-loud / dev in-process
fallback) live in the sibling ``_run_dispatch_service`` module.

Store / vault / executor are passed IN by the endpoint (``routes_runs`` accessors,
which tests monkeypatch). The logger keeps the ORIGINAL ``agentos.api.routes_runs`` name.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from ._run_typed_inputs import typed_inputs  # noqa: F401  (gate 3, #1916)
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.routes_runs")


# ── 1. Workflow resolution ───────────────────────────────────────────────────

def resolve_workflow_for_run(store, workflow_id: str, tenant_id: str,
                             principal=None) -> dict:
    """Tenant-scoped workflow lookup for a run start.

    Tenant is the hard isolation boundary — the caller resolves it fail-closed and
    this lookup is scoped by it so a user can only start a run against a workflow
    their own tenant owns (no cross-tenant run start; legacy NULL-tenant rows are
    likewise not runnable). Bound as TEXT.

    When ``principal`` is given, the worker-assignment gate (:func:`assert_may_run`,
    spec O-3) runs HERE, on the row just read — one door, authorising exactly the
    row it is about to run. ``principal`` is keyword-optional only so the call site
    can be wired in one line (handoff IR-3); every production caller passes it.
    """
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM workflows WHERE id=%s AND tenant_id=%s", (workflow_id, tenant_id)
        )
    wf_data = store._row(row, json_cols=["definition_json"])
    if not wf_data:
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail="Không tìm thấy quy trình cho lượt chạy này.",
            detail_en="The workflow for this run was not found.",
            resolution="Kiểm tra lại quy trình hoặc tải lại danh sách.",
            resolution_en="Check the workflow or reload the list.",
            scope="workflow",
        )
    if principal is not None:
        assert_may_run(store, wf_data, principal)
    return wf_data


def assert_credentials_ready(store, wf_data: dict, defn: Any, tenant_id: str, workflow_id: str,
                             *, idp: str | None = None, inputs: dict | None = None) -> None:
    """R-13 at ``POST /runs``: the run-door credential gate (as chat/schedule/handoff) — refused
    BEFORE the run row (409 naming skill + system); ``inputs`` = THIS run's (mcp-aegis R-6)."""
    from ..runtime.tools.mcp_credential_gate import CredentialNotReady
    from ..runtime.tools.mcp_requester_identity import assert_person_run_ready as ready
    try:
        ready(store, tenant_id=tenant_id, workflow_id=workflow_id, identity_provider=idp,
              definition=wf_data.get("definition_json") if defn is None else defn, inputs=inputs)
    except CredentialNotReady as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT", detail=str(exc), detail_en=str(exc), scope="run",
            phase="start", resource_id=workflow_id,
            extensions={"reason": "credential_not_ready", "missing": exc.missing}) from exc

# ── 1b. Worker-assignment gate (spec v3-teach-byot O-3) ──────────────────────

def assert_may_run(store, wf_data: dict, principal) -> None:
    """Refuse a run of a workflow whose owning digital worker is not assigned to
    the caller.

    Before this gate ``POST /runs`` checked only ``runs.trigger`` + tenant, so
    anybody who could run *something* in the tenant could run *everything* in it
    (spec §Context, "Gap quyền"). The rule itself is NOT here: it lives once in
    ``runtime/workers/membership.may_run`` and every other door — chat confirm, the
    intent label set, a scheduled firing, the approval inbox — calls the same
    function. This wrapper only turns a deny into the canonical problem+json.

    Fail-loud with an ACTIONABLE 403: the reason and the owning worker ride in the
    RFC 9457 extension members so the portal can say which worker to ask for access,
    instead of a bare "forbidden".
    """
    from ..runtime.workers.membership import may_run

    decision = may_run(store, principal, wf_data)
    if decision.allowed:
        return
    logger.warning(
        "run start denied: workflow=%s worker=%s actor=%s via=%s",
        wf_data.get("id"), decision.worker_id,
        getattr(principal, "username", ""), decision.via)
    raise workflow_problem(
        "PERMISSION_DENIED",
        detail=(decision.reason
                or "Bạn chưa được giao việc của nhân viên số này."),
        detail_en="This workflow belongs to a digital worker you are not assigned to.",
        resolution="Nhờ người quản lý nhân viên số thêm bạn vào danh sách thành viên.",
        resolution_en="Ask the worker's manager to add you to its members.",
        scope="run", phase="start",
        phase_label="Khởi chạy", phase_label_en="Run start",
        step_name="Kiểm tra quyền", step_name_en="Permission check",
        step_task="Xác minh bạn được giao việc của nhân viên số chủ.",
        step_task_en="Verify you are assigned to the owning digital worker.",
        resource_id=str(wf_data.get("id") or ""),
        # R-9: name the missing permission so the portal shows its "no permission" copy.
        extensions={"reason": decision.via, "worker_id": decision.worker_id,
                    **({"permission": "runs.trigger"} if decision.via == "no_permission" else {})},
    )


# ── 2. Definition decode ─────────────────────────────────────────────────────

def pin_problem(exc: Exception, workflow_id: str):
    """The problem for a pin that failed before any run row exists: an unknown
    explicit version ⇒ 404; a draft whose write has no enforced approval in front of
    it (mcp-enablement R-5) or a write fed by page/external data with no approval after
    the read (``untrusted_write``, cowork-untrusted-page-content R-2) ⇒ 422."""
    from ..runtime.workflow_versions import PublishRefused
    from ..runtime.workflow_versions.publish import pin_refusal_text

    if isinstance(exc, PublishRefused):
        detail, resolution, resolution_en = pin_refusal_text(exc.reason)
        return workflow_problem(
            "WORKFLOW_CONTRACT_INVALID", detail=detail, detail_en=str(exc),
            resolution=resolution, resolution_en=resolution_en,
            scope="workflow", resource_id=workflow_id)
    return workflow_problem(
        "WORKFLOW_NOT_FOUND",
        detail=f"Không tìm thấy phiên bản {exc} của quy trình này.",
        detail_en=f"Version {exc} of this workflow was not found.",
        resolution="Chọn lại phiên bản trong danh sách phiên bản của quy trình.",
        resolution_en="Pick a version from the workflow's version list.",
        scope="workflow", resource_id=workflow_id)


def parse_definition(wf_data: dict) -> Any:
    """Decode the stored workflow definition (JSON text or already-parsed dict).

    R-09 pre-flight input: every login session this run needs must still be live.
    Fail fast (don't half-run) + alert the owner via FPTChat to re-login."""
    _defn = wf_data.get("definition_json") or wf_data
    if isinstance(_defn, str):
        try:
            _defn = json.loads(_defn)
        except (json.JSONDecodeError, TypeError):
            _defn = {}
    return _defn


# ── 3. Executable-steps gate ─────────────────────────────────────────────────

def assert_workflow_runnable(defn: Any, workflow_id: str) -> None:
    """R-2 fail-loud gate: refuse to run a workflow that has NO executable steps.

    A runnable WorkflowDefinition always carries a non-empty ``steps`` list; a
    previously-activated BARE GRAPH (nodes/edges, no steps — e.g. wf_4f9264a796e8,
    activated before the activate-gate existed) has none. Without this check the
    in-process executor would parse_workflow(defn) and either raise a raw pydantic
    ValidationError (dev) or — for a definition that parsed with an empty steps
    list — iterate zero work and report a SILENT fake success. Reject up-front for
    BOTH the Temporal and the in-process path so the user gets an actionable error
    (recreate the team) instead of an empty, "successful" run. We detect on the
    definition shape: a bare graph declaring nodes/edges but no steps is NOT
    runnable; a definition with neither is also not runnable."""
    if isinstance(defn, dict) and not defn.get("steps"):
        raise workflow_problem(
            "RUN_NOT_RUNNABLE",
            detail="Quy trình này không có bước thực thi — hãy tạo lại đội để sinh đặc tả cho các worker.",
            detail_en="This workflow has no executable steps — recreate the team so its worker specs are generated.",
            resolution="Mở lại quy trình trong Tạo đội, dựng lại đặc tả, rồi kích hoạt lại.",
            resolution_en="Reopen the workflow in Team creation, regenerate the specifications, then activate again.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kiểm tra quy trình", step_name_en="Workflow check",
            step_task="Xác minh quy trình có bước chạy được.",
            step_task_en="Verify the workflow has executable steps.",
            resource_id=workflow_id,
        )


# ── 4. Date-range gate ───────────────────────────────────────────────────────

def assert_input_date_ranges(inputs: dict | None, workflow_id: str) -> None:
    """Fail-loud date-range guard (mirrors the recording test-run gate): reject an
    inverted range (e.g. from_Date > to_Date) BEFORE dispatch. Injected into a
    portal date picker via page.fill() the bad value never commits, so the replay
    would otherwise hang at export until timeout and fail as "downloaded no file".
    Generic (detects from/to pairs by name) + fail-open (only strict from > to;
    from == to is a valid single-day range)."""
    from ..runtime.date_range_validation import assert_valid_date_ranges, DateRangeError
    try:
        assert_valid_date_ranges(inputs or {})
    except DateRangeError as exc:
        raise workflow_problem(
            "INVALID_DATE_RANGE",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra lại khoảng ngày: ngày bắt đầu phải trước hoặc bằng ngày kết thúc.",
            resolution_en="Check the date range: the start date must be before or equal to the end date.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kiểm tra tham số", step_name_en="Parameter check",
            step_task="Xác minh khoảng thời gian hợp lệ.",
            step_task_en="Verify the date range is valid.",
            resource_id=workflow_id,
        )


def assert_recording_params(store: Any, definition: dict, inputs: dict | None,
                            tenant_id: str, *, workflow_id: str, at=None) -> dict:
    """R-5: typed recording parameters are checked HERE, before any run row, by the one
    validator (``run_param_check``) ⇒ 422 ``CodedError`` (``param_invalid`` /
    ``param_missing``, ``loc = ["body", "inputs", key]``). Returns the run's parameter
    clock (MAP-1: now, in the workflow's schedule zone) — the SAME instant the check
    used; :func:`build_run_inputs` freezes it into the run."""
    from fastapi import HTTPException

    from ..runtime.recording_params import ParamInvalid
    from ..runtime.run_param_check import ScheduleZoneError, run_start_clock

    try:
        return run_start_clock(store, definition, inputs, tenant_id=tenant_id,
                               workflow_id=workflow_id, at=at)  # at: re-run clock (D-3)
    except ScheduleZoneError as exc:
        raise HTTPException(422, [{"loc": ["body", "workflow_id"], "msg": str(exc),
                                   "type": "param_invalid", "key": None,
                                   "reason": "relative"}]) from exc
    except ParamInvalid as exc:
        raise HTTPException(422, [exc.field_error()]) from exc


def assert_input_object_keys_in_tenant(inputs: dict | None, tenant_id: str) -> None:
    """TD-0198 fail-fast: a run input naming a tenant-owned object key
    (``tenants/…``) must name the CALLER's tenant — refuse before any run row exists.

    The authoritative check is the worker's read (``specs/upload_data`` + the report
    template loader), which covers every run door; this only stops a forged key at the
    request so it never becomes a failed run. Same helper, same rule."""
    from services.infra.object_key_scope import (
        TENANT_KEY_ROOT, ObjectKeyScopeError, require_tenant_scoped_key,
    )

    from services.runtime.perf.table_transport import is_table_ref

    for name, value in (inputs or {}).items():
        refs = value if isinstance(value, (list, tuple)) else [value]
        for ref in refs:
            # A TableRef is a producer-minted handle to a ``runs/*/spill`` object; the
            # worker treats one as already materialized and never tenant-checks it, so a
            # client may not hand one in (review Pass 1: TD-0198 bypass by shape).
            forged_ref = is_table_ref(ref)
            if not forged_ref and not (
                    isinstance(ref, str) and ref.lstrip("/").startswith(TENANT_KEY_ROOT + "/")):
                continue
            try:
                if forged_ref:
                    raise ObjectKeyScopeError("client-supplied TableRef")
                require_tenant_scoped_key(ref, tenant_id)
            except ObjectKeyScopeError:
                logger.warning("run start refused: input %r names an object outside the "
                               "caller's tenant", name)
                raise workflow_problem(
                    "PERMISSION_DENIED",
                    detail=f"Tệp của tham số '{name}' không thuộc đơn vị của bạn.",
                    detail_en=f"The file in input '{name}' does not belong to your tenant.",
                    resolution="Tải lại tệp từ máy của bạn rồi chạy lại.",
                    resolution_en="Upload the file again from your machine and re-run.",
                    scope="run", phase="start",
                    phase_label="Khởi chạy", phase_label_en="Run start",
                    step_name="Kiểm tra tham số", step_name_en="Parameter check",
                    step_task="Xác minh tệp đầu vào thuộc đơn vị của bạn.",
                    step_task_en="Verify the input files belong to your tenant.",
                ) from None


# ── 5. Session liveness gate ─────────────────────────────────────────────────
# Owned by ``_run_session_gate`` since MR !394 package 2B (operation 3): the gate became
# the typed keyed producer + the frozen 409 ``session_outcomes`` envelope, which does not
# fit this module's LOC budget. Re-exported here so the historical
# ``start_service.assert_sessions_live`` import/monkeypatch surface is unchanged.
from ._run_session_gate import assert_sessions_live  # noqa: E402,F401


# ── 6. Session → fetch-worker binding ─────────────────────────────────────────

def bind_run_sessions(
    store,
    vault,
    inputs: dict,
    defn: dict,
    *,
    initiator: str,
    tenant_id: str,
    is_admin: bool,
    workflow_id: str | None = None,
    out_bound: list | None = None,
) -> dict[str, str]:
    """Resolve session→fetch-worker bindings for a run (R-03 live_fetch cutover).

    For every fetch session key the run references, resolve the per-portal fetch
    worker (via capability) and — when the initiator owns the session (or is admin)
    — bind it so the runtime can read it through the service-principal endpoint.
    Binding is owner-authorized here (the runtime itself must NEVER self-bind, as
    that would bypass ownership). Idempotent + backfill-safe: existing sessions
    auto-bind on their owner's next run, so the cutover breaks nothing.

    Returns ``{session_key: worker_id}`` to thread into the run inputs so each
    fetch activity knows which worker identity to read its session as. When
    ``out_bound`` is provided, the keys ACTUALLY bound to their worker for this
    initiator (owner/admin-authorized) are appended to it — distinct from the
    returned ``worker_map``, which lists every key for which a fetch worker merely
    EXISTS (issue #8 P2: a foreign-session reference lands in ``worker_map`` but is
    never bound, so the fail-fast gate must consult ``out_bound``, not the map).
    """
    from ..runtime.session_preflight import collect_session_capabilities
    from ..runtime.workers.registry import worker_registry
    from ..runtime.workers.bootstrap_finance import register_finance_workers

    if not worker_registry.list_all():
        register_finance_workers(worker_registry)

    cap_by_key = collect_session_capabilities(inputs, defn)
    worker_map: dict[str, str] = {}
    bound: list[str] = []
    for key, capability in cap_by_key.items():
        specs = worker_registry.find_by_capability(capability)
        if not specs:
            logger.warning("no fetch worker for capability %s (session %s)", capability, key)
            continue
        worker_id = specs[0].worker_id
        worker_map[key] = worker_id
        meta = vault._read_meta(key, tenant_id=tenant_id)
        if not meta:
            continue  # missing session already surfaced by pre-flight
        if is_admin or meta.get("actor") == initiator:
            vault.bind_worker(key, worker_id, bound_by=initiator)
            bound.append(key)
    # Browser-recording fetch workers bind their login session at CAPTURE (not
    # run-start), so collect_session_capabilities deliberately omits them (no
    # run-wizard gate → the team stays one-click). Thread their existing capture-time
    # binding into the run so a replayed fetch step reads the right session.
    # D4: pass workflow_id so the resolver prefers workflow-scoped bindings.
    # #490 BYOT: that is the TEACHER's session; another initiator binds (owner-authorized)
    # and reads their OWN live session on that portal. None ⇒ the step parks awaiting_login.
    from ..runtime.session_binding_resolver import runner_session_for_worker
    from ..runtime.session_preflight import browser_recording_bindings

    for skey, worker_id in browser_recording_bindings(
            store, defn, tenant_id, workflow_id=workflow_id).items():
        own = runner_session_for_worker(store, worker_id=worker_id, tenant_id=tenant_id,
                                        on_behalf_of=initiator, mapped_key=skey,
                                        require_bound=False) or skey
        worker_map.setdefault(own, worker_id)
        if own != skey:
            vault.bind_worker(own, worker_id, bound_by=initiator)
            bound.append(own)
    # HR-07b R-5 / AD-8: a portal read as the runner binds the initiator's OWN session.
    from ._run_portal_sessions import bind_owner_portal_sessions

    for key, worker_id in bind_owner_portal_sessions(
            store, vault, defn, inputs, initiator=initiator, tenant_id=tenant_id).items():
        worker_map[key] = worker_id
        bound.append(key)

    if bound:
        store.audit(actor=initiator, event_type="session.bound", payload={
            "sessions": bound, "workers": [worker_map[k] for k in bound],
            "reason": "run_start"})
    if out_bound is not None:
        out_bound.extend(bound)
    return worker_map


# ── 7. Required-session gate ─────────────────────────────────────────────────

def assert_required_sessions_bound(
    defn: Any, inputs: dict, bound_keys: list[str], workflow_id: str, *,
    store: Any = None, tenant_id: str | None = None, initiator: str | None = None,
) -> None:
    """Issue #8 Defect B fail-fast: if the workflow requires portal sessions for
    THIS submission (derived from step capability/activity — the authoritative
    binding — but HONORING each fetch step's guard) but no live/bound session
    resolved for a needed portal, refuse BEFORE dispatching. Otherwise the run
    is guaranteed to fail on the missing session deep inside a fetch activity
    (``_read_session_state`` → RuntimeError), which — even with Defect A fixed —
    is a worse experience than an actionable 409 at submit time. Same shape as
    the live-mode SESSION_EXPIRED path above.

    Guard-aware (P0 fix): ``required_sessions_for_inputs`` skips fetch steps
    whose guard (e.g. ``live_mode == true``) evaluates falsy for these inputs.
    In the DEFAULT upload (file) mode (``live_mode`` false/absent) every
    tax-recon fetch step auto-skips → required set is empty → no 409, the run
    proceeds with guarded fetch steps auto-skipped exactly as the runtime does.
    HR-07b R-5: a portal read as the runner is resolved only when the initiator's own
    session key of it (``store``/``tenant_id``/``initiator``) is in ``bound_keys``."""
    from ..runtime.session_preflight import (
        collect_session_capabilities,
        required_sessions_for_inputs,
        portal_for_capability,
    )
    from ._run_portal_sessions import bound_portal_sources, session_required_problem

    _required = required_sessions_for_inputs(defn, inputs)
    if not _required:
        return
    # Portals for which a CONCRETE, pre-flight-live session key is ACTUALLY
    # BOUND to its fetch worker for this initiator. The referenced keys already
    # passed ``check_liveness`` so any referenced key is live; ``bound_keys``
    # (P2 fix) is the owner/admin-authorized bound set — a foreign-session
    # reference lands in the worker map but NOT in ``bound_keys``, so it is
    # correctly treated as unresolved and caught here at submit time rather
    # than failing deep inside the fetch activity.
    _cap_by_key = collect_session_capabilities(inputs, defn)
    _resolved_portals = {
        portal_for_capability(cap)
        for key, cap in _cap_by_key.items()
        if portal_for_capability(cap) and key in bound_keys
    } | bound_portal_sources(store, defn, inputs, bound_keys, tenant_id=tenant_id,
                             initiator=initiator)
    _missing = [s for s in _required if s.get("source_system") not in _resolved_portals]
    if _missing:
        raise session_required_problem(workflow_id, [s["source_system"] for s in _missing])


# ── 8. Run inputs (server-authoritative chain) ───────────────────────────────

def build_run_inputs(
    inputs: dict,
    tenant_id: str,
    worker_map: dict[str, str],
    *,
    execution_options: dict[str, bool],
    param_clock: dict | None = None, principal: Any = None,
) -> tuple[dict, dict]:
    """Return ``(run_inputs, record_inputs)``.

    R-03: the chain is server-authoritative — overwrite any FE-supplied value
    with the identity-derived tenant so a persisted/downstream `chain` can never
    diverge from the caller's actual tenant. (The security path already uses
    `_run_chain`; this keeps the run record consistent too.)

    The persisted run record must reflect what actually ran (the authoritative
    chain), not the raw FE value — otherwise a forensic reader could see a
    `chain` that diverges from the tenant the run executed under. Persist the
    corrected inputs but without the internal binding keys (those are runtime
    wiring, not user inputs, and `_session_worker_map` can be large/sensitive).

    ``_execution_options`` and ``SERVER_OWNED_RUN_INPUT_KEYS`` (BYOT actor, run-start
    wiring) are server-owned: callers cannot smuggle them through ``inputs``. The already validated option model is copied into both
    snapshots so persistence, Temporal retries and in-process execution observe
    the same decision.

    ``_param_clock`` (MAP-1) is server-owned too: any client value is dropped and
    the run-start clock (:func:`assert_recording_params`) is frozen into BOTH, so a
    retry or a re-run of this shift resolves "last month" exactly as it first did."""
    from ..runtime.run_param_check import PARAM_CLOCK_KEY
    from ..runtime.session_runner_gate import SERVER_OWNED_RUN_INPUT_KEYS as owned
    from ..runtime.session_runner_gate import initiator_identity_inputs
    run_inputs = {k: v for k, v in inputs.items() if k not in owned and k != PARAM_CLOCK_KEY}
    run_inputs.update(initiator_identity_inputs(principal))  # employee code, AD-22 hr-07-fptshop
    if param_clock:
        run_inputs[PARAM_CLOCK_KEY] = dict(param_clock)
    run_inputs["chain"] = tenant_id
    run_inputs["_execution_options"] = dict(execution_options)
    record_inputs = dict(run_inputs)
    record_inputs["_execution_options"] = dict(execution_options)
    # Stage 3I / R-11: the run's chain ALWAYS (per-chain runtime credential; the recording
    # replay gate scopes to it) — also with no session yet, so that step asks for a login.
    run_inputs["_run_chain"] = tenant_id
    if worker_map:  # Stage 3E: which worker identity each fetch reads its session as.
        run_inputs["_session_worker_map"] = worker_map
    return run_inputs, record_inputs
