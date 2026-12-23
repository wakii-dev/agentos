"""TD-0551: a ``pg_store`` test that rebinds the API app singleton must not leak it.

Tests such as ``test_sessions_api_tenant.py`` do ``app_mod._store = pg_store``. The
per-test isolation fixture is skipped for ``pg_store`` tests, so nothing restored the
singleton: after the clone was DROPPED, ``services.api.app._store`` still pointed at it
and the next test reaching the app through it failed on a database that no longer
exists (``FATAL: database "agentos_t_…" does not exist``) — a false red whose cause
lives in an earlier test.

#1577: this used to be two tests (A binds, B checks) that only proved anything when B ran
right after A on the SAME xdist worker; on another worker B failed for the wrong reason.
Now ONE test drives the real ``pg_store`` lifecycle (``pg_store_lifecycle`` = the very
context manager the fixture wraps) for an "earlier test", then asserts what any LATER test
on this worker would see. Red when ``_pg_restore_app_bindings`` is removed from teardown.
"""

from __future__ import annotations

import os

import psycopg
import pytest


def test_a_dropped_pg_store_clone_is_never_left_bound_to_the_app(pg_store_lifecycle):
    import services.api.app as app_mod

    prev_store, prev_url = app_mod._store, os.environ.get("AGENTOS_DB_URL")
    with pg_store_lifecycle() as earlier:  # an earlier pg_store test that rebinds the app
        app_mod._store = earlier
        os.environ["AGENTOS_DB_URL"] = earlier.dsn
        stale = earlier.dsn

    # The clone really is gone — otherwise the assertions below would prove nothing.
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(stale, connect_timeout=5).close()
    # ... and nothing a later test reaches still points at it: the bindings are restored.
    assert getattr(app_mod._store, "dsn", None) != stale
    assert app_mod._store is prev_store
    assert os.environ.get("AGENTOS_DB_URL") != stale
    assert os.environ.get("AGENTOS_DB_URL") == prev_url
