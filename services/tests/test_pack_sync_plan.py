"""Pack sync after deploy — fingerprint, manifest, plan, config, boot wiring (no install).

Spec ``docs/specs/pack-sync-after-deploy.html`` R-1 (only changed packs), R-3 (order +
library dependencies computed from the pack files), R-2/R-4 (config fails loud, boot
survives). The install passes are in ``test_pack_sync_run_pg.py``. Synthetic data only.
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
from pathlib import Path

import pytest

from services.runtime.workforce_seed import available_packs, pack_sync, pack_tools, pack_v2
from services.tests._dwf_lib_support import library_pack, worker_pack_v2

FIXTURES = pack_tools.CONTRACT_DIR


def _write(directory: Path, document: dict, *, indent: int | None = None,
           sort: bool = False) -> Path:
    path = directory / f"{document['pack_id']}.json"
    path.write_text(json.dumps(document, ensure_ascii=False, indent=indent, sort_keys=sort),
                    encoding="utf-8")
    return path


def _reversed_keys(value):
    if isinstance(value, dict):
        return {k: _reversed_keys(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [_reversed_keys(v) for v in value]
    return value


# ── fingerprint (R-1) ───────────────────────────────────────────────────────


def test_the_fingerprint_ignores_key_order_and_whitespace(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    _write(a, library_pack())
    _write(b, _reversed_keys(library_pack()), indent=4)
    assert pack_sync.fingerprint("library-demo", pack_dir=a) == \
        pack_sync.fingerprint("library-demo", pack_dir=b)


def test_one_changed_value_changes_the_fingerprint_without_a_version_bump(tmp_path):
    _write(tmp_path, worker_pack_v2())
    before = pack_sync.fingerprint("dwf-lib-demo", pack_dir=tmp_path)
    edited = worker_pack_v2()
    edited["workflows"][0]["name"] = "Tên đã sửa"
    assert edited["pack_version"] == worker_pack_v2()["pack_version"]
    _write(tmp_path, edited)
    assert pack_sync.fingerprint("dwf-lib-demo", pack_dir=tmp_path) != before


def test_a_tool_contract_edit_changes_every_pack_using_that_server(tmp_path, monkeypatch):
    contracts = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, contracts)
    monkeypatch.setattr(pack_tools, "CONTRACT_DIR", contracts)
    library, worker = library_pack(), worker_pack_v2()
    assert "inside" in pack_sync.contract_servers(library)
    servers = pack_sync.contract_servers(worker)
    unused = next(p.stem for p in sorted(contracts.glob("*.json"))
                  if p.stem not in servers and p.stem not in ("inside", "ssc"))
    before = (pack_sync.fingerprint_document(library), pack_sync.fingerprint_document(worker))

    unrelated = contracts / f"{unused}.json"  # a server neither pack uses
    doc = json.loads(unrelated.read_text("utf-8"))
    doc["tools"][0]["description"] += " (sửa)"
    unrelated.write_text(json.dumps(doc), encoding="utf-8")
    assert (pack_sync.fingerprint_document(library),
            pack_sync.fingerprint_document(worker)) == before

    used = contracts / "inside.json"
    used.write_text(json.dumps(json.loads(used.read_text("utf-8")), indent=8), "utf-8")
    assert pack_sync.fingerprint_document(library) == before[0]  # whitespace only
    doc = json.loads(used.read_text("utf-8"))
    doc["tools"][0]["description"] += " (sửa)"
    used.write_text(json.dumps(doc), encoding="utf-8")
    assert pack_sync.fingerprint_document(library) != before[0]


def test_a_new_aegis_base_changes_a_pack_with_an_aegis_server(monkeypatch):
    """The install writes ``<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<key>`` onto an aegis row, so
    a new base (https → http) must re-install the pack; a pack without one is unchanged."""
    aegis = {"pack_id": "p-aegis", "mcp_servers": [{"server_key": "lc", "transport": "aegis"}]}
    plain = {"pack_id": "p-plain", "mcp_servers": [{"server_key": "lc"}]}
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "https://aegis.test")
    before = (pack_sync.fingerprint_document(aegis), pack_sync.fingerprint_document(plain))
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "http://aegis.test")
    assert pack_sync.fingerprint_document(aegis) != before[0]
    assert pack_sync.fingerprint_document(plain) == before[1]


def test_a_shipped_trial_case_is_part_of_a_library_fingerprint(monkeypatch):
    """Library entries without MCP are trialled from ``packs/trials`` — that case counts."""
    from services.runtime.skills import contract_trial_cases as cases

    pack = pack_sync.read_pack("library-table")
    assert any(cases.case_for(e) is not None for e in pack["skills"])
    before = pack_sync.fingerprint_document(pack)
    real = cases.case_for
    monkeypatch.setattr(cases, "case_for",
                        lambda e: None if real(e) is None else {**real(e), "expect": "khác"})
    assert pack_sync.fingerprint_document(pack) != before


# ── plan ────────────────────────────────────────────────────────────────────


@pytest.fixture
def packs(tmp_path):
    _write(tmp_path, library_pack())
    _write(tmp_path, worker_pack_v2())
    return tmp_path


MANIFEST = {"libraries": ["library-demo"], "workers": ["dwf-lib-demo"], "excluded": []}


def test_plan_orders_libraries_first_and_skips_only_unchanged_synced(packs):
    fp = {p: pack_sync.fingerprint(p, pack_dir=packs) for p in ("library-demo", "dwf-lib-demo")}
    manifest = {"libraries": ["library-demo"], "workers": ["dwf-lib-demo"], "excluded": []}
    fresh = pack_sync.plan(manifest, {}, pack_dir=packs)
    assert [(i.pack_id, i.kind, i.action) for i in fresh] == [
        ("library-demo", "library", "sync"), ("dwf-lib-demo", "worker", "sync")]

    state = {"library-demo": {"fingerprint": fp["library-demo"], "status": "synced"},
             "dwf-lib-demo": {"fingerprint": fp["dwf-lib-demo"], "status": "synced"}}
    assert [i.action for i in pack_sync.plan(manifest, state, pack_dir=packs)] == ["skip"] * 2

    for status, action in (("pending_publish", "recheck"), ("waiting_library", "sync"),
                           ("failed", "sync")):
        state["library-demo"]["status"] = status
        assert pack_sync.plan(manifest, state, pack_dir=packs)[0].action == action
    state["library-demo"] = {"fingerprint": "older", "status": "synced"}
    assert pack_sync.plan(manifest, state, pack_dir=packs)[0].action == "sync"


def test_plan_reports_a_missing_or_misfiled_pack_as_an_error(packs):
    items = pack_sync.plan({"libraries": ["dwf-lib-demo", "library-nope"], "workers": [],
                            "excluded": []}, {}, pack_dir=packs)
    assert [i.pack_id for i in items] == ["dwf-lib-demo", "library-nope"]
    assert "là library, pack là worker" in items[0].error
    assert "không có pack 'library-nope'" in items[1].error


def test_worker_dependencies_come_from_the_pack_files(packs):
    items = pack_sync.plan(MANIFEST, {}, pack_dir=packs)
    worker = items[1].document
    assert pack_sync.dependencies(worker, pack_sync.providers(items)) == ["library-demo"]
    assert pack_sync.dependencies(worker, {}) == []


def test_w6_waits_for_the_aegis_library_on_the_real_packs():
    items = pack_sync.plan(pack_sync.load_manifest(), {})
    assert not [i.error for i in items if i.error]
    by_id = {i.pack_id: i for i in items}
    deps = pack_sync.dependencies(by_id["ams-w6-access-config-admin"].document,
                                  pack_sync.providers(items))
    assert "library-atlassian-aegis" in deps


# ── manifest ────────────────────────────────────────────────────────────────


def test_the_manifest_lists_every_shipped_pack_exactly_once():
    """A new pack under packs/ that nobody adds to the manifest would never sync."""
    manifest = pack_sync.load_manifest()
    assert pack_sync.manifest_problems(manifest, available_packs()) == []
    for pack_id in manifest["libraries"]:
        assert pack_v2.pack_kind(pack_sync.read_pack(pack_id)) == pack_v2.KIND_LIBRARY
    for pack_id in manifest["workers"]:
        assert pack_v2.pack_kind(pack_sync.read_pack(pack_id)) == pack_v2.KIND_WORKER
    assert set(manifest["excluded"]) == {"device-sample"}  # hr-leave-request is a real worker
    assert manifest["libraries"][:3] == ["library-data-warehouse", "library-fund-report",
                                         "library-jira-confluence"]  # runbook S-1a order
    assert manifest["workers"][0] == "ams-w1-ticket-coordination"  # S-1b: W1 first
    # R-8a (hr-bhxh-worker-consolidation): a retired pack no longer ships, its successor
    # is a worker pack of the manifest (load_manifest refuses anything else)
    for pack_id, entry in manifest["retired"].items():
        assert pack_id not in available_packs()
        assert entry["successor"] is None or entry["successor"] in manifest["workers"]


def test_the_manifest_is_not_discovered_as_a_pack():
    assert pack_sync.MANIFEST_PATH.parent.name == "sync"
    assert "manifest" not in available_packs()


def test_manifest_problems_name_the_unlisted_and_the_unknown_pack(tmp_path):
    manifest = {"libraries": ["library-demo"], "workers": ["ghost"], "excluded": []}
    problems = pack_sync.manifest_problems(manifest, ("library-demo", "new-pack"))
    assert any("'new-pack' ships in packs/" in p for p in problems)
    assert any("'ghost', which is not a shipped pack" in p for p in problems)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"libraries": ["a"], "workers": ["a"], "excluded": []}))
    with pytest.raises(pack_sync.PackSyncError, match="more than once"):
        pack_sync.load_manifest(path)
    path.write_text(json.dumps({"libraries": ["a"], "workers": "b", "excluded": []}))
    with pytest.raises(pack_sync.PackSyncError, match="'workers' must be a list"):
        pack_sync.load_manifest(path)


# ── config + boot wiring (R-2, R-4) ─────────────────────────────────────────


def test_mode_defaults_off_and_an_unknown_mode_raises(monkeypatch):
    from services.api.config_flags_extra import pack_sync_maintainer, pack_sync_mode

    monkeypatch.delenv("AGENTOS_PACK_SYNC_MODE", raising=False)
    monkeypatch.delenv("AGENTOS_PACK_SYNC_MAINTAINER", raising=False)
    assert pack_sync_mode() == "off" and pack_sync_maintainer() == ""
    monkeypatch.setenv("AGENTOS_PACK_SYNC_MODE", " Approve ")
    monkeypatch.setenv("AGENTOS_PACK_SYNC_MAINTAINER", " svc.pack-sync ")
    assert pack_sync_mode() == "approve" and pack_sync_maintainer() == "svc.pack-sync"
    monkeypatch.setenv("AGENTOS_PACK_SYNC_MODE", "yes")
    with pytest.raises(ValueError, match="AGENTOS_PACK_SYNC_MODE"):
        pack_sync_mode()


def test_run_refuses_an_unknown_mode_and_does_nothing_when_off():
    with pytest.raises(ValueError):
        pack_sync.run(object(), mode="sometimes", maintainer_sub="m")
    assert pack_sync.run(object(), mode="off", maintainer_sub=None) == []  # no DB touched


def test_boot_starts_nothing_when_off_and_logs_a_bad_mode(monkeypatch, caplog):
    from services.api import _app_bootstrap as boot

    monkeypatch.delenv("AGENTOS_PACK_SYNC_MODE", raising=False)
    assert boot.start_pack_sync(object()) is None
    monkeypatch.setenv("AGENTOS_PACK_SYNC_MODE", "yes")
    with caplog.at_level(logging.ERROR, logger="agentos.api"):
        assert boot.start_pack_sync(object()) is None
    assert "pack sync NOT started" in caplog.text


def test_boot_runs_the_pass_in_the_background_after_the_demo_seed(monkeypatch):
    from services.api import _app_bootstrap as boot

    demo_done, calls = threading.Event(), []
    monkeypatch.setenv("AGENTOS_PACK_SYNC_MODE", "auto")
    monkeypatch.setenv("AGENTOS_PACK_SYNC_MAINTAINER", "svc.pack-sync")

    def fake_run(store, *, mode, maintainer_sub):
        calls.append((mode, maintainer_sub, demo_done.is_set()))
        raise RuntimeError("DB down")  # the thread logs it; the api keeps serving

    monkeypatch.setattr(pack_sync, "run", fake_run)
    demo = threading.Thread(target=demo_done.wait, args=(5,))
    demo.start()
    thread = boot.start_pack_sync(object(), after=demo)
    assert thread is not None and thread.daemon and thread.name == "pack-sync"
    demo_done.set()
    thread.join(10)
    assert calls == [("auto", "svc.pack-sync", True)]
