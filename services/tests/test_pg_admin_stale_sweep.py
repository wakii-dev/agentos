"""TD-0558 — orphaned harness clones from a killed run are swept by age, not by run id.

``pytest_sessionfinish`` only swept names carrying THIS run's id, so a run that was
SIGKILLed (no sessionfinish) leaked its ``agentos_t_*`` / ``agentos_flip_*`` clones
forever. Clone names now embed the creating process's start epoch and
``_pg_admin.sweep_stale`` drops any clone older than ``STALE_CLONE_MAX_AGE_S`` — other
sessions run concurrently against the same server, so younger clones and names with
no epoch (per-worker default DB, templates, legacy names) are never touched.

The real-PG test uses its own ``agentos_t_s25probe_`` prefix so it can never drop a
clone belonging to a live session.
"""
from __future__ import annotations

import os
import time
import uuid

import pytest

from services.tests import _pg_admin
from services.tests.conftest import _pg_worker_tag

_PROBE = "agentos_t_s25probe_"


def test_clone_names_carry_a_parseable_start_epoch():
    tag = _pg_worker_tag()
    name = f"agentos_flip_{tag}_{uuid.uuid4().hex[:10]}"
    epoch = _pg_admin.clone_epoch(name)
    assert epoch is not None and abs(epoch - time.time()) < 7 * 24 * 3600
    assert len(name) <= 63  # PostgreSQL identifier limit


@pytest.mark.parametrize("name", [
    "agentos_flip_gw0",                         # per-worker default DB (kept)
    "agentos_flip_tmpl",                        # shared template (kept)
    "agentos_t_gw0_abcd1234_0123456789",        # legacy name, no epoch (age unknown ⇒ kept)
    "agentos_t_master_p1234567_9f8e7d6c5b",     # legacy, pid run id
])
def test_names_without_an_epoch_are_never_aged(name):
    assert _pg_admin.clone_epoch(name) is None


def _exists(admin: str, name: str) -> bool:
    return bool(_pg_admin.execute(
        admin, "SELECT 1 FROM pg_database WHERE datname = %s", (name,), fetch="one"))


def test_sweep_stale_drops_only_clones_older_than_the_cutoff():
    admin = _pg_admin.swap_db(os.environ["AGENTOPS_TEST_PG_URL"], "postgres")
    now = int(time.time())
    old_epoch = now - _pg_admin.STALE_CLONE_MAX_AGE_S - 60
    fresh_epoch = now - _pg_admin.STALE_CLONE_MAX_AGE_S + 600
    stale = f"{_PROBE}gw0_r1_{old_epoch}_{uuid.uuid4().hex[:10]}"
    fresh = f"{_PROBE}gw0_r2_{fresh_epoch}_{uuid.uuid4().hex[:10]}"
    legacy = f"{_PROBE}gw0_r3_{uuid.uuid4().hex[:10]}"
    names = (stale, fresh, legacy)
    try:
        for name in names:
            _pg_admin.execute(admin, f'CREATE DATABASE "{name}"')
        dropped = _pg_admin.sweep_stale(admin, now=now, prefixes=(_PROBE,))
        assert dropped == [stale]
        assert not _exists(admin, stale)
        assert _exists(admin, fresh) and _exists(admin, legacy)
    finally:
        for name in names:
            _pg_admin.drop_clone(admin, name)
