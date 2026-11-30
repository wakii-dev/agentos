"""Pack sync after deploy — one pass against real PostgreSQL (spec pack-sync-after-deploy
R-1..R-5, R-7, R-8).

A synthetic library pack (``library-demo``) + a worker pack that uses it
(``dwf-lib-demo``, ``_dwf_lib_support``) in a tmp packs dir with a tmp manifest, through
the SAME install path the runbook uses (``loader.seed_worker_pack``). The contract trial is
injected for the synthetic library (its entries are not on the mock) — one test runs the
real trial on a shipped library pack. Synthetic data only.
"""
from __future__ import annotations

import importlib.util
import json
import threading
from pathlib import Path

import pytest
from prometheus_client import REGISTRY

from services.runtime.skills.versioning import gate_signature
from services.runtime.workforce_seed import pack_sync, seed_worker_pack
from services.runtime.workforce_seed.skill_library import library_row_id
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    MAINTAINER, fetch, library_pack, store, worker_pack_v2,
)

LIB, WORKER = "library-demo", "dwf-lib-demo"
_CLI = Path(__file__).resolve().parents[2] / "scripts" / "seed_worker_pack.py"


def fake_trial(store, document: dict, maintainer: str) -> None:
    """What the contract trial records (``mark_tested`` with the op-chain signature)."""
    from services.runtime.skills.store import mark_tested

    for entry in document["skills"]:
        for tenant in document["deployment"]["tenants"]:
            row = library_row_id(entry["skill_id"], tenant)
            if fetch(store, "SELECT 1 FROM skills s JOIN skill_versions v ON v.id = "
                            "s.current_version_id WHERE s.id=%s AND v.version=%s",
                     (row, entry["version"])):
                continue  # already published at this version
            mark_tested(store, tenant, row, version=entry["version"],
                        signature=gate_signature(entry["spec"]), actor_sub=maintainer)


def _write(directory: Path, document: dict) -> None:
    (directory / f"{document['pack_id']}.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def env(tmp_path):
    packs = tmp_path / "packs"
    packs.mkdir()
    _write(packs, library_pack())
    _write(packs, worker_pack_v2())
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"libraries": [LIB], "workers": [WORKER],
                                    "excluded": []}), encoding="utf-8")
    return {"packs": packs, "manifest": manifest}


def _run(store, env, mode: str, maintainer: str | None = MAINTAINER, trial=fake_trial):
    return pack_sync.run(store, mode=mode, maintainer_sub=maintainer,
                         manifest_path=env["manifest"], pack_dir=env["packs"], trial=trial)


def _status(results: list[dict]) -> dict[str, str]:
    return {r["pack_id"]: r["status"] for r in results}


def _state(store) -> dict[str, dict]:
    return {r["pack_id"]: r for r in fetch(store, "SELECT * FROM pack_sync_state")}


def _audit(store) -> list[dict]:
    return fetch(store, "SELECT event_type, actor, payload_json FROM audit_events "
                        "WHERE event_type LIKE 'pack.%%' ORDER BY id")


def _lib_status(store) -> set[str]:
    return {r["status"] for r in fetch(store, "SELECT status FROM skills WHERE id LIKE %s",
                                       ("%.fptshop",))}


def _workflows(store) -> list[str]:
    return [r["id"] for r in fetch(store, "SELECT id FROM workflows WHERE worker_id=%s "
                                          "ORDER BY id", ("wk_dwf_lib_demo",))]


def _metric(pack: str, outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_pack_sync_total",
                                     {"pack": pack, "outcome": outcome}) or 0.0


# ── modes (R-2, R-3) ────────────────────────────────────────────────────────


def test_off_writes_nothing(store, env):
    assert _run(store, env, "off") == []
    assert _state(store) == {} and _lib_status(store) == set()


