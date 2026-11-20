"""HR-07b R-5 / AD-8 on real PostgreSQL — the runner's own portal session is picked and
bound at run start; another person's session never is.

Offline half (definition scan, gates, fakes): ``test_portal_session_requirements.py``.
Seeds the same ``sessions`` / ``session_worker_binding`` columns the vault writes (as
``test_byot_runner_session_resume``).

Red when reverted:
  * ``own_portal_session_key`` without the owner/portal/tenant filters →
    ``test_own_portal_session_key_never_widens``;
  * ``require_bound=True`` not a ``JOIN`` →
    ``test_own_portal_session_key_require_bound_reads_only_a_bound_session``;
  * the portal loop dropped from ``bind_run_sessions`` →
    ``test_bind_run_sessions_binds_owner_portal_session``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.session_binding_resolver import own_portal_session_key
from services.runtime.workers.bootstrap_finance import register_finance_workers
from services.runtime.workers.registry import worker_registry

register_finance_workers(worker_registry)

_TENANT = "fptshop"
_PORTAL = "econtract_fpt_com"
_WORKER = "automation_portal_api"
_DEFN = {"steps": [{"id": "s01", "skill_spec": {"operations": [
    {"id": "f", "kind": "fetch",
     "params": {"source": "live", "access_method": "portal_session_api",
                "params": {"portal": _PORTAL}}}]}}]}


def _session(store, key, *, actor, portal=_PORTAL, status="captured", revoked=False,
             expires_in=3600, tenant=_TENANT):
    exp = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    with store._conn() as c:
        store._exec(c, "INSERT INTO sessions (key, encrypted, actor, source_system, "
                       "status, revoked, tenant_id, expires_at) VALUES (?,?,?,?,?,?,?,?)",
                    (key, b"x", actor, portal, status, revoked, tenant, exp))


def _bind(store, key, worker=_WORKER):
    with store._conn() as c:
        store._exec(c, "INSERT INTO session_worker_binding (session_key, worker_id) "
                       "VALUES (?,?)", (key, worker))


def _pick(store, owner="u1"):
    return own_portal_session_key(store, worker_id=_WORKER, tenant_id=_TENANT, owner=owner,
                                  source_system=_PORTAL)


def test_own_portal_session_key_prefers_the_bound_session(pg_store):
    _session(pg_store, "sess_old", actor="u1")
    _bind(pg_store, "sess_old")
    _session(pg_store, "sess_new", actor="u1")
    assert _pick(pg_store) == "sess_old"
    assert _pick(pg_store, owner="u2") is None


@pytest.mark.parametrize("other", [
    dict(portal="cqt_portal"), dict(revoked=True), dict(expires_in=-60),
    dict(tenant="long_chau"), dict(actor="u2"), dict(status="pending"),
])
def test_own_portal_session_key_never_widens(pg_store, other):
    """Another portal / tenant / person, a revoked, expired or never-captured login."""
    _session(pg_store, "sess_x", **{"actor": "u1", **other})
    assert _pick(pg_store) is None


def test_own_portal_session_key_require_bound_reads_only_a_bound_session(pg_store):
    """Ruling B (scheduled lane, never self-binds): a captured but UNBOUND session of the
    owner is not picked; one bound to another worker is not either; bound to the portal
    worker ⇒ picked."""
    def pick_bound():
        return own_portal_session_key(pg_store, worker_id=_WORKER, tenant_id=_TENANT,
                                      owner="u1", source_system=_PORTAL, require_bound=True)

    _session(pg_store, "sess_u1", actor="u1")
    assert _pick(pg_store) == "sess_u1"  # default: any captured session (run start binds)
    assert pick_bound() is None
    _bind(pg_store, "sess_u1", worker="automation_cqt_browser")
    assert pick_bound() is None
    _bind(pg_store, "sess_u1")
    assert pick_bound() == "sess_u1"

def test_bind_run_sessions_binds_owner_portal_session(pg_store):
    from services.api import _run_start_service as svc
    from services.api.errors import AppException
    from services.tests.conftest import TestSessionVault

    _session(pg_store, "sess_u1", actor="u1")
    vault, out_bound = TestSessionVault(), []
    wmap = svc.bind_run_sessions(pg_store, vault, {}, _DEFN, initiator="u1",
                                 tenant_id=_TENANT, is_admin=False, out_bound=out_bound)
    assert wmap == {"sess_u1": _WORKER}
    assert out_bound == ["sess_u1"]
    assert vault.bound_workers("sess_u1") == [_WORKER]
    svc.assert_required_sessions_bound(_DEFN, {}, out_bound, "wf_1", store=pg_store,
                                       tenant_id=_TENANT, initiator="u1")

    other_vault, other_bound = TestSessionVault(), []
    assert svc.bind_run_sessions(pg_store, other_vault, {}, _DEFN, initiator="u2",
                                 tenant_id=_TENANT, is_admin=False,
                                 out_bound=other_bound) == {}
    assert other_bound == [] and other_vault.bound_workers("sess_u1") == []
    with pytest.raises(AppException) as err:
        svc.assert_required_sessions_bound(_DEFN, {}, other_bound, "wf_1", store=pg_store,
                                           tenant_id=_TENANT, initiator="u2")
    assert err.value.definition.code == "SESSION_REQUIRED"
    assert err.value.extensions["required_sessions"] == [{"source_system": _PORTAL}]
