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


# ── TD-1407: other fingerprints' templates / per-worker DBs, age-gated + exact names ──
_OWN = "mig:" + "0" * 32
_DAY = 24 * 3600


def _stamp(fp8: str, age_s: int, now: int) -> str:
    return f"mig:{fp8}{'0' * 24} used={now - age_s}"


@pytest.mark.parametrize(("name", "age_s", "stamped", "dropped"), [
    ("agentos_flip_tmpl_1a2b3c4d", 4 * _DAY, True, True),       # other fp, stale
    ("agentos_flip_1a2b3c4d_gw3", 4 * _DAY, True, True),        # its worker DB
    ("agentos_flip_1a2b3c4d_master", 4 * _DAY, True, True),
    ("agentos_flip_tmpl_1a2b3c4d", 2 * _DAY, True, False),      # younger than threshold
    ("agentos_flip_tmpl_1a2b3c4d", 4 * _DAY, False, False),     # no used stamp ⇒ age unknown
    ("agentos_flip_tmpl_00000000", 9 * _DAY, True, False),      # our own fingerprint
    ("agentos_flip_00000000_gw0", 9 * _DAY, True, False),
    ("agentos_flip_tmpl", 9 * _DAY, True, False),               # legacy shared template
    ("agentos_flip_gw0", 9 * _DAY, True, False),                # legacy worker DB
    ("agentos_flip_tmpl_1a2b3c4d_x", 9 * _DAY, True, False),    # near-miss names
    ("agentos_flip_1a2b3c4d_gw0_x", 9 * _DAY, True, False),
    ("xagentos_flip_tmpl_1a2b3c4d", 9 * _DAY, True, False),
    ("agentos_t_tmpl_1a2b3c4d", 9 * _DAY, True, False),
])
def test_stale_selector_respects_age_and_exact_name_pattern(name, age_s, stamped, dropped):
    now = 2_000_000_000
    comment = _stamp("1a2b3c4d", age_s, now) if stamped else "mig:" + "1" * 32
    got = _pg_admin.stale_harness_dbs([(name, comment)], own_fingerprint=_OWN, now=now)
    assert got == ([name] if dropped else [])


def test_threshold_is_at_least_a_day():
    assert _pg_admin.STALE_TEMPLATE_MAX_AGE_S >= _DAY


def _fake_admin(monkeypatch, rows, *, locked=True):
    """Stand-in for ``_pg_admin.execute``: the sweep is exercised WITHOUT a server scan.

    Deliberately not run against the shared :5434 server — a reverted selector there
    would drop every other worktree's databases (it did once while proving red-on-revert).
    """
    log: list[str] = []

    def fake(_dsn, sql, params=None, *, fetch="none"):
        log.append(sql)
        if "pg_try_advisory_lock" in sql:
            return (locked,)
        if sql.startswith("SELECT datname"):
            assert params == ("agentos\\_flip\\_%",)
            return rows
        return None

    monkeypatch.setattr(_pg_admin, "execute", fake)
    return log


def test_sweep_stale_harness_dbs_drops_exactly_the_selected_names(monkeypatch):
    now = 2_000_000_000
    rows = [("agentos_flip_tmpl_1a2b3c4d", _stamp("1a2b3c4d", 4 * _DAY, now)),
            ("agentos_flip_1a2b3c4d_gw0", _stamp("1a2b3c4d", 4 * _DAY, now)),
            ("agentos_flip_tmpl_5e6f7a8b", _stamp("5e6f7a8b", 3600, now)),
            ("agentos_flip_tmpl", _stamp("1a2b3c4d", 9 * _DAY, now))]
    log = _fake_admin(monkeypatch, rows)
    dropped = _pg_admin.sweep_stale_harness_dbs("dsn", own_fingerprint=_OWN, now=now)
    assert dropped == ["agentos_flip_tmpl_1a2b3c4d", "agentos_flip_1a2b3c4d_gw0"]
    drops = [s for s in log if s.startswith("DROP DATABASE")]
    assert drops == [f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)' for n in dropped]
    assert "pg_try_advisory_lock" in log[0] and "pg_advisory_unlock" in log[-1]


def test_sweep_skips_when_another_session_holds_the_template_lock(monkeypatch):
    log = _fake_admin(monkeypatch, [("agentos_flip_tmpl_1a2b3c4d", "mig:x used=1")],
                      locked=False)
    assert _pg_admin.sweep_stale_harness_dbs("dsn", own_fingerprint=_OWN) == []
    assert len(log) == 1  # only the try-lock: no scan, no drop
