"""Re-login binding inheritance (SessionVault.inherit_bindings).

Regression cover for the re-login gap: "Đăng nhập lại" mints a NEW session id
(sess_<uuid>) instead of refreshing the expired row in place, so all three
surfaces the runtime resolves a portal login through kept pointing at the dead
session and the run failed "no bound login session" even after the user logged
back in:

  1. skill_recordings.session_ref   (recording-first, priority 1)
  2. workflow_session_bindings       (workflow-scoped, priority 2)
  3. session_worker_binding           (legacy global,   priority 3)

inherit_bindings moves ALL rows keyed by the OLD session key onto the NEW key in
one transaction (generic Session-component fix — sweeps by session key, not
per-workflow, so multiple workflows/recordings sharing one session all follow the
re-login). These tests run on real Postgres (pg_store fixture from conftest) and
invoke the REAL SessionVault method (conftest monkeypatches the module attr to an
in-memory double, so we load the real class from source and point it at the clone).
"""

from __future__ import annotations

import importlib.util
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import psycopg
import pytest

from services.runtime.session_vault_bindings import SupersedeCode

from services.runtime.workflow_session_bindings import resolve_scoped_session
from services.runtime.session_preflight import browser_recording_bindings

_TENANT = "fptshop"
_OWNER = "finance.lead"
_WORKER = "report_frt_portal"
_OTHER_TENANT = "other_co"
_REC = "rec_inherit_1"


# ── Real-vault loader ────────────────────────────────────────────────────────

def _real_vault(store):
    """Load the REAL SessionVault from source (conftest replaces the module attr
    with an in-memory double) as an isolated module, bypass __init__ (which needs
    crypto/env), and point it at the pg_store clone DB. inherit_bindings only uses
    self._conn() → self._dsn, so this exercises the real SQL against real PG without
    disturbing the global conftest monkeypatch."""
    import services.runtime.session_vault as sv_patched
    spec = importlib.util.spec_from_file_location("_real_session_vault", sv_patched.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    v = mod.SessionVault.__new__(mod.SessionVault)
    v._dsn = store.dsn
    return v


class _ObservedConnection:
    """Delegate a psycopg connection while exposing the real FOR UPDATE boundary."""

    def __init__(self, delegate, *, before_lock=None, after_lock=None, release=None):
        self._delegate = delegate
        self._before_lock = before_lock
        self._after_lock = after_lock
        self._release = release

    def execute(self, query, *args, **kwargs):
        is_lock = "FOR UPDATE" in str(query).upper()
        if is_lock and self._before_lock is not None:
            self._before_lock.set()
        result = self._delegate.execute(query, *args, **kwargs)
        if is_lock and self._after_lock is not None:
            self._after_lock.set()
        if is_lock and self._release is not None:
            if not self._release.wait(timeout=10):
                raise TimeoutError("test did not release supersede row locks")
        return result

    def __getattr__(self, name):
        return getattr(self._delegate, name)


def _observe_lock(vault, *, before_lock=None, after_lock=None, release=None):
    original_conn = vault._conn

    def connect():
        return _ObservedConnection(
            original_conn(),
            before_lock=before_lock,
            after_lock=after_lock,
            release=release,
        )

    vault._conn = connect
    return vault


# ── Seed helpers ─────────────────────────────────────────────────────────────

def _seed_session(
    store,
    *,
    key,
    tenant=_TENANT,
    revoked=False,
    status="captured",
    actor=_OWNER,
    source_system="bi_report",
    name=None,
    name_source="auto",
):
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO sessions "
            "(key, tenant_id, revoked, encrypted, status, actor, source_system, name, name_source) "
            "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT (key) DO UPDATE SET "
            "tenant_id=EXCLUDED.tenant_id, revoked=EXCLUDED.revoked, "
            "status=EXCLUDED.status, actor=EXCLUDED.actor, "
            "source_system=EXCLUDED.source_system, name=EXCLUDED.name, "
            "name_source=EXCLUDED.name_source",
            (
                key,
                tenant,
                bool(revoked),
                b"",
                status,
                actor,
                source_system,
                name,
                name_source,
            ),
        )


def _seed_worker(store, worker_id=_WORKER):
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workers (worker_id, status, tenant_id) VALUES (?, 'active', 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id,),
        )


