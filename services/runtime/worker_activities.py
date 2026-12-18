"""Temporal activity wrapping and worker-local execution dependencies.

Connects to Temporal at $AGENTOS_TEMPORAL_HOST, registers the RunWorkflow
and all activities from the activity registry, runs on task queue
``agentos-default``.
"""
from __future__ import annotations

import logging
from typing import Any


logger = logging.getLogger("agentos.worker")

# R-4: the memory-heavy KB activities share ONE bounded pool per process.
from . import step_waits  # noqa: E402
from .activity_slots import (  # noqa: E402 — re-exported for callers/tests
    MEMORY_BOUND_ACTIVITIES,
    _memory_bounded,
    _memory_slot,  # noqa: F401 — re-exported (tests read the live limit)
)


def _connect_memory(dsn: str):
    """Open a dict-row psycopg connection for the memory store (test seam).

    Isolated so tests can monkeypatch it.
    """
    from psycopg.rows import dict_row

    from services.runtime.db_pool import direct_connect

    return direct_connect(dsn, row_factory=dict_row)


def _resolve_tenant_and_memory(store: Any, run_id: str):
    """Resolve the run's tenant + build a :class:`TypedMemoryStore` (best-effort).

    Returns ``(tenant_id, mem, mem_conn)``. Memory is enrichment, never a hard
    dependency of the worker contract — so ANY failure (flag off, no tenant on the
    run, DB unreachable, missing table) degrades to ``(None, None, None)`` and the
    run proceeds without recall/record. ``mem_conn`` is returned so the caller can
    close it after the invocation (one dedicated conn per memory-bearing activity).
    """
    from services.api.config import get_memory_runtime_enabled

    # Global gate (no tenant in scope yet) — fast path off when memory is disabled
    # process-wide via env/Settings (config-sot P3).
    if not get_memory_runtime_enabled():
        return None, None, None
    mem_conn = None
    try:
        from services.runtime.memory.typed_store import TypedMemoryStore

        mem_conn = _connect_memory(store.dsn)
        with mem_conn.cursor() as cur:
            cur.execute("SELECT tenant_id FROM runs WHERE run_id=%s", (run_id,))
            row = cur.fetchone()
        tenant_id = None
        if row is not None:
            tenant_id = row["tenant_id"] if isinstance(row, dict) else row[0]
        if not tenant_id:
            mem_conn.close()
            return None, None, None
        # Per-tenant gate (config-sot P3): a tenant may disable memory via the
        # memory.runtime_enabled override even when it is globally enabled.
        if not get_memory_runtime_enabled(tenant_id=tenant_id):
            mem_conn.close()
            return None, None, None
        return tenant_id, TypedMemoryStore(mem_conn, tenant_id), mem_conn
    except Exception as exc:  # noqa: BLE001 - memory is best-effort enrichment, must NEVER fail a run
        logger.warning("memory store init skipped (run=%s): %s", run_id, exc)
        if mem_conn is not None:
            try:
                mem_conn.close()
            except Exception:  # noqa: BLE001 - cleanup; original error already logged
                pass
        return None, None, None


