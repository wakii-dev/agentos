"""Three-way per-cell merge when a pack installs a newer version of a pack table (spec
pack-sync-skip-older R-7…R-10, AD-8…AD-10, GitLab #3191).

A Portal edit (``pack_tables_admin.save_version``) must survive the next pack bump: per
cell, A (pack rows installed before) ≠ B (new pack) ⇒ B, else C (newest DB version).
Real PostgreSQL through ``pg_store``; synthetic, generic data (no use case known).

Red when reverted: without the merge the bump writes the pack rows verbatim (the Portal
``mail_to`` is lost, admin rows vanish); without ``pack_rows_json`` a re-seed or a second
bump has no A.
"""
from __future__ import annotations

import copy
import json
import logging

import pytest
from prometheus_client import REGISTRY

from services.runtime.migrations import pack_tables as migration
from services.runtime.workforce_seed import pack_sync_db
from services.runtime.workforce_seed.pack_tables import (
    NOTE_NO_BASE, NOTE_OVERWRITTEN, PackTableError, content_hash, install_tables, portal_edited,
    read_table, table_problems,
)
from services.runtime.workforce_seed.pack_tables_admin import save_version
from services.runtime.workforce_seed.pack_tables_merge import merge3

TENANT = "fixture_merge3"
PACK_ID = "fixture-merge3-pack"
NAME = "merge3_export_chains"
COLUMNS = [{"name": "chain", "type": "string"}, {"name": "mail_to", "type": "account_list"},
           {"name": "mail_body_template", "type": "string"}]
ROWS = [{"chain": "c1", "mail_to": ["team.a"], "mail_body_template": "body v1"},
        {"chain": "c2", "mail_to": ["team.b"], "mail_body_template": "body c2"}]


def _table(version: str, rows: list[dict], columns: list[dict] | None = None,
           **extra) -> dict:
    return {"name": NAME, "version": version, "description": "chains",
            "columns": copy.deepcopy(columns or COLUMNS), "rows": copy.deepcopy(rows),
            **extra}


def _install(store, *tables: dict, notes: list[dict] | None = None) -> list[str]:
    with store._conn() as conn:
        done = install_tables(store, conn, {"pack_id": PACK_ID, "tables": list(tables)},
                              TENANT, merge_notes=notes)
        conn.commit()
    return done


def _newest(store) -> dict:
    with store._conn() as conn:
        return read_table(store, conn, TENANT, NAME)


def _versions(store) -> list[str]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT version FROM pack_tables WHERE tenant_id = %s "
                                     "AND name = %s ORDER BY installed_at", (TENANT, NAME))
    return [str(r["version"]) for r in rows]


def _edit(store, base: str, rows: list[dict]) -> str:
    return save_version(store, TENANT, NAME, base_version=base, rows=rows,
                        actor_sub="fixture.admin")["version"]


def _portal_mail_to(rows: list[dict]) -> list[dict]:
    out = copy.deepcopy(rows)
    out[0]["mail_to"] = ["portal.team"]
    return out


# (1) R-7 — the Portal value stays where the pack did not change the cell
def test_portal_edit_survives_a_pack_bump_that_changes_another_cell(pg_store):
    _install(pg_store, _table("1.0.0", ROWS, row_key=["chain"]))
    edited = _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    assert edited == "1.0.1"
    bumped = copy.deepcopy(ROWS)
    bumped[0]["mail_body_template"] = "body v2"
    notes: list[dict] = []
    _install(pg_store, _table("1.1.0", bumped, row_key=["chain"]), notes=notes)

    top = _newest(pg_store)
    assert top["version"] == "1.1.0"
    assert top["rows"][0] == {"chain": "c1", "mail_to": ["portal.team"],
                              "mail_body_template": "body v2"}
    assert top["rows"][1] == ROWS[1]
    assert notes == []


# (2) R-10 — both changed the same cell: the pack wins and it is reported
def test_cell_changed_by_pack_and_portal_goes_to_the_pack_and_is_listed(pg_store):
    _install(pg_store, _table("1.0.0", ROWS))
    _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    bumped = copy.deepcopy(ROWS)
    bumped[0]["mail_to"] = ["pack.team"]
    notes: list[dict] = []
    _install(pg_store, _table("1.1.0", bumped), notes=notes)

    assert _newest(pg_store)["rows"][0]["mail_to"] == ["pack.team"]
    assert [(n["kind"], n["table"], n["column"]) for n in notes] == [
        (NOTE_OVERWRITTEN, NAME, "mail_to")]
    assert "c1" in notes[0]["key"]
    detail = pack_sync_db.merge_detail(
        pack_sync_db.merge_items({"tenant_id": TENANT, "table_merge": notes}))
    assert detail is not None and NAME in detail and "mail_to" in detail


