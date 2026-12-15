"""Pack-sync table gate (spec pack-sync-skip-older R-11, GitLab #3232).

Every sync pass checks each worker pack's tables against the database: the newest version
equal to the pack's but with other rows is a stale seed. No Portal edit ever versioned it
(the audit row ``pack_table.version_created``) ⇒ certain ⇒ the pack is ``failed`` with the
table, tenant and both hashes in ``detail``; a Portal edit did ⇒ a doubt ⇒ the pack stays
``synced`` with a WARNING + metric. Real PostgreSQL, the real pass (``pack_sync.run``);
synthetic data. The stale state is made with one UPDATE: since #3232 no code path writes it.

Red when reverted: without the gate a pack whose fingerprint did not change is skipped and
the stale table is served for ever (a same-version install is a no-op).
"""
from __future__ import annotations

import logging

from prometheus_client import REGISTRY

from services.runtime.workforce_seed.pack_tables import content_hash
from services.runtime.workforce_seed.pack_tables_admin import AUDIT_EVENT, save_version
from services.tests._dwf_lib_support import TENANT, fetch, store  # noqa: F401 — fixture
from services.tests.test_pack_sync_skip_older_pg import (  # noqa: F401 — env is a fixture
    ROUTES, WORKER, _pack, _ship, _sync, _table, env,
)

STALE = [{"code": "A1", "team": "Old team"}, {"code": "B2", "team": "Data platform"}]
LOGGER = "agentos.runtime.workforce_seed.pack_sync"


def _drift_metric(verdict: str) -> float:
    return REGISTRY.get_sample_value("agentos_pack_sync_table_drift_total",
                                     {"pack": WORKER, "verdict": verdict}) or 0.0


def _go_stale(store, name: str = ROUTES) -> None:
    """The pre-#3232 CI state: the newest version has the pack's number, the previous seed's rows."""
    with store._conn() as conn:
        store._exec(conn, "UPDATE pack_tables SET rows_json = %s WHERE tenant_id = %s "
                          "AND name = %s", (store._json(STALE), TENANT, name))
        conn.commit()


def _portal_edit_audit(store, name: str = ROUTES) -> None:
    store.audit(event_type=AUDIT_EVENT, actor="fixture.admin", tenant_id=TENANT,
                payload={"name": name, "pack_id": WORKER})


def _state(store) -> dict:
    return fetch(store, "SELECT status, detail FROM pack_sync_state WHERE pack_id=%s",
                 (WORKER,))[0]


def _hashes(table: dict) -> tuple[str, str]:
    return (content_hash({"columns": table["columns"], "rows": STALE})[:8],
            content_hash(table)[:8])


def _synced(store, env) -> dict:
    _ship(env, _pack(tables=(_table(ROUTES),)))
    assert _sync(store, env)[WORKER]["status"] == "synced"
    return _table(ROUTES)


# (e1) an unchanged pack is still gated; no Portal edit ⇒ certain ⇒ failed, with the evidence
def test_a_stale_table_fails_a_pack_nothing_re_installs(store, env, caplog):
    table = _synced(store, env)
    _go_stale(store)
    before = _drift_metric("stale")

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        out = _sync(store, env)[WORKER]

    db_hash, seed_hash = _hashes(table)
    assert out["status"] == "failed"
    for part in (ROUTES, TENANT, db_hash, seed_hash, "bump version"):
        assert part in out["detail"], part
    assert _state(store) == {"status": "failed", "detail": out["detail"]}
    assert _drift_metric("stale") == before + 1
    assert any(ROUTES in r.getMessage() and "stale seed" in r.getMessage()
               for r in caplog.records if r.levelno == logging.WARNING)
    assert fetch(store, "SELECT event_type FROM audit_events WHERE event_type = 'pack.failed' "
                        "AND payload_json->>'pack_id' = %s", (WORKER,))


# (e2) a Portal edit explains it ⇒ a doubt: still synced (skipped = untouched), loud
def test_a_stale_looking_table_with_a_portal_edit_stays_synced_and_warns(store, env, caplog):
    _synced(store, env)
    _go_stale(store)
    _portal_edit_audit(store)
    before = _drift_metric("portal")

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        out = _sync(store, env)[WORKER]

    assert out["status"] == "skipped" and _state(store)["status"] == "synced"
    assert _drift_metric("portal") == before + 1
    assert any(ROUTES in r.getMessage() and "Portal edit" in r.getMessage()
               for r in caplog.records if r.levelno == logging.WARNING)


# (e3) the pack re-installs (its fingerprint moved): the same verdicts
def test_the_gate_also_runs_after_an_install(store, env):
    _synced(store, env)
    _go_stale(store)
    _ship(env, _pack(pack_version="2.0.1", tables=(_table(ROUTES),)))
    out = _sync(store, env)[WORKER]
    assert out["status"] == "failed" and ROUTES in out["detail"]

    _portal_edit_audit(store)
    before = _drift_metric("portal")
    _ship(env, _pack(pack_version="2.0.2", tables=(_table(ROUTES),)))
    out = _sync(store, env)[WORKER]
    assert out["status"] == "synced" and out["detail"] is None
    assert _drift_metric("portal") == before + 1


# (e4) the fix a person makes: bump the table's version ⇒ written as the seed, pack synced
def test_bumping_the_table_version_repairs_a_stale_table(store, env):
    _synced(store, env)
    _go_stale(store)
    assert _sync(store, env)[WORKER]["status"] == "failed"
    bumped = _table(ROUTES, "1.0.1")
    _ship(env, _pack(pack_version="2.0.1", tables=(bumped,)))

    out = _sync(store, env)[WORKER]

    assert out["status"] == "synced" and out["detail"] is None
    rows = fetch(store, "SELECT version, content_hash FROM pack_tables WHERE tenant_id = %s "
                        "AND name = %s ORDER BY version", (TENANT, ROUTES))
    assert [r["version"] for r in rows] == ["1.0.0", "1.0.1"]
    assert rows[-1]["content_hash"] == content_hash(bumped)
    assert _sync(store, env)[WORKER]["status"] == "skipped"  # and stays clean


# (e5) not drift: no stale state ⇒ nothing; a Portal version AHEAD of the pack is not compared
def test_clean_and_portal_ahead_tables_are_not_drift(store, env, caplog):
    table = _synced(store, env)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert _sync(store, env)[WORKER]["status"] == "skipped"
        rows = [dict(r) for r in table["rows"]]
        rows[0]["team"] = "Portal team"
        save_version(store, TENANT, ROUTES, base_version="1.0.0", rows=rows,
                     actor_sub="fixture.admin")
        out = _sync(store, env)[WORKER]
    assert out["status"] == "skipped" and _state(store)["status"] == "synced"
    assert [r for r in caplog.records
            if r.name == LOGGER and r.levelno >= logging.WARNING] == []


# (e6) the repo changed a table's rows and forgot the version: the install skips it (the
# database is "not older"), the gate says what that means — no Portal edit ⇒ failed
def test_a_table_changed_in_the_repo_without_a_version_bump_fails_the_pack(store, env):
    _synced(store, env)
    _ship(env, _pack(tables=(_table(ROUTES, team="Changed in the repo"),)))

    out = _sync(store, env)[WORKER]

    assert out["status"] == "failed" and ROUTES in out["detail"] and TENANT in out["detail"]
    assert fetch(store, "SELECT event_type FROM audit_events WHERE event_type = 'pack.failed' "
                        "AND payload_json->>'pack_id' = %s", (WORKER,))
