"""HR-07b R-5 — a live ``portal_session_api`` op needs the RUNNER's own portal session.

Spec ``docs/specs/hr-07b-econtract-signing-reminder.html`` R-5 / G-3 / AD-7 / AD-8.
Offline (no PG): the definition scan is pure, the store-backed pick is monkeypatched at
its one seam (``session_binding_resolver.own_portal_session_key``); the PG half lives in
``test_portal_session_binding_pg.py``.

Red when reverted, per group:
  * drop the op scan in ``session_requirements`` → the ``*_needs_*`` / ``derive_*`` tests;
  * drop ``automation_portal_api`` from the finance roster → ``test_portal_worker_registered``;
  * drop the portal loop in ``bind_run_sessions`` / the portal check in
    ``assert_required_sessions_bound`` → ``test_run_start_*``;
  * drop the owner key from either session gate → ``test_*_gate_*``.
"""
from __future__ import annotations

import asyncio
import copy

import pytest

from services.runtime import session_binding_resolver as resolver
from services.runtime.session_binding_resolver import own_portal_session_key
from services.runtime.session_requirements import (
    definition_fetch_capabilities,
    derive_required_sessions,
    portal_session_needs,
    portal_session_needs_for_inputs,
    required_sessions_for_inputs,
)
from services.runtime.workers.bootstrap_finance import register_finance_workers
from services.runtime.workers.registry import WorkerRegistry, worker_registry

# Same as test_run_start_binding: the process registry may already hold another roster
# (so the lazy bootstrap is skipped) — the run door relies on the finance roster in it.
register_finance_workers(worker_registry)

_PORTAL = "econtract_fpt_com"
_WORKER = "automation_portal_api"
_TENANT = "fptshop"


def _portal_op(op_id: str = "f", portal: str = _PORTAL) -> dict:
    return {"id": op_id, "kind": "fetch",
            "params": {"source": "live", "access_method": "portal_session_api",
                       "params": {"portal": portal}}}


def _defn(*ops: dict, guard: str | None = None) -> dict:
    step: dict = {"id": "s01", "skill_spec": {"operations": list(ops) or [_portal_op()]}}
    if guard:
        step["guard"] = guard
    return {"steps": [step]}


# ── the definition scan (pure) ───────────────────────────────────────────────

def test_live_portal_op_needs_its_portal():
    defn = _defn()
    assert {"source_system": _PORTAL} in derive_required_sessions(defn)
    assert "fetch.portal_api" in definition_fetch_capabilities(defn)
    assert portal_session_needs(defn) == [
        {"source_system": _PORTAL, "capability": "fetch.portal_api", "op_id": "f"}]


def test_portal_needs_dedupe_by_source_system_and_read_nested_specs():
    defn = {"steps": [
        {"id": "s01", "config": {"skill_spec": {"operations": [
            _portal_op("a"), _portal_op("b"), _portal_op("c", "other_portal")]}}},
        {"id": "s02", "config": {"skill_spec": {"operations": [_portal_op("d")]}}},
    ]}
    assert [(n["source_system"], n["op_id"]) for n in portal_session_needs(defn)] == [
        (_PORTAL, "a"), ("other_portal", "c")]
    assert derive_required_sessions(defn) == [
        {"source_system": _PORTAL}, {"source_system": "other_portal"}]


@pytest.mark.parametrize("op", [
    # a live capability that needs no session
    {"id": "p", "kind": "fetch", "params": {"source": "live", "access_method":
                                            "prior_run_table", "params": {"step": "x"}}},
    # a session capability of another role (the tax tables own those)
    {"id": "t", "kind": "fetch", "params": {"source": "live", "access_method":
                                            "fetch_bi_source", "params": {"portal": _PORTAL}}},
    # not live / not a fetch / no portal named
    {"id": "u", "kind": "fetch", "params": {"source": "upload", "access_method":
                                            "portal_session_api", "params": {"portal": _PORTAL}}},
    {"id": "k", "kind": "filter", "params": {"source": "live", "access_method":
                                             "portal_session_api", "params": {"portal": _PORTAL}}},
    {"id": "n", "kind": "fetch", "params": {"source": "live", "access_method":
                                            "portal_session_api", "params": {}}},
])
def test_other_ops_need_no_portal_session(op):
    defn = _defn(op)
    assert portal_session_needs(defn) == []
    assert "fetch.portal_api" not in definition_fetch_capabilities(defn)
    assert {"source_system": _PORTAL} not in derive_required_sessions(defn)


