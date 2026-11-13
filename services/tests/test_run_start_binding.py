"""R-03 live_fetch cutover: run-start session→worker binding (routes_runs)."""
from __future__ import annotations

from services.api.routes_runs import _bind_run_sessions
from services.runtime.workers.registry import worker_registry
from services.runtime.workers.bootstrap_finance import register_finance_workers

register_finance_workers(worker_registry)


class _FakeVault:
    def __init__(self, metas: dict):
        self._metas = metas
        self.binds: list[tuple[str, str, str | None]] = []

    def _read_meta(self, key, tenant_id=None):
        return self._metas.get(key)

    def bind_worker(self, key, worker_id, *, bound_by=None):
        self.binds.append((key, worker_id, bound_by))


class _FakeStore:
    def __init__(self):
        self.audits: list[dict] = []

    def audit(self, *, actor=None, event_type=None, payload=None, **_kw):
        self.audits.append({"actor": actor, "event_type": event_type, "payload": payload})


def test_binds_owned_sessions_and_returns_worker_map():
    vault = _FakeVault({
        "cqt-1": {"actor": "alice"},
        "bi-1": {"actor": "alice"},
        "einv-1": {"actor": "alice"},
    })
    store = _FakeStore()
    inputs = {"cqt_session_key": "cqt-1", "bi_session_key": "bi-1",
              "einvoice_session_key": "einv-1"}
    worker_map = _bind_run_sessions(store, vault, inputs, {}, initiator="alice",
                                   tenant_id="t", is_admin=False)
    assert worker_map == {
        "cqt-1": "automation_cqt_browser",
        "bi-1": "automation_bi_browser",
        "einv-1": "automation_einvoice_browser",
    }
    # All owned → all bound.
    assert {b[0] for b in vault.binds} == {"cqt-1", "bi-1", "einv-1"}
    assert all(b[2] == "alice" for b in vault.binds)
    assert any(a["event_type"] == "session.bound" for a in store.audits)


def test_skips_binding_when_initiator_not_owner():
    vault = _FakeVault({"cqt-1": {"actor": "bob"}})  # owned by someone else
    store = _FakeStore()
    worker_map = _bind_run_sessions(store, vault, {"cqt_session_key": "cqt-1"}, {},
                                   initiator="alice", tenant_id="t", is_admin=False)
    # Worker still resolved (so a previously-owner-bound session can still be read),
    # but NOT bound by a non-owner.
    assert worker_map == {"cqt-1": "automation_cqt_browser"}
    assert vault.binds == []
    assert store.audits == []


def test_admin_can_bind_any_session():
    vault = _FakeVault({"cqt-1": {"actor": "bob"}})
    store = _FakeStore()
    _bind_run_sessions(store, vault, {"cqt_session_key": "cqt-1"}, {},
                       initiator="admin", tenant_id="t", is_admin=True)
    assert vault.binds == [("cqt-1", "automation_cqt_browser", "admin")]


def test_missing_session_resolved_but_not_bound():
    vault = _FakeVault({})  # session not in vault (pre-flight surfaces it)
    store = _FakeStore()
    worker_map = _bind_run_sessions(store, vault, {"bi_session_key": "bi-x"}, {},
                                   initiator="alice", tenant_id="t", is_admin=False)
    assert worker_map == {"bi-x": "automation_bi_browser"}
    assert vault.binds == []


def test_no_fetch_sessions_returns_empty():
    vault = _FakeVault({})
    store = _FakeStore()
    worker_map = _bind_run_sessions(store, vault, {"some_other_input": 1}, {},
                                   initiator="alice", tenant_id="t", is_admin=False)
    assert worker_map == {}
    assert vault.binds == []


def test_out_bound_lists_only_actually_bound_keys():
    """Issue #8 P2: ``out_bound`` is the actually-bound (owner/admin-authorized)
    set — distinct from ``worker_map``, which lists every key for which a worker
    merely EXISTS. A foreign-session reference lands in ``worker_map`` but NOT in
    ``out_bound``, so the run-start gate (which consults ``out_bound``) correctly
    treats it as unresolved instead of falsely 'resolved'."""
    vault = _FakeVault({
        "cqt-own": {"actor": "alice"},   # owned by initiator → bound
        "bi-foreign": {"actor": "bob"},  # owned by someone else → NOT bound
    })
    store = _FakeStore()
    bound: list[str] = []
    worker_map = _bind_run_sessions(
        store, vault,
        {"cqt_session_key": "cqt-own", "bi_session_key": "bi-foreign"}, {},
        initiator="alice", tenant_id="t", is_admin=False, out_bound=bound)
    # Both keys resolve an EXISTING worker → both in worker_map.
    assert set(worker_map) == {"cqt-own", "bi-foreign"}
    # Only the owned one is actually bound → only it in out_bound.
    assert bound == ["cqt-own"]
