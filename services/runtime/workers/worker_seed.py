"""Worker/capability SoT seed-then-load (config-sot-migration P2 / bug B2).

PROBLEM (audit B2): the ``workers`` / ``capabilities`` / ``worker_capabilities``
tables exist and ``WorkerRegistry.save_to_db`` / ``load_from_db`` were written —
but only ever exercised in tests. In production the live registry was rebuilt
from the hardcoded persona constants (``bootstrap_finance`` / ``bootstrap_enterprise``
/ ``registry._BOOTSTRAP``) on every boot, leaving the DB tables dead.

THIS MODULE makes Postgres the runtime source of truth:

  1. ``build_seed_registry()`` — materialises the FULL hardcoded roster
     (``_BOOTSTRAP`` first, then finance + enterprise + bank) into a fresh
     in-memory ``WorkerRegistry``. This is the single, canonical seed source.
  2. ``seed_workers_to_db(store)`` — idempotently upserts that roster + its
     capabilities into the DB (``ON CONFLICT`` semantics via
     ``WorkerRegistry.save_to_db``). Running twice does NOT duplicate.
  3. ``seed_and_load_registry(store, registry)`` — the boot entrypoint: seed the
     DB if empty, then ``load_from_db`` so the LIVE registry is populated FROM
     the DB (DB = SoT). On any DB error, or an empty registry after the seed
     attempt, it falls back to the in-memory hardcode registration so the app
     NEVER boots with an empty registry.

Behaviour parity: after seed+load the live registry contains EXACTLY the same
workers (ids, owner_role, risk_level, capabilities, kind) as the pure-hardcode
path — policy / RBAC / run behaviour is unchanged. ``owner_role`` and
``risk_level`` drive governance and are carried through verbatim.
"""
from __future__ import annotations

import logging

from services.runtime.workers.registry import WorkerRegistry, worker_registry

logger = logging.getLogger("agentos.workers.seed")


def register_all_rosters(registry: WorkerRegistry) -> int:
    """Register the FULL hardcoded roster into ``registry`` (in-memory only).

    Order matters: ``_BOOTSTRAP`` (the 7 platform-kind workers) is registered
    first, then the finance roster — whose ``human_approver`` (kind=HUMAN,
    display_name "Người duyệt") intentionally OVERRIDES the bootstrap
    ``human_approver`` via upsert semantics — then the enterprise orchestrator
    and bank personas. This is the exact composition the legacy boot produced.

    Returns the number of workers in the registry after registration.
    """
    # Lazy imports avoid a circular import at module load (bootstrap modules
    # import from registry, which this module also imports).
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from services.runtime.workers.bootstrap_enterprise import register_enterprise_workers
    from services.runtime.workers.bootstrap_pure_llm import register_pure_llm_workers
    from services.runtime.workers.bootstrap_price_intel import register_price_intel_workers
    from services.runtime.workers.bootstrap_marketing import register_marketing_workers
    from services.runtime.workers.registry import _BOOTSTRAP

    for spec in _BOOTSTRAP:
        registry.register(spec)
    register_finance_workers(registry)
    register_enterprise_workers(registry)
    # W4: the 3 pure-LLM personas (An Tóm Lược / An Trích Xuất / An Phân Loại) so
    # teams/new can compose them and find_by_capability resolves summarize/extract/
    # classify. Registered into the same DB-SoT roster as finance/enterprise.
    register_pure_llm_workers(registry)
    # W5: the 2 price-intelligence personas (An Dò Giá / An So Giá) — fetch competitor
    # prices via the fetch_competitor_prices activity (crawler lane) → reconcile/detect/
    # report compose. Same DB-SoT roster; find_by_capability resolves fetch.competitor_
    # prices / compare.prices.
    register_price_intel_workers(registry)
    # W6: the 4 marketing-social personas (An Biên Tập / An Lịch Nội Dung / An Đăng
    # Bài / An Đo Tương Tác) — edit → schedule → publish (risky_action, gated) →
    # measure. Registered via the marketing domain-pack (NOT bootstrap_finance); same
    # DB-SoT roster so find_by_capability resolves edit.content / schedule.content /
    # publish.post / measure.engagement and GET /workers surfaces their display_name.
    register_marketing_workers(registry)
    return len(registry.list_all())


def build_seed_registry() -> WorkerRegistry:
    """Return a FRESH registry holding the canonical hardcoded roster.

    Used as both the DB seed source and the in-memory fallback. Never touches
    the process singleton.
    """
    seed = WorkerRegistry()
    register_all_rosters(seed)
    return seed


