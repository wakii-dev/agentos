"""App bootstrap helpers — extracted from app.py (P7a).

Mechanical, behavior-preserving move of the import-time boot wiring out of the
thin app.py entrypoint:

* ``init_otel`` — OpenTelemetry tracer provider setup (no-op without an endpoint).
* ``bootstrap_store`` — the lazy phase-4B/4C/3 migrations + workflow-template +
  builtin-usecase-team + domain-pack seeds (run once right after the Store boots).
* ``seed_registries`` — the post-router-include tool-catalog / skill_type-metadata /
  worker-roster / vendor-profile seeds.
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
import threading
from typing import Any

import psycopg.errors

from .config import (
    get_otel_endpoint,
    get_otel_service_name,
    get_require_temporal,
    get_signal_reconciler_interval_seconds,
)
from ..runtime.store_boot import boot_step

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


@boot_step("bootstrap_store")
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

    # (No phase-3 step: its DDL moved to ``agentos_core`` and the old
    # ``ensure_phase3`` was a no-op — TD-0387.)

    try:
        # pin/T-26 IR-2: the carried seeder was ``ON CONFLICT (id) DO UPDATE SET
        # definition_json = EXCLUDED.definition_json``, so EVERY pod restart pulled
        # a template-backed workflow back to its baked definition and silently
        # discarded the user's edits (P1). ``workflow_versions.seed_workflow_templates``
        # is the same signature ``(store) -> dict`` but leaves a row a human has
        # touched alone (it reports them as ``skipped_user_*``).
        from ..runtime.workflow_versions import seed_workflow_templates as _seed_templates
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


@boot_step("seed_registries")
def seed_registries(store) -> None:
    """Seed the MCP tool catalog, base-skill_type metadata overlay, and worker roster.

    Runs AFTER the routers are included (mirrors app.py ordering). All three are
    FAIL-SAFE: a DB error logs + falls back to the code-registered defaults so the
    registries are never empty."""
    # Authoring-loop R-A1: seed the MCP tool catalog at boot so /mcp + /tools are populated
    # regardless of first-request timing. Idempotent (dict upsert keyed by name+version).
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

    # mcp-external-gateway T-13 C1: the shipped vendor profiles (data of the ONE generic
    # adapter) — FAIL-SAFE like the seeders above, but a refusal logs at ERROR.
    seed_vendor_profiles(store)

    # Golden 2 (R-17): install the tracked DEMO packs — a digital worker + its published
    # process + its MCP tool registry (workforce pack), and the synthetic policy document +
    # intent examples (KB pack). Both are DATA; the loaders know nothing about any use case
    # (rules.md §3.2). OFF by default (``AGENTOS_SEED_DEMO_PACKS``) so no production tenant
    # grows demo rows by accident; FAIL-SAFE like every seeder above (bad pack ⇒ log, go on).
    from .config_flags import seed_demo_packs_enabled
    demo = start_demo_pack_seed(store) if seed_demo_packs_enabled() else None
    start_pack_sync(store, after=demo)  # pack-sync-after-deploy: shipped packs that changed

    run_kb_governance_checks(store)


def seed_vendor_profiles(store) -> dict[str, int] | None:
    """Seed ``workforce_seed/vendor_profiles/*.json`` (non-recursive: the synthetic vendor
    stays test-only) through ``vendor_profiles.seed_profiles`` — the one owner of the
    seed-vs-admin rule (admin-edited rows kept + reported as drift, retired rows never
    revived; idempotent). Never raises: a refused seed logs at ERROR with its reason."""
    try:
        from ..runtime.tools import vendor_profiles as _vp

        with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
            items = _vp.seed_profiles(conn, _vp.SHIPPED_DIR)
    except Exception as exc:  # noqa: BLE001 — boot must survive; the reason is logged loud
        logger.error("vendor profile seed REFUSED (%s at %s): %s", getattr(exc, "code",
                     type(exc).__name__), getattr(exc, "path", ""), exc)
        return None
    counts: dict[str, int] = {}
    for item in items:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1
        if item["outcome"] == "admin_drift":
            logger.warning("vendor profile %s: edited on the Portal, shipped version differs "
                           "— kept the admin version", item["row"]["server_key"])
    logger.info("vendor profiles seeded: %s", counts)
    return counts


def seed_demo_packs(store) -> int:
    """Install every tracked demo WORKER pack; one bad pack logs and the next still
    installs. Library packs are skipped: they need an owner/maintainer from the install
    call (``seed_worker_pack.py --owner-sub``, spec T-14). Returns the failures."""
    from ..runtime.knowledge import kb_pack as _kb_pack
    from ..runtime.workforce_seed import available_packs, load_pack, pack_v2, seed_worker_pack

    failed = 0
    for pack_id in available_packs():
        try:
            if pack_v2.pack_kind(load_pack(pack_id)) == pack_v2.KIND_LIBRARY:
                continue
            seed_worker_pack(store, pack_id)
        except Exception as exc:  # noqa: BLE001 — boot must survive a bad demo pack
            failed += 1
            logger.warning("demo pack %s seeding failed (non-fatal): %s", pack_id, exc)
    for path in sorted(_kb_pack.PACK_DIR.glob("*.json")):
        try:
            with store._conn() as conn:
                _kb_pack.seed_kb_pack(conn, _kb_pack.load_pack(path))
        except Exception as exc:  # noqa: BLE001 — same rule for the KB demo packs
            failed += 1
            logger.warning("demo kb pack %s seeding failed (non-fatal): %s", path.name, exc)
    logger.info("demo pack seeding done (%d failed)", failed)
    return failed


def start_demo_pack_seed(store) -> threading.Thread:
    """Run :func:`seed_demo_packs` OFF the startup path. With the factory packs it takes
    minutes (intent re-embedding per pack) and the liveness probe killed the api in a loop
    on kind (E2E-4); the seed is idempotent, so serving while it runs is safe."""
    thread = threading.Thread(target=seed_demo_packs, args=(store,), name="demo-pack-seed",
                              daemon=True)
    thread.start()
    return thread


def start_pack_sync(store, after: threading.Thread | None = None) -> threading.Thread | None:
    """pack-sync-after-deploy R-1..R-5: shipped packs whose content changed, in a thread after
    the demo seed (``pack_sync.start_background``). ``off`` ⇒ nothing; bad mode ⇒ ERROR (R-4)."""
    from ..runtime.workforce_seed import pack_sync
    from .config_flags_extra import pack_sync_maintainer, pack_sync_mode

    try:
        mode = pack_sync_mode()
    except ValueError as exc:
        logger.error("pack sync NOT started: %s", exc)
        return None
    if mode == pack_sync.MODE_OFF:
        return None
    return pack_sync.start_background(store, mode=mode, after=after,
                                      maintainer_sub=pack_sync_maintainer())


def run_kb_governance_checks(store) -> None:
    """KB governance invariants at boot (spec kb-v2-port R-11 / R-12, v2 port).

    ``faq_unservable.startup_check`` retracts published FAQ whose source is no longer
    live and publishes ``agentos_kb_faq_published_unservable``;
    ``approval_consistency.startup_check`` is READ-ONLY and publishes the approval-stage
    gauges (it never repairs — which half of an RBAC/chain disagreement is wrong is a
    governance decision). Both swallow their own errors, and this wrapper catches the
    rest, so a locked/unreachable KB never blocks boot. ``store._conn()`` is the pooled
    door (``app`` is mid-import here, so ``_kb_db.kb_connection`` would be circular).
    """
    try:
        from ..runtime.knowledge.approval_consistency import (
            startup_check as _approval_invariant_check,
        )
        from ..runtime.knowledge.faq_unservable import startup_check as _faq_drift_check

        with store._conn() as _conn:  # noqa: SLF001 — the canonical pooled door
            _faq_drift_check(_conn)
        with store._conn() as _conn:  # noqa: SLF001
            _approval_invariant_check(_conn)
    except Exception as exc:  # noqa: BLE001 — an invariant report must never block boot
        logger.warning("kb governance invariant check skipped (non-fatal): %s", exc)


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
                if run and run.get("status") in ("succeeded", "partially_failed", "failed",
                                                   "cancelled"):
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


def include_v3_routers(app: Any) -> None:
    """Register the v3 chặng-1 routers on ``app`` (handoffs IR-S4 · IR-L2 · intent IR-3).

    Registered HERE rather than inline in ``app.py`` for the same reason
    ``_v2_bootstrap.include_tail_routers`` exists: ``app.py`` sits at its 500-LOC
    code-health budget (§6.2), so each new surface would otherwise push it over.
    Called BEFORE :func:`sort_routes_static_first`, so these paths take part in the
    same specificity sort as every other router (``/skills/mine`` must win over
    ``/skills/{skill_id}``).

    ``/workers`` + ``/workforce/org-chart`` are NOT here — they were already
    registered inline in ``app.py`` before this wave and stay where they are.
    """
    from . import (
        routes_capabilities,
        routes_chat_gateway,
        routes_cowork_conversations,
        routes_devices,
        routes_intent,
        routes_issues,
        routes_kb_chat_intent,
        routes_kb_unanswered,
        routes_mcp_credentials,
        routes_mcp_endpoints,
        routes_mcp_servers,
        routes_people_cross_tenant,
        routes_service_grants,
        routes_skills,
        routes_skills_lifecycle,
        routes_teach,
        routes_vendor_oauth,
        routes_vendor_profiles,
        routes_worker_members,
    )

    # T-27 — skill CRUD/versions + the lifecycle verbs (tested/archive/unarchive/
    # clone/dependents). Two routers, one surface: included back-to-back so the
    # registered-path set is identical to a single-router registration.
    app.include_router(routes_skills.router)
    app.include_router(routes_skills_lifecycle.router)
    # T-29 — report-an-error inbox (/issues).
    app.include_router(routes_issues.router)
    # T-15 — intent gateway (/intent/route, /intent/confirm).
    app.include_router(routes_intent.router)
    # T-16 / R-17 — the ONE conversational door for the Cowork client (/chat): text | chip
    # | form | confirm turns as an AI-SDK UI stream; intent.gateway_turn → dispatch.start_run.
    app.include_router(routes_chat_gateway.router)
    # cowork-chat-sessions H1 §4: the threads /chat stores + "Việc của tôi".
    app.include_router(routes_cowork_conversations.router)
    # tax-reconciliation-onboarding R-1: Portal Tím's "Đồng ý" on a run confirm
    # card — the SAME confirm/plan_hash door as /chat, answered as JSON.
    app.include_router(routes_kb_chat_intent.router)
    # kb-v2-port T-14 / R-17: unanswered backlog + xlsx/csv export. Registered ONCE,
    # here — NOT as a routes_kb_admin sub-router (test_kb_unanswered_export pins it).
    app.include_router(routes_kb_unanswered.router)
    # v3-teach-byot: worker roster (O-3/O-4), service-identity grants (O-6),
    # teach activation with an owning worker (O-1). v3-device-execution: devices.
    app.include_router(routes_worker_members.router)
    app.include_router(routes_people_cross_tenant.router)  # cross-tenant-staff R-2
    app.include_router(routes_service_grants.router)
    app.include_router(routes_teach.router)
    app.include_router(routes_devices.router)
    # spec mcp-enablement R-2: MCP catalog admin (/admin/mcp/*, mcp.admin).
    app.include_router(routes_mcp_servers.router)
    # B 2026-10-25: endpoint registry per FRT environment (/admin/mcp/endpoints).
    app.include_router(routes_mcp_endpoints.router)
    # mcp-enabler T-7: owner credentials per skill usage ("Kết nối"). Stub until 0C.
    app.include_router(routes_mcp_credentials.router)
    # mcp-external-gateway T-8: vendor "Kết nối" (OAuth) + vendor profiles admin.
    app.include_router(routes_vendor_oauth.router)
    app.include_router(routes_vendor_profiles.router)
    # capability-registry T-4: GET /capabilities (allowed_labels-filtered). Stub until R1.
    app.include_router(routes_capabilities.router)


def install_funnel_metrics(store_factory: Any) -> None:
    """Expose the 6 product-funnel series on ``/metrics`` (R-29 / T-40, metrics IR #1).

    The collector describes its series without touching the DB, so registering it at
    boot costs nothing and cannot make the process depend on a reachable Postgres;
    each scrape queries behind a TTL cache. Fail-safe by contract
    (``install_product_funnel_collector`` returns ``None`` instead of raising when
    prometheus_client is absent or the collector is already registered) — but it is
    still wrapped, because observability must never be able to stop the boot.
    """
    try:
        from ..runtime.metrics.product_funnel_exporter import (
            install_product_funnel_collector,
        )
        install_product_funnel_collector(store_factory)
    except Exception as exc:  # noqa: BLE001 — metrics must never break the app
        logger.warning("product-funnel collector install failed (non-fatal): %s", exc)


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
