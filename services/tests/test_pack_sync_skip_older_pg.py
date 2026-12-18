"""Pack sync — an item that is NOT newer than the database is skipped, not a failed pack
(spec pack-sync-skip-older R-1..R-6; GitLab #3050).

The database may be AHEAD of the image: a Portal publish mints the next workflow version
(the number the repo then reuses), a Portal edit makes a newer table version. Real
PostgreSQL, the real sync pass (``pack_sync.run``) on the synthetic library + worker packs
of ``_dwf_lib_support`` — the two incidents of 2026-12-10 are rebuilt with generic data:

* #2724 — the database's CURRENT version has the pack's number with another definition;
* #3040 — an OLDER version row has the pack's number with another definition.

Red when the fix is reverted: the pack is ``failed`` and nothing of it installs.
"""
from __future__ import annotations

import copy
import json
import logging

import pytest
from prometheus_client import REGISTRY

from services.runtime.workforce_seed import PackValidationError, pack_sync, seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    MAINTAINER, TENANT, fetch, library_pack, store, worker_pack_v2,
)
from services.tests.test_pack_sync_run_pg import fake_trial

LIB, WORKER = "library-demo", "dwf-lib-demo"
WF, WF2 = "wf_dwf_lib_main", "wf_dwf_lib_second"
ROUTES, CODES = "skip_demo_routes", "skip_demo_codes"


def _table(name: str, version: str = "1.0.0", team: str = "Payment", **extra) -> dict:
    return {"name": name, "version": version, "description": "Mã → nhóm xử lý",
            "columns": [{"name": "code", "type": "string"}, {"name": "team", "type": "string"}],
            "rows": [{"code": "A1", "team": team}, {"code": "B2", "team": "Data platform"}],
            **extra}


def _pack(*, wf_version: str = "2.0.0", pack_version: str | None = None,
          title: str | None = None, tables: tuple[dict, ...] = ()) -> dict:
    """The worker pack; ``title`` edits ONE step of the main workflow (another definition,
    the second workflow untouched); ``pack_version`` moves alone (the workflows keep theirs)."""
    pack = worker_pack_v2(version=wf_version)
    if title:
        pack["workflows"][0]["definition"]["steps"][1]["title"] = title
    pack["pack_version"] = pack_version or wf_version
    if tables:
        pack["tables"] = [copy.deepcopy(t) for t in tables]
    return pack


@pytest.fixture
def env(tmp_path):
    packs = tmp_path / "packs"
    packs.mkdir()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"libraries": [LIB], "workers": [WORKER],
                                    "excluded": []}), encoding="utf-8")
    env = {"packs": packs, "manifest": manifest}
    _ship(env, library_pack())
    return env


def _ship(env, document: dict) -> None:
    (env["packs"] / f"{document['pack_id']}.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8")


def _sync(store, env) -> dict[str, dict]:
    results = pack_sync.run(store, mode="auto", maintainer_sub=MAINTAINER,
                            manifest_path=env["manifest"], pack_dir=env["packs"],
                            trial=fake_trial)
    return {r["pack_id"]: r for r in results}


def _workflow(store, wf_id: str = WF) -> dict:
    """Everything of the ``workflows`` row a pack install could write."""
    return fetch(store, "SELECT status, version, current_version_id, name, worker_id, "
                        "definition_json::text AS definition, updated_at, published_at "
                        "FROM workflows WHERE id=%s", (wf_id,))[0]


def _versions(store, wf_id: str = WF) -> list[tuple[str, str]]:
    return [(r["version"], r["definition_hash"]) for r in fetch(
        store, "SELECT version, definition_hash FROM workflow_versions WHERE workflow_id=%s "
               "ORDER BY version", (wf_id,))]


def _strategies(store, wf_id: str = WF) -> list[dict]:
    return fetch(store, "SELECT server_key, token_strategy, source, updated_by, updated_at "
                        "FROM mcp_usage_strategies WHERE workflow_id=%s ORDER BY server_key",
                 (wf_id,))


def _tables(store) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    for r in fetch(store, "SELECT name, version, rows_json::text AS rows FROM pack_tables "
                          "WHERE tenant_id=%s ORDER BY name, version", (TENANT,)):
        out.setdefault(r["name"], []).append((r["version"], r["rows"]))
    return out