# (3) R-8 — structure: new column, new row, admin row kept, pack-removed row removed
def test_structure_changes_merge_by_rule(pg_store):
    key = {"row_key": ["chain"]}
    _install(pg_store, _table("1.0.0", ROWS, **key))
    admin = copy.deepcopy(ROWS) + [{"chain": "c9", "mail_to": ["admin.team"],
                                    "mail_body_template": "admin row"}]
    _edit(pg_store, "1.0.0", admin)
    columns = COLUMNS + [{"name": "active", "type": "boolean"}]
    new_rows = [{**ROWS[0], "active": True},
                {"chain": "c3", "mail_to": ["team.c"], "mail_body_template": "c3",
                 "active": True}]  # c2 removed by the pack, c3 new
    _install(pg_store, _table("2.0.0", new_rows, columns, **key))

    rows = {r["chain"]: r for r in _newest(pg_store)["rows"]}
    assert set(rows) == {"c1", "c3", "c9"}
    assert rows["c1"]["active"] is True
    assert rows["c3"] == new_rows[1]
    assert rows["c9"] == {"chain": "c9", "mail_to": ["admin.team"],
                          "mail_body_template": "admin row", "active": False}


# (4) R-9 — no stored A (a version installed before #3191): C kept entirely, noted
def test_no_stored_pack_rows_keeps_the_database_and_says_so(pg_store):
    _install(pg_store, _table("1.0.0", ROWS))
    _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    with pg_store._conn() as conn:
        pg_store._exec(conn, "UPDATE pack_tables SET pack_rows_json = NULL "
                             "WHERE tenant_id = %s AND name = %s", (TENANT, NAME))
        conn.commit()
    bumped = copy.deepcopy(ROWS)
    bumped[0]["mail_to"] = ["pack.team"]
    bumped[1]["mail_body_template"] = "body c2 v2"
    notes: list[dict] = []
    _install(pg_store, _table("1.1.0", bumped), notes=notes)

    assert _newest(pg_store)["rows"] == _portal_mail_to(ROWS)
    assert notes == [{"kind": NOTE_NO_BASE, "table": NAME, "key": "", "column": ""}]
    assert "giữ nguyên DB" in pack_sync_db.merge_detail(
        pack_sync_db.merge_items({"table_merge": notes}))


# (4b) R-9 then R-7 — after a no-base install the next bump merges against the stored pack
def test_second_bump_after_a_no_base_install_merges(pg_store):
    _install(pg_store, _table("1.0.0", ROWS, row_key=["chain"]))
    _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    with pg_store._conn() as conn:
        pg_store._exec(conn, "UPDATE pack_tables SET pack_rows_json = NULL "
                             "WHERE tenant_id = %s AND name = %s", (TENANT, NAME))
        conn.commit()
    _install(pg_store, _table("1.1.0", ROWS, row_key=["chain"]))  # no base: DB kept, pack rows now stored
    bumped = copy.deepcopy(ROWS)
    bumped[0]["mail_body_template"] = "body v3"
    notes: list[dict] = []
    _install(pg_store, _table("1.2.0", bumped, row_key=["chain"]), notes=notes)

    top = _newest(pg_store)
    assert top["version"] == "1.2.0"
    assert top["rows"][0] == {"chain": "c1", "mail_to": ["portal.team"],
                              "mail_body_template": "body v3"}
    assert notes == []


# (5) AD-1…AD-7 — re-seeding the identical pack after a merge is a no-op
def test_reseed_of_an_identical_pack_writes_nothing(pg_store):
    _install(pg_store, _table("1.0.0", ROWS))
    _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    bumped = copy.deepcopy(ROWS)
    bumped[0]["mail_body_template"] = "body v2"
    _install(pg_store, _table("1.1.0", bumped))
    before = _versions(pg_store)

    assert _install(pg_store, _table("1.1.0", bumped)) == [f"{NAME}@1.1.0"]
    assert _versions(pg_store) == before
    with pytest.raises(PackTableError, match="DIFFERENT rows"):
        _install(pg_store, _table("1.1.0", ROWS))  # same version, other pack rows


# (6) AD-10 — a Portal edit carries the pack rows of the version it was edited from
def test_save_version_copies_pack_rows(pg_store):
    _install(pg_store, _table("1.0.0", ROWS))
    _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    with pg_store._conn() as conn:
        rows = pg_store._fetchall(conn, "SELECT version, pack_rows_json FROM pack_tables "
                                        "WHERE tenant_id = %s AND name = %s",
                                  (TENANT, NAME))
    stored = {str(r["version"]): r["pack_rows_json"] for r in rows}
    loads = (lambda v: json.loads(v) if isinstance(v, str) else v)  # noqa: E731
    assert loads(stored["1.0.0"]) == ROWS and loads(stored["1.0.1"]) == ROWS


