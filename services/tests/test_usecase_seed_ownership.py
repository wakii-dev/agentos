"""The builtin usecase seed follows THE workflow seed ownership rule (v3 CI 2026-10-22).

It used to overwrite ``definition_json`` and DELETE every version of the workflow at
each boot: migrated / user versions were wiped, and once a run pointed at a version
the boot failed on ``runs_workflow_version_id_fkey``. Red when ``_upsert_team`` goes
back to delete-and-reinsert.
"""
from __future__ import annotations

import json

from services.runtime.ai.builtin_usecase_teams import (
    USECASE1_WORKFLOW_ID,
    seed_usecase_teams,
)
from services.runtime.store import Store


def _versions(store, wid):
    with store._conn() as conn:
        return {r["id"]: r["version"] for r in store._fetchall(
            conn, "SELECT id, version FROM workflow_versions WHERE workflow_id = ?", (wid,))}


def test_reseed_is_idempotent_and_keeps_versions():
    store = Store()
    seed_usecase_teams(store)
    first = _versions(store, USECASE1_WORKFLOW_ID)
    seed_usecase_teams(store)
    assert _versions(store, USECASE1_WORKFLOW_ID) == first, "a re-seed replaced versions"
    with store._conn() as conn:
        n = store._fetchone(conn, "SELECT count(*) AS n FROM workflow_schedules "
                            "WHERE workflow_id = ?", (USECASE1_WORKFLOW_ID,))["n"]
    assert n == 1


def test_seed_never_touches_a_migrated_definition_or_a_version_runs_point_at():
    store = Store()
    seed_usecase_teams(store)
    migrated = {"steps": [{"id": "migrated", "config": {}}], "workflow_id": USECASE1_WORKFLOW_ID}
    with store._conn() as conn:
        # what the ETL writes: the converted definition + v2 provenance (never 'seed')
        store._exec(conn, "UPDATE workflows SET definition_json = ?, created_by = 'v2:seed' "
                    "WHERE id = ?", (json.dumps(migrated), USECASE1_WORKFLOW_ID))
        vid = next(iter(_versions(store, USECASE1_WORKFLOW_ID)))
        store._exec(conn, "INSERT INTO workflow_versions (id, workflow_id, version, "
                    "definition_json, published_by, tenant_id) SELECT 'wfv_migrated', id, "
                    "'1.0.1', ?, 'v2:seed', tenant_id FROM workflows WHERE id = ?",
                    (json.dumps(migrated), USECASE1_WORKFLOW_ID))
        store._exec(conn, "INSERT INTO runs (run_id, workflow_id, workflow_version_id, "
                    "status, started_at, tenant_id) SELECT 'run_pin', id, ?, 'succeeded', "
                    "NOW(), tenant_id FROM workflows WHERE id = ?", (vid, USECASE1_WORKFLOW_ID))
    before = _versions(store, USECASE1_WORKFLOW_ID)
    seed_usecase_teams(store)  # must not raise (FK) nor rewrite anything
    assert _versions(store, USECASE1_WORKFLOW_ID) == before
    with store._conn() as conn:
        live = store._fetchone(conn, "SELECT definition_json FROM workflows WHERE id = ?",
                               (USECASE1_WORKFLOW_ID,))["definition_json"]
    live = json.loads(live) if isinstance(live, str) else live
    assert live == migrated, "the seed overwrote a migrated definition"