def test_auto_publishes_the_library_then_installs_the_worker(store, env):
    results = _run(store, env, "auto")
    assert [(r["pack_id"], r["status"]) for r in results] == [
        (LIB, "synced"), (WORKER, "synced")]
    assert _lib_status(store) == {"published"}
    assert _workflows(store) == ["wf_dwf_lib_main", "wf_dwf_lib_second"]
    state = _state(store)
    assert state[LIB]["fingerprint"] == pack_sync.fingerprint(LIB, pack_dir=env["packs"])
    assert (state[LIB]["actor"], state[WORKER]["actor"]) == (MAINTAINER, "system")
    audit = _audit(store)
    assert [(a["event_type"], a["payload_json"]["pack_id"]) for a in audit] == [
        ("pack.synced", LIB), ("pack.synced", WORKER)]
    assert audit[0]["actor"] == MAINTAINER
    assert audit[0]["payload_json"]["fingerprint"] == state[LIB]["fingerprint"]


def test_a_second_pass_with_nothing_changed_installs_nothing(store, env):
    _run(store, env, "auto")
    skipped = _metric(WORKER, "skipped")

    def no_trial(*_a):
        raise AssertionError("an unchanged pack must not be trialled again")

    assert _status(_run(store, env, "auto", trial=no_trial)) == {
        LIB: "skipped", WORKER: "skipped"}
    assert len(_audit(store)) == 2  # no new audit row
    assert _metric(WORKER, "skipped") == skipped + 1


def test_only_the_changed_pack_syncs(store, env):
    _run(store, env, "auto")
    edited = worker_pack_v2(version="2.0.1")
    edited["workflows"][0]["name"] = "Tên đã sửa"
    _write(env["packs"], edited)
    assert _status(_run(store, env, "auto")) == {LIB: "skipped", WORKER: "synced"}


def test_bumping_a_published_workflow_to_tested_demotes_it_and_stops_target_readiness(store, env):
    """Pausing a published workflow by bumping patch + status='tested' genuinely moves the DB
    row out of 'published', so triggers.targets.target_cause reports not_published (#2389)."""
    from services.runtime.triggers.targets import target_cause

    assert _status(_run(store, env, "auto")) == {LIB: "synced", WORKER: "synced"}
    wf_id = "wf_dwf_lib_main"
    assert fetch(store, "SELECT status, version FROM workflows WHERE id=%s", (wf_id,)) == [
        {"status": "published", "version": "2.0.0"}]
    assert target_cause(store, wf_id, "fptshop") == (wf_id, "published", "")

    paused = worker_pack_v2(version="2.0.1")
    paused["workflows"][0]["status"] = "tested"
    _write(env["packs"], paused)
    results = _run(store, env, "auto")
    assert _status(results) == {LIB: "skipped", WORKER: "synced"}
    assert fetch(store, "SELECT status, version FROM workflows WHERE id=%s", (wf_id,)) == [
        {"status": "tested", "version": "2.0.1"}]
    assert target_cause(store, wf_id, "fptshop") == (wf_id, "tested", "not_published")


def test_approve_stops_before_publish_and_the_next_pass_follows_a_manual_publish(store, env):
    results = _run(store, env, "approve")
    assert _status(results) == {LIB: "pending_publish", WORKER: "waiting_library"}
    assert _lib_status(store) == {"tested"} and _workflows(store) == []
    assert "chờ thư viện phát hành" in results[1]["detail"] and LIB in results[1]["detail"]
    # an unchanged re-check writes nothing new
    assert _status(_run(store, env, "approve")) == {
        LIB: "pending_publish", WORKER: "waiting_library"}
    assert [a["event_type"] for a in _audit(store)] == [
        "pack.pending_publish", "pack.waiting_library"]

    # a person publishes with the runbook command (đợt 1: seed_worker_pack --maintainer-sub)
    seed_worker_pack(store, library_pack(), maintainer_sub=MAINTAINER)
    assert _status(_run(store, env, "approve")) == {LIB: "synced", WORKER: "synced"}
    assert _workflows(store) == ["wf_dwf_lib_main", "wf_dwf_lib_second"]
    assert _status(_run(store, env, "approve")) == {LIB: "skipped", WORKER: "skipped"}


# ── failures (R-4) ──────────────────────────────────────────────────────────


