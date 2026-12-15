"""Pack tables with an owner tenant (spec pack-table-owner-tenant R-1…R-5, GitLab #3213).

One tenant edits a table that declares ``owner_tenant``; every other tenant of the ho_shared
pack holds an exact copy, written on a Portal save at the owner and on pack sync. Real
PostgreSQL through ``pg_store``; synthetic, generic data (no use case known).

Red when reverted: without ``owner_problems`` a stray owner passes; without the copy in
``save_version`` the other tenant keeps its old rows; without ``_owned_elsewhere`` the copy is
listed and editable; without ``sync_owned_copies`` the tenants drift; without the first merge
a copy-only edit is lost silently; without the shared ``max + 1`` version the PK clashes.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.migrations import pack_tables as migration
from services.runtime.workforce_seed import pack_sync_db, pack_tables_admin
from services.runtime.workforce_seed.pack_tables import (
    NOTE_OVERWRITTEN, PackTableError, install_tables, read_table, table_problems,
)
from services.runtime.workforce_seed.pack_tables_admin import (
    PackTableNotOwner, list_tables, save_version, table_view,
)
from services.runtime.workforce_seed.pack_tables_owner import sync_owned_copies
from services.tests._dwf_lib_support import store  # noqa: F401 — the PG fixture

OWNER, COPY = "fixture_owner_a", "fixture_owner_b"
PACK_ID = "fixture-owner-pack"
NAME = "owner_title_policy"
COLUMNS = [{"name": "code", "type": "string"}, {"name": "exempt", "type": "boolean"},
           {"name": "label", "type": "string"}]
ROWS = [{"code": "01040", "exempt": False, "label": "lead"},
        {"code": "02000", "exempt": False, "label": "staff"}]


def _table(version: str, rows: list[dict], owner: str | None = OWNER) -> dict:
    out = {"name": NAME, "version": version, "description": "policy", "row_key": ["code"],
           "columns": copy.deepcopy(COLUMNS), "rows": copy.deepcopy(rows)}
    if owner is not None:
        out["owner_tenant"] = owner
    return out


def _pack(*tables: dict, tenants=(OWNER, COPY)) -> dict:
    return {"pack_id": PACK_ID, "deployment": {"kind": "ho_shared", "tenants": list(tenants)},
            "tables": list(tables)}


def _install(store, pack: dict, tenant: str, notes: list[dict] | None = None) -> None:
    with store._conn() as conn:
        install_tables(store, conn, pack, tenant, merge_notes=notes)
        conn.commit()


def _sync_pack(store, pack: dict) -> list[dict]:
    """What the loader does for an ho_shared pack: every tenant, then the owned copies."""
    notes: list[dict] = []
    for tenant in pack["deployment"]["tenants"]:
        _install(store, pack, tenant, notes)
    return notes + sync_owned_copies(store, pack)


def _newest(store, tenant: str) -> dict:
    with store._conn() as conn:
        return read_table(store, conn, tenant, NAME)


def _set_exempt(rows: list[dict], code: str, value: bool = True) -> list[dict]:
    out = copy.deepcopy(rows)
    for r in out:
        if r["code"] == code:
            r["exempt"] = value
    return out


# (1) R-1 — owner_tenant must be a tenant of an ho_shared pack
@pytest.mark.parametrize("pack, fragment", [
    (_pack(_table("1.0.0", ROWS, owner="nowhere")), "not in deployment.tenants"),
    ({"pack_id": PACK_ID, "tenant_id": OWNER, "tables": [_table("1.0.0", ROWS)]},
     "needs deployment.kind ho_shared"),
    (_pack(_table("1.0.0", ROWS, owner="")), "must be a tenant slug"),
])
def test_owner_tenant_validation(pack, fragment):
    problems = table_problems(pack)
    assert any(NAME in p and fragment in p for p in problems), problems


def test_a_valid_owner_tenant_has_no_problem():
    assert table_problems(_pack(_table("1.0.0", ROWS))) == []


# (2) R-2 — a save at the owner writes the same version + rows into the other tenant
def test_save_at_owner_copies_to_the_other_tenant_and_flags_both(pg_store, monkeypatch):
    from services.runtime.skills import dependents

    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS)))
    monkeypatch.setattr(pack_tables_admin, "bound_workflows", lambda s, c, tenant, n: [
        {"workflow_id": f"wf_{tenant}", "workflow_name": "wf", "workflow_status": "published",
         "bound_version": "1.0.0"}])
    calls: list[tuple] = []
    monkeypatch.setattr(dependents, "propose_upgrades", lambda store, tenant, **kw: (
        calls.append((tenant, kw["to_version"], list(kw["targets"]))) or [{"tenant": tenant}]))

    edited = _set_exempt(ROWS, "01040")
    out = save_version(pg_store, OWNER, NAME, base_version="1.0.0", rows=edited,
                       actor_sub="fixture.lead")

    assert out["version"] == "1.0.1" and out["copied_to"] == [COPY]
    owner, held = _newest(pg_store, OWNER), _newest(pg_store, COPY)
    assert (held["version"], held["rows"]) == ("1.0.1", edited)
    assert held["content_hash"] == owner["content_hash"]
    assert sorted(c[0] for c in calls) == [OWNER, COPY]
    assert all(c[1] == "1.0.1" for c in calls)
    audits = [r for r in pg_store.list_audit(page_size=200)[0]
              if r.get("event_type") == pack_tables_admin.AUDIT_EVENT]
    assert sorted(r.get("tenant_id") for r in audits) == [OWNER, COPY]


# (3) R-3 — the copy is not listed nor editable at the other tenant (platform admin too)
def test_non_owner_cannot_see_or_save_the_copy(pg_store):
    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS)))
    assert [t["name"] for t in list_tables(pg_store, OWNER)] == [NAME]
    assert list_tables(pg_store, COPY) == []
    assert not pack_tables_admin.has_editable_tables(pg_store, COPY, frozenset({"ams.lead"}))
    with pytest.raises(PackTableNotOwner) as exc:
        save_version(pg_store, COPY, NAME, base_version="1.0.0",
                     rows=_set_exempt(ROWS, "01040"), actor_sub="fixture.admin")
    assert exc.value.owner_tenant == OWNER
    with pytest.raises(PackTableNotOwner):
        table_view(pg_store, COPY, NAME)
    assert _newest(pg_store, COPY)["version"] == "1.0.0"


# (4) R-4 — after a pack sync every tenant ends on the owner's content
def test_pack_sync_gives_the_copy_the_owner_content(pg_store):
    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS)))
    save_version(pg_store, OWNER, NAME, base_version="1.0.0",
                 rows=_set_exempt(ROWS, "01040"), actor_sub="fixture.lead")
    bumped = copy.deepcopy(ROWS) + [{"code": "03000", "exempt": False, "label": "new"}]
    _sync_pack(pg_store, _pack(_table("1.1.0", bumped)))
    owner, held = _newest(pg_store, OWNER), _newest(pg_store, COPY)
    assert owner["version"] == held["version"] == "1.1.0"
    assert owner["content_hash"] == held["content_hash"]
    assert {r["code"]: r["exempt"] for r in held["rows"]} == {
        "01040": True, "02000": False, "03000": False}
    # a second sync writes nothing
    _sync_pack(pg_store, _pack(_table("1.1.0", bumped)))
    assert _newest(pg_store, COPY)["version"] == "1.1.0"


# (5) R-5 — first time owner_tenant: a copy-only edit moves to the owner, a clash is noted
def test_first_owner_sync_brings_a_copy_only_edit_into_the_owner(pg_store):
    legacy = _pack(_table("1.0.0", ROWS, owner=None))
    _sync_pack(pg_store, legacy)
    save_version(pg_store, COPY, NAME, base_version="1.0.0",
                 rows=_set_exempt(ROWS, "01040"), actor_sub="fixture.lead")

    notes = _sync_pack(pg_store, _pack(_table("1.0.1", ROWS)))

    owner, held = _newest(pg_store, OWNER), _newest(pg_store, COPY)
    assert {r["code"]: r["exempt"] for r in owner["rows"]}["01040"] is True
    assert owner["content_hash"] == held["content_hash"]
    assert owner["version"] == held["version"]
    assert [n for n in notes if n["kind"] == NOTE_OVERWRITTEN] == []


def test_first_owner_sync_both_edited_owner_wins_and_is_listed(pg_store):
    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS, owner=None)))
    for tenant, label in ((OWNER, "owner label"), (COPY, "copy label")):
        rows = copy.deepcopy(ROWS)
        rows[0]["label"] = label
        save_version(pg_store, tenant, NAME, base_version="1.0.0", rows=rows,
                     actor_sub="fixture.lead")

    notes = _sync_pack(pg_store, _pack(_table("1.0.1", ROWS)))

    held = _newest(pg_store, COPY)
    assert held["rows"][0]["label"] == "owner label"
    over = [n for n in notes if n["kind"] == NOTE_OVERWRITTEN]
    assert [(n["table"], n["column"], n["tenant_id"]) for n in over] == [
        (NAME, "label", COPY)]
    detail = pack_sync_db.merge_detail(pack_sync_db.merge_items(
        {"instances": [{"tenant_id": COPY, "table_merge": [
            {k: v for k, v in n.items() if k != "tenant_id"} for n in over]}]}))
    assert detail is not None and NAME in detail and "label" in detail


# (5b) #3232 — a pre-owner copy no Portal edit ever versioned holds a stale seed, not an edit:
# its rows must not be carried into the owner (the evidence is the audit row, as for merge3)
def test_first_owner_sync_does_not_carry_a_stale_seed_of_an_unedited_copy(pg_store):
    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS, owner=None)))
    with pg_store._conn() as conn:  # the copy serves other rows at the pack's version
        pg_store._exec(conn, "UPDATE pack_tables SET rows_json = %s WHERE tenant_id = %s "
                             "AND name = %s", (pg_store._json(_set_exempt(ROWS, "01040")),
                                               COPY, NAME))
        conn.commit()

    _sync_pack(pg_store, _pack(_table("1.0.1", ROWS)))

    owner, held = _newest(pg_store, OWNER), _newest(pg_store, COPY)
    assert owner["rows"] == ROWS and held["rows"] == ROWS
    assert owner["content_hash"] == held["content_hash"]


# (5c) #3232 F1 — the audit rows the sync itself writes (actor pack-sync, source owner_copy)
# are not a Portal edit: a synced owner table and its copy, no Portal edit, take the seed
def test_owner_copy_audit_rows_of_the_sync_are_not_a_portal_edit(pg_store):
    pack = _pack(_table("1.0.0", ROWS))
    _sync_pack(pg_store, pack)
    with pg_store._conn() as conn:  # the copy drifts from the owner at the same version
        pg_store._exec(conn, "UPDATE pack_tables SET rows_json = %s, content_hash = 'drifted' "
                             "WHERE tenant_id = %s AND name = %s",
                       (pg_store._json(_set_exempt(ROWS, "01040")), COPY, NAME))
        conn.commit()
    sync_owned_copies(pg_store, pack)  # the sync re-copies: one audit row per tenant
    with pg_store._conn() as conn:
        audits = pg_store._fetchall(
            conn, "SELECT tenant_id, actor, payload_json->>'source' AS source FROM audit_events "
                  "WHERE event_type = %s", (pack_tables_admin.AUDIT_EVENT,))
        pg_store._exec(conn, "UPDATE pack_tables SET pack_rows_json = NULL WHERE name = %s",
                       (NAME,))  # no stored A: only the evidence tells merge3 from the seed
        conn.commit()
    assert sorted((a["tenant_id"], a["actor"], a["source"]) for a in audits) == [
        (OWNER, "pack-sync", "owner_copy"), (COPY, "pack-sync", "owner_copy")]
    assert _newest(pg_store, OWNER)["version"] == "1.0.1"

    bumped = copy.deepcopy(ROWS) + [{"code": "03000", "exempt": False, "label": "new"}]
    _sync_pack(pg_store, _pack(_table("1.1.0", bumped)))

    owner, held = _newest(pg_store, OWNER), _newest(pg_store, COPY)
    assert (owner["version"], owner["rows"]) == ("1.1.0", bumped)
    assert (held["version"], held["rows"]) == ("1.1.0", bumped)


# (6) AD-3 — a copy already ahead of the owner: shared max + 1, no primary-key clash
def test_copy_ahead_of_owner_gets_a_shared_next_version(pg_store):
    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS, owner=None)))
    rows = ROWS
    for base in ("1.0.0", "1.0.1"):  # the copy is two Portal edits ahead
        rows = _set_exempt(rows, "02000", base == "1.0.0")
        save_version(pg_store, COPY, NAME, base_version=base, rows=rows,
                     actor_sub="fixture.lead")

    _sync_pack(pg_store, _pack(_table("1.0.1", ROWS)))

    owner, held = _newest(pg_store, OWNER), _newest(pg_store, COPY)
    assert owner["version"] == held["version"] == "1.0.3"
    assert owner["content_hash"] == held["content_hash"]
    out = save_version(pg_store, OWNER, NAME, base_version="1.0.3",
                       rows=_set_exempt(owner["rows"], "01040"), actor_sub="fixture.lead")
    assert out["version"] == "1.0.4" and _newest(pg_store, COPY)["version"] == "1.0.4"


# (7) AD-4 — a single-tenant run at the copy reads the owner from the DB; no owner ⇒ loud
def test_single_tenant_sync_without_owner_fails_loud(pg_store):
    pack = _pack(_table("1.0.0", ROWS))
    _install(pg_store, pack, COPY)
    with pytest.raises(PackTableError, match="owner tenant"):
        sync_owned_copies(pg_store, pack, COPY)


def test_single_tenant_sync_reads_the_owner_rows(pg_store):
    pack = _pack(_table("1.0.0", ROWS))
    _sync_pack(pg_store, pack)
    save_version(pg_store, OWNER, NAME, base_version="1.0.0",
                 rows=_set_exempt(ROWS, "01040"), actor_sub="fixture.lead")
    with pg_store._conn() as conn:  # simulate a copy that missed the save
        pg_store._exec(conn, "DELETE FROM pack_tables WHERE tenant_id = %s AND version = %s",
                       (COPY, "1.0.1"))
        conn.commit()
    sync_owned_copies(pg_store, pack, COPY)
    assert _newest(pg_store, COPY)["content_hash"] == _newest(pg_store, OWNER)["content_hash"]


# (8) P3.2 — the migration is idempotent and adds the column
def test_migration_runs_twice(pg_store):
    with pg_store._conn() as conn:
        migration.apply_postgres(conn)
        migration.apply_postgres(conn)
        row = pg_store._fetchone(
            conn, "SELECT data_type, is_nullable FROM information_schema.columns "
                  "WHERE table_name = 'pack_tables' AND column_name = 'owner_tenant'", ())
    assert row is not None and row["data_type"] == "text" and row["is_nullable"] == "YES"


def test_install_stores_owner_tenant(pg_store):
    _sync_pack(pg_store, _pack(_table("1.0.0", ROWS)))
    with pg_store._conn() as conn:
        rows = pg_store._fetchall(conn, "SELECT tenant_id, owner_tenant FROM pack_tables "
                                        "WHERE name = %s ORDER BY tenant_id", (NAME,))
    assert [(r["tenant_id"], r["owner_tenant"]) for r in rows] == [(OWNER, OWNER), (COPY, OWNER)]
    assert json.dumps(rows, default=str)  # rows are plain data


# (9) R-4 through the real loader: a Portal save at the owner, then a boot re-sync with
# on_older='skip' — the copy stays on the owner's version, nothing skipped, no new version.
def test_loader_resync_after_owner_save_keeps_copy_equal_and_writes_nothing(store):
    from services.runtime.workforce_seed import seed_worker_pack
    from services.tests._dwf_lib_support import OTHER_TENANT, TENANT, install_library
    from services.tests.test_pack_sync_retire import shared

    install_library(store, tenants=(TENANT, OTHER_TENANT))
    pack = shared()
    pack["tables"] = [_table("1.0.0", ROWS, owner=TENANT)]
    seed_worker_pack(store, copy.deepcopy(pack))

    def newest(tenant):
        with store._conn() as conn:
            return read_table(store, conn, tenant, NAME)

    assert newest(OTHER_TENANT)["content_hash"] == newest(TENANT)["content_hash"]
    edited = _set_exempt(ROWS, "01040")
    save_version(store, TENANT, NAME, base_version="1.0.0", rows=edited, actor_sub="fx")
    summary = seed_worker_pack(store, copy.deepcopy(pack), on_older="skip")
    skipped = [s for inst in summary.get("instances") or [summary]
               for s in inst.get("skipped") or [] if s.get("kind") == "table"]
    assert skipped == []
    assert (newest(OTHER_TENANT)["version"], newest(OTHER_TENANT)["rows"]) == ("1.0.1", edited)
    with store._conn() as conn:
        count = store._fetchone(conn, "SELECT count(*) AS n FROM pack_tables WHERE name = %s",
                                (NAME,))["n"]
    assert count == 4  # 1.0.0 + 1.0.1 in each tenant, the re-sync added none
    # a pack bump: the owner merges it, the copy (skipped by _install) follows only via the sync
    bumped = copy.deepcopy(ROWS) + [{"code": "03000", "exempt": False, "label": "new"}]
    pack["tables"] = [_table("1.1.0", bumped, owner=TENANT)]
    seed_worker_pack(store, copy.deepcopy(pack), on_older="skip")
    assert newest(OTHER_TENANT)["version"] == newest(TENANT)["version"] == "1.1.0"
    assert newest(OTHER_TENANT)["content_hash"] == newest(TENANT)["content_hash"]
