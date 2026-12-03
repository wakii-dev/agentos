"""Boot demo-pack seeding runs OFF the startup path (E2E-4 on kind).

With the factory packs installed, ``AGENTOS_SEED_DEMO_PACKS`` boot seeding took minutes
(intent re-embedding per pack) and the api failed its liveness probe in a loop; one bad
pack also aborted every pack after it. ``seed_registries`` now starts the seed in a
daemon thread, and each pack fails on its own.
"""
from __future__ import annotations

import threading

from services.api import _app_bootstrap as boot


def _env(monkeypatch, name, value):
    if value is None:  # explicit: never depend on the env of the machine running the test
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)


def _fake(monkeypatch, tmp_path, seed, mode=None, maintainer=None, manifest=None):
    _env(monkeypatch, "AGENTOS_PACK_SYNC_MODE", mode)
    _env(monkeypatch, "AGENTOS_PACK_SYNC_MAINTAINER", maintainer)
    from services.runtime.workforce_seed import pack_sync

    def load_manifest(*_a, **_k):
        if manifest is None:
            raise pack_sync.PackSyncError("manifest: unreadable")
        return manifest

    monkeypatch.setattr(pack_sync, "load_manifest", load_manifest)
    from services.runtime import workforce_seed
    from services.runtime.knowledge import kb_pack

    monkeypatch.setattr(workforce_seed, "available_packs", lambda: ["bad", "good", "lib"])
    monkeypatch.setattr(workforce_seed, "load_pack", lambda pack_id: (
        {"skills": []} if pack_id == "lib" else {"worker": {}}))
    monkeypatch.setattr(workforce_seed, "seed_worker_pack", seed)
    monkeypatch.setattr(kb_pack, "PACK_DIR", tmp_path)  # no KB demo pack


def test_a_bad_pack_does_not_stop_the_next_one(monkeypatch, tmp_path):
    seeded = []

    def seed(_store, pack_id):
        if pack_id == "bad":
            raise ValueError("refused")
        seeded.append(pack_id)

    _fake(monkeypatch, tmp_path, seed)
    assert boot.seed_demo_packs(object()) == 1
    assert seeded == ["good"]


def test_the_seed_runs_in_the_background_and_startup_returns(monkeypatch, tmp_path):
    release, started = threading.Event(), threading.Event()

    def seed(_store, _pack_id):
        started.set()
        assert release.wait(10)

    _fake(monkeypatch, tmp_path, seed)
    thread = boot.start_demo_pack_seed(object())
    assert started.wait(5)
    assert thread.daemon and thread.is_alive()  # startup is not waiting on it
    release.set()
    thread.join(10)
    assert not thread.is_alive()


class _Conn:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _Store:
    def _conn(self):
        return _Conn()


def _kb_demo(monkeypatch, tmp_path):
    from services.runtime.knowledge import kb_pack

    (tmp_path / "kb-demo.json").write_text("{}")
    loaded = []
    monkeypatch.setattr(kb_pack, "load_pack", lambda path: path.name)
    monkeypatch.setattr(kb_pack, "seed_kb_pack", lambda _conn, pack: loaded.append(pack))
    return loaded


_MANIFEST = {"libraries": ["lib"], "workers": ["good"], "excluded": ["bad"], "retired": {}}


def test_pack_sync_on_leaves_its_packs_to_it_but_installs_the_excluded_ones(
        monkeypatch, tmp_path):
    seeded = []
    _fake(monkeypatch, tmp_path, lambda _s, pack_id: seeded.append(pack_id), mode="auto",
          maintainer="svc.pack-sync", manifest=_MANIFEST)
    loaded = _kb_demo(monkeypatch, tmp_path)
    assert boot.seed_demo_packs(_Store()) == 0
    assert seeded == ["bad"]  # "good" (workers) is sync's; "bad" is excluded ⇒ demo seed's
    assert loaded == ["kb-demo.json"]


def test_a_pack_missing_from_the_manifest_is_still_installed_by_the_demo_seed(
        monkeypatch, tmp_path):
    seeded = []
    _fake(monkeypatch, tmp_path, lambda _s, pack_id: seeded.append(pack_id), mode="approve",
          maintainer="svc.pack-sync",
          manifest={"libraries": [], "workers": ["bad"], "excluded": [], "retired": {}})
    assert boot.seed_demo_packs(object()) == 0
    assert seeded == ["good"]


def test_pack_sync_without_a_maintainer_installs_nothing_so_the_demo_seed_does(
        monkeypatch, tmp_path):
    for maintainer in (None, "", "  "):
        seeded = []
        _fake(monkeypatch, tmp_path, lambda _s, pack_id: seeded.append(pack_id), mode="auto",
              maintainer=maintainer, manifest=_MANIFEST)
        assert boot.seed_demo_packs(object()) == 0
        assert seeded == ["bad", "good"]


def test_an_unreadable_manifest_installs_every_worker_pack(monkeypatch, tmp_path, caplog):
    seeded = []
    _fake(monkeypatch, tmp_path, lambda _s, pack_id: seeded.append(pack_id), mode="auto",
          maintainer="svc.pack-sync", manifest=None)
    with caplog.at_level("WARNING", logger="agentos.api"):
        assert boot.seed_demo_packs(object()) == 0
    assert seeded == ["bad", "good"]
    assert [r for r in caplog.records if "manifest unreadable" in r.getMessage()]


def test_the_log_counts_the_packs_left_to_pack_sync(monkeypatch, tmp_path, caplog):
    _fake(monkeypatch, tmp_path, lambda _s, _p: None, mode="auto",
          maintainer="svc.pack-sync", manifest=_MANIFEST)
    with caplog.at_level("INFO", logger="agentos.api"):
        boot.seed_demo_packs(object())
    assert "demo seed: 2 worker packs left to pack sync" in caplog.text  # "good" + "lib"


def test_pack_sync_off_or_unset_installs_worker_packs_as_before(monkeypatch, tmp_path):
    for mode in (None, "off"):
        seeded = []
        _fake(monkeypatch, tmp_path, lambda _s, pack_id: seeded.append(pack_id), mode=mode,
              maintainer="svc.pack-sync", manifest=_MANIFEST)
        assert boot.seed_demo_packs(object()) == 0
        assert seeded == ["bad", "good"]


def test_a_bad_pack_sync_mode_still_installs_worker_packs(monkeypatch, tmp_path):
    seeded = []
    _fake(monkeypatch, tmp_path, lambda _s, pack_id: seeded.append(pack_id), mode="bogus",
          maintainer="svc.pack-sync", manifest=_MANIFEST)
    assert boot.seed_demo_packs(object()) == 0  # sync will not run (ERROR) ⇒ demo seed installs
    assert seeded == ["bad", "good"]