def _seed_recording(store, *, recording_id=_REC, worker_id=_WORKER, tenant=_TENANT, session_ref, version=1):
    _seed_worker(store, worker_id)
    with store._conn() as c:
        # v3: skill_recordings.skill_id → skills(id); seed the FK parent.
        store._exec(
            c,
            "INSERT INTO skills (id, tenant_id, skill_type, name) "
            "VALUES (?, ?, 'fetch', ?) ON CONFLICT (id) DO NOTHING",
            (worker_id, tenant, worker_id),
        )
        store._exec(
            c,
            "INSERT INTO skill_recordings "
            "(id, skill_id, tenant_id, version, recorded_steps, recorded_at, "
            "recorded_by, status, session_ref) VALUES (?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT (skill_id, version) DO NOTHING",
            (recording_id, worker_id, tenant, version, store._json([]),
             store._now(), "test", "active", session_ref),
        )


def _seed_global_binding(store, *, key, worker_id=_WORKER):
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO session_worker_binding (session_key, worker_id, bound_by) "
            "VALUES (?,?,?) ON CONFLICT (session_key, worker_id) DO NOTHING",
            (key, worker_id, "test"),
        )


def _seed_wsb(store, *, workflow_id, worker_id=_WORKER, session_key, tenant=_TENANT, recording_id=_REC):
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflow_session_bindings "
            "(tenant_id, workflow_id, worker_id, recording_id, session_key, scope) "
            "VALUES (?,?,?,?,?, 'published')",
            (tenant, workflow_id, worker_id, recording_id, session_key),
        )


def _recording_session_ref(store, recording_id=_REC):
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT session_ref FROM skill_recordings WHERE id=?", (recording_id,))
    return (store._row(row) or {}).get("session_ref") if row else None


def _wsb_session_key(store, workflow_id):
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT session_key FROM workflow_session_bindings WHERE workflow_id=?",
            (workflow_id,))
    return (store._row(row) or {}).get("session_key") if row else None


def _global_binding_keys(store, worker_id=_WORKER):
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT session_key FROM session_worker_binding WHERE worker_id=?", (worker_id,))
    return sorted((store._row(r) or {}).get("session_key") for r in rows)


def _browser_defn(worker_id=_WORKER, recording_id=_REC):
    return {
        "steps": [{
            "type": "ai_generated",
            "config": {"skill_spec": {
                "skill_id": worker_id,
                "operations": [{
                    "kind": "fetch",
                    "params": {"source": "recording",
                               "access_method": "browser_recording",
                               "recording_id": recording_id},
                }],
            }},
        }]
    }


# ── Tests ────────────────────────────────────────────────────────────────────

