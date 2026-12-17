"""``POST /runs`` — the run-start flow (moved out of ``routes_runs.start_run``).

Spec run-rerun D-4: the body of ``start_run`` moved here VERBATIM (same gate order, same
problems, same dispatch) so the route stays inside its 400-LOC budget while the one
``rerun_of`` branch is added (D-1, D-3, D-7). ``routes_runs.start_run`` is now a thin
wrapper. The shared accessors (``_get_store`` / ``_get_temporal_client`` /
``_get_executor``) and the gate / dispatch services are still resolved THROUGH
``routes_runs`` at request time, so every existing monkeypatch on that module (and on
``start_service`` / ``dispatch_service``) keeps taking effect.

Also home of :func:`assert_input_objects_exist` (spec run-rerun D-6, R-7): every run
whose inputs name tenant file objects checks they still exist BEFORE a run row — a file
past its retention fails here on its input (422 ``file_missing``), not deep in a worker.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from prometheus_client import Counter

from .config import WORKSPACE_DIR
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.routes_runs")

RUN_INPUT_OBJECT_CHECK_TOTAL = Counter(
    "agentos_run_input_object_check_total",
    "Run-start existence checks of input file objects by outcome",
    ["outcome"],  # ok | missing | error
)
FILE_MISSING_MSG = "Tệp của ca trước không còn — chọn lại tệp."
#: S3 error codes that mean "no such object" (any other error is the store's, not the file's).
_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})


def _s3_client():
    """The shared metered S3 client (``services.infra.s3_client`` via ``activities._s3``)."""
    from services.runtime.activities._s3 import _client

    return _client()


def assert_input_objects_exist(inputs: dict | None, tenant_id: str) -> None:
    """Each tenant object key a run input names must still exist (HEAD) — refused BEFORE
    any run row with HTTP 422 per missing input, shaped like the recording-param errors
    (``type: param_invalid``, ``reason: file_missing``, ``key`` = the input). An S3 error
    other than not-found ⇒ 503 ``DEPENDENCY_UNAVAILABLE`` (never guessed either way).
    No-op when S3 is not configured (dev / in-process: the host reads local paths)."""
    from services.api.config import get_s3_bucket, get_s3_bucket_if_set, get_s3_endpoint

    from ._run_rerun_service import file_keys

    if not (get_s3_endpoint() and get_s3_bucket_if_set()):
        return
    wanted = [(name, key) for name, value in (inputs or {}).items()
              for key in file_keys(value)]
    if not wanted:
        return
    client, bucket = _s3_client(), get_s3_bucket()
    missing: list[str] = []
    for name, key in wanted:
        try:
            client.head_object(Bucket=bucket, Key=key.lstrip("/"))
            RUN_INPUT_OBJECT_CHECK_TOTAL.labels("ok").inc()
        except Exception as exc:  # noqa: BLE001 — classified below; unknown ⇒ 503, re-raised
            code = str(((getattr(exc, "response", None) or {}).get("Error") or {}).get("Code"))
            if code not in _NOT_FOUND_CODES:
                RUN_INPUT_OBJECT_CHECK_TOTAL.labels("error").inc()
                logger.error("run start: object check failed for input %r (tenant %s): %s",
                             name, tenant_id, type(exc).__name__)
                raise workflow_problem(
                    "DEPENDENCY_UNAVAILABLE",
                    detail="Không kiểm tra được tệp đầu vào trong kho lưu trữ.",
                    detail_en="The input files could not be checked in the object store.",
                    resolution="Thử lại sau ít phút.", resolution_en="Try again shortly.",
                    scope="run", phase="start") from exc
            RUN_INPUT_OBJECT_CHECK_TOTAL.labels("missing").inc()
            if name not in missing:
                missing.append(name)
    if missing:
        logger.warning("run start refused: input file(s) gone for %s (tenant %s)",
                       missing, tenant_id)
        raise HTTPException(422, [
            {"loc": ["body", "inputs", name], "msg": FILE_MISSING_MSG,
             "type": "param_invalid", "key": name, "reason": "file_missing"}
            for name in missing])


def assert_may_run_source_draft(cur, wf_data: dict, defn: Any, version_id: str | None,
                                p) -> None:
    """R-8 (spec ``workflow-create-api``): a run pinned to a DRAFT (snapshot row) of a
    workflow created from source (``_source_pack``) is its owner's test run — anybody
    else, admins aside, is refused (403) before a run row exists; raised inside the pin's
    transaction, so a snapshot that pin just wrote is rolled back too. Every other run —
    any published version, any workflow without the stamp — is not looked at."""
    from ..runtime.workflow_versions import is_draft_version
    from ._workflows_lifecycle_state import can_write, owner_of
    from ._workflows_source_publish import carries_source_pack

    if not carries_source_pack(defn) or not is_draft_version(cur, version_id):
        return
    if can_write(wf_data, p.username, is_admin=p.is_admin):
        return
    logger.warning("run start denied: draft %s of %s is its owner's test run (actor=%s)",
                   version_id, wf_data.get("id"), p.username)
    raise workflow_problem(
        "PERMISSION_DENIED",
        detail=(f"Bản nháp của quy trình chỉ chủ sở hữu ({owner_of(wf_data) or 'không rõ'}) "
                "hoặc quản trị viên chạy thử được."),
        detail_en="Only the workflow's owner or an admin may run its draft.",
        resolution="Nhờ chủ quy trình chạy thử, hoặc chạy bản đã publish.",
        resolution_en="Ask the owner to run the test, or run the published version.",
        scope="run", phase="start", resource_id=str(wf_data.get("id") or ""),
        extensions={"reason": "draft_owner_only", "workflow_version_id": version_id})


async def start_run_flow(req, p, creds: Any) -> dict:
    """The ``POST /runs`` body (see module docstring). ``req.rerun_of`` (optional): the
    finished run this one re-runs — its access gate (D-3), its frozen parameter clock and a
    server-owned ``_rerun_of`` stamp + ``run.rerun_requested`` audit (D-7, R-8)."""
    from . import routes_runs as rr
    from . import _run_dispatch_service as dispatch_service
    from . import _run_rerun_service as rerun
    from . import _run_start_service as start_service
    from ..runtime.session_runner_gate import RERUN_OF_INPUT_KEY

    store = rr._get_store()
    # Tenant is the hard isolation boundary — resolve fail-closed up-front and
    # scope the workflow lookup so a user can only start a run against a workflow
    # their own tenant owns (see ``resolve_workflow_for_run``).
    from .auth import tenant_of

    _tid = tenant_of(p)
    wf_data = start_service.resolve_workflow_for_run(store, req.workflow_id, _tid, principal=p)

    # R-09 pre-flight: every login session must still be live (fail fast, owner alerted).
    _defn = start_service.parse_definition(wf_data)

    # spec run-rerun: the source run is gated like GET /runs/{id} BEFORE any other check.
    _source = (rerun.load_rerun_source(store, req.rerun_of, p, workflow_id=req.workflow_id)
               if req.rerun_of else None)
    _rerun_at = rerun.rerun_clock(_source) if _source else None
    # the run form's inputs (incl. recording runtime params) decide mode + dropped_inputs
    _served = await rerun.served_definition(req.workflow_id, p) if _source else None
    _mode = rerun.rerun_mode(req.inputs, _source, _served) if _source else None

    from ._dataset_read_access import assert_raw_dataset_access
    assert_raw_dataset_access(p, _defn)
    req.inputs = start_service.typed_inputs(_defn, req.inputs, store=store, tenant_id=_tid)
    # R-2 fail-loud gate: refuse to run a workflow that has NO executable steps.
    start_service.assert_workflow_runnable(_defn, req.workflow_id)
    start_service.assert_credentials_ready(store, wf_data, _defn, _tid, req.workflow_id,
                                           idp=p.identity_provider,
                                           inputs=req.inputs or {})

    start_service.assert_input_date_ranges(req.inputs or {}, req.workflow_id)
    _clock = start_service.assert_recording_params(store, _defn, req.inputs, _tid,
                                                   workflow_id=req.workflow_id, at=_rerun_at)
    start_service.assert_input_object_keys_in_tenant(req.inputs or {}, _tid)
    assert_input_objects_exist(req.inputs or {}, _tid)  # R-7: every run, before a row

    from ..runtime.session_vault import SessionVault

    _vault = SessionVault()
    # Package 2B: the typed keyed session gate. Refuses with 409 problem+json
    # (SESSION_EXPIRED / SESSION_NOT_READY + top-level ``session_outcomes[]``) HERE —
    # before ``store.create_run``, before ``client.start_workflow`` and before the
    # in-process DAG dispatch further down, so a blocked submission leaves no run row.
    await start_service.assert_sessions_live(
        _vault,
        store,
        req.inputs,
        _defn,
        tenant_id=_tid,
        workflow_id=req.workflow_id,
        workflow_name=str(wf_data.get("name") or req.workflow_id), initiator=p.username,
    )

    # R-03 live_fetch cutover: bind referenced fetch sessions to their per-portal
    # skill (owner-authorized) and pass the key→skill map into the run so each
    # fetch activity reads its session via the service-principal endpoint.
    _bound_keys: list[str] = []
    _skill_map = start_service.bind_run_sessions(
        store,
        _vault,
        req.inputs,
        _defn,
        initiator=p.username,
        tenant_id=_tid,
        is_admin=p.is_admin,
        workflow_id=req.workflow_id,
        out_bound=_bound_keys,
    )

    # Issue #8 Defect B fail-fast: a required portal session with no bound, live
    # session for its portal must be refused BEFORE dispatch (guard-aware).
    start_service.assert_required_sessions_bound(
        _defn, req.inputs, _bound_keys, req.workflow_id, store=store,
        tenant_id=_tid, initiator=p.username)

    run_inputs, record_inputs = start_service.build_run_inputs(
        req.inputs,
        _tid,
        _skill_map, principal=p,
        execution_options=req.execution_options.model_dump(mode="json"), param_clock=_clock,
    )
    if _source is not None:  # D-7: the server's link to the old run (client value dropped)
        run_inputs[RERUN_OF_INPUT_KEY] = record_inputs[RERUN_OF_INPUT_KEY] = req.rerun_of
    from ..runtime.devices.origin import origin_inputs  # the machine it is started from (#3325)
    _origin = origin_inputs(store, tenant_id=_tid, user_sub=p.username)
    run_inputs.update(_origin)
    record_inputs.update(_origin)

    def _respond(run_id: str, version_id: Any) -> dict:
        out = {"run_id": run_id, "workflow_version_id": version_id}
        if _source is not None:
            _, dropped = rerun.user_inputs(rerun.stored_inputs(_source), _served)
            store.audit(actor=p.username, event_type="run.rerun_requested", run_id=run_id,
                        payload={"run_id": run_id, "rerun_of": req.rerun_of, "mode": _mode,
                                 "dropped_inputs": dropped})
            out["dropped_inputs"] = dropped
        return out

    # R-21/T-26: pin BEFORE dispatch — an unknown explicit version ⇒ 404 with NO run row;
    # the response names the exact version this shift runs (``Run.workflow_version_id``).
    from ..runtime.workflow_versions import PublishRefused
    from ..runtime.workflow_versions.store import VersionNotFound, pin_for_request
    try:
        with store._conn() as _c:
            version_id, _ = pin_for_request(_c.cursor(), req.workflow_id,
                                            req.workflow_version_id)
            assert_may_run_source_draft(_c.cursor(), wf_data, _defn, version_id, p)
    except (VersionNotFound, PublishRefused) as exc:
        raise start_service.pin_problem(exc, req.workflow_id) from exc
    client = await rr._get_temporal_client()
    if client is not None:
        # ``create_run`` stamps BOTH version columns from the pinned row (no invented one).
        run_id = store.create_run(
            workflow_id=req.workflow_id,
            workflow_version="",
            inputs=record_inputs,
            workspace=str(WORKSPACE_DIR / "temporal"),
            initiator=p.username,
            workflow_version_id=version_id,
        )
        await dispatch_service.persist_sources_or_fail(store, run_id, run_inputs)
        try:  # a vault failure fails the run here, before Temporal starts it
            workflow_inputs = {**run_inputs, "initiator": p.username, "run_id": run_id,
                               **dispatch_service.vault_requester_token(
                                   _vault, _defn, wf_data, creds, _tid, run_id, p.username)}
            await client.start_workflow(
                "RunWorkflow",
                args=[run_id, req.workflow_id, workflow_inputs],
                id=run_id,
                task_queue="agentos-default",
            )
        except Exception as exc:
            store.set_run_status(run_id, "failed", error=str(exc))
            raise HTTPException(500, f"failed to start workflow: {exc}")
        return _respond(run_id, version_id)

    # client is None — Temporal unavailable: fail loud in prod (raises), otherwise
    # warn and fall through to the NON-DURABLE in-process executor (dev only).
    dispatch_service.refuse_or_warn_temporal_unavailable(req.workflow_id)

    run_id = await dispatch_service.start_in_process_run(
        rr._get_executor(),
        wf_data,
        run_inputs,
        workflow_id=req.workflow_id,
        initiator=p.username,
    )
    # The dev lane mints its run inside the executor (which pins per policy); read the
    # pin back so BOTH lanes return the SAME response shape.
    return _respond(run_id, (store.get_run(run_id) or {}).get("workflow_version_id"))