def test_a_failing_pack_is_recorded_and_the_others_still_sync(store, env):
    (env["packs"] / "library-broken.json").write_text("{not json", encoding="utf-8")
    env["manifest"].write_text(json.dumps({"libraries": ["library-broken", LIB],
                                           "workers": [WORKER], "excluded": []}))
    failed = _metric("library-broken", "failed")
    results = _run(store, env, "auto")
    assert _status(results) == {"library-broken": "failed", LIB: "synced", WORKER: "synced"}
    assert "không phải JSON hợp lệ" in results[0]["detail"]
    assert _state(store)["library-broken"]["status"] == "failed"
    assert _metric("library-broken", "failed") == failed + 1


def test_a_failed_library_holds_its_dependent_worker(store, env):
    def broken_trial(*_a):
        raise RuntimeError("mock không phản hồi")

    results = _run(store, env, "auto", trial=broken_trial)
    assert _status(results) == {LIB: "failed", WORKER: "waiting_library"}
    assert "mock không phản hồi" in results[0]["detail"]
    assert "thư viện lỗi" in results[1]["detail"] and LIB in results[1]["detail"]
    assert _workflows(store) == []
    # the failed library is retried on the next pass
    assert _status(_run(store, env, "auto")) == {LIB: "synced", WORKER: "synced"}


def test_an_edited_published_definition_fails_with_the_loader_reason(store, env):
    """R-4: a published definition edited without a version bump is refused, not forced."""
    _run(store, env, "auto")
    spec = library_pack()["skills"][0]["spec"]
    spec["mission"] = "Đã sửa mà không tăng version."
    _write(env["packs"], library_pack(spec=spec))
    results = _run(store, env, "auto")
    assert results[0]["status"] == "failed"
    assert "DIFFERENT definition" in results[0]["detail"]
    assert results[1]["status"] == "skipped"  # installed + unchanged: never re-held


def test_auto_without_a_maintainer_installs_nothing_and_fails_every_pack(store, env, caplog):
    results = _run(store, env, "auto", maintainer=" ")
    assert _status(results) == {LIB: "failed", WORKER: "failed"}
    assert {r["detail"] for r in results} == {pack_sync.NO_MAINTAINER}
    assert _lib_status(store) == set() and _workflows(store) == []
    assert {r["status"] for r in _state(store).values()} == {"failed"}
    assert pack_sync.NO_MAINTAINER in caplog.text


def test_a_missing_maintainer_keeps_an_unchanged_synced_pack_synced(store, env):
    """Review P2: an unchanged synced pack IS installed — only changed packs fail."""
    _run(store, env, "auto")
    edited = worker_pack_v2(version="2.0.1")
    edited["workflows"][0]["name"] = "Tên đã sửa"
    _write(env["packs"], edited)
    assert _status(_run(store, env, "auto", maintainer="")) == {
        LIB: "skipped", WORKER: "failed"}
    assert _state(store)[LIB]["status"] == "synced"


def test_auto_publishes_a_library_left_pending_by_approve_or_a_manual_install(store, env):
    """Review P1: ``auto`` has no person to wait for — ``pending_publish`` is trialled +
    published, and its worker follows in the same pass."""
    assert _status(_run(store, env, "approve")) == {
        LIB: "pending_publish", WORKER: "waiting_library"}
    assert _status(_run(store, env, "auto")) == {LIB: "synced", WORKER: "synced"}
    assert _lib_status(store) == {"published"}
    assert _workflows(store) == ["wf_dwf_lib_main", "wf_dwf_lib_second"]


# ── one runner (R-5) ────────────────────────────────────────────────────────


def test_a_held_lock_skips_the_pass(store, env):
    with store._conn() as conn:
        assert store._fetchone(conn, "SELECT pg_try_advisory_lock(hashtext(%s)) AS ok",
                               (pack_sync.LOCK_NAME,))["ok"]
        conn.commit()
        try:
            assert _run(store, env, "auto") == []
            assert _state(store) == {}
        finally:
            store._fetchone(conn, "SELECT pg_advisory_unlock(hashtext(%s)) AS ok",
                            (pack_sync.LOCK_NAME,))
            conn.commit()
    assert _status(_run(store, env, "auto"))[LIB] == "synced"  # released after the pass