def _portal_publish(store, wf_id: str = WF) -> str:
    """What the Portal's publish does: mint the NEXT version (minor bump) of the workflow's
    current definition through the one writer, and make it current + published."""
    from services.runtime.workflow_versions import publish_version, set_published

    with store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT definition_json FROM workflows WHERE id=%s", (wf_id,))
            definition = dict(cur.fetchone())["definition_json"]
            if isinstance(definition, str):
                definition = json.loads(definition)
            out = publish_version(cur, wf_id, definition, published_by="portal.user-0001",
                                  changelog="xuất bản lại từ Portal", tenant_id=TENANT)
            set_published(cur, wf_id, tenant_id=TENANT, version_id=out["version_id"],
                          version=out["version"], definition=definition,
                          actor="portal.user-0001", source="portal")
        # a person also owns the usage strategies from here on (R-6: the pack must not)
        store._exec(conn, "UPDATE mcp_usage_strategies SET updated_by='portal.user-0001' "
                          "WHERE workflow_id=%s", (wf_id,))
        conn.commit()
    return out["version"]


def _skipped_metric(kind: str) -> float:
    return REGISTRY.get_sample_value("agentos_pack_sync_items_skipped_total",
                                     {"pack": WORKER, "kind": kind}) or 0.0


def _last_audit(store) -> dict:
    return fetch(store, "SELECT event_type, payload_json FROM audit_events WHERE event_type "
                        "LIKE 'pack.%%' AND payload_json->>'pack_id'=%s ORDER BY id DESC "
                        "LIMIT 1", (WORKER,))[0]


def _item(kind: str, item_id: str, pack_version: str, db_version: str) -> dict:
    return {"kind": kind, "id": item_id, "pack_version": pack_version,
            "db_version": db_version, "tenant_id": TENANT}


@pytest.fixture
def installed(store, env):
    """The pack at 2.0.0 synced: both workflows published, the usage strategies written."""
    _ship(env, _pack(tables=(_table(ROUTES),)))
    first = _sync(store, env)
    assert (first[LIB]["status"], first[WORKER]["status"]) == ("synced", "synced")
    assert first[WORKER]["detail"] is None
    assert _workflow(store)["status"] == "published" and _strategies(store)
    return store


# ── R-1, R-3, R-6: the workflow ─────────────────────────────────────────────


def test_a_workflow_the_portal_published_at_the_packs_number_is_skipped(installed, env, caplog):
    """#2724: the Portal minted 2.1.0 (current); the pack now carries 2.1.0 with ANOTHER
    definition + a new table. The table installs, the workflow is left alone, the pack is
    ``synced`` and the skipped item is in detail, log, metric and audit."""
    store = installed
    assert _portal_publish(store) == "2.1.0"
    before = (_workflow(store), _versions(store), _strategies(store))
    counted = (_skipped_metric("workflow"), _skipped_metric("table"))
    _ship(env, _pack(wf_version="2.1.0", title="Bước đã sửa trong repo",
                     tables=(_table(ROUTES), _table(CODES))))

    with caplog.at_level(logging.WARNING, logger="agentos.runtime.workforce_seed.pack_sync"):
        result = _sync(store, env)[WORKER]

    assert result["status"] == "synced"
    assert result["detail"] == f"bỏ qua (DB mới hơn): workflow {WF} pack 2.1.0 / DB 2.1.0"
    # R-1: the other items of the pack are installed …
    assert [v for v, _ in _tables(store)[CODES]] == ["1.0.0"]
    assert _workflow(store, WF2)["version"] == "2.1.0"
    # … R-6: and nothing of the skipped workflow was written by the pack
    assert (_workflow(store), _versions(store), _strategies(store)) == before
    assert before[0]["status"] == "published" and before[0]["version"] == "2.1.0"
    # R-3: state row, WARNING line, metric, audit
    state = fetch(store, "SELECT status, detail FROM pack_sync_state WHERE pack_id=%s",
                  (WORKER,))[0]
    assert state == {"status": "synced", "detail": result["detail"]}
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
                and r.name == "agentos.runtime.workforce_seed.pack_sync"]
    assert len(warnings) == 1 and WF in warnings[0] and "2.1.0" in warnings[0]
    assert (_skipped_metric("workflow"), _skipped_metric("table")) == (
        counted[0] + 1, counted[1])
    audit = _last_audit(store)
    assert audit["event_type"] == "pack.synced"
    assert audit["payload_json"]["skipped"] == [_item("workflow", WF, "2.1.0", "2.1.0")]


