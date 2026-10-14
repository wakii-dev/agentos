"""Agent/capability SoT seed-then-load (config-sot-migration P2 / bug B2).

PROBLEM (audit B2): the ``agents`` / ``capabilities`` / ``agent_capabilities``
tables exist and ``AgentRegistry.save_to_db`` / ``load_from_db`` were written —
but only ever exercised in tests. In production the live registry was rebuilt
from the hardcoded persona constants (``bootstrap_finance`` / ``bootstrap_enterprise``
/ ``registry._BOOTSTRAP``) on every boot, leaving the DB tables dead.

THIS MODULE makes Postgres the runtime source of truth:

  1. ``build_seed_registry()`` — materialises the FULL hardcoded roster
     (``_BOOTSTRAP`` first, then finance + enterprise + bank) into a fresh
     in-memory ``AgentRegistry``. This is the single, canonical seed source.
  2. ``seed_agents_to_db(store)`` — idempotently upserts that roster + its
     capabilities into the DB (``ON CONFLICT`` semantics via
     ``AgentRegistry.save_to_db``). Running twice does NOT duplicate.
  3. ``seed_and_load_registry(store, registry)`` — the boot entrypoint: seed the
     DB if empty, then ``load_from_db`` so the LIVE registry is populated FROM
     the DB (DB = SoT). On any DB error, or an empty registry after the seed
     attempt, it falls back to the in-memory hardcode registration so the app
     NEVER boots with an empty registry.

Behaviour parity: after seed+load the live registry contains EXACTLY the same
agents (ids, owner_role, risk_level, capabilities, kind) as the pure-hardcode
path — policy / RBAC / run behaviour is unchanged. ``owner_role`` and
``risk_level`` drive governance and are carried through verbatim.
"""
from __future__ import annotations

import logging

from services.runtime.agents.registry import AgentRegistry, agent_registry

logger = logging.getLogger("agentops.agents.seed")


def register_all_rosters(registry: AgentRegistry) -> int:
    """Register the FULL hardcoded roster into ``registry`` (in-memory only).

    Order matters: ``_BOOTSTRAP`` (the 7 platform-kind agents) is registered
    first, then the finance roster — whose ``human_approver`` (kind=HUMAN,
    display_name "Người duyệt") intentionally OVERRIDES the bootstrap
    ``human_approver`` via upsert semantics — then the enterprise orchestrator
    and bank personas. This is the exact composition the legacy boot produced.

    Returns the number of agents in the registry after registration.
    """
    # Lazy imports avoid a circular import at module load (bootstrap modules
    # import from registry, which this module also imports).
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    from services.runtime.agents.bootstrap_enterprise import register_enterprise_agents
    from services.runtime.agents.bootstrap_pure_llm import register_pure_llm_agents
    from services.runtime.agents.bootstrap_price_intel import register_price_intel_agents
    from services.runtime.agents.bootstrap_marketing import register_marketing_agents
    from services.runtime.agents.registry import _BOOTSTRAP

    for spec in _BOOTSTRAP:
        registry.register(spec)
    register_finance_agents(registry)
    register_enterprise_agents(registry)
    # W4: the 3 pure-LLM personas (An Tóm Lược / An Trích Xuất / An Phân Loại) so
    # teams/new can compose them and find_by_capability resolves summarize/extract/
    # classify. Registered into the same DB-SoT roster as finance/enterprise.
    register_pure_llm_agents(registry)
    # W5: the 2 price-intelligence personas (An Dò Giá / An So Giá) — fetch competitor
    # prices via the fetch_competitor_prices activity (crawler lane) → reconcile/detect/
    # report compose. Same DB-SoT roster; find_by_capability resolves fetch.competitor_
    # prices / compare.prices.
    register_price_intel_agents(registry)
    # W6: the 4 marketing-social personas (An Biên Tập / An Lịch Nội Dung / An Đăng
    # Bài / An Đo Tương Tác) — edit → schedule → publish (risky_action, gated) →
    # measure. Registered via the marketing domain-pack (NOT bootstrap_finance); same
    # DB-SoT roster so find_by_capability resolves edit.content / schedule.content /
    # publish.post / measure.engagement and GET /agents surfaces their display_name.
    register_marketing_agents(registry)
    return len(registry.list_all())


def build_seed_registry() -> AgentRegistry:
    """Return a FRESH registry holding the canonical hardcoded roster.

    Used as both the DB seed source and the in-memory fallback. Never touches
    the process singleton.
    """
    seed = AgentRegistry()
    register_all_rosters(seed)
    return seed


def seed_agents_to_db(store) -> int:
    """Idempotently seed the agents/capabilities tables from the hardcoded roster.

    Materialises the canonical roster into a fresh registry, attaches the store,
    and writes through via ``save_to_db`` (which uses ``ON CONFLICT`` upserts for
    agents + capabilities and a DELETE-then-INSERT rebuild of the link rows).
    Running this twice leaves the same rows — no duplicates.

    Returns the number of agent definitions seeded.
    """
    seed = build_seed_registry()
    seed.set_store(store)
    seed.save_to_db()
    count = len(seed.list_all())
    logger.info("Seeded %d agent definitions into the DB (idempotent)", count)
    return count


def seed_and_load_registry(store, registry: AgentRegistry | None = None) -> AgentRegistry:
    """Boot entrypoint: idempotently seed the DB, then load the live registry FROM DB.

    DB is the source of truth. The hardcoded roster is only the SEED SOURCE and
    the fail-safe fallback:

      * Idempotently upsert the hardcoded roster into the DB. This runs every
        boot (24 cheap ``ON CONFLICT`` upserts) so the canonical personas are
        guaranteed present even if the table was only partially populated (e.g.
        an admin previously created a custom agent) — it never duplicates and
        never clobbers admin-created agents outside the roster.
      * Then ``load_from_db`` so the LIVE registry mirrors the DB (SoT).
      * If ANY DB step raises, or the registry is still empty afterwards →
        register the hardcoded roster in-memory so the app never boots empty.

    The registry's public read API is unchanged; callers are untouched.
    """
    registry = registry or agent_registry
    registry.set_store(store)
    try:
        seed_agents_to_db(store)
        registry.load_from_db()
        if registry.list_all():
            logger.info(
                "Agent registry loaded from DB (SoT): %d agents",
                len(registry.list_all()),
            )
            return registry
        logger.warning(
            "Agent registry empty after DB seed+load — falling back to hardcode"
        )
    except Exception as exc:  # noqa: BLE001 — fail-safe fallback (annotated)
        # DB unreachable / schema drift / transient error at boot MUST NOT crash
        # the app. Fall back to the in-memory hardcode roster so the registry is
        # never empty. The error is logged for ops; the next boot retries the DB.
        logger.warning(
            "Agent registry DB seed/load failed (%s) — falling back to hardcode roster",
            exc,
        )
    register_all_rosters(registry)
    return registry