def test_guard_false_portal_op_not_required():
    defn = _defn(guard="flag == true")
    assert required_sessions_for_inputs(defn, {"flag": False}) == []
    assert portal_session_needs_for_inputs(defn, {"flag": False}) == []
    assert required_sessions_for_inputs(defn, {"flag": True}) == [{"source_system": _PORTAL}]
    # the structural view stays guard-blind (the run-new page lists every portal)
    assert derive_required_sessions(defn) == [{"source_system": _PORTAL}]


def test_tax_tables_unchanged():
    defn = {"steps": [{"id": "s", "inputs": {"cqt_session_key": "${cqt_session_key}"}}]}
    assert derive_required_sessions(defn) == [{"source_system": "cqt_portal"}]
    assert portal_session_needs(defn) == []
    assert definition_fetch_capabilities(
        {"steps": [{"capability": "fetch.cqt"}]}) == {"fetch.cqt"}


def test_portal_worker_registered():
    reg = WorkerRegistry()
    register_finance_workers(reg)
    assert [w.worker_id for w in reg.find_by_capability("fetch.portal_api")] == [_WORKER]


def test_own_portal_session_key_without_db_is_none():
    assert own_portal_session_key(object(), worker_id="w", tenant_id="t", owner="u",
                                  source_system="p") is None


def test_scheduled_service_bindings_never_pick_a_worker_keyed_portal_session():
    """The portal read is per (owner, portal) — a worker-keyed service pick could hand a
    scheduled firing ANOTHER person's (or another portal's) session to probe."""
    assert resolver._fetch_worker_ids(_defn()) == set()


# ── run start: bind the initiator's own portal session ───────────────────────

class _Vault:
    def __init__(self):
        self.binds: list[tuple[str, str, str | None]] = []

    def _read_meta(self, key, tenant_id=None):  # pragma: no cover - tax lane only
        return None

    def bind_worker(self, key, worker_id, *, bound_by=None):
        self.binds.append((key, worker_id, bound_by))


class _Store:
    def __init__(self):
        self.audits: list[dict] = []

    def audit(self, *, actor=None, event_type=None, payload=None, **_kw):
        self.audits.append({"actor": actor, "event_type": event_type, "payload": payload})


@pytest.fixture()
def bound() -> set[str]:
    """Session keys already bound to the portal worker (``require_bound=True`` sees only
    these) — empty: u1 only logged in, never ran by hand."""
    return set()


@pytest.fixture()
def owned_by_u1(monkeypatch, bound):
    """u1 has a captured session of the portal; nobody else has one."""
    calls: list[dict] = []

    def _own(store, *, worker_id, tenant_id, owner, source_system, require_bound=False):
        calls.append(dict(worker_id=worker_id, tenant_id=tenant_id, owner=owner,
                          source_system=source_system, require_bound=require_bound))
        key = "sess_u1" if (owner, source_system) == ("u1", _PORTAL) else None
        return None if require_bound and key not in bound else key

    monkeypatch.setattr(resolver, "own_portal_session_key", _own)
    return calls


def test_run_start_binds_the_initiators_own_portal_session(owned_by_u1):
    from services.api import _run_start_service as svc

    vault, store, out_bound = _Vault(), _Store(), []
    wmap = svc.bind_run_sessions(store, vault, {}, _defn(), initiator="u1",
                                 tenant_id=_TENANT, is_admin=False, out_bound=out_bound)
    assert wmap == {"sess_u1": _WORKER}
    assert out_bound == ["sess_u1"]
    assert vault.binds == [("sess_u1", _WORKER, "u1")]
    assert owned_by_u1[0] == dict(worker_id=_WORKER, tenant_id=_TENANT, owner="u1",
                                  source_system=_PORTAL, require_bound=False)
    assert store.audits and store.audits[0]["event_type"] == "session.bound"
    svc.assert_required_sessions_bound(_defn(), {}, out_bound, "wf_1", store=store,
                                       tenant_id=_TENANT, initiator="u1")


def test_run_start_never_uses_another_persons_portal_session(owned_by_u1):
    from services.api import _run_start_service as svc
    from services.api.errors import AppException

    vault, out_bound = _Vault(), []
    wmap = svc.bind_run_sessions(_Store(), vault, {}, _defn(), initiator="u2",
                                 tenant_id=_TENANT, is_admin=True, out_bound=out_bound)
    assert wmap == {} and out_bound == [] and vault.binds == []
    with pytest.raises(AppException) as err:
        svc.assert_required_sessions_bound(_defn(), {}, out_bound, "wf_1", store=_Store(),
                                           tenant_id=_TENANT, initiator="u2")
    assert err.value.definition.code == "SESSION_REQUIRED"
    assert err.value.definition.status == 409
    assert err.value.extensions["required_sessions"] == [{"source_system": _PORTAL}]