def test_a_pack_number_the_portal_already_passed_is_skipped(installed, env):
    """#3040: the Portal minted 2.1.0 then 2.2.0 (current); the pack carries 2.1.0 with its
    own definition — the 2.1.0 row exists with another one. Skipped; current stays 2.2.0."""
    store = installed
    assert [_portal_publish(store), _portal_publish(store)] == ["2.1.0", "2.2.0"]
    before = (_workflow(store), _versions(store), _strategies(store))
    _ship(env, _pack(wf_version="2.1.0", title="Bước đã sửa trong repo",
                     tables=(_table(ROUTES),)))

    result = _sync(store, env)[WORKER]

    assert result["status"] == "synced"
    assert result["detail"] == f"bỏ qua (DB mới hơn): workflow {WF} pack 2.1.0 / DB 2.2.0"
    assert (_workflow(store), _versions(store), _strategies(store)) == before
    assert before[0]["version"] == "2.2.0" and _workflow(store, WF2)["version"] == "2.1.0"
    assert _last_audit(store)["payload_json"]["skipped"] == [
        _item("workflow", WF, "2.1.0", "2.2.0")]


def test_a_colliding_row_above_the_current_version_is_reported_at_its_own_number(installed, env):
    """The Portal minted 2.1.0, then the workflow went back to 2.0.0 (current). The pack's
    2.1.0 collides with the 2.1.0 ROW: the item names that number, never the lower
    current one under "DB mới hơn"."""
    store = installed
    assert _portal_publish(store) == "2.1.0"
    with store._conn() as conn:
        store._exec(conn, "UPDATE workflows SET version='2.0.0', current_version_id=(SELECT id "
                          "FROM workflow_versions WHERE workflow_id=%s AND version='2.0.0') "
                          "WHERE id=%s", (WF, WF))
        conn.commit()
    before = (_workflow(store), _versions(store), _strategies(store))
    assert before[0]["version"] == "2.0.0"
    _ship(env, _pack(wf_version="2.1.0", title="Bước đã sửa trong repo",
                     tables=(_table(ROUTES),)))

    result = _sync(store, env)[WORKER]

    assert result["status"] == "synced"
    assert result["detail"] == f"bỏ qua (DB mới hơn): workflow {WF} pack 2.1.0 / DB 2.1.0"
    assert (_workflow(store), _versions(store), _strategies(store)) == before
    assert _last_audit(store)["payload_json"]["skipped"] == [
        _item("workflow", WF, "2.1.0", "2.1.0")]


def _pack_examples(store, wf_id: str = WF) -> list[str]:
    return [r["text"] for r in fetch(
        store, "SELECT text FROM intent_example WHERE tenant_id=%s AND label=%s AND "
               "source_ref=%s ORDER BY text", (TENANT, f"workflow:{wf_id}", f"pack:{WORKER}"))]


def test_the_packs_intent_examples_are_not_written_for_a_skipped_workflow(installed, env):
    """AD-6: the authored examples belong to the definition that was NOT installed — the
    rows the first install wrote stay; a workflow of the same pack that installs gets its."""
    store = installed
    before = _pack_examples(store)
    assert before and _pack_examples(store, WF2) == []
    _portal_publish(store)
    edited = _pack(wf_version="2.1.0", title="Bước đã sửa trong repo", tables=(_table(ROUTES),))
    edited["workflows"][0]["intent"]["examples"] = [f"câu mẫu mới số {i} của repo"
                                                    for i in range(8)]
    edited["workflows"][1]["intent"] = {"examples": [f"câu mẫu quy trình hai số {i}"
                                                     for i in range(8)],
                                        "negative_examples": []}
    _ship(env, edited)

    assert _sync(store, env)[WORKER]["status"] == "synced"

    assert _pack_examples(store) == before
    assert len(_pack_examples(store, WF2)) == 8  # the installed one of the same pack


def test_a_skipped_workflow_is_not_counted_as_held_at_tested(installed, env):
    """The ``N quy trình ở tested`` note is for a refused publish — never a skipped item."""
    _portal_publish(installed)
    _ship(env, _pack(wf_version="2.1.0", title="Bước đã sửa trong repo",
                     tables=(_table(ROUTES),)))
    result = _sync(installed, env)[WORKER]
    assert result["status"] == "synced" and "tested" not in result["detail"]


# ── R-2: tables ─────────────────────────────────────────────────────────────


