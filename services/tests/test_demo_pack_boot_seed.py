"""Boot demo-pack seeding runs OFF the startup path (E2E-4 on kind).

With the factory packs installed, ``AGENTOS_SEED_DEMO_PACKS`` boot seeding took minutes
(intent re-embedding per pack) and the api failed its liveness probe in a loop; one bad
pack also aborted every pack after it. ``seed_registries`` now starts the seed in a
daemon thread, and each pack fails on its own.
"""
from __future__ import annotations

import threading

from services.api import _app_bootstrap as boot


def _fake(monkeypatch, tmp_path, seed):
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
