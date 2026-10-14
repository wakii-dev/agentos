"""PostgreSQL concurrency detector for the Teams transactional write door (R-7/R-12).

Proves the ``mutate_draft`` row-lock (``SELECT … FOR UPDATE`` spanning the read →
validate → write → version-bump inside ONE transaction) actually serialises two
competing writers, so there is no lost update / duplicate version, and that a build
that raises fails loud WITHOUT a partial write (rollback, no version bump).

These run on real Postgres via the conftest ``pg_store`` fixture (a per-test clone of
the migrated template that carries ``team_sessions``). Without ``AGENTOPS_TEST_PG_URL``
the fixture skips — the pure/logic side of the write door is covered by
``test_teams_draft_coherence.py`` (fakes, no DB).

REVERT-FIX DETECTOR: if ``TeamsSessionStore.locked_session`` were downgraded to a
lock-free ``get`` (or ``FOR UPDATE`` dropped), the second writer would no longer block
on the first, so ``second_locked`` would fire immediately and both writers would read
the same ``before`` version → final ``draft_version`` would be 1, not 2. Either
assertion turns this test red.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from services.api.teams_draft_mutations import (
    DraftInvariantError,
    DraftStaleError,
    mutate_draft,
)
from services.api.teams_session_store import TeamsSessionStore

TENANT = "fptshop"


# ── Lock instrumentation (mirrors test_session_relogin_inherit._ObservedConnection) ──
# The write door executes its ``FOR UPDATE`` on a CURSOR (``with conn.cursor() as cur``),
# so the observation point is the cursor, not the connection.


class _ObservedCursor:
    def __init__(self, delegate, *, after_lock=None, release=None):
        self._delegate = delegate
        self._after_lock = after_lock
        self._release = release

    def execute(self, query, *args, **kwargs):
        is_lock = "FOR UPDATE" in str(query).upper()
        result = self._delegate.execute(query, *args, **kwargs)
        if is_lock:
            if self._after_lock is not None:
                self._after_lock.set()
            if self._release is not None and not self._release.wait(timeout=10):
                raise TimeoutError("test did not release the row lock")
        return result

    def __enter__(self):
        self._delegate.__enter__()
        return self

    def __exit__(self, *exc):
        return self._delegate.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._delegate, name)


class _ObservedConnection:
    def __init__(self, delegate, **kw):
        self._delegate = delegate
        self._kw = kw

    def cursor(self, *args, **kwargs):
        return _ObservedCursor(self._delegate.cursor(*args, **kwargs), **self._kw)

    def __enter__(self):
        self._delegate.__enter__()
        return self

    def __exit__(self, *exc):
        return self._delegate.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._delegate, name)


def _observe(store: TeamsSessionStore, **kw) -> TeamsSessionStore:
    original = store._conn

    def connect():
        return _ObservedConnection(original(), **kw)

    store._conn = connect  # type: ignore[method-assign]
    return store


def _set_analysis(summary: str):
    def build(before):
        return {"analysis": {"summary": summary, "business_rules": []}}, ["analysis"]
    return build


def test_two_writers_serialize_no_lost_update(pg_store):
    """A holds the locked row; B's FOR UPDATE must WAIT, then read A's committed bump."""
    store = TeamsSessionStore(pg_store.dsn)
    session_id = store.create_session(TENANT, owner="u", name="race")

    first_locked = Event()
    release_first = Event()
    second_locked = Event()

    store_a = _observe(TeamsSessionStore(pg_store.dsn), after_lock=first_locked, release=release_first)
    store_b = _observe(TeamsSessionStore(pg_store.dsn), after_lock=second_locked)

    def writer(store_x, summary):
        return mutate_draft(
            store_x, session_id, TENANT, action="edit", target="analysis",
            build_patch=_set_analysis(summary),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(writer, store_a, "A")
        assert first_locked.wait(timeout=10), "first writer never acquired the row lock"
        second = pool.submit(writer, store_b, "B")
        # Serialization proof: B cannot pass its FOR UPDATE while A holds the row.
        # A mere thread-start barrier would false-pass; this asserts real blocking.
        assert not second_locked.wait(timeout=0.5)
        assert not second.done()
        release_first.set()
        receipt_a = first.result(timeout=20)
        receipt_b = second.result(timeout=20)

    assert (receipt_a.before_version, receipt_a.after_version) == (0, 1)
    # B ran AFTER A committed, so it read version 1 and stacked its bump to 2.
    assert (receipt_b.before_version, receipt_b.after_version) == (1, 2)
    final = store.get(session_id)
    assert final["draft_version"] == 2  # no lost update / duplicate version
    assert final["analysis"]["summary"] == "B"  # serialized: B committed last


def test_build_error_rolls_back_without_version_bump(pg_store):
    """A build that fails loud leaves NO partial write — version unchanged, no event."""
    store = TeamsSessionStore(pg_store.dsn)
    session_id = store.create_session(TENANT, owner="u", name="rollback")
    store.update(session_id, draft_version=7, analysis={"summary": "keep"})

    def boom(before):
        raise DraftInvariantError("simulated validation failure")

    with pytest.raises(DraftInvariantError):
        mutate_draft(store, session_id, TENANT, action="x", target="t", build_patch=boom)

    got = store.get(session_id)
    assert got["draft_version"] == 7  # transaction rolled back, no bump
    assert got["analysis"]["summary"] == "keep"


def test_stale_expected_version_rejects_after_concurrent_commit(pg_store):
    """A writer that composed against version N must be REJECTED once a rival commit
    advanced the row to N+1 — the out-of-lock snapshot cannot clobber the newer edit
    (R-7/R-8, build_team's expect_version CAS on real Postgres).

    REVERT-FIX DETECTOR: without the expect_version guard the second write would
    commit "stale" over "rival" → final summary would be "stale" and version 2, not
    the asserted rival/1."""
    store = TeamsSessionStore(pg_store.dsn)
    session_id = store.create_session(TENANT, owner="u", name="stale")
    expected = store.get(session_id).get("draft_version") or 0

    # A rival writer commits first, bumping the version out from under the composer.
    mutate_draft(store, session_id, TENANT, action="edit", target="analysis",
                 build_patch=_set_analysis("rival"))

    # The staler writer (composed against `expected`) is rejected — no clobber.
    with pytest.raises(DraftStaleError):
        mutate_draft(store, session_id, TENANT, action="build_team", target="team",
                     build_patch=_set_analysis("stale"), expect_version=expected)

    final = store.get(session_id)
    assert final["draft_version"] == 1  # only the rival's bump landed
    assert final["analysis"]["summary"] == "rival"  # stale writer did not overwrite