def _portal_edit(store, name: str, version: str, team: str) -> None:
    """A Portal edit of a pack table: a NEW version row owned by the same pack, and the audit
    row ``save_version`` writes for it (#3232: the evidence the table gate reads)."""
    from services.runtime.workforce_seed.pack_tables import install_tables
    from services.runtime.workforce_seed.pack_tables_admin import AUDIT_EVENT

    with store._conn() as conn:
        install_tables(store, conn, {"pack_id": WORKER,
                                     "tables": [_table(name, version, team)]}, TENANT)
        conn.commit()
    store.audit(event_type=AUDIT_EVENT, actor="portal.user-0001", tenant_id=TENANT,
                payload={"name": name, "pack_id": WORKER, "to_version": version})


def test_tables_that_are_not_newer_than_the_database_are_skipped(installed, env):
    """The database has ``routes`` 1.1.0 (a Portal edit); the pack carries 1.0.5 — never
    installed, older. ``codes`` is at 1.0.0 with other rows than the pack's 1.0.0. Both are
    left as they are; the new workflow version of the same pack installs."""
    store = installed
    _portal_edit(store, ROUTES, "1.1.0", "Sửa trên Portal")
    _portal_edit(store, CODES, "1.0.0", "Sửa trên Portal")
    before, counted = _tables(store), _skipped_metric("table")
    _ship(env, _pack(wf_version="2.0.1", tables=(_table(ROUTES, "1.0.5"), _table(CODES))))

    result = _sync(store, env)[WORKER]

    assert result["status"] == "synced"
    assert result["detail"] == (f"bỏ qua (DB mới hơn): table {ROUTES} pack 1.0.5 / DB 1.1.0; "
                                f"table {CODES} pack 1.0.0 / DB 1.0.0")
    assert _tables(store) == before and [v for v, _ in before[ROUTES]] == ["1.0.0", "1.1.0"]
    assert (_workflow(store)["version"], _workflow(store, WF2)["version"]) == ("2.0.1", "2.0.1")
    assert _skipped_metric("table") == counted + 2
    assert _last_audit(store)["payload_json"]["skipped"] == [
        _item("table", ROUTES, "1.0.5", "1.1.0"), _item("table", CODES, "1.0.0", "1.0.0")]


def test_other_edit_roles_at_the_same_table_version_still_fail_in_both_modes(installed, env):
    """Same version, same rows, other ``edit_roles``: a Portal edit always mints a new
    version and copies the roles, so this is a repo change without a bump — never "the
    database is ahead". Refused by hand AND under ``on_older='skip'`` (the sync)."""
    edited = _pack(pack_version="2.0.1", tables=(_table(ROUTES, edit_roles=["demo.lead"]),))
    for mode in ("refuse", "skip"):
        with pytest.raises(PackValidationError, match="different edit_roles"):
            seed_worker_pack(installed, copy.deepcopy(edited), on_older=mode)
    _ship(env, edited)
    result = _sync(installed, env)[WORKER]
    assert result["status"] == "failed" and "different edit_roles" in result["detail"]
    assert fetch(installed, "SELECT edit_roles_json FROM pack_tables WHERE name=%s",
                 (ROUTES,)) == [{"edit_roles_json": []}]


def test_a_table_another_pack_owns_still_fails_the_pack(installed, env):
    """Not "the database is ahead" but a pack error: refused in the sync too."""
    from services.runtime.workforce_seed.pack_tables import install_tables

    with installed._conn() as conn:
        install_tables(installed, conn, {"pack_id": "another-pack",
                                         "tables": [_table(CODES)]}, TENANT)
        conn.commit()
    _ship(env, _pack(pack_version="2.0.1", tables=(_table(ROUTES), _table(CODES))))
    result = _sync(installed, env)[WORKER]
    assert result["status"] == "failed" and "a name belongs to one pack" in result["detail"]


# ── R-5: no re-install on the next boot; a bump above the database installs ─


def test_a_second_pass_skips_the_pack_and_a_bump_above_the_database_installs(installed, env):
    store = installed
    _portal_publish(store)  # the database: 2.1.0
    _ship(env, _pack(wf_version="2.1.0", title="Bước đã sửa trong repo",
                     tables=(_table(ROUTES),)))
    assert _sync(store, env)[WORKER]["status"] == "synced"
    audits = fetch(store, "SELECT count(*) AS n FROM audit_events WHERE event_type LIKE "
                          "'pack.%%'")[0]["n"]
    counted = _skipped_metric("workflow")

    again = _sync(store, env)
    assert (again[LIB]["status"], again[WORKER]["status"]) == ("skipped", "skipped")
    assert fetch(store, "SELECT count(*) AS n FROM audit_events WHERE event_type LIKE "
                        "'pack.%%'")[0]["n"] == audits
    assert _skipped_metric("workflow") == counted  # nothing re-installed, nothing re-counted

    _ship(env, _pack(wf_version="2.2.0", title="Bước đã sửa trong repo",
                     tables=(_table(ROUTES),)))
    result = _sync(store, env)[WORKER]
    assert (result["status"], result["detail"]) == ("synced", None)
    assert _workflow(store)["version"] == "2.2.0"
    assert "Bước đã sửa trong repo" in _workflow(store)["definition"]


