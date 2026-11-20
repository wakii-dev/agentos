"""FastAPI app — bootstrap, lifecycle, middleware, router assembly.

Thin entrypoint (P7a): the inline route handlers were extracted into cohesive
``routes_*.py`` routers (auth, uploads, approvals, audit/inbox, policies, internal,
streams). The import-time boot wiring (OTel, lazy migrations + seeds, registry
seeds) and the approval-signal reconciler live in ``_app_bootstrap.py``. What stays
here is genuinely the assembly: Store/Executor singletons, the Temporal client, the
shared approval signal-delivery helpers (test- and reconciler-pinned), lifespan,
middleware, the trivial liveness probes, and the router include block.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .config import (
    WORKSPACE_DIR,
    get_cors_allowed_origins,
    get_db_url,
    get_require_temporal,
    get_temporal_host,
    get_temporal_namespace,
    settings,
)
from .config_environments import api_docs_kwargs
from ._app_bootstrap import (
    bootstrap_store,
    include_v3_routers,
    init_otel,
    install_funnel_metrics,
    seed_registries,
    signal_reconciler_loop,
    sort_routes_static_first,
)
from ..runtime import Executor, Store
from ..runtime.bus import bus
from ..runtime.observability import span
from ..runtime.store_boot import boot_step, boot_step_begin, boot_step_end, store_with_retry
from ..infra.log_center import configure_logging

configure_logging("api")  # stdout + Log Center when enabled (#1865)
logger = logging.getLogger("agentos.api")


init_otel()

# ── Singleton wiring ────────────────────────────────────────────────────────
_db_target = get_db_url() or None
if not _db_target:
    raise SystemExit("AGENTOS_DB_URL must be set. Format: postgresql://<user>:<password>@<host>:5432/<database>")


# Bounded, jittered backoff on a TRANSIENT PG outage — ONE helper shared with the worker (P1-C).
_store = store_with_retry(_db_target, store_factory=Store)

bootstrap_store(_store)  # migrations (fail-loud) + SoT / team / pack seeds (fail-safe)

_executor = Executor(_store, WORKSPACE_DIR)
_temporal_client = None


async def _get_temporal_client():
    """Return a cached Temporal client, or ``None`` when Temporal is unavailable.

    Two distinct ``None`` causes — kept observable for operators (gating MR2 item
    B step 3): the host is simply unset (``AGENTOS_TEMPORAL_HOST unset``) vs a
    connect attempt that failed (``Temporal connect failed``). Callers decide the
    policy: with ``get_require_temporal()`` true they fail loud; otherwise they
    fall back to the non-durable in-process executor with a clear warning.
    """
    global _temporal_client
    if _temporal_client is not None:
        return _temporal_client
    if not get_temporal_host():
        logger.info("Temporal client unavailable: AGENTOS_TEMPORAL_HOST unset")
        return None
    try:
        from temporalio.client import Client
        # P0-4: connect on the SAME namespace as the worker (worker.py uses
        # get_temporal_namespace()). Without this the API client lands on
        # "default" while the worker listens on the configured namespace →
        # start_workflow/signal/cancel are orphaned (prod-only, invisible in dev).
        from services.runtime.perf.payload_codec import build_data_converter
        _temporal_client = await Client.connect(
            settings.temporal_host, namespace=get_temporal_namespace(),
            data_converter=build_data_converter(),
        )
        return _temporal_client
    except Exception as exc:
        logger.warning("Temporal connect failed: %s", exc)
        return None


def get_store() -> Store:
    return _store


def get_executor() -> Executor:
    return _executor


# ── Approval signal delivery (shared: /approvals decide route + reconciler) ──
# These stay in app.py: the lifespan reconciler (in _app_bootstrap) and the
# extracted /approvals/{id}/decide route both drive them, and the app-level
# no-wedge tests monkeypatch them as ``services.api.app`` attributes.
async def _deliver_approval_signal(
    approval_id: str, appr: dict, status: str | None, decided_by: str,
    comment: str | None, reason_category: str | None, reason_note: str | None,
    result: dict | None = None,
) -> dict:
    """Deliver (or RE-deliver) the terminal ``approve`` signal to the run's
    durable workflow — the shared signal-delivery path for both a FRESH terminal
    decision and an idempotent re-delivery of an ALREADY-terminal one (MR-F /
    P1-7 no-wedge).

    The signal carries the TERMINAL status so the workflow/bus consumer dispatches
    on the quorum outcome (not an individual vote). Re-delivery is safe because the
    workflow re-confirms terminal with the store (the single source of truth)
    before resuming, so a duplicate signal is a no-op. The fail-loud R1 behaviour
    for the genuine missing-Temporal-in-prod case is preserved: when Temporal is
    REQUIRED but unavailable we 503 so the operator sees the outage (a transient
    Temporal blip that still has a reachable client is logged + retryable)."""
    payload = {"approval_id": approval_id, "status": status,
               "decided_by": decided_by, "comment": comment,
               "terminal": True,
               "reason_category": reason_category, "reason_note": reason_note}
    run_id = appr.get("run_id")
    client = await _get_temporal_client()
    if client is not None and run_id:
        try:
            await _signal_workflow_approve(client, run_id, payload)
        except Exception as exc:
            # MR-L / P1-7 (no-wedge recovery). The DB row is ALREADY terminal but
            # the durable approve-signal delivery RAISED (a transient Temporal
            # blip / lost handle). The OLD code only logged a warning and returned
            # 200 → the run stayed awaiting_approval FOREVER. Now: mark the row
            # signal_pending so the background reconciler re-delivers, and in prod
            # (require_temporal) fail LOUD with a queued-for-retry 503 so the
            # operator sees the outage instead of a false success. The re-delivery
            # is idempotent — the workflow re-confirms terminal with the store
            # (approval_is_terminal) before resuming, so a duplicate signal is a
            # safe no-op.
            logger.warning("Temporal approval signal failed for run %s: %s", run_id, exc)
            _store.mark_signal_pending(approval_id, error=str(exc))
            # Observability: record WHY the signal failed (and that it is queued)
            # so an operator inspecting a wedged run — or the reconciler's history —
            # can see the cause, not just a silent pending flag. Best-effort: the
            # recovery (pending flag + 503) must not depend on the audit succeeding.
            try:
                _store.audit(run_id=run_id, event_type="approval.signal_failed",
                             payload={"approval_id": approval_id, "queued": True,
                                      "error": str(exc)})
            except Exception as audit_exc:  # noqa: BLE001 — audit is best-effort
                logger.warning("approval.signal_failed audit failed for %s: %s",
                               approval_id, audit_exc)
            if get_require_temporal():
                raise HTTPException(503, {
                    "error": "SIGNAL_QUEUED",
                    "message": "durable workflow engine signal failed; queued for retry",
                })
        else:
            _store.mark_signal_delivered(approval_id)
    elif client is None and run_id:
        # Gating MR2 item B step 4: the run's workflow lives in Temporal but the
        # client is unavailable. In prod (require_temporal) the approve signal
        # would silently never reach the workflow — the run would hang forever
        # awaiting approval. Queue it for the reconciler + fail loud so the
        # operator sees the outage; the in-process bus.signal below only serves
        # dev in-process runs.
        if get_require_temporal():
            _host = get_temporal_host()
            _cause = "AGENTOS_TEMPORAL_HOST unset" if not _host else "Temporal connect failed"
            logger.error(
                "Approval signal cannot reach durable workflow %s: Temporal "
                "unavailable (%s) and AGENTOS_REQUIRE_TEMPORAL is set",
                run_id, _cause)
            _store.mark_signal_pending(approval_id, error=_cause)
            try:
                _store.audit(run_id=run_id, event_type="approval.signal_failed",
                             payload={"approval_id": approval_id, "queued": True,
                                      "error": _cause})
            except Exception as audit_exc:  # noqa: BLE001 — audit is best-effort
                logger.warning("approval.signal_failed audit failed for %s: %s",
                               approval_id, audit_exc)
            raise HTTPException(503, {
                "error": "SIGNAL_QUEUED",
                "message": "durable workflow engine signal failed; queued for retry",
            })
        logger.warning(
            "Temporal unavailable for approval signal of run %s — relying on the "
            "in-process bus (dev only; prod must fail loud)", run_id)
    await bus.signal(f"approval:{approval_id}", payload)
    return result or payload


async def _signal_workflow_approve(client, run_id: str, payload: dict) -> None:
    """Deliver the terminal ``approve`` signal to the run's durable workflow,
    preferring SignalWithStart so a LOST workflow handle is healed (MR-L / P1-7).

    SignalWithStart (``start_workflow(..., start_signal='approve',
    start_signal_args=[payload])``) delivers the signal to the EXISTING execution
    when the workflow id is already running (the normal terminal-decision case),
    and re-creates + signals it when the handle was lost — closing the wedge where
    a vanished workflow can never be resumed. We reconstruct the start args from
    the run record so the heal path can start a faithful ``RunWorkflow`` if needed;
    if the run record is unavailable we fall back to a plain
    ``get_workflow_handle().signal`` (which still resumes a running workflow)."""
    run = None
    try:
        run = _store.get_run(run_id)
    except Exception as exc:  # noqa: BLE001 — fall back to a plain signal below
        logger.debug("run lookup for signal-with-start failed (%s): %s", run_id, exc)
    if run is not None:
        from temporalio.common import (
            WorkflowIDConflictPolicy,
            WorkflowIDReusePolicy,
        )
        workflow_id_def = run.get("workflow_id")
        inputs = dict(run.get("inputs") or {})
        inputs.setdefault("run_id", run_id)
        if run.get("initiator"):
            inputs.setdefault("initiator", run["initiator"])
        # SignalWithStart that NEVER re-runs a completed workflow:
        #   * id_conflict_policy=USE_EXISTING → when the workflow id is STILL
        #     RUNNING (the normal terminal-decision + reconciler case) the signal is
        #     delivered to the EXISTING execution (no new run, no
        #     WorkflowAlreadyStartedError).
        #   * id_reuse_policy=REJECT_DUPLICATE → when the prior execution already
        #     CLOSED, the start is REJECTED (raises) rather than silently launching a
        #     brand-new run of the whole workflow. The raise becomes the caller's
        #     no-wedge recovery path (mark pending / 503) — far safer than
        #     accidentally re-executing a finished run.
        await client.start_workflow(
            "RunWorkflow",
            args=[run_id, workflow_id_def, inputs],
            id=run_id,
            task_queue="agentos-default",
            start_signal="approve",
            start_signal_args=[payload],
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
        )
        return
    # No run record to reconstruct start args — the workflow is (still) running, so
    # a direct signal on its handle resumes it. Raises on a transient RPC failure,
    # which the caller turns into the no-wedge recovery path.
    handle = client.get_workflow_handle(run_id)
    await handle.signal("approve", payload)


# ── App ─────────────────────────────────────────────────────────────────────
@asynccontextmanager
async def _lifespan(_app: "FastAPI"):
    """App lifespan: starts the approval-signal reconciler (MR-L / P1-7) and the
    recording + device GC reapers; on shutdown cancels them and best-effort closes
    the psycopg pool (Phase 2b) — hygiene only, never raises."""
    reconciler_task = asyncio.create_task(signal_reconciler_loop())
    # Idle live-recording GC reaper (multi-user isolation, T-8). No-op when isolation
    # is OFF, so it's always-on + harmless by default.
    from .recording_gc import reaper_loop as _recording_reaper
    recording_gc_task = asyncio.create_task(_recording_reaper())
    from .devices_gc import reaper_loop as _devices_reaper  # TD-0481: device housekeeping
    devices_gc_task = asyncio.create_task(_devices_reaper())
    # Cross-pod SSE fan-out: wire the bus to Redis when REDIS_URL is set so every
    # wizard/run event reaches the pod holding the client's SSE stream (replicas>1).
    # The fail-loud policy lives in the bus module (start_sse_bridge).
    from .sse_bus import start_sse_bridge, stop_sse_bridge
    with boot_step("lifespan.sse_bridge"):
        await start_sse_bridge(logger)
    from ..runtime.ai.redactor_ner import prewarm as _ner_prewarm  # #2327 H-28: not on turn 1
    with boot_step("lifespan.ner_prewarm"):
        await asyncio.to_thread(_ner_prewarm)
    try:
        yield
    finally:
        await stop_sse_bridge(logger)
        for _task, _name in ((reconciler_task, "signal reconciler"),
                             (recording_gc_task, "recording GC reaper"),
                             (devices_gc_task, "devices GC reaper")):
            _task.cancel()
            try:
                await _task
            except asyncio.CancelledError:
                pass
            except Exception as exc:  # noqa: BLE001 — teardown of the task must not raise
                logger.warning("%s shutdown error: %s", _name, exc)
        try:
            from ..runtime.db_pool import close_all_pools
            close_all_pools()
        except Exception as exc:  # never let teardown raise
            logger.warning("DB pool shutdown cleanup failed: %s", exc)


app = FastAPI(title="HO AgentOS API", version="0.1.0", lifespan=_lifespan, **api_docs_kwargs())

from .error_handlers import register_error_handlers  # noqa: E402

register_error_handlers(app)

try:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    FastAPIInstrumentor.instrument_app(app)
except ImportError:
    pass
except Exception as exc:
    logger.warning("FastAPIInstrumentor attach failed: %s", exc)

try:
    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
except ImportError:
    pass

_cors_origins = get_cors_allowed_origins()
app.add_middleware(CORSMiddleware, allow_origins=_cors_origins,
    allow_credentials=True, allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-Id", "Accept", "Accept-Language"])


class _TraceMiddleware:
    """Pure-ASGI request-tracing middleware.

    Deliberately NOT a Starlette ``BaseHTTPMiddleware`` (``@app.middleware("http")``):
    BaseHTTPMiddleware buffers the response and is incompatible with long-lived
    SSE (``EventSourceResponse``) — on client disconnect it raises
    ``RuntimeError: No response returned``, which surfaced as api crashes under
    concurrent ``/runs/stream`` + ``/approvals/stream`` load (the wedged worker
    then missed the liveness probe and got SIGKILL'd, exit 137). A pure-ASGI
    middleware passes streaming responses straight through, so SSE works and
    ``/health`` stays responsive. The span is a no-op when OTel has no endpoint."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        with span("agentos.api.request",
                  method=scope.get("method", ""), path=scope.get("path", "")):
            await self.app(scope, receive, send)