# (7) P3.2 — the migration is idempotent and adds the column
def test_migration_runs_twice(pg_store):
    with pg_store._conn() as conn:
        migration.apply_postgres(conn)
        migration.apply_postgres(conn)
        row = pg_store._fetchone(
            conn, "SELECT data_type FROM information_schema.columns "
                  "WHERE table_name = 'pack_tables' AND column_name = 'pack_rows_json'", ())
    assert row is not None and row["data_type"] == "jsonb"


# (8) AD-8 — row_key validation
@pytest.mark.parametrize("row_key, ok", [
    (["chain"], True), (["chain", "mail_body_template"], True),
    (["missing"], False), (["mail_to"], False), ([], False), (["chain", "chain"], False),
    ("chain", False),
])
def test_row_key_validation(row_key, ok):
    problems = table_problems({"tables": [_table("1.0.0", ROWS, row_key=row_key)]})
    assert (problems == []) is ok, problems


def test_fallback_key_only_adds_rows_it_cannot_match():
    """No row_key: rows match on every scalar column of A. A row the pack changed in a
    scalar column cannot be matched: the pack's row is added, the database's row is kept
    (never edited or removed) — a table that edits such rows declares ``row_key``."""
    portal = _portal_mail_to(ROWS)
    table = _table("1.1.0", [{**ROWS[0], "mail_body_template": "body v2"}, ROWS[1]])
    result = merge3(table, base=ROWS, current=portal, current_columns=COLUMNS)
    assert sorted(r["mail_body_template"] for r in result["rows"]) == [
        "body c2", "body v1", "body v2"]
    assert portal[0] in result["rows"]


def test_merge_detail_caps_the_cells_it_names():
    from services.runtime.workforce_seed.pack_tables import NOTE_OVERWRITTEN
    items = [{"kind": NOTE_OVERWRITTEN, "table": "t", "key": f"k={n}", "column": "c",
              "tenant_id": "x"} for n in range(500)]
    detail = pack_sync_db.merge_detail(items)
    assert "500 ô" in detail and "và 480 ô khác" in detail and "k=25]" not in detail
    assert len(detail) < 1000


# ── #3232 — a table no Portal edit ever versioned has nothing to protect: the pack's rows
# verbatim (merge3 reads "no stored A" as A = B and keeps the DATABASE rows, i.e. a stale seed)

def _forget_pack_rows(store) -> None:
    """The state of a version installed before #3191: ``pack_rows_json`` NULL."""
    with store._conn() as conn:
        store._exec(conn, "UPDATE pack_tables SET pack_rows_json = NULL "
                          "WHERE tenant_id = %s AND name = %s", (TENANT, NAME))
        conn.commit()


def _seed_bump(rows: list[dict]) -> list[dict]:
    out = copy.deepcopy(rows)
    out[0]["mail_body_template"] = "body v2"
    out[0]["mail_to"] = ["team.new"]
    return out


# (a) no A, no Portal edit: the new version is B, not the stale rows of the database
@pytest.mark.parametrize("keyed", [True, False])
def test_no_stored_pack_rows_and_no_portal_edit_install_the_pack_rows(pg_store, keyed):
    extra = {"row_key": ["chain"]} if keyed else {}
    _install(pg_store, _table("1.0.0", ROWS, **extra))
    _forget_pack_rows(pg_store)
    bumped = _seed_bump(ROWS)
    notes: list[dict] = []
    _install(pg_store, _table("1.1.0", bumped, **extra), notes=notes)

    top = _newest(pg_store)
    assert (top["version"], top["rows"]) == ("1.1.0", bumped)
    assert top["content_hash"] == content_hash({"columns": COLUMNS, "rows": bumped})
    assert notes == []


# (b) no A, no Portal edit: a row new in the pack is present (merge3 dropped it as "removed")
def test_a_row_new_in_the_pack_is_not_dropped_when_there_is_no_stored_pack_rows(pg_store):
    _install(pg_store, _table("1.0.0", ROWS, row_key=["chain"]))
    _forget_pack_rows(pg_store)
    bumped = copy.deepcopy(ROWS) + [{"chain": "c3", "mail_to": ["team.c"],
                                     "mail_body_template": "c3"}]
    _install(pg_store, _table("1.1.0", bumped, row_key=["chain"]))

    assert _newest(pg_store)["rows"] == bumped


# (c) no row_key and A present: a row the pack changed replaces the old one, no leftover
def test_a_changed_row_of_a_table_without_row_key_leaves_no_old_row(pg_store):
    _install(pg_store, _table("1.0.0", ROWS))
    bumped = copy.deepcopy(ROWS)
    bumped[0]["mail_body_template"] = "body v2"
    _install(pg_store, _table("1.1.0", bumped))

    assert _newest(pg_store)["rows"] == bumped  # merge3 alone would keep the "body v1" row too