def seed_workers_to_db(store) -> int:
    """Idempotently seed the workers/capabilities tables from the hardcoded roster.

    Materialises the canonical roster into a fresh registry, attaches the store,
    and writes through via ``save_to_db`` (which uses ``ON CONFLICT`` upserts for
    workers + capabilities and a DELETE-then-INSERT rebuild of the link rows).
    Running this twice leaves the same rows — no duplicates.

    Returns the number of worker definitions seeded.
    """
    seed = build_seed_registry()
    seed.set_store(store)
    seed.save_to_db()
    count = len(seed.list_all())
    logger.info("Seeded %d worker definitions into the DB (idempotent)", count)
    return count


def seed_and_load_registry(store, registry: WorkerRegistry | None = None) -> WorkerRegistry:
    """Boot entrypoint: idempotently seed the DB, then load the live registry FROM DB.

    DB is the source of truth. The hardcoded roster is only the SEED SOURCE and
    the fail-safe fallback:

      * Seed the ORGANISATION first (``org_seed.seed_organisation``): the real
        org-unit tree, the chức danh per unit, and the untagged functional catalog
        the FE dropdown reads. It must precede the worker seed so a persona can be
        given its unit/role in the same boot (T-1), and it is the ONE owner of
        organisation rows — the department store no longer writes them from a read
        path (TD-0374).
      * Idempotently upsert the hardcoded roster into the DB. This runs every
        boot (24 cheap ``ON CONFLICT`` upserts) so the canonical personas are
        guaranteed present even if the table was only partially populated (e.g.
        an admin previously created a custom worker) — it never duplicates and
        never clobbers admin-created workers outside the roster.
      * Give those personas a real organisational home
        (``org_seed.assign_bootstrap_personas``) — only while they still carry the
        seed default (``org_unit_id IS NULL``), so an admin transfer is never
        overwritten.
      * Then ``load_from_db`` so the LIVE registry mirrors the DB (SoT).
      * If ANY DB step raises, or the registry is still empty afterwards →
        register the hardcoded roster in-memory so the app never boots empty.

    The registry's public read API is unchanged; callers are untouched.
    """
    registry = registry or worker_registry
    registry.set_store(store)
    try:
        seed_organisation_safely(store)
        seed_workers_to_db(store)
        _assign_personas_safely(store)
        registry.load_from_db()
        if registry.list_all():
            logger.info(
                "Worker registry loaded from DB (SoT): %d workers",
                len(registry.list_all()),
            )
            return registry
        logger.warning(
            "Worker registry empty after DB seed+load — falling back to hardcode"
        )
    except Exception as exc:  # noqa: BLE001 — fail-safe fallback (annotated)
        # DB unreachable / schema drift / transient error at boot MUST NOT crash
        # the app. Fall back to the in-memory hardcode roster so the registry is
        # never empty. The error is logged for ops; the next boot retries the DB.
        logger.warning(
            "Worker registry DB seed/load failed (%s) — falling back to hardcode roster",
            exc,
        )
    register_all_rosters(registry)
    return registry


def seed_organisation_safely(store) -> dict[str, int]:
    """Seed the organisation, never blocking boot on a seed fault.

    A MALFORMED in-code tree still raises (``OrgSeedError`` is a programmer error
    that must be loud), but a transient DB fault only degrades: the roster seed
    and registry load still run, and the personas stay unplaced until the next
    boot. Returns the seed counts (empty dict when it degraded).
    """
    from services.runtime.workers.org_seed import OrgSeedError, seed_organisation

    try:
        return seed_organisation(store)
    except OrgSeedError:
        raise
    except Exception as exc:  # noqa: BLE001 — transient DB fault: degrade, don't block
        logger.warning(
            "Organisation seed failed (%s) — org chart/roster will be incomplete "
            "until the next boot", exc)
        return {}


def _assign_personas_safely(store) -> int:
    """Home the bootstrap personas; a fault here never blocks the registry load."""
    from services.runtime.workers.org_seed import assign_bootstrap_personas

    try:
        placed = assign_bootstrap_personas(store)
        if placed:
            logger.info("Placed %d bootstrap personas into their org unit/role", placed)
        return placed
    except Exception as exc:  # noqa: BLE001 — cosmetic placement, not load-bearing
        logger.warning("Bootstrap persona placement failed (%s)", exc)
        return 0