app.add_middleware(_TraceMiddleware)


# ── Health (trivial liveness probes — kept inline) ──────────────────────────
@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


# ── Include routers ─────────────────────────────────────────────────────────
_routers_started = boot_step_begin("routers")  # import + include (heavy imports)
from . import routes_ai, routes_recording, routes_recording_library, routes_workflows, routes_workflows_schedule, routes_runs, routes_runs_views, routes_ws_tickets  # noqa: E402
from . import routes_runs_reports  # noqa: E402 — read/reporting run views split out of routes_runs_views (TD-0058)
from . import routes_workers, routes_sessions, routes_tasks, routes_portal_catalog, routes_runtime_sessions, routes_inbox, routes_builder  # noqa: E402
from . import (  # noqa: E402 — session routers split out of routes_sessions (MR394 2A.1)
    routes_sessions_probe,
    routes_sessions_bindings,
    routes_sessions_ws,
)
# MR394 package 2B operation 4 — the session remediation (repair descriptor) routes.
from . import routes_session_remediations  # noqa: E402
from . import routes_notification, routes_diagnostic, routes_builder_v3  # noqa: E402
from . import routes_marketplace, routes_onboarding, routes_teams, routes_teams_directives  # noqa: E402
from . import routes_teams_chat, routes_intake, routes_dataset  # noqa: E402
from . import (  # noqa: E402 — teams wizard routers split out of routes_teams (P6c-BE)
    routes_teams_drafts,
    routes_teams_propose,
    routes_teams_trial,
    routes_teams_activate,
    routes_teams_specs, routes_teams_activity_config,
)
from . import (  # noqa: E402 — inline route handlers extracted out of app.py (P7a)
    routes_auth,
    routes_uploads,
    routes_approvals,
    routes_audit_inbox,
    routes_policies,
    routes_internal,
    routes_streams,
)
from . import routes_metrics  # noqa: E402
from . import routes_runs_cross_domain  # noqa: E402
from . import routes_diagnosis  # noqa: E402
from . import routes_goals  # noqa: E402
from . import routes_mcp, routes_skill_type_proposals  # noqa: E402
from . import routes_domain_pack_review  # noqa: E402
from . import routes_tenants  # noqa: E402
from . import routes_workers_admin  # noqa: E402
from . import routes_domains  # noqa: E402
from . import routes_admin_flags  # noqa: E402
from . import routes_rbac  # noqa: E402
from . import routes_admin_users  # noqa: E402
from . import routes_departments  # noqa: E402
from . import routes_registry_admin  # noqa: E402
from . import routes_admin_policies  # noqa: E402
# KB policy chatbot (spec kb-policy-chatbot T-6/T-21): Q&A + KB admin + FAQ edit screen.
from . import routes_kb_chat  # noqa: E402
from . import routes_kb_admin  # noqa: E402
from . import routes_kb_faq  # noqa: E402
# Tail routers (admin analyzer, /me) + /v2 BFF facade → _v2_bootstrap (app.py LOC budget).
# include_tail_routers already imports + includes routes_admin_analyzer (teams-unified-flow R-14)
# and routes_me, so no separate import is needed here.
from ._v2_bootstrap import include_tail_routers  # noqa: E402