# (d) a Portal edit IS the evidence: the merge stays as #3191 has it, and the note is loud
def test_portal_edit_with_no_stored_pack_rows_keeps_the_portal_cells_and_warns(pg_store, caplog):
    _install(pg_store, _table("1.0.0", ROWS, row_key=["chain"]))
    _edit(pg_store, "1.0.0", _portal_mail_to(ROWS))
    _forget_pack_rows(pg_store)
    notes: list[dict] = []
    _install(pg_store, _table("1.1.0", _seed_bump(ROWS), row_key=["chain"]), notes=notes)

    assert _newest(pg_store)["rows"][0]["mail_to"] == ["portal.team"]
    assert [n["kind"] for n in notes] == [NOTE_NO_BASE]
    before = REGISTRY.get_sample_value("agentos_pack_sync_table_no_base_total",
                                       {"pack": PACK_ID}) or 0.0
    with caplog.at_level(logging.WARNING, logger="agentos.runtime.workforce_seed.pack_sync"):
        pack_sync_db.count_merge(PACK_ID, pack_sync_db.merge_items(
            {"tenant_id": TENANT, "table_merge": notes}))
    assert [r.levelno for r in caplog.records if r.levelno >= logging.WARNING] == [logging.WARNING]
    assert NAME in caplog.text and TENANT in caplog.text
    assert REGISTRY.get_sample_value("agentos_pack_sync_table_no_base_total",
                                     {"pack": PACK_ID}) == before + 1


# (g) F3 — the evidence is scoped to (tenant, table): 2 tenants × 2 tables, one Portal edit
def test_the_portal_edit_protects_only_its_own_tenant_and_table(pg_store):
    other_tenant, other_name = f"{TENANT}_b", f"{NAME}_2"
    cells = [(TENANT, NAME), (other_tenant, NAME), (TENANT, other_name),
             (other_tenant, other_name)]
    with pg_store._conn() as conn:
        for tenant, name in cells:
            install_tables(pg_store, conn, {"pack_id": PACK_ID, "tables": [
                {**_table("1.0.0", ROWS, row_key=["chain"]), "name": name}]}, tenant)
        pg_store._exec(conn, "UPDATE pack_tables SET pack_rows_json = NULL WHERE name = ANY(%s)",
                       ([NAME, other_name],))  # no stored A: merge3 would keep the database
        conn.commit()
    save_version(pg_store, TENANT, NAME, base_version="1.0.0", rows=_portal_mail_to(ROWS),
                 actor_sub="fixture.admin")  # the ONE Portal edit: (TENANT, NAME)
    with pg_store._conn() as conn:
        assert portal_edited(pg_store, conn, TENANT, [NAME, other_name]) == {NAME}
        assert portal_edited(pg_store, conn, other_tenant, [NAME, other_name]) == set()

    bumped = _seed_bump(ROWS)
    with pg_store._conn() as conn:
        for tenant, name in cells:
            install_tables(pg_store, conn, {"pack_id": PACK_ID, "tables": [
                {**_table("1.1.0", bumped, row_key=["chain"]), "name": name}]}, tenant)
        conn.commit()

    def rows(tenant: str, name: str) -> list[dict]:
        with pg_store._conn() as conn:
            return read_table(pg_store, conn, tenant, name)["rows"]

    assert rows(TENANT, NAME) == _portal_mail_to(ROWS)  # protected: merge3 keeps the edit
    assert rows(other_tenant, NAME) == bumped  # same table, other tenant: the seed
    assert rows(TENANT, other_name) == bumped  # same tenant, other table: the seed
    assert rows(other_tenant, other_name) == bumped


# (f) the CI state of 2026-12-15, shrunk: 1.55.0 holds the old seed (13 rows say "58…",
# pack_rows_json NULL) and the pack's 1.56.0 has none — the table must end equal to the seed
def test_a_table_holding_the_previous_seed_ends_equal_to_the_new_seed(pg_store):
    cols = [{"name": "field", "type": "string"}, {"name": "rule", "type": "string"}]
    old = [{"field": f"f{n:02d}", "rule": "bắt đầu bằng 58" if n < 13 else "bắt buộc"}
           for n in range(15)]
    new = [{"field": f"f{n:02d}", "rule": "bắt buộc"} for n in range(15)]
    _install(pg_store, _table("1.55.0", old, cols))
    _forget_pack_rows(pg_store)
    _install(pg_store, _table("1.56.0", new, cols))

    top = _newest(pg_store)
    assert top["version"] == "1.56.0" and top["rows"] == new
    assert top["content_hash"] == content_hash({"columns": cols, "rows": new})
    assert not [r for r in top["rows"] if "58" in r["rule"]]
