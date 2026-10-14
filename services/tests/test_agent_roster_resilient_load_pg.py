"""TD-0160 — the agent roster DB load must be fail-PER-RECORD, not fail-ALL.

Before the fix, a single ``agents`` row whose ``display_name`` violates the persona
naming rule ("'An ' + 1..3 capitalised words") raised out of
``AgentRegistry.load_from_db`` → the ENTIRE roster load aborted → ``seed_and_load_registry``
silently fell back to the hardcoded roster (WARNING only), so every admin-created /
legacy agent vanished from the live registry. Now the offending row is SKIPPED + logged
and the rest of the roster still loads.

PG-only: a REAL ``agents`` table (the naming rule is a Pydantic MODEL validator, not a DB
CHECK, so the bad row CAN be inserted directly — exactly the production scenario the SQLite
double could never reproduce).
"""
from __future__ import annotations

import logging

from services.runtime.agents.agent_seed import seed_agents_to_db
from services.runtime.agents.registry import AgentRegistry

# The exact production trip wire from the ledger: 'Rsa …' fails the "'An ' + 1..3
# capitalised words" rule (wrong prefix). Not in seed code — a legacy/other-env DB row.
_BAD_NAME = "Rsa Shift Assignment Portal"


def _clear_agents(store) -> None:
    """Empty the three agent tables (child → parents) so the count is deterministic
    (the migrated template seeds a ``__governance__`` sentinel agent)."""
    with store._conn() as c:
        store._exec(c, "DELETE FROM agent_capabilities")
        store._exec(c, "DELETE FROM agents")
        store._exec(c, "DELETE FROM capabilities")


def _insert_agent(store, agent_id: str, display_name: str, archetype: str = "transform") -> None:
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents (agent_id, display_name, archetype, status, owner_role) "
            "VALUES (?, ?, ?, 'active', '') ON CONFLICT (agent_id) DO UPDATE SET "
            "display_name=EXCLUDED.display_name, archetype=EXCLUDED.archetype",
            (agent_id, display_name, archetype),
        )


def test_one_invalid_persona_name_does_not_lose_the_rest(pg_store, caplog):
    store = pg_store
    _clear_agents(store)
    # Seed the full canonical roster into the DB (N valid personas).
    n_seeded = seed_agents_to_db(store)
    assert n_seeded > 1

    # Inject ONE row that violates the naming rule — the exact production trip wire.
    _insert_agent(store, "rsa_shift_assignment_portal", _BAD_NAME)

    reg = AgentRegistry()
    reg.set_store(store)
    caplog.set_level(logging.WARNING, logger="services.runtime.agents.registry")
    reg.load_from_db()  # MUST NOT raise, MUST NOT wipe the roster

    ids = {s.agent_id for s in reg.list_all()}
    # The bad row is skipped …
    assert "rsa_shift_assignment_portal" not in ids
    # … but every valid persona still loaded (no total loss — the whole point).
    assert len(ids) == n_seeded
    # A canonical persona is present (proves this is the REAL roster, not the empty
    # set an aborted load would have produced).
    assert "human_approver" in ids
    # The skip is OBSERVABLE (logged), not silent.
    assert any("SKIPPING invalid DB row" in r.getMessage() for r in caplog.records)


def test_valid_roster_loads_unchanged(pg_store):
    """Control: with NO bad row, load_from_db yields exactly the seeded roster."""
    store = pg_store
    _clear_agents(store)
    n = seed_agents_to_db(store)
    reg = AgentRegistry()
    reg.set_store(store)
    reg.load_from_db()
    assert len(reg.list_all()) == n


def test_multiple_valid_and_one_bad_loads_all_valid(pg_store):
    """Two hand-inserted VALID personas + one invalid → both valid load, bad skipped
    (fail-per-record generalises beyond the canonical roster)."""
    store = pg_store
    _clear_agents(store)
    _insert_agent(store, "an_alpha", "An Alpha")
    _insert_agent(store, "an_beta", "An Beta Gamma")
    _insert_agent(store, "bad_persona", _BAD_NAME)

    reg = AgentRegistry()
    reg.set_store(store)
    reg.load_from_db()

    ids = {s.agent_id for s in reg.list_all()}
    assert ids == {"an_alpha", "an_beta"}