def test_a_failed_unlock_closes_the_session_so_the_lock_is_not_leaked():
    """Review P2: the lock connection goes back to the pool; a failed unlock must not
    return it still holding the session lock (every later pass would skip)."""
    from contextlib import contextmanager

    class Conn:
        closed = False

        def commit(self):
            pass

        def close(self):
            self.closed = True

    conn = Conn()

    class FakeStore:
        @contextmanager
        def _conn(self):
            yield conn

        def _fetchone(self, _conn, sql, _params):
            if "unlock" in sql:
                raise RuntimeError("connection reset")
            return {"ok": True}

    with pack_sync._single_runner(FakeStore()) as acquired:
        assert acquired
    assert conn.closed


def test_two_concurrent_passes_install_once(store, env):
    inside, release = threading.Event(), threading.Event()

    def slow_trial(*args):
        inside.set()
        assert release.wait(30)
        fake_trial(*args)

    out: dict[str, list] = {}
    first = threading.Thread(target=lambda: out.setdefault(
        "a", _run(store, env, "auto", trial=slow_trial)))
    first.start()
    assert inside.wait(30)
    out["b"] = _run(store, env, "auto", trial=slow_trial)  # while the first holds the lock
    release.set()
    first.join(60)
    assert out["b"] == []
    assert _status(out["a"]) == {LIB: "synced", WORKER: "synced"}


# ── the real trial on a shipped library pack ────────────────────────────────


def test_auto_runs_the_real_contract_trial_on_a_shipped_library(store, tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"libraries": ["library-data-warehouse"], "workers": [],
                                    "excluded": []}))
    results = pack_sync.run(store, mode="auto", maintainer_sub="svc.pack-sync",
                            manifest_path=manifest)
    assert _status(results) == {"library-data-warehouse": "synced"}
    rows = fetch(store, "SELECT tenant_id, status, owner_sub FROM skills WHERE id LIKE %s "
                        "ORDER BY tenant_id", ("mcp_data_warehouse_export_by_template.%",))
    assert [(r["tenant_id"], r["status"], r["owner_sub"]) for r in rows] == [
        ("fptshop", "published", "svc.pack-sync"), ("long_chau", "published", "svc.pack-sync")]


# ── the manual path records the same fingerprint (R-8) ──────────────────────


@pytest.fixture
def cli(store, monkeypatch):
    import services.api.config as api_config
    import services.runtime.store as store_module

    monkeypatch.setattr(api_config, "get_db_url", lambda: "postgresql://test/db")
    monkeypatch.setattr(store_module, "Store", lambda: store)
    spec = importlib.util.spec_from_file_location("seed_worker_pack_cli_sync", _CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


def test_the_manual_seed_records_the_fingerprint_the_boot_compares(store, env, cli):
    lib_file, worker_file = (str(env["packs"] / f"{p}.json") for p in (LIB, WORKER))
    assert cli(["--pack", lib_file, "--owner-sub", MAINTAINER]) == 0
    assert _state(store)[LIB]["status"] == "pending_publish"
    fake_trial(store, library_pack(), MAINTAINER)
    assert cli(["--pack", lib_file, "--maintainer-sub", MAINTAINER]) == 0
    assert cli(["--pack", worker_file]) == 0
    state = _state(store)
    assert {p: state[p]["status"] for p in (LIB, WORKER)} == {LIB: "synced", WORKER: "synced"}
    assert state[LIB]["fingerprint"] == pack_sync.fingerprint(LIB, pack_dir=env["packs"])
    assert state[WORKER]["fingerprint"] == pack_sync.fingerprint(WORKER, pack_dir=env["packs"])
    assert state[LIB]["actor"] == MAINTAINER and state[WORKER]["actor"] == "manual"

    def no_trial(*_a):
        raise AssertionError("a pack installed by hand must not be installed again")

    assert _status(_run(store, env, "auto", trial=no_trial)) == {
        LIB: "skipped", WORKER: "skipped"}


def test_a_dry_run_or_a_single_tenant_seed_records_nothing(store, env, cli):
    lib_file = str(env["packs"] / f"{LIB}.json")
    assert cli(["--pack", lib_file, "--owner-sub", MAINTAINER, "--dry-run"]) == 0
    assert cli(["--pack", lib_file, "--owner-sub", MAINTAINER, "--tenant", "fptshop"]) == 0
    assert _state(store) == {}