class TestInheritSurfaces:
    """Each of the three resolution surfaces follows the re-login."""

    def test_moves_recording_session_ref(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        _seed_recording(store, session_ref="sess_old")

        counts = _real_vault(store).inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        assert _recording_session_ref(store) == "sess_new"
        assert counts["recordings"] == 1

    def test_moves_workflow_binding(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        _seed_wsb(store, workflow_id="wf_x", session_key="sess_old")

        counts = _real_vault(store).inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        assert _wsb_session_key(store, "wf_x") == "sess_new"
        assert counts["workflow_bindings"] == 1

    def test_moves_global_binding(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        _seed_worker(store)
        _seed_global_binding(store, key="sess_old")

        counts = _real_vault(store).inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        assert _global_binding_keys(store) == ["sess_new"]
        assert counts["worker_bindings"] == 1


class TestInheritEndToEnd:
    """After inherit, the runtime resolvers pick the NEW live session."""

    def test_resolvers_pick_new_session(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        _seed_recording(store, session_ref="sess_old")
        _seed_wsb(store, workflow_id="wf_e2e", session_key="sess_old")
        _seed_global_binding(store, key="sess_old")

        _real_vault(store).inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        # Priority 2: workflow-scoped resolve now returns the fresh session.
        assert resolve_scoped_session(
            store, workflow_id="wf_e2e", worker_id=_WORKER, tenant_id=_TENANT) == "sess_new"
        # Priority 1: recording-first bindings map the fresh session to the worker.
        out = browser_recording_bindings(store, _browser_defn(), _TENANT, workflow_id="wf_e2e")
        assert out == {"sess_new": _WORKER}


class TestInheritSafety:
    """Tenant-scoping + conflict-safety + idempotency."""

    def test_tenant_scoped_recording_not_swept(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        # A DIFFERENT tenant's recording also points at sess_old — must NOT move.
        _seed_recording(store, recording_id="rec_other", worker_id="worker_other",
                        tenant=_OTHER_TENANT, session_ref="sess_old")

        _real_vault(store).inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        assert _recording_session_ref(store, "rec_other") == "sess_old"

    def test_conflict_safe_when_new_already_bound(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        _seed_worker(store)
        # New key already carries a binding for the same worker (idempotent re-run
        # or a prior partial inherit) — INSERT ... ON CONFLICT must not raise.
        _seed_global_binding(store, key="sess_old")
        _seed_global_binding(store, key="sess_new")

        _real_vault(store).inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        assert _global_binding_keys(store) == ["sess_new"]

    def test_idempotent_second_run_is_noop(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", revoked=True)
        _seed_session(store, key="sess_new")
        _seed_recording(store, session_ref="sess_old")

        v = _real_vault(store)
        v.inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)
        counts2 = v.inherit_bindings("sess_old", "sess_new", tenant_id=_TENANT)

        assert _recording_session_ref(store) == "sess_new"
        assert counts2["recordings"] == 0  # nothing left pointing at old


class TestSupersedeAtomicOnRealVault:
    """R-06: production SQL serializes OLD → NEW and leaves one live successor."""

    @staticmethod
    def _session_row(store, key):
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT name, name_source, status, revoked, supersedes_session_key "
                "FROM sessions WHERE key=?",
                (key,),
            )
        return store._row(row) or {}

    def test_supersede_carries_locked_custom_name_and_revokes_old(self, pg_store):
        store = pg_store
        _seed_session(
            store,
            key="sess_old",
            name="Đối soát CQT HCM",
            name_source="user",
        )
        _seed_session(store, key="sess_new", name="Tên mới", name_source="auto")
        _seed_recording(store, session_ref="sess_old")

        outcome = _real_vault(store).supersede(
            "sess_old",
            "sess_new",
            tenant_id=_TENANT,
            actor=_OWNER,
        )

        assert outcome.code is SupersedeCode.SUCCESS
        assert outcome.name_inherited is True
        assert outcome.counts["recordings"] == 1
        assert _recording_session_ref(store) == "sess_new"
        new_row = self._session_row(store, "sess_new")
        assert new_row["name"] == "Đối soát CQT HCM"
        assert new_row["name_source"] == "inherited"
        assert self._session_row(store, "sess_old")["revoked"] is True

    def test_supersede_without_custom_name_keeps_new_name(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", name="Tên auto", name_source="auto")
        _seed_session(store, key="sess_new", name="Tên mới", name_source="auto")

        outcome = _real_vault(store).supersede(
            "sess_old",
            "sess_new",
            tenant_id=_TENANT,
            actor=_OWNER,
        )

        assert outcome.code is SupersedeCode.SUCCESS
        assert outcome.name_inherited is False
        new_row = self._session_row(store, "sess_new")
        assert new_row["name"] == "Tên mới"
        assert new_row["name_source"] == "auto"
        assert self._session_row(store, "sess_old")["revoked"] is True

    def test_uncaptured_destination_is_rejected_without_mutation(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", name="Phiên cũ", name_source="user")
        _seed_session(store, key="sess_new", status="active")

        outcome = _real_vault(store).supersede(
            "sess_old",
            "sess_new",
            tenant_id=_TENANT,
            actor=_OWNER,
        )

        assert outcome.code is SupersedeCode.SESSION_NOT_READY
        assert self._session_row(store, "sess_old")["revoked"] is False
        assert self._session_row(store, "sess_new")["revoked"] is False

    def test_exact_retry_preserves_the_committed_winner(self, pg_store):
        store = pg_store
        _seed_session(store, key="sess_old", name="Phiên gốc", name_source="user")
        _seed_session(store, key="sess_new", name="Tên mới")
        vault = _real_vault(store)

        first = vault.supersede(
            "sess_old", "sess_new", tenant_id=_TENANT, actor=_OWNER
        )
        retry = vault.supersede(
            "sess_old", "sess_new", tenant_id=_TENANT, actor=_OWNER
        )

        assert first.code is SupersedeCode.SUCCESS
        assert retry.code is SupersedeCode.RESOURCE_CONFLICT
        assert retry.loser_retired is False
        winner = self._session_row(store, "sess_new")
        assert winner["revoked"] is False
        assert winner["supersedes_session_key"] == "sess_old"

    def test_two_connections_block_then_leave_one_fully_wired_successor(self, pg_store):
        store = pg_store
        _seed_session(
            store,
            key="sess_old",
            name="Phiên quan trọng",
            name_source="user",
        )
        _seed_session(store, key="sess_new_a", name="A")
        _seed_session(store, key="sess_new_b", name="B")
        _seed_recording(store, session_ref="sess_old")
        _seed_wsb(store, workflow_id="wf_race", session_key="sess_old")
        _seed_global_binding(store, key="sess_old")

        first_locked = Event()
        release_first = Event()
        second_attempted = Event()
        second_locked = Event()
        first_vault = _observe_lock(
            _real_vault(store), after_lock=first_locked, release=release_first
        )
        second_vault = _observe_lock(
            _real_vault(store), before_lock=second_attempted, after_lock=second_locked
        )

        def supersede(vault, new_key):
            return vault.supersede(
                "sess_old", new_key, tenant_id=_TENANT, actor=_OWNER
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(supersede, first_vault, "sess_new_a")
            try:
                assert first_locked.wait(timeout=10), "first transaction never acquired row locks"
                second = pool.submit(supersede, second_vault, "sess_new_b")
                assert second_attempted.wait(timeout=10), "second transaction never attempted lock"
                # This is the serialization proof: the second SELECT FOR UPDATE cannot
                # return while the first connection deliberately holds OLD+NEW_A. A mere
                # thread-start barrier could false-pass if the calls happened sequentially.
                assert not second_locked.wait(timeout=0.25)
                assert not second.done()
            finally:
                release_first.set()
            outcomes = [first.result(timeout=20), second.result(timeout=20)]

        winner = next(o for o in outcomes if o.code is SupersedeCode.SUCCESS)
        conflict = next(o for o in outcomes if o.code is SupersedeCode.RESOURCE_CONFLICT)
        assert winner.counts == {
            "recordings": 1, "workflow_bindings": 1, "worker_bindings": 1
        }
        assert conflict.loser_retired is True
        assert self._session_row(store, "sess_old")["revoked"] is True
        live = [
            key for key in ("sess_new_a", "sess_new_b")
            if not self._session_row(store, key)["revoked"]
        ]
        assert len(live) == 1
        live_key = live[0]
        assert self._session_row(store, live_key)["name"] == "Phiên quan trọng"
        assert self._session_row(store, live_key)["name_source"] == "inherited"
        assert self._session_row(store, live_key)["supersedes_session_key"] == "sess_old"
        assert _recording_session_ref(store) == live_key
        assert _wsb_session_key(store, "wf_race") == live_key
        assert _global_binding_keys(store) == [live_key]

    def test_write_meta_omission_preserves_name_source_on_postgres(self, pg_store):
        store = pg_store
        _seed_session(
            store,
            key="sess_capture",
            name="Tên do user đặt",
            name_source="user",
        )

        _real_vault(store)._write_meta(
            "sess_capture",
            {"name": "Tên do user đặt", "status": "captured"},
            tenant_id=_TENANT,
        )

        assert self._session_row(store, "sess_capture")["name_source"] == "user"

    def test_name_source_check_rejects_unknown_value(self, pg_store):
        store = pg_store
        with pytest.raises(psycopg.errors.CheckViolation):
            with store._conn() as c:
                store._exec(
                    c,
                    "INSERT INTO sessions "
                    "(key, tenant_id, encrypted, status, actor, source_system, name_source) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (
                        "sess_invalid_name_source",
                        _TENANT,
                        b"",
                        "captured",
                        _OWNER,
                        "bi_report",
                        "unknown",
                    ),
                )