def _finalize_worker_result(result: Any, store: Any, *, run_id: str | None,
                           task_id: str, activity_name: str) -> dict:
    """Inspect an :class:`WorkerResult` and convert a failure into a real activity
    failure (issue #8 Defect A — stop swallowing).

    The WorkerRuntime contract NEVER raises: a thrown adapter becomes an
    ``WorkerResult(status="failed", error=...)``. Returning ``result.output or {}``
    unconditionally (as the worker used to) makes the Temporal activity SUCCEED on
    that failure — the workflow body then proceeds with empty vars and the run
    finishes "succeeded" with garbage or dies later on an unrelated error, with the
    real cause buried only in the worker log + ``worker_invocations.error_code``.

    On a terminal failure (``failed``/``blocked``) this raises
    :class:`temporalio.exceptions.ApplicationError` so the activity genuinely fails.
    ``ApplicationError`` carries an ``error_code``-derived ``type`` so the existing
    ``RetryPolicy`` still applies — a ``ValueError``/``PermissionError`` surfaced as
    a non-retryable type fails fast, transient errors retry. (This wrapper runs
    OUTSIDE the workflow sandbox, so it does not affect replay determinism and needs
    no ``workflow.patched`` gate.)

    MR-M / P3-2: the failed ``run_steps`` row is NO LONGER written here — the caller
    (``_wrapped``) owns the SINGLE per-outcome run_steps write (succeeded XOR
    failed) so the failed row is written exactly once (this function used to write a
    second failed row, double-writing). This is now a pure raise-on-failure /
    return-output-on-success converter.

    A non-failure result returns ``result.output or {}`` exactly as before.
    ``_record_invocation_finish`` has already run inside ``invoke`` — left as-is.
    """
    from temporalio.exceptions import ApplicationError

    status = getattr(result, "status", None)
    if status in ("failed", "blocked"):
        err = result.error or "worker failed"
        # error_code → ApplicationError.type so the RetryPolicy's
        # non_retryable_error_types (ValueError/PermissionError) still applies.
        # WorkerRuntime.invoke sets error_code=type(exc).__name__ when an adapter
        # raises, so a ValueError-/PermissionError-throwing fetch activity yields
        # ApplicationError.type in {"ValueError","PermissionError"} (non-retryable);
        # a runtime-internal failure with no captured class falls back to
        # "WorkerFailed" (retryable per the fetch RetryPolicy). These error_code
        # strings MUST stay in lockstep with workflow.py's
        # non_retryable_error_types.
        raise ApplicationError(err, type=(result.error_code or "WorkerFailed"))
    from .specs.run_skill_spec_exec import jsonsafe_outputs
    return jsonsafe_outputs(result.output or {}, run_id=run_id, step_id=task_id)


def _prewarm_heavy_imports() -> None:
    """Eager-import the heavy activity dependency graph at worker STARTUP.

    Root cause (UC10 Stage-4 live RCA): the data activities lazy-import their heavy
    dependencies INSIDE the async activity body — e.g. ``transform_cqt`` does
    ``from services.runtime.preview import …`` → pandas/openpyxl, and the worker
    runtime pulls in the tools registry + spec engine. On a FRESH worker the FIRST
    such import is a ~60s cold cascade that runs SYNCHRONOUSLY on the event loop
    (before the first ``await``), starving the ``/health`` coroutine past the
    liveness grace → the kubelet SIGKILLs the pod (exit 137) → it restarts → the
    next worker hits the same storm on its first activity → the run never gets past
    its first data step.

    Warming the import cache HERE (at startup, inside the k8s ``startupProbe`` grace
    window — see infra/helm/agentos-worker) makes every later in-coroutine import a
    cache hit (instant), so the runtime event loop is never blocked and liveness
    stays green. Best-effort per module: a prewarm miss simply falls back to the
    original lazy import at runtime (no behaviour change, never crash-loops boot).
    """
    import importlib
    import time as _time

    _HEAVY_MODULES = (
        # Data libs (the dominant cold-import cost).
        "pandas", "openpyxl", "boto3",
        # Transform readers (pandas) + S3 materialization seam.
        "services.runtime.preview",
        "services.runtime.activities._s3",
        # Worker-runtime graph pulled in on the first invoke (the observed storm:
        # tools registry + the sandboxed expr/spec engine).
        "services.runtime.tools.registry",
        "services.runtime.specs.expr_engine",
        "services.runtime.specs.run_skill_spec_exec",
        # Tax-reconciliation domain (transform → detect → reconcile → report).
        "services.domain.tax_reconciliation.chains",
        "services.domain.tax_reconciliation.detectors",
        "services.domain.tax_reconciliation.reconciler",
        "services.domain.tax_reconciliation.reports",
    )
    t0 = _time.perf_counter()
    ok = 0
    for mod in _HEAVY_MODULES:
        try:
            importlib.import_module(mod)
            ok += 1
        except Exception as exc:  # noqa: BLE001 - best-effort; lazy import still works at runtime
            logger.warning("prewarm import %s skipped (lazy fallback): %s", mod, exc)
    # #2327 H-28: the Presidio/spaCy engine is built on first use, not on import — build it
    # here too, so the first redaction (KB ingest, FAQ derive) is not a 3–8 s cold start.
    try:
        from .ai.redactor_ner import prewarm as _ner_prewarm
        _ner_prewarm()
    except Exception as exc:  # noqa: BLE001 - best-effort like the imports; lazy path stays
        logger.warning("prewarm NER engine skipped (lazy fallback): %s", exc)
    logger.info(
        "prewarmed %d/%d heavy modules in %.1fs (prevents runtime cold-import "
        "loop-starvation → liveness SIGKILL)", ok, len(_HEAVY_MODULES),
        _time.perf_counter() - t0)