def test_run_start_guarded_off_portal_step_binds_nothing(owned_by_u1):
    from services.api import _run_start_service as svc

    defn, vault = _defn(guard="flag == true"), _Vault()
    assert svc.bind_run_sessions(_Store(), vault, {"flag": False}, defn, initiator="u1",
                                 tenant_id=_TENANT, is_admin=False) == {}
    svc.assert_required_sessions_bound(defn, {"flag": False}, [], "wf_1")
    assert owned_by_u1 == [] and vault.binds == []


# ── the interactive session gate (POST /runs) ────────────────────────────────

def _passing_gate(monkeypatch, module: str, name: str) -> list:
    from services.runtime.session_run_gate import GateLane, SessionGateVerdict

    seen: list = []

    async def _evaluate(vault, keys, *, tenant_id, lane, **_kw):
        seen.append(set(keys))
        return SessionGateVerdict(lane=GateLane(lane), outcomes={}, blocking=(), code=None)

    monkeypatch.setattr(f"{module}.{name}", _evaluate)
    return seen


def test_interactive_gate_probes_the_initiators_portal_session(owned_by_u1, monkeypatch):
    from services.api import _run_session_gate as gate

    seen = _passing_gate(monkeypatch, "services.api._run_session_gate",
                         "evaluate_run_session_gate")
    asyncio.run(gate.assert_sessions_live(
        object(), _Store(), {}, _defn(), tenant_id=_TENANT, workflow_id="wf_1",
        workflow_name="Nhắc ký", initiator="u1"))
    assert seen == [{"sess_u1"}]


def test_interactive_gate_refuses_a_runner_without_a_portal_session(owned_by_u1, monkeypatch):
    from services.api import _run_session_gate as gate
    from services.api.errors import AppException

    seen = _passing_gate(monkeypatch, "services.api._run_session_gate",
                         "evaluate_run_session_gate")
    with pytest.raises(AppException) as err:
        asyncio.run(gate.assert_sessions_live(
            object(), _Store(), {}, _defn(), tenant_id=_TENANT, workflow_id="wf_1",
            workflow_name="Nhắc ký", initiator="u2"))
    assert err.value.definition.code == "SESSION_REQUIRED"
    assert err.value.extensions["required_sessions"] == [{"source_system": _PORTAL}]
    assert seen == []  # refused before any probe


# ── the scheduled session gate (create_scheduled_run) ────────────────────────
# Ruling B: the scheduled lane reads only a session ALREADY BOUND to the portal worker
# (the runtime never self-binds); an unbound one is refused SESSION_REQUIRED + owner alert.

_DISPLAY = "Hợp đồng điện tử FPT"
_UNBOUND_COPY = (f"Chưa gắn phiên đăng nhập {_DISPLAY} cho lịch chạy. Anh chị chạy tay quy "
                 "trình một lần (hoặc bấm Đăng nhập lại trên trang Phiên đăng nhập) để gắn "
                 "phiên.")


class _SchedVault(_Vault):
    def get_portal(self, source_system, *, tenant_id):
        return {"source_system": source_system, "display_name": _DISPLAY}


@pytest.fixture()
def sched(monkeypatch):
    from services.runtime import session_scheduled_gate as gate

    async def _no_device_check(store, *, workflow_def_id):
        return None

    monkeypatch.setattr(gate, "assert_device_sessions_checked", _no_device_check)
    monkeypatch.setattr(gate, "_suppression_client", lambda: None)  # per-process window
    gate._alerted_at.clear()
    yield gate
    gate._alerted_at.clear()


@pytest.fixture()
def alerts(monkeypatch) -> list[dict]:
    calls: list[dict] = []
    monkeypatch.setattr("services.runtime.session_gate.alert_sessions_dead",
                        lambda dead, *, workflow_name: calls.append(
                            {"dead": dead, "workflow_name": workflow_name}))
    return calls


