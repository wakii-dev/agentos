"""Usecase 7 (LIVE API fetch) seeded as a builtin activatable team — STRUCTURE only.

Unlike usecase 1–6, usecase 7's source="api" fetch op does a REAL HTTP call at run time
(no embedded snapshot), so this test does NOT execute it (no network in a unit test). It
proves the seed persists an active, runnable 3-step definition whose api fetch op carries
the live config (source=api + the Frankfurter URL) and — crucially — embeds NO
``fetch_data_records`` for it (so the run goes LIVE via ``resolve_api_fetch_data``).

Deterministic: NO network, SQLite TestStore (no Postgres / Temporal).
"""

from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase_teams import seed_usecase_teams
from services.runtime.ai.builtin_usecase7_team import (
    USECASE7_API_URL,
    USECASE7_TENANT_ID,
    USECASE7_WORKFLOW_ID,
)
from services.runtime.store import Store


def _fresh_store() -> Store:
    """A real PgStore on this test's isolated per-test PG clone (the PG-only flip
    lane gives every test a fresh migrated DB via AGENTOS_DB_URL)."""
    return Store()


def _usecase7_definition(store: Store) -> dict:
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT * FROM workflows WHERE id = ?", (USECASE7_WORKFLOW_ID,))
    assert row is not None, "seed did not persist a usecase7 workflows row"
    assert row["status"] == "published"
    assert row["tenant_id"] == USECASE7_TENANT_ID
    definition = row["definition_json"]
    return json.loads(definition) if isinstance(definition, str) else definition


def test_usecase7_seeds_active_runnable_api_team() -> None:
    store = _fresh_store()
    seeded = seed_usecase_teams(store)
    assert USECASE7_WORKFLOW_ID in seeded
    definition = _usecase7_definition(store)
    ai_steps = [s for s in definition["steps"] if s.get("type") == "ai_generated"]
    assert len(ai_steps) == 3, f"expected 3 steps (fetch→label→report), got {len(ai_steps)}"


def test_usecase7_fetch_op_is_live_api_no_snapshot() -> None:
    """The fetch op must be source=api with the real URL, and carry NO embedded
    fetch_data_records — so the one-click run fetches LIVE (the whole point)."""
    store = _fresh_store()
    seed_usecase_teams(store)
    definition = _usecase7_definition(store)

    fetch_ops = []
    for step in definition["steps"]:
        cfg = step.get("config") or {}
        for op in (cfg.get("skill_spec") or {}).get("operations") or []:
            if op.get("kind") == "fetch":
                fetch_ops.append((step, op))
    assert len(fetch_ops) == 1, "usecase7 has exactly one fetch op"
    step, op = fetch_ops[0]
    assert op["params"]["source"] == "api"
    assert op["params"]["url"] == USECASE7_API_URL
    assert op["params"]["record_path"] == "rates"
    assert (op["params"].get("auth") or {}).get("type") == "none"
    # LIVE: no embedded snapshot for this op (else it would NOT call the API).
    fetch_cfg = (step.get("config") or {}).get("fetch") or {}
    records = fetch_cfg.get("fetch_data_records") or {}
    assert op["id"] not in records, "usecase7 must NOT embed a snapshot (it fetches live)"


def test_usecase7_seed_idempotent() -> None:
    store = _fresh_store()
    seed_usecase_teams(store)
    seed_usecase_teams(store)
    with store._conn() as conn:
        n = store._fetchone(
            conn, "SELECT COUNT(*) AS c FROM workflows WHERE id = ?",
            (USECASE7_WORKFLOW_ID,))["c"]
    assert n == 1, f"idempotent seed left {n} usecase7 rows"