def all_activities(name_filter=None, *, store=None) -> list:
    """Collect every registered activity as a Temporal-wrapped @activity.defn.

    Each activity wrapper invokes WorkerRuntime.invoke() when possible,
    falling back to direct execution for backward compatibility with v1.

    ``name_filter`` (Hazard-4 task-queue split): an optional predicate
    ``(name) -> bool``; when given, only registry activities whose name passes are
    wrapped. The default worker registers ALL activities (``None`` = all), and the
    optional dedicated fetch worker uses ``name_filter`` to register ONLY the
    long-fetch activities on its own queue — so the SAME wrapping logic builds both
    (no duplication). NOTE: the default worker intentionally still serves the fetch
    activities even when the split is on, because the workflow body has not yet been
    changed to route fetch steps to the fetch queue (a determinism-sensitive
    follow-up); excluding them here would leave them unhandled. ``None`` = all.
    """
    from pathlib import Path
    from temporalio import activity
    from .activities import REGISTRY, activity_kwargs
    from .store import Store
    from .store_boot import store_with_retry
    from .workers.registry import worker_registry
    from .workers.runtime import WorkerContext, WorkerRuntime
    from .workers.worker_seed import seed_and_load_registry

    # P1-C consistency: build the boot Store with the SAME bounded, jittered
    # backoff the api uses (shared ``store_boot`` helper). The shared-Postgres OOM
    # /restart incident that the api now rides out otherwise crash-loops the worker
    # identically to the pre-fix api. ``Store()`` takes no arg (resolves the DSN
    # from config) and runs the migrations in its ctor, so the transient-Postgres
    # window is ridden out HERE — by the time this returns, PG is reachable.
    _store_singleton = store or store_with_retry(store_factory=Store)
    # kb-v2-port R-23: KB tunables resolve DB override → env seed; the worker has no
    # ``services.api.app`` to find the store through, so bind it here.
    from .kb_settings_store import bind_store
    bind_store(_store_singleton)
    # config-sot-migration P2 / bug B2: load the live registry FROM the DB (SoT),
    # seeding it from the hardcoded rosters if empty. ``seed_and_load_registry`` is
    # ALREADY fail-safe (it catches every DB error internally and falls back to the
    # in-memory hardcode roster), so it can never crash-loop the worker. We still
    # route it through ``store_with_retry`` for consistency + defense-in-depth: if
    # Postgres drops in the window BETWEEN the Store handshake above and this seed,
    # a re-raised OperationalError would be retried under the same bounded, jittered
    # backoff (the seed is idempotent — ON CONFLICT upserts + re-read of the SoT).
    store_with_retry(
        store_factory=lambda: seed_and_load_registry(_store_singleton, worker_registry)
    )
    # skills IR-S5: the API overlays the DB-backed skill_type METADATA at boot
    # (``_app_bootstrap.seed_registries``) but the worker did not, so a skill type
    # created through an APPROVED proposal existed for the API and not for the
    # process that actually runs the work. Same call, same fail-safe contract
    # (it catches every DB error internally and leaves the code-registered types
    # standing), so it can never crash-loop the worker.
    try:
        from .skill_types.skill_type_store import (
            seed_and_load_registry as _skill_type_seed_load,
        )
        _skill_type_seed_load()
    except Exception as exc:  # noqa: BLE001 — boot must not crash on the overlay
        logger.warning("worker skill_type metadata overlay failed (non-fatal): %s", exc)

    _runtime = WorkerRuntime(store=_store_singleton)

    # UC10 Stage-4 (loop-starvation RCA): warm the heavy activity import graph NOW,
    # at worker STARTUP (inside the k8s startupProbe grace), so the FIRST real
    # activity is a cache hit and never triggers a ~60s synchronous cold-import
    # cascade on the event loop (which starved /health → liveness SIGKILL exit-137
    # → restart → next worker hits the same storm → the run never progressed past
    # its first activity). See _prewarm_heavy_imports for the full RCA.
    _prewarm_heavy_imports()

    wrapped = []
    for name, fn in REGISTRY.items():
        if name_filter is not None and not name_filter(name):
            continue
        # R-4: the memory-heavy KB activities share ONE bounded pool per process.
        if name in MEMORY_BOUND_ACTIVITIES:
            fn = _memory_bounded(name, fn)
        def _make(name=name, fn=fn):
            @activity.defn(name=name)
            async def _wrapped(payload: dict) -> dict:
                run_id = payload.pop("_run_id", None)
                # Config-driven workspace (respects AGENTOS_DATA_DIR); the prior
                # hardcoded "/root/.agentos/workspaces/{run_id}" broke the DEPLOYED
                # worker, which runs non-root (pooluser) and cannot write /root.
                # Defensive import fallback keeps the worker alive if config can't load.
                try:
                    from services.api.config import WORKSPACE_DIR
                    _base = str(WORKSPACE_DIR)
                except Exception:
                    _base = "/tmp/agentos/workspaces"
                workspace = payload.pop("_workspace", None) or (
                    f"{_base}/{run_id}" if run_id else "/tmp"
                )
                Path(workspace).mkdir(parents=True, exist_ok=True)
                initiator = payload.pop("_initiator", None)
                tenant_hint = payload.pop("_tenant_id", None)
                task_id = payload.pop("_task_id", None) or name
                # MR-M / P2-3 (per-attempt identity). The REAL retry number is the
                # live Temporal activity attempt — NOT a workflow-baked ``_attempt``
                # (which was always 1, since the body never re-resolved it). Reading
                # it here (activity-side, OUTSIDE the workflow sandbox) makes each
                # Temporal retry a NEW invocation_id = sha256(run_id:step_id:attempt),
                # so a retried run gets a fresh worker_invocations row instead of
                # overwriting the prior attempt's. ``activity.info()`` raises
                # ``RuntimeError`` outside an activity context (the legacy
                # direct-execution unit path) — fall back to the payload's ``_attempt``
                # there. No determinism gate: this is activity-side code.
                from temporalio import activity
                try:
                    attempt = activity.info().attempt
                except RuntimeError:
                    attempt = payload.pop("_attempt", 1)
                # Keep the payload clean of the legacy hint on the live path too.
                payload.pop("_attempt", None)
                capability = payload.pop("_capability", None)

                # Try to resolve worker via registry
                skill_spec = None
                if capability:
                    specs = worker_registry.find_by_capability(capability)
                    if specs:
                        skill_spec = specs[0]
                    else:
                        # P1-1-residual (FAIL-CLOSED): a capability was DECLARED but
                        # resolved NO registered worker. Falling back to
                        # workflow_runtime (risk=normal) would SILENTLY downgrade a
                        # possibly sensitive/risky_action step to ungated — the exact
                        # fail-OPEN class the gate is meant to close. RAISE a
                        # non-retryable error so the run fails loudly instead of
                        # running ungated. (The activate-time gate catches this first;
                        # this is the runtime backstop.)
                        from temporalio.exceptions import ApplicationError
                        logger.error(
                            "RISK-GATE BLOCK: activity %r declared capability %r but it "
                            "resolved NO registered worker — failing the step closed "
                            "(register the capability or fix the team).", name, capability,
                        )
                        raise ApplicationError(
                            f"capability {capability!r} (activity {name!r}) resolved no "
                            f"registered worker — cannot risk-gate (fail-closed)",
                            type="CapabilityUnresolved", non_retryable=True,
                        )
                if skill_spec is None:
                    skill_spec = worker_registry.find_by_activity(name)

                if skill_spec and run_id:
                    # R-08 activation: resolve tenant + attach worker memory so the
                    # runtime's recall-before / record-after hooks fire. Best-effort:
                    # a None store leaves the hooks dormant and the run proceeds.
                    tenant_id, mem, mem_conn = _resolve_tenant_and_memory(
                        _store_singleton, run_id)
                    # Invoke via WorkerRuntime contract
                    ctx = WorkerContext(
                        run_id=run_id,
                        task_id=task_id,
                        attempt=attempt,
                        workspace=workspace,
                        initiator=initiator,
                        correlation_id=payload.pop("_correlation_id", None),
                        tenant_id=tenant_id,
                    )
                    inputs = {
                        **payload,
                        "_inputs": payload.pop("_inputs", {}),
                        "_activity_name": name,
                        "_adapter_type": "activity",
                    }
                    if mem is not None:
                        inputs["_memory"] = mem
                    # MR-M / P3-2 (single write path for run_steps). Open the per-step
                    # display row ONCE here (before invoke), then write EXACTLY ONE
                    # terminal row per outcome (succeeded XOR failed) — _finalize no
                    # longer writes its own failed row (it used to, double-writing).
                    # ``task_id`` is the real step id (P2-1), so the row keys on the
                    # node, and ``step_started`` is UPSERT-idempotent on
                    # (run_id, step_id) so a Temporal retry reuses the row (no
                    # phantom). All run_steps writes are best-effort (display data) —
                    # a write hiccup must NEVER mask the authoritative invoke result.
                    sid = None
                    try:
                        sid = _store_singleton.step_started(run_id, task_id, "activity")
                    except Exception as exc:  # noqa: BLE001 - display row only
                        logger.warning(
                            "step_started failed (run=%s step=%s): %s",
                            run_id, task_id, exc)
                    try:
                        result = await _runtime.invoke(skill_spec, ctx, inputs)
                    finally:
                        if mem_conn is not None:
                            try:
                                mem_conn.close()
                            except Exception:  # noqa: BLE001 - cleanup only
                                pass
                    # Issue #8 Defect A: a failed/blocked WorkerResult must FAIL the
                    # activity (write the failed step row + raise), not be swallowed
                    # into a successful {} return. _finalize raises on failure; the
                    # SINGLE failed-row write lives here (not in _finalize) so the
                    # succeeded/failed writes are symmetric and never doubled.
                    status = getattr(result, "status", None)
                    if status in ("failed", "blocked"):
                        if sid is not None:
                            try:
                                _store_singleton.step_finished(
                                    sid, "failed", error=result.error or "worker failed")
                            except Exception as exc:  # noqa: BLE001 - the raise in
                                # _finalize is authoritative; row write is best-effort.
                                logger.warning(
                                    "step_finished(failed) write failed "
                                    "(run=%s step=%s): %s", run_id, task_id, exc)
                        # _finalize raises ApplicationError (no run_steps write now).
                        return _finalize_worker_result(
                            result, _store_singleton, run_id=run_id,
                            task_id=task_id, activity_name=name)
                    # Success: write the ONE succeeded row (now ALSO the resolved
                    # inputs, for parity with the ai_generated activity — so a
                    # hand-written-template step on Temporal shows its input handoff
                    # in the run-detail per-worker view, not just its output). This
                    # generic path runs the adapter contract (not the spec
                    # interpreter), so there is no per-op trace here — log stays NULL.
                    # The inputs dict carries plumbing keys (_inputs/_memory/…); the
                    # API's _PRIVATE_INPUT_KEYS + leading-underscore filter drop them,
                    # and jsonsafe_outputs coerces any DataFrame/memory object so the
                    # write never throws. One atomic UPDATE, wrapped best-effort:
                    # a write hiccup must NEVER mask the authoritative invoke result.
                    if sid is not None:
                        try:
                            from .specs.run_skill_spec_exec import (
                                jsonsafe_outputs as _jsonsafe)
                            _safe_inputs = (
                                _jsonsafe(inputs) if isinstance(inputs, dict) else None)
                            _store_singleton.step_finished(
                                sid, "succeeded", outputs=result.output or {},
                                inputs=_safe_inputs or None)
                        except Exception as exc:  # noqa: BLE001 - display row only
                            logger.warning(
                                "step_finished(succeeded) write failed "
                                "(run=%s step=%s): %s", run_id, task_id, exc)
                    return _finalize_worker_result(
                        result, _store_singleton, run_id=run_id,
                        task_id=task_id, activity_name=name)

                # Legacy fallback: direct execution (v1 compat)
                ctx_dict = {
                    "workspace": workspace,
                    "run_id": run_id,
                    # The NODE this call runs (the threaded ``_task_id``, else the activity
                    # name) — what a step keys its own data on (notify recipients and
                    # idempotency, T-11 lane), same identity as WorkerContext.task_id.
                    "task_id": task_id,
                    "inputs": payload.pop("_inputs", {}),
                    "initiator": initiator,
                    "approval_id": payload.pop("_approval_id", None),
                    "approval_decision": payload.pop("_approval_decision", None),
                    "store": _store_singleton,
                    "vars": {"chain": tenant_hint},
                }
                sid = None
                if run_id:
                    try:
                        # Keyed on the NODE (``task_id`` = the threaded ``_task_id``, else
                        # the activity name) like the worker path above: keyed on the
                        # activity name, N steps of one activity in a run (e.g. four
                        # ``edge_dispatch`` machine steps) UPSERTed into ONE row.
                        sid = _store_singleton.step_started(run_id, task_id, "activity")
                    except Exception as exc:
                        logger.warning("step_started failed (run=%s activity=%s): %s", run_id, name, exc)
                try:
                    result = await fn(ctx_dict, **activity_kwargs(fn, payload))
                    if sid is not None:
                        try:
                            _store_singleton.step_finished(
                                sid, "succeeded",
                                outputs=result if isinstance(result, dict) else {},
                            )
                        except Exception as exc:
                            logger.warning("step_finished(succeeded) failed (sid=%s): %s", sid, exc)
                    from .specs.run_skill_spec_exec import jsonsafe_outputs
                    return jsonsafe_outputs(result, run_id=run_id, step_id=task_id)
                except Exception as exc:
                    if wait := step_waits.as_wait(exc):
                        try:
                            step_waits.row_goes_on(_store_singleton, sid)
                        except Exception as exc2:  # noqa: BLE001 - display row only
                            logger.warning("step row of a wait (sid=%s): %s", sid, exc2)
                        raise wait from exc
                    if sid is not None:
                        from .workflow_step_policy import step_error_text  # #2327 H-27
                        try:
                            _store_singleton.step_finished(sid, "failed",
                                                           error=step_error_text(exc))
                        except Exception as exc2:
                            logger.warning("step_finished(failed) failed (sid=%s): %s", sid, exc2)
                    raise
            return _wrapped
        wrapped.append(_make())
    return wrapped



__all__ = ["all_activities"]
