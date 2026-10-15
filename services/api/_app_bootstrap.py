"""App bootstrap helpers — extracted from app.py (P7a).

Mechanical, behavior-preserving move of the import-time boot wiring out of the
thin app.py entrypoint:

* ``init_otel`` — OpenTelemetry tracer provider setup (no-op without an endpoint).
* ``bootstrap_store`` — the lazy phase-4B/4C/3 migrations + workflow-template +
  builtin-usecase-team + domain-pack seeds (run once right after the Store boots).
* ``seed_registries`` — the post-router-include tool-catalog / skill_type-metadata /
  worker-roster seeds.
* ``signal_reconciler_loop`` — the MR-L / P1-7 background task that re-delivers
  swallowed approve signals. It references the app singletons (``_store``,
  ``_get_temporal_client``, ``_signal_workflow_approve``) lazily via the app module
  so the resolution stays identical to the original inline loop.

All heavy imports stay lazy (inside the functions) exactly as before, so importing
this module is cheap and free of import cycles.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import psycopg.errors

from .config import (
    get_otel_endpoint,
    get_otel_service_name,
    get_require_temporal,
    get_signal_reconciler_interval_seconds,
)

logger = logging.getLogger("agentos.api")

# Backstop reaper threshold: a run still non-terminal longer than this is treated as
# orphaned (worker/Postgres crash mid-run) and failed. Set generously — well beyond any
# legitimate run — so a genuinely live run is never reaped.
_STALE_RUN_REAP_SECONDS = 4 * 3600


def init_otel() -> None:
    endpoint = get_otel_endpoint()
    if not endpoint:
        logger.info("OTel disabled: no endpoint configured")
        return
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        service_name = get_otel_service_name()
        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True)))
        trace.set_tracer_provider(provider)
        logger.info("OTel tracer initialised → %s", endpoint)
    except ImportError as exc:
        logger.info("OTel not installed; skipping tracer init (%s)", exc)
    except Exception as exc:
        logger.warning("OTel tracer init failed: %s", exc)


def bootstrap_store(store) -> None:
    """Run the lazy migrations + SoT/usecase/domain seeds against ``store``.

    Migrations fail LOUD (re-raise) so a broken schema crashes boot; the usecase-
    team + domain-pack seeds are FAIL-SAFE (log, never raise) so a bad demo team /
    pack never blocks boot — preserving the exact guard semantics from app.py."""
    try:
        from ..runtime.migrations_phase4b import ensure_phase4b as _ensure_phase4b
        _ensure_phase4b(store)
    except (psycopg.errors.DuplicateTable, psycopg.errors.DuplicateColumn):
        logger.warning("Phase 4B lazy migration skipped (already applied)")
    except Exception as exc:
        logger.error("Phase 4B lazy migration FAILED: %s", exc)
        raise

    try:
        from ..runtime.migrations_phase4c import ensure_phase4c as _ensure_phase4c
        _ensure_phase4c(store)
    except (psycopg.errors.DuplicateTable, psycopg.errors.DuplicateColumn):
        logger.warning("Phase 4C lazy migration skipped (already applied)")
    except Exception as exc:
        logger.error("Phase 4C lazy migration FAILED: %s", exc)
        raise

    try:
        from ..runtime.migrations_phase3 import ensure_phase3 as _ensure_phase3
        _ensure_phase3(store)
    except (psycopg.errors.DuplicateTable, psycopg.errors.DuplicateColumn):
        logger.warning("Phase 3 lazy migration skipped (already applied)")
    except Exception as exc:
        logger.error("Phase 3 lazy migration FAILED: %s", exc)
        raise

    try:
        from ..runtime.migrations_phase3 import seed_workflow_templates as _seed_templates
        _seed_templates(store)
    except (psycopg.errors.DuplicateTable, psycopg.errors.DuplicateColumn):
        logger.warning("Workflow template seeding skipped (already applied)")
    except Exception as exc:
        logger.error("Workflow template seeding FAILED: %s", exc)
        raise

    # AC-4 (spec docs/specs/phase12-usecases-golden-set.html): seed the Phase-12
    # retail price-intelligence usecase as a builtin, ACTIVATABLE team — a runnable
    # WorkflowDefinition persisted into workflows/workflow_versions/workflow_schedules
    # (manual schedule_mode → no Temporal schedule needed) so the golden-verified team
    # is listed in /workflows and triggerable via POST /runs on the live system.
    # Idempotent upsert. FAIL-SAFE: a seed error is logged, never raised — boot MUST
    # survive (mirrors the domain-pack guard below; the demo team is non-critical).
    try:
        from ..runtime.ai.builtin_usecase_teams import seed_usecase_teams as _seed_usecases
        _seeded_usecases = _seed_usecases(store)
        if _seeded_usecases:
            logger.info("Seeded builtin usecase team(s): %s", _seeded_usecases)
    except Exception as exc:  # noqa: BLE001 — boot must survive a usecase-seed failure
        logger.warning("Usecase team seeding failed (non-fatal): %s", exc)

    # Domain-pack onboarding (spec docs/specs/domain-pack-onboarding.html). Runs AFTER
    # the base SoT seeds (``Store(...)`` already ran ``migrations.apply`` — domains /
    # departments / nist / redaction / rbac matrix exist). Each pack idempotently +
    # seed-only seeds its domain/nist/redaction/dept/tenant-bindings/RBAC-grants
    # through the SoT stores. FAIL-SAFE: a pack error is logged, never raised — boot
    # MUST survive a bad pack (mirrors the lazy-migration guard style above).
    try:
        from ..runtime.domain_packs import apply_all_packs as _apply_domain_packs
        _pack_results = _apply_domain_packs()
        logger.info("Domain packs applied: %s", _pack_results)
    except Exception as exc:  # noqa: BLE001 - boot must survive a pack failure
        logger.error("Domain-pack application FAILED (continuing boot): %s", exc)


def seed_registries(store) -> None:
    """Seed the MCP tool catalog, base-skill_type metadata overlay, and worker roster.

    Runs AFTER the routers are included (mirrors app.py ordering). All three are
    FAIL-SAFE: a DB error logs + falls back to the code-registered defaults so the
    registries are never empty."""
    # Authoring-loop R-A1: seed the MCP tool catalog at boot so /mcp + /tools
    # are populated regardless of first-request timing. Idempotent (register is a
    # dict upsert keyed by name+version).
    try:
        from ..runtime.tools.builtin_tools import register_builtin_tools as _register_builtin_tools
        _register_builtin_tools()
        # sot-closeout A1 (§5): overlay the DB-backed tool METADATA
        # (description/risk_level/delegation_level) onto the code-registered
        # descriptors (handlers stay code). Fail-safe: DB error → code metadata stands.
        from ..runtime.tools.tool_catalog_store import seed_and_load_registry as _tool_seed_load
        _tool_seed_load(store)
    except Exception as exc:
        logger.warning("builtin tool registration failed (non-fatal): %s", exc)

    # sot-closeout A1 (§5): overlay the DB-backed base-skill_type METADATA (label,
    # delegation_level, default_tools) onto the code-registered worker types (the
    # config_schema / validation semantics stay code). Fail-safe: DB error → code stands.
    try:
        from ..runtime.skill_types.skill_type_store import seed_and_load_registry as _skill_type_seed_load
        _skill_type_seed_load()
    except Exception as exc:  # noqa: BLE001 — boot must not crash on skill_type overlay
        logger.warning("worker skill_type metadata overlay failed (non-fatal): %s", exc)

    # config-sot-migration P2 / bug B2: make Postgres the source of truth for the
    # worker roster. Seed the workers/capabilities tables from the hardcoded rosters
    # IF empty (idempotent), then load the live registry FROM the DB. On any DB
    # error this falls back to in-memory hardcode registration so the registry is
    # never empty (see services/runtime/workers/worker_seed.py).
    try:
        from ..runtime.workers.registry import worker_registry as _worker_registry
        from ..runtime.workers.worker_seed import seed_and_load_registry as _seed_and_load_registry
        _seed_and_load_registry(store, _worker_registry)
    except Exception as exc:  # noqa: BLE001 — boot must not crash on registry seed
        logger.warning("worker registry seed/load failed (non-fatal): %s", exc)


async def signal_reconciler_loop() -> None:
    """Re-deliver terminal approvals whose durable ``approve`` signal FAILED
    (MR-L / P1-7 no-wedge recovery).

    The decide path commits the terminal approval row, then tries to signal the
    run's workflow; a transient Temporal failure leaves the row ``signal_pending``
    (the DB is terminal but the workflow never resumed → the run wedges
    awaiting_approval). This loop sweeps those rows every
    ``get_signal_reconciler_interval_seconds()`` and re-invokes the IDEMPOTENT
    signal-delivery path (the workflow re-confirms terminal with the store before
    resuming, so a duplicate signal is a safe no-op). Each iteration is guarded so
    one failure (a still-down Temporal, a single bad row) never kills the loop —
    the row simply stays pending for the next sweep.

    The app singletons (``_store`` / ``_get_temporal_client`` /
    ``_signal_workflow_approve``) are resolved through the app module each use so
    the behaviour is identical to the original inline loop."""
    from . import app as _app_mod
    interval = get_signal_reconciler_interval_seconds()
    while True:
        try:
            await asyncio.sleep(interval)
            # Backstop reaper: fail runs stuck NON-terminal way past any real duration
            # (orphaned by a worker/Postgres crash) so they never sit 'running' forever
            # and are findable as 'done'. Pure DB op — runs regardless of Temporal mode.
            # Best-effort: a reap error must not kill the loop.
            try:
                _app_mod._store.reap_stale_runs(stale_seconds=_STALE_RUN_REAP_SECONDS)
            except Exception as exc:  # noqa: BLE001 — reaper is a backstop, never fatal
                logger.warning("stale-run reaper failed: %s", exc)
            # Gate on prod-durable mode: in dev (no required Temporal) the
            # in-process bus already delivered, so there is nothing durable to
            # reconcile. Re-read each sweep so a runtime config flip is honoured.
            if not get_require_temporal():
                continue
            client = await _app_mod._get_temporal_client()
            if client is None:
                continue  # Temporal still unreachable — retry next sweep
            try:
                pending = _app_mod._store.list_pending_signal_approvals()
            except Exception as exc:  # noqa: BLE001 — a read error must not kill the loop
                logger.warning("signal reconciler list failed: %s", exc)
                continue
            for appr in pending:
                approval_id = appr.get("approval_id")
                run_id = appr.get("run_id")
                if not approval_id or not run_id:
                    continue
                payload = {"approval_id": approval_id, "status": appr.get("status"),
                           "decided_by": appr.get("decided_by"),
                           "comment": appr.get("comment"), "terminal": True,
                           "reason_category": None, "reason_note": None}
                # Skip + clear a run that already reached a TERMINAL lifecycle
                # state: there is no awaiting workflow left to resume, so retrying
                # the signal forever is pointless (and a REJECT_DUPLICATE
                # signal-with-start would keep raising). Clearing the flag stops the
                # endless re-attempt for a finished run.
                try:
                    run = _app_mod._store.get_run(run_id)
                except Exception as exc:  # noqa: BLE001 — read error: retry next sweep
                    logger.warning("signal reconciler run lookup failed for %s: %s",
                                   run_id, exc)
                    continue
                if run and run.get("status") in ("succeeded", "failed", "cancelled"):
                    _app_mod._store.mark_signal_delivered(approval_id)
                    logger.info(
                        "signal reconciler cleared pending signal for already-"
                        "terminal run %s (status=%s, approval %s)",
                        run_id, run.get("status"), approval_id)
                    continue
                try:
                    await _app_mod._signal_workflow_approve(client, run_id, payload)
                except Exception as exc:  # noqa: BLE001 — leave pending, retry next sweep
                    logger.warning(
                        "signal reconciler re-delivery failed for approval %s "
                        "(run %s): %s", approval_id, run_id, exc)
                    continue
                _app_mod._store.mark_signal_delivered(approval_id)
                logger.info("signal reconciler re-delivered approve for run %s "
                            "(approval %s)", run_id, approval_id)
        except asyncio.CancelledError:
            raise  # clean shutdown — propagate so the task ends
        except Exception as exc:  # noqa: BLE001 — never let the loop die on an unexpected error
            logger.warning("signal reconciler iteration error: %s", exc)


def sort_routes_static_first(app: Any) -> None:
    """Re-sort ``app.router.routes`` so STATIC paths win over parameterised ones.

    Starlette matches in registration order, so ``/kb/scopes/{id}`` registered
    before ``/kb/scopes/mine`` would swallow the literal path. Sorting by
    (number of path params, -path length) makes the specific route win
    regardless of which router registered first.

    Moved here from ``app.py`` (code-health: app.py was over its 500-LOC budget);
    behaviour is byte-identical — same key function, same call site at the end of
    boot, right after every router is included.
    """
    from starlette.routing import Route

    def _specificity(route: object) -> tuple[int, int]:
        if not isinstance(route, Route):
            return (999, 0)
        path = getattr(route, "path", "") or ""
        return (path.count("{"), -len(path))

    app.router.routes.sort(key=_specificity)