# ── R-4: the manual install still refuses ───────────────────────────────────


def test_a_manual_install_still_refuses_and_writes_nothing(installed):
    store = installed
    _portal_publish(store)
    _portal_edit(store, ROUTES, "1.1.0", "Sửa trên Portal")
    before = (_workflow(store), _versions(store), _tables(store))
    with pytest.raises(PackValidationError, match="already published with a DIFFERENT"):
        seed_worker_pack(store, _pack(wf_version="2.1.0", title="Bước đã sửa trong repo",
                                      tables=(_table(ROUTES),)))
    with pytest.raises(PackValidationError, match="only moves forward"):
        seed_worker_pack(store, _pack(tables=(_table(ROUTES, "1.0.5"),)))
    with pytest.raises(PackValidationError, match="DIFFERENT rows"):
        seed_worker_pack(store, _pack(tables=(_table(ROUTES, "1.1.0"),)))
    assert (_workflow(store), _versions(store), _tables(store)) == before


def test_on_older_skip_reports_the_items_on_the_install_summary(installed):
    """The contract the sync reads: ``skipped`` on the instance summary; a skipped
    workflow is neither ``published`` nor ``unpublished`` by this install."""
    _portal_publish(installed)
    summary = seed_worker_pack(installed, _pack(wf_version="2.1.0", title="Bước đã sửa",
                                                tables=(_table(ROUTES),)), on_older="skip")
    assert summary["skipped"] == [{"kind": "workflow", "id": WF, "pack_version": "2.1.0",
                                   "db_version": "2.1.0"}]
    assert summary["published"] == [WF2] and summary["unpublished"] == {}
    assert summary["workflow_ids"] == [WF, WF2]
    assert seed_worker_pack(installed, _pack(tables=(_table(ROUTES),)))["skipped"] == []


def test_an_unknown_on_older_is_refused_before_any_write(store):
    with pytest.raises(ValueError, match="on_older"):
        seed_worker_pack(store, _pack(), on_older="force")
    assert fetch(store, "SELECT 1 FROM workflows WHERE id=%s", (WF,)) == []


# ── AD-8: a pack shared by several tenants (pure: the wording + the gathering) ──


def test_items_of_several_tenant_instances_are_gathered_and_name_their_tenant():
    from services.runtime.workforce_seed import pack_sync_db as db

    item = {"kind": "table", "id": ROUTES, "pack_version": "1.0.5", "db_version": "1.1.0"}
    wf = {"kind": "workflow", "id": WF, "pack_version": "2.1.0", "db_version": "2.2.0"}
    shared = {"instances": [{"tenant_id": "fptshop", "skipped": [item, wf]},
                            {"tenant_id": "long_chau", "skipped": [item]},
                            {"tenant_id": "other", "skipped": []}]}
    items = db.skipped_items(shared)
    assert items == [{**item, "tenant_id": "fptshop"}, {**wf, "tenant_id": "fptshop"},
                     {**item, "tenant_id": "long_chau"}]
    assert db.skipped_detail(items) == (
        f"bỏ qua (DB mới hơn): table {ROUTES} pack 1.0.5 / DB 1.1.0 (fptshop); "
        f"workflow {WF} pack 2.1.0 / DB 2.2.0 (fptshop); "
        f"table {ROUTES} pack 1.0.5 / DB 1.1.0 (long_chau)")
    # one tenant: no tenant in the wording; nothing skipped: no detail at all
    assert db.skipped_detail(items[:2]) == (
        f"bỏ qua (DB mới hơn): table {ROUTES} pack 1.0.5 / DB 1.1.0; "
        f"workflow {WF} pack 2.1.0 / DB 2.2.0")
    assert db.skipped_items({"tenant_id": TENANT, "skipped": []}) == []
    assert db.skipped_detail([]) is None
