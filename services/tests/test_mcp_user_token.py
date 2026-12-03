"""The requester's token reaches the tool call — and never the run row.

A ``token_strategy="user"`` tool server must be called AS THE PERSON (R-8b), so
the credential has to travel from the HTTP request to a worker activity. The two
cheap routes are both defects: putting it in ``runs.inputs_json`` stores a live
token at rest in plain data that audit payloads copy, and minting a platform
token silently changes who the call is made as.

These tests pin the chosen path (run-scoped slot in the canonical vault) and,
more importantly, pin what must NOT happen.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.intent import plan as intent_plan
from services.runtime.tools import mcp_user_token

TENANT = "fptshop"
RUN_TOKEN = "eyJfake.token.for.tests"


class FakeVault:
    """Enough of SessionVault for the credential helpers (put/get + TTL)."""

    def __init__(self, *, fail: bool = False):
        self.items: dict[str, bytes] = {}
        self.ttls: dict[str, int] = {}
        self.fail = fail

    def put(self, key, blob, *, actor=None, source_system=None, tenant_id=None,
            ttl_seconds=None):
        if self.fail:
            raise RuntimeError("vault unavailable")
        self.items[key] = blob
        self.ttls[key] = int(ttl_seconds or 0)

    def get(self, key, *, tenant_id=None, **_access):
        return self.items.get(key)

    def bind_worker(self, key, worker_id, *, bound_by=None):
        pass


class FakeStore:
    def __init__(self):
        self.created: list[dict] = []
        self.statuses: list[tuple] = []

    def create_run(self, **kwargs):
        self.created.append(kwargs)
        return "run_fixed_id"

    def set_run_status(self, run_id, status, error=None):
        self.statuses.append((run_id, status, error))


class FakeClient:
    def __init__(self):
        self.started: list[dict] = []

    async def start_workflow(self, entrypoint, *, args, id, task_queue):
        self.started.append({"entrypoint": entrypoint, "args": args, "id": id})
        return object()


class FakePrincipal:
    username = "finance.lead"
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ("/chains/fptshop",)


def _plan():
    return intent_plan.compile_plan(
        label="workflow:wf_leave_request", turn_id="t", label_source="t0",
        confidence=0.9, schema=intent_plan.TargetSchema())


def _start(store, client, vault, monkeypatch, token=RUN_TOKEN):
    monkeypatch.setattr("services.runtime.session_vault.SessionVault",
                        lambda *a, **kw: vault)
    # The worker-assignment door has its own suite (test_tb_perm_intent_door.py);
    # this file is about the token round-trip, so the DB-backed gate is a no-op here.
    monkeypatch.setattr(intent_dispatch, "_assert_assigned", lambda *a, **kw: None)
    return asyncio.run(intent_dispatch.start_run(
        _plan(), principal=FakePrincipal(), store=store, client=client,
        workflow_id="wf_leave_request", principal_token=token))


def test_the_token_round_trips_through_the_vault(monkeypatch):
    store, client, vault = FakeStore(), FakeClient(), FakeVault()
    run_id = _start(store, client, vault, monkeypatch)
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id=run_id) == RUN_TOKEN


def test_the_token_is_never_written_to_the_run_row(monkeypatch):
    """The security property, stated as a test: no persisted field may contain
    the credential — not the run inputs, not the Temporal workflow args."""
    store, client, vault = FakeStore(), FakeClient(), FakeVault()
    _start(store, client, vault, monkeypatch)
    persisted = repr(store.created) + repr(client.started)
    assert RUN_TOKEN not in persisted, (
        "the requester credential leaked into persisted run data")
    assert "principal_token" not in persisted


def test_a_vault_failure_fails_the_start_loudly(monkeypatch):
    """Better an honest 503 than a run that dies mid-way at the first tool call."""
    store, client = FakeStore(), FakeClient()
    with pytest.raises(intent_dispatch.DispatchError):
        _start(store, client, FakeVault(fail=True), monkeypatch)
    assert store.statuses and store.statuses[-1][1] == "failed"
    assert not client.started, "no workflow may start without the credential"


def test_a_run_without_a_token_still_starts(monkeypatch):
    """Only a `user`-strategy tool needs it; that call then fails closed."""
    store, client, vault = FakeStore(), FakeClient(), FakeVault()
    run_id = _start(store, client, vault, monkeypatch, token=None)
    assert client.started and run_id == "run_fixed_id"
    assert vault.items == {}


def test_the_slot_is_scoped_to_one_run_and_expires():
    vault = FakeVault()
    key = mcp_user_token.store_user_token(
        vault, tenant_id=TENANT, run_id="run_a", token=RUN_TOKEN)
    assert vault.ttls[key] == mcp_user_token.DEFAULT_TTL_SECONDS
    # Another run cannot read it, and a missing slot answers None (never a
    # platform fallback that would change WHO the call is made as).
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id="run_b") is None
    assert mcp_user_token.load_user_token(
        None, tenant_id=TENANT, run_id="run_a") is None


def test_a_blank_run_id_is_refused():
    with pytest.raises(ValueError):
        mcp_user_token.token_op_ref("")


# ── POST /runs: the canonical run start vaults the token too (mcp-enablement S3) ──
# A taught workflow is started from the portal with ``POST /runs``, not from chat.
# Before this, only chat dispatch vaulted the bearer, so the first MCP read of a
# portal-started run failed ``reason=auth`` (lane mcp_onboarding R-1, 2026-10-21).

class _Creds:
    credentials = RUN_TOKEN


def _mcp_defn() -> dict:
    return {"steps": [{"id": "read", "type": "activity", "activity": "mcp_call"}]}


def test_post_runs_vaults_the_token_for_a_workflow_that_calls_mcp():
    from services.api._run_dispatch_service import vault_requester_token

    vault = FakeVault()
    extra = vault_requester_token(vault, _mcp_defn(), {"worker_id": "wk_hr"}, _Creds(),
                                  TENANT, "run_portal_1", "finance.lead")

    assert extra == {"worker_id": "wk_hr"}  # the activity reads as the owning worker
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id="run_portal_1", worker_id="wk_hr") == RUN_TOKEN


def test_post_runs_vaults_nothing_for_a_workflow_without_mcp():
    from services.api._run_dispatch_service import vault_requester_token

    vault = FakeVault()
    defn = {"steps": [{"id": "a", "type": "activity", "activity": "fetch"}]}
    assert vault_requester_token(vault, defn, {"worker_id": "wk_hr"}, _Creds(),
                                 TENANT, "run_portal_2", "finance.lead") == {}
    assert vault.items == {}


def test_post_runs_vault_failure_raises():
    from services.api._run_dispatch_service import vault_requester_token

    with pytest.raises(Exception):
        vault_requester_token(FakeVault(fail=True), _mcp_defn(), {"worker_id": "wk_hr"},
                              _Creds(), TENANT, "run_portal_3", "finance.lead")


def test_post_runs_start_run_wires_the_token_into_the_workflow_inputs():
    """The route must call the helper (a helper with no caller is the same defect)."""
    import inspect

    from services.api import _run_start_flow, routes_runs

    # spec run-rerun D-4: the route delegates its body to ``_run_start_flow.start_run_flow``.
    src = inspect.getsource(routes_runs.start_run) + inspect.getsource(
        _run_start_flow.start_run_flow)
    assert "vault_requester_token(" in src and "Depends(bearer)" in src


# ── A run with NO owning worker (chat MCP tool plan) must still read its slot ──
# ``FakeVault`` above ignores the worker binding, which is how run_647a081c… escaped:
# chat ``compile_tool_plan`` stamps ``worker_id=None``, the slot was stored UNBOUND and
# the activity's service read was refused "session not bound to this worker" → the
# tool failed ``reason=auth``. These use the policy-faithful double (production
# ``service_read_denied``), so they go red if the fallback identity is removed.

def _policy_vault():
    from services.tests._session_vault_double import TestSessionVault

    return TestSessionVault()


def test_a_run_without_a_worker_reads_its_slot_as_the_requester_service():
    vault = _policy_vault()
    mcp_user_token.store_user_token(vault, tenant_id=TENANT, run_id="run_chat",
                                    token=RUN_TOKEN, worker_id=None)
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id="run_chat", worker_id=None) == RUN_TOKEN


def test_a_worker_owned_slot_is_still_bound_to_that_worker_only():
    vault = _policy_vault()
    mcp_user_token.store_user_token(vault, tenant_id=TENANT, run_id="run_wk",
                                    token=RUN_TOKEN, worker_id="wk_hr")
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id="run_wk", worker_id="wk_hr") == RUN_TOKEN
    # Neither another worker nor the no-worker identity may read a worker's slot.
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id="run_wk", worker_id="wk_other") is None
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id="run_wk", worker_id=None) is None


def test_the_slot_stays_tenant_scoped():
    vault = _policy_vault()
    mcp_user_token.store_user_token(vault, tenant_id=TENANT, run_id="run_t",
                                    token=RUN_TOKEN)
    assert mcp_user_token.load_user_token(
        vault, tenant_id="long_chau", run_id="run_t") is None


def test_chat_dispatch_without_a_worker_round_trips_through_the_real_policy(monkeypatch):
    store, client, vault = FakeStore(), FakeClient(), _policy_vault()
    run_id = _start(store, client, vault, monkeypatch)   # start_run(worker_id=None)
    assert "worker_id" not in store.created[-1]["inputs"]
    assert mcp_user_token.load_user_token(
        vault, tenant_id=TENANT, run_id=run_id, worker_id=None) == RUN_TOKEN