def test_own_portal_session_key_require_bound_joins_the_binding():
    import contextlib

    class _SqlStore:
        sql: list[str] = []

        @contextlib.contextmanager
        def _conn(self):
            yield None

        def _fetchone(self, c, sql, params):
            self.sql.append(sql)
            assert params[0] == "w" and params[-1] == "p"
            return {"key": "sess_x"}

    store = _SqlStore()
    kw = dict(worker_id="w", tenant_id="t", owner="u", source_system="p")
    assert own_portal_session_key(store, require_bound=True, **kw) == "sess_x"
    assert own_portal_session_key(store, **kw) == "sess_x"
    bound_sql, default_sql = store.sql
    assert " JOIN session_worker_binding" in bound_sql and "LEFT JOIN" not in bound_sql
    assert "LEFT JOIN session_worker_binding" in default_sql


def test_scheduled_gate_probes_the_schedule_actors_bound_portal_session(
        owned_by_u1, bound, sched, alerts, monkeypatch):
    bound.add("sess_u1")
    seen = _passing_gate(monkeypatch, "services.runtime.session_run_gate",
                         "evaluate_session_gate")
    monkeypatch.setattr("services.runtime.session_runner_gate.schedule_run_actor",
                        lambda store, wf: "u1")
    vault = _SchedVault()
    asyncio.run(sched.assert_scheduled_sessions_live(
        _Store(), _defn(), {}, tenant_id=_TENANT, workflow_def_id="wf_1", vault=vault))
    assert seen == [{"sess_u1"}]
    assert [c["require_bound"] for c in owned_by_u1] == [True]
    # the BYOT stamp already on the run inputs is the identity the activity reads as
    seen.clear()
    monkeypatch.setattr("services.runtime.session_runner_gate.schedule_run_actor",
                        lambda store, wf: "u2")
    asyncio.run(sched.assert_scheduled_sessions_live(
        _Store(), copy.deepcopy(_defn()), {"_on_behalf_of": "u1"}, tenant_id=_TENANT,
        workflow_def_id="wf_1", vault=vault))
    assert seen == [{"sess_u1"}]
    assert alerts == [] and vault.binds == []  # never self-binds


def test_scheduled_gate_refuses_an_unbound_owner_session_and_alerts_the_owner(
        owned_by_u1, sched, alerts, monkeypatch):
    from services.runtime.session_gate import _REASON_LABEL_VI
    from temporalio.exceptions import ApplicationError

    seen = _passing_gate(monkeypatch, "services.runtime.session_run_gate",
                         "evaluate_session_gate")
    monkeypatch.setattr("services.runtime.session_runner_gate.schedule_run_actor",
                        lambda store, wf: "u1")  # u1 HAS a session — just never bound
    vault = _SchedVault()
    for _ in range(2):  # the second (cron) firing is refused again, alerted once
        with pytest.raises(ApplicationError) as err:
            asyncio.run(sched.assert_scheduled_sessions_live(
                _Store(), {**_defn(), "name": "Nhắc ký"}, {}, tenant_id=_TENANT,
                workflow_def_id="wf_1", vault=vault))
        assert err.value.type == "SESSION_REQUIRED" and err.value.non_retryable
        assert err.value.message == _UNBOUND_COPY
        assert list(err.value.details) == [[{"source_system": _PORTAL}]]
    assert seen == [] and vault.binds == []  # refused before any probe; never self-binds
    assert alerts == [{"dead": [{"session_key": _DISPLAY, "reason": "unbound",
                                 "owner": "u1"}], "workflow_name": "Nhắc ký"}]
    assert _REASON_LABEL_VI["unbound"] == "chưa gắn phiên"


def test_scheduled_gate_refuses_when_the_schedule_actor_has_no_session(owned_by_u1, sched,
                                                                       alerts, monkeypatch):
    from temporalio.exceptions import ApplicationError

    seen = _passing_gate(monkeypatch, "services.runtime.session_run_gate",
                         "evaluate_session_gate")
    monkeypatch.setattr("services.runtime.session_runner_gate.schedule_run_actor",
                        lambda store, wf: "u2")
    with pytest.raises(ApplicationError) as err:
        asyncio.run(sched.assert_scheduled_sessions_live(
            _Store(), _defn(), {}, tenant_id=_TENANT, workflow_def_id="wf_1",
            vault=object()))  # no catalog reader ⇒ the portal slug names it
    assert err.value.type == "SESSION_REQUIRED" and err.value.non_retryable
    assert _PORTAL in str(err.value)
    assert seen == []
    assert [a["dead"][0]["owner"] for a in alerts] == ["u2"]
