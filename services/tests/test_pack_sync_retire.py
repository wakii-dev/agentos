"""Retire the instances a pack no longer installs (spec hr-bhxh-worker-consolidation R-8).

* R-8b — a shared pack narrowed by ``deployment.workflow_tenants`` archives the instance it
  left out (the loader, ``pack_retire.archive_stale_workflows``); another pack's rows and a
  hand-made row carrying the same ``_pack_ref`` are never touched; a second install changes
  nothing.
* R-8a — a manifest ``retired`` entry archives the old worker's instances and the workflows
  it still owns, after its live members were added to the successor's instance of the SAME
  tenant; a second pass is skipped; a successor that did not sync makes it wait.
* the manifest's ``retired`` map is validated (shape, other lists, successor, shipped file).

Real PostgreSQL, the real install path (``seed_worker_pack`` / ``pack_sync.run``).
Synthetic pack ids and data only.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.workers.membership_store import add_member, list_members
from services.runtime.workforce_seed import pack_retire, pack_sync, seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    MAINTAINER, OTHER_TENANT, TENANT, fetch, install_library, library_pack, store,
    worker_pack_v2,
)
from services.tests.test_pack_sync_run_pg import fake_trial

TENANTS = (TENANT, OTHER_TENANT)
PACK, OTHER, SUCCESSOR = "test-shared-pack", "test-other-pack", "test-successor-pack"
OLD_WORKER, SUCCESSOR_WORKER = "wk_dwf_lib_demo", "wk_test_successor"
MAIN, SECOND = "wf_dwf_lib_main", "wf_dwf_lib_second"


def shared(pack_id: str = PACK, *, version: str = "2.0.0", second: bool = True,
           suffix: str = "", worker_id: str = OLD_WORKER, name: str = "An Phép") -> dict:
    pack = worker_pack_v2(version=version, second=second, wf_suffix=suffix)
    pack.pop("tenant_id")
    pack["pack_id"] = pack_id
    pack["deployment"] = {"kind": "ho_shared", "tenants": list(TENANTS)}
    pack["worker"].update({"worker_id": worker_id, "display_name": name})
    return pack


def narrowed() -> dict:
    pack = shared()
    pack["deployment"]["workflow_tenants"] = {SECOND: [TENANT]}
    return pack


def _status(store, like: str) -> dict[str, str]:
    return {r["id"]: r["status"] for r in fetch(
        store, "SELECT id, status FROM workflows WHERE id LIKE %s", (like,))}


def _archive_audits(store) -> int:
    return len(fetch(store, "SELECT 1 FROM audit_events WHERE event_type = %s",
                     ("workflow.archived",)))


@pytest.fixture
def lib(store):
    install_library(store, tenants=TENANTS)
    return store


# ── R-8b: stale workflow instances ──────────────────────────────────────────


def _hand_made_copy(store) -> None:
    """A row a person made from a pack workflow: same ``_pack_ref``, not an instance id."""
    ref = {"pack_id": PACK, "workflow_id": SECOND}
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                          "definition_json) VALUES (%s, %s, %s, 'published', %s, %s)",
                    ("wf_hand_copy", OTHER_TENANT, "Bản sao tự làm",
                     f"{OLD_WORKER}.{OTHER_TENANT}",
                     store._json({"steps": [{"id": "s"}], "_pack_ref": ref})))


def test_narrowing_workflow_tenants_archives_the_left_out_instance_only(lib):
    first = seed_worker_pack(lib, shared())
    assert first["archived_workflows"] == []
    seed_worker_pack(lib, shared(OTHER, suffix="_other", worker_id="wk_test_other",
                                 name="An Thử Khác"))
    _hand_made_copy(lib)
    before = {**_status(lib, f"{MAIN}%"), **_status(lib, f"{SECOND}%"),
              **_status(lib, "wf_hand_copy")}
    assert set(before.values()) == {"published"}

    summary = seed_worker_pack(lib, narrowed())

    stale = f"{SECOND}.{OTHER_TENANT}"
    assert summary["archived_workflows"] == [stale]
    after = {**_status(lib, f"{MAIN}%"), **_status(lib, f"{SECOND}%"),
             **_status(lib, "wf_hand_copy")}
    assert after == {**before, stale: "archived"}  # every other row as it was
    assert after[f"{SECOND}_other.{OTHER_TENANT}"] == "published"  # other pack untouched
    assert after["wf_hand_copy"] == "published"  # no instance id ⇒ never selected
    audit = fetch(lib, "SELECT tenant_id, payload_json FROM audit_events "
                       "WHERE event_type = 'workflow.archived'")
    assert [(a["tenant_id"], a["payload_json"]["workflow_id"], a["payload_json"]["pack_id"])
            for a in audit] == [(OTHER_TENANT, stale, PACK)]


def test_a_second_install_changes_nothing(lib):
    seed_worker_pack(lib, shared())
    seed_worker_pack(lib, narrowed())
    rows, audits = _status(lib, "wf_dwf_lib_%"), _archive_audits(lib)
    assert seed_worker_pack(lib, narrowed())["archived_workflows"] == []
    assert _status(lib, "wf_dwf_lib_%") == rows and _archive_audits(lib) == audits


def test_a_narrowed_run_reconciles_its_own_tenant_only(lib):
    seed_worker_pack(lib, shared())
    one = seed_worker_pack(lib, narrowed(), tenant_id=TENANT)  # fptshop keeps SECOND
    assert one["archived_workflows"] == []
    assert _status(lib, f"{SECOND}.{OTHER_TENANT}") == {f"{SECOND}.{OTHER_TENANT}": "published"}
    both = seed_worker_pack(lib, narrowed(), tenant_id=OTHER_TENANT)
    assert both["archived_workflows"] == [f"{SECOND}.{OTHER_TENANT}"]


def test_a_workflow_dropped_from_the_pack_is_archived_in_every_tenant(lib):
    seed_worker_pack(lib, shared())
    summary = seed_worker_pack(lib, shared(second=False))
    assert summary["archived_workflows"] == sorted(f"{SECOND}.{t}" for t in TENANTS)
    assert set(_status(lib, f"{MAIN}.%").values()) == {"published"}


# ── R-8a: retired packs ─────────────────────────────────────────────────────


def _write(directory: Path, document: dict) -> None:
    (directory / f"{document['pack_id']}.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def retiring(lib, tmp_path):
    """The old pack installed (members on both instances); the shipped dir has only the
    library + the successor (which takes over MAIN), the manifest retires the old pack."""
    seed_worker_pack(lib, shared())
    add_member(lib, worker_id=f"{OLD_WORKER}.{TENANT}", member_kind="user",
               member_ref="user.sub-0001", role="user", granted_by="owner.sub-0001",
               tenant_id=TENANT)
    add_member(lib, worker_id=f"{OLD_WORKER}.{OTHER_TENANT}", member_kind="org_unit",
               member_ref="unit-demo", role="approver", granted_by="owner.sub-0001",
               tenant_id=OTHER_TENANT)
    packs = tmp_path / "packs"
    packs.mkdir()
    _write(packs, library_pack(tenants=TENANTS))
    _write(packs, shared(SUCCESSOR, version="2.0.1", second=False, worker_id=SUCCESSOR_WORKER,
                         name="An Kế Nhiệm"))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "libraries": ["library-demo"], "workers": [SUCCESSOR], "excluded": [],
        "retired": {PACK: {"worker_id": OLD_WORKER, "successor": SUCCESSOR}}}),
        encoding="utf-8")
    return {"store": lib, "packs": packs, "manifest": manifest}


def _run(env) -> dict[str, dict]:
    results = pack_sync.run(env["store"], mode="auto", maintainer_sub=MAINTAINER,
                            manifest_path=env["manifest"], pack_dir=env["packs"],
                            trial=fake_trial)
    return {r["pack_id"]: r for r in results}


def _members(store, worker_id: str) -> set[tuple]:
    return {(m["tenant_id"], m["member_kind"], m["member_ref"], m["role"])
            for m in list_members(store, worker_id)}


def test_a_retired_pack_hands_over_and_is_archived(retiring):
    store = retiring["store"]
    results = _run(retiring)
    assert results[SUCCESSOR]["status"] == "synced"
    assert (results[PACK]["status"], results[PACK]["kind"]) == ("synced", "retired")

    workers = {r["worker_id"]: (r["tenant_id"], r["status"]) for r in fetch(
        store, "SELECT worker_id, tenant_id, status FROM workers WHERE worker_id LIKE %s "
               "OR worker_id LIKE %s", (f"{OLD_WORKER}.%", f"{SUCCESSOR_WORKER}.%"))}
    assert workers == {**{f"{OLD_WORKER}.{t}": (t, "archived") for t in TENANTS},
                       **{f"{SUCCESSOR_WORKER}.{t}": (t, "active") for t in TENANTS}}
    rows = {r["id"]: (r["worker_id"], r["status"]) for r in fetch(
        store, "SELECT id, worker_id, status FROM workflows WHERE id LIKE 'wf_dwf_lib_%%'")}
    for t in TENANTS:  # MAIN moved to the successor and stays live; SECOND had no new home
        assert rows[f"{MAIN}.{t}"] == (f"{SUCCESSOR_WORKER}.{t}", "published")
        assert rows[f"{SECOND}.{t}"] == (f"{OLD_WORKER}.{t}", "archived")
    # members moved to the successor of the SAME tenant; the old rows are kept (history)
    assert _members(store, f"{SUCCESSOR_WORKER}.{TENANT}") == {
        (TENANT, "user", "user.sub-0001", "user")}
    assert _members(store, f"{SUCCESSOR_WORKER}.{OTHER_TENANT}") == {
        (OTHER_TENANT, "org_unit", "unit-demo", "approver")}
    assert _members(store, f"{OLD_WORKER}.{TENANT}") == {(TENANT, "user", "user.sub-0001",
                                                           "user")}
    state = fetch(store, "SELECT fingerprint, status, actor FROM pack_sync_state "
                         "WHERE pack_id = %s", (PACK,))
    assert state[0]["status"] == "synced" and state[0]["actor"] == "system"
    assert state[0]["fingerprint"] == pack_retire.fingerprint(
        PACK, {"worker_id": OLD_WORKER, "successor": SUCCESSOR})


def test_a_second_pass_skips_the_retired_entry(retiring):
    store = retiring["store"]
    _run(retiring)
    snapshot = (fetch(store, "SELECT COUNT(*) AS n FROM worker_members")[0]["n"],
                _archive_audits(store),
                fetch(store, "SELECT COUNT(*) AS n FROM audit_events WHERE event_type "
                             "LIKE 'pack.%%'")[0]["n"])
    assert _run(retiring)[PACK]["status"] == "skipped"
    assert snapshot == (fetch(store, "SELECT COUNT(*) AS n FROM worker_members")[0]["n"],
                        _archive_audits(store),
                        fetch(store, "SELECT COUNT(*) AS n FROM audit_events WHERE event_type "
                                     "LIKE 'pack.%%'")[0]["n"])


def test_retire_waits_for_a_successor_that_did_not_sync(retiring):
    (retiring["packs"] / f"{SUCCESSOR}.json").unlink()
    results = _run(retiring)
    assert results[SUCCESSOR]["status"] == "failed"
    assert results[PACK]["status"] == "waiting_library"
    assert SUCCESSOR in results[PACK]["detail"]
    assert {r["status"] for r in fetch(retiring["store"], "SELECT status FROM workers "
                                       "WHERE worker_id LIKE %s", (f"{OLD_WORKER}.%",))} == {
        "active"}


def test_a_retired_pack_whose_file_still_ships_fails_loud(retiring):
    _write(retiring["packs"], shared())
    assert _run(retiring)[PACK]["status"] == "failed"
    assert {r["status"] for r in fetch(retiring["store"], "SELECT status FROM workers "
                                       "WHERE worker_id LIKE %s", (f"{OLD_WORKER}.%",))} == {
        "active"}


RATE_TABLE = {"name": "test_rate_codes", "version": "1.0.0", "description": "Mã → tỷ lệ",
              "columns": [{"name": "code", "type": "string"}, {"name": "rate", "type": "number"}],
              "rows": [{"code": "A1", "rate": 32}, {"code": "B2", "rate": 0.5}]}

def _with_table(pack: dict) -> dict:
    pack["tables"] = [json.loads(json.dumps(RATE_TABLE))]
    return pack

def test_a_successor_takes_over_the_tables_of_the_pack_it_replaces(lib, tmp_path):
    """The successor declares a table the retired pack installed: without the hand-over
    ``pack_tables`` refuses it ("a name belongs to one pack") wherever the old pack ran."""
    seed_worker_pack(lib, _with_table(shared()))
    packs = tmp_path / "packs"
    packs.mkdir()
    _write(packs, library_pack(tenants=TENANTS))
    _write(packs, _with_table(shared(SUCCESSOR, version="2.0.1", second=False,
                                     worker_id=SUCCESSOR_WORKER, name="An Kế Nhiệm")))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "libraries": ["library-demo"], "workers": [SUCCESSOR], "excluded": [],
        "retired": {PACK: {"worker_id": OLD_WORKER, "successor": SUCCESSOR}}}),
        encoding="utf-8")
    env = {"store": lib, "packs": packs, "manifest": manifest}
    results = _run(env)
    assert results[SUCCESSOR]["status"] == "synced", results[SUCCESSOR]["detail"]
    assert results[PACK]["status"] == "synced", results[PACK]["detail"]
    owners = {(r["tenant_id"], r["pack_id"]) for r in fetch(
        lib, "SELECT tenant_id, pack_id FROM pack_tables WHERE name = %s",
        (RATE_TABLE["name"],))}
    assert owners == {(t, SUCCESSOR) for t in TENANTS}
    assert _run(env)[SUCCESSOR]["status"] == "skipped"  # idempotent

def test_a_table_the_successor_does_not_declare_stays_with_the_retired_pack(lib, tmp_path):
    seed_worker_pack(lib, _with_table(shared()))
    moved = pack_retire.hand_over_tables(
        lib, {PACK: {"worker_id": OLD_WORKER, "successor": SUCCESSOR}},
        {SUCCESSOR: shared(SUCCESSOR, worker_id=SUCCESSOR_WORKER)})
    assert moved == {}
    assert {r["pack_id"] for r in fetch(lib, "SELECT pack_id FROM pack_tables WHERE name = %s",
                                        (RATE_TABLE["name"],))} == {PACK}

# ── manifest ``retired`` validation (no DB) ─────────────────────────────────


def _manifest(tmp_path: Path, retired) -> Path:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"libraries": ["lib-a"], "workers": ["new-a"],
                                "excluded": ["demo-a"], "retired": retired}), "utf-8")
    return path


@pytest.mark.parametrize("retired, match", [
    ({"new-a": {"worker_id": "wk_a", "successor": None}}, "also in another manifest list"),
    ({"old-a": {"worker_id": "wk_a", "successor": "lib-a"}}, "is not in 'workers'"),
    ({"old-a": {"worker_id": "wk_a", "successor": "old-a"}}, "names itself"),
    ({"old-a": {"worker_id": "", "successor": None}}, "worker_id must be a non-empty"),
    ({"old-a": {"worker_id": "wk_a"}}, "exactly {worker_id, successor}"),
    ({"old-a": {"worker_id": "wk_a", "successor": 3}}, "successor must be a pack id"),
    (["old-a"], "'retired' must be an object"),
])
def test_a_malformed_retired_map_is_refused(tmp_path, retired, match):
    with pytest.raises(pack_sync.PackSyncError, match=match):
        pack_sync.load_manifest(_manifest(tmp_path, retired))


def test_a_valid_retired_map_loads_and_must_not_ship(tmp_path):
    manifest = pack_sync.load_manifest(_manifest(
        tmp_path, {"old-a": {"worker_id": " wk_a ", "successor": "new-a"}}))
    assert manifest["retired"] == {"old-a": {"worker_id": "wk_a", "successor": "new-a"}}
    shipped = ("lib-a", "new-a", "demo-a")
    assert pack_sync.manifest_problems(manifest, shipped) == []
    problems = pack_sync.manifest_problems(manifest, (*shipped, "old-a"))
    assert problems == ["retired pack 'old-a' still ships in packs/ — delete the file"]
    without = pack_sync.load_manifest(_manifest(tmp_path, {}))
    assert without["retired"] == {}