app.include_router(routes_ai.router)
app.include_router(routes_recording.router)
app.include_router(routes_recording_library.router)
app.include_router(routes_workflows.router)
app.include_router(routes_workflows_schedule.router)
app.include_router(routes_runs.router)
app.include_router(routes_runs_views.router)
# TD-0058 — read/reporting run views (contributions, worker-work, audit) split out of
# routes_runs_views; included right after the owner so the specificity sort keeps the
# identical registered-path set (same paths, no prefix change).
app.include_router(routes_runs_reports.router)
app.include_router(routes_workers.router)
from . import routes_org_chart  # noqa: E402
app.include_router(routes_org_chart.router)
app.include_router(routes_sessions.router)
# Split siblings of routes_sessions (MR394 2A.1) — included right after the owner so
# the registration order (hence the specificity sort below) matches the single router.
app.include_router(routes_sessions_probe.router)
app.include_router(routes_sessions_bindings.router)
app.include_router(routes_sessions_ws.router)
app.include_router(routes_ws_tickets.router)  # TD-0148 WS-ticket mint endpoints (extracted)
app.include_router(routes_session_remediations.router)
app.include_router(routes_tasks.router)
app.include_router(routes_portal_catalog.router)
app.include_router(routes_runtime_sessions.router)  # runtime session read/write (HR-07b AD-9)
app.include_router(routes_inbox.router)
app.include_router(routes_builder.router)
app.include_router(routes_notification.router)
app.include_router(routes_diagnostic.router)
app.include_router(routes_builder_v3.router)
app.include_router(routes_marketplace.router)
app.include_router(routes_onboarding.router)
app.include_router(routes_teams.router)
app.include_router(routes_teams_drafts.router)
app.include_router(routes_teams_propose.router)
app.include_router(routes_teams_trial.router)
app.include_router(routes_teams_activate.router)
app.include_router(routes_teams_specs.router)
app.include_router(routes_teams_activity_config.router)
app.include_router(routes_teams_directives.router)
app.include_router(routes_teams_chat.router)
app.include_router(routes_intake.router)
app.include_router(routes_dataset.router)  # dataset config-time verify (dataset-persist-activity DT-7)
app.include_router(routes_auth.router)
app.include_router(routes_uploads.router)
app.include_router(routes_approvals.router)
app.include_router(routes_audit_inbox.router)
app.include_router(routes_policies.router)
app.include_router(routes_internal.router)
app.include_router(routes_streams.router)
app.include_router(routes_metrics.router)
app.include_router(routes_runs_cross_domain.router)
app.include_router(routes_diagnosis.router)
app.include_router(routes_goals.router)
app.include_router(routes_mcp.router)
app.include_router(routes_skill_type_proposals.router)
app.include_router(routes_domain_pack_review.router)
app.include_router(routes_tenants.router)
app.include_router(routes_workers_admin.router)
app.include_router(routes_domains.router)
app.include_router(routes_admin_flags.router)
app.include_router(routes_rbac.router)
app.include_router(routes_admin_users.router)
app.include_router(routes_departments.router)
app.include_router(routes_registry_admin.router)
app.include_router(routes_admin_policies.router)
app.include_router(routes_kb_chat.router)
app.include_router(routes_kb_admin.router)
app.include_router(routes_kb_faq.router)
include_tail_routers(app)
# v3 chặng 1 — skills (T-27) · issues (T-29) · intent (T-15); in _app_bootstrap
# for the app.py LOC budget, like include_tail_routers above.
include_v3_routers(app)
boot_step_end("routers", _routers_started)
# Post-include boot seeds (tool catalog, base-skill_type metadata overlay, worker
# roster) — extracted to ``_app_bootstrap.seed_registries`` in P7a. Same ordering
# (after the routers are registered), same fail-safe semantics.
seed_registries(_store)
# Product-funnel series on /metrics (R-29 / T-40) — queried behind a TTL cache.
install_funnel_metrics(get_store)

# Route ordering: static paths before parameterised ones (helper in _app_bootstrap).
sort_routes_static_first(app)
