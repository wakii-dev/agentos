"""TD-0551: a ``pg_store`` test that rebinds the API app singleton must not leak it.

Tests such as ``test_sessions_api_tenant.py`` do ``app_mod._store = pg_store``. The
per-test isolation fixture is skipped for ``pg_store`` tests, so nothing restored the
singleton: after the clone was DROPPED, ``services.api.app._store`` still pointed at it
and the next test reaching the app through it failed on a database that no longer
exists (``FATAL: database "agentos_t_…" does not exist``) — a false red whose cause
lives in an earlier test. The two tests below run in order on one worker; the second
one is red if the first one's clone is still bound.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.xdist_group("td0551_pg_store_leak")

_SEEN: dict[str, str] = {}


def test_a_pg_store_test_rebinds_the_app_singleton_to_its_clone(pg_store):
    import services.api.app as app_mod

    app_mod._store = pg_store
    os.environ["AGENTOS_DB_URL"] = pg_store.dsn
    _SEEN["dsn"] = pg_store.dsn


def test_b_the_next_test_never_sees_the_dropped_clone(pg_store):
    import services.api.app as app_mod

    stale = _SEEN["dsn"]
    assert stale != pg_store.dsn
    assert getattr(app_mod._store, "dsn", None) != stale
    assert os.environ.get("AGENTOS_DB_URL") != stale
