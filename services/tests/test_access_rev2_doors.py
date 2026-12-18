"""Spec kb-chat-intent-access Rev 2 — ONE run rule at every door (R-9) + tool labels (R-11/R-12).

Run rule = ``membership_access.may_trigger``:
``(runs.trigger ∧ assignment) ∨ explicit runner row (owner|user) of the worker``.
Doors: ``POST /runs``, ``POST /v2/workflows/{id}/run``, ``/kb/chat/confirm`` +
``/kb/chat/recheck``, Cowork ``POST /chat`` confirm, ``intent/dispatch.start_run`` and the
suggestion layer ``intent/context.allowed_labels``.

Per door, the same table (``SCENARIOS``) for a person holding ONLY ``tenant.member``:
roster role ``tenant.member`` ⇒ allowed / offered; worker without roster, HR roster or an
approver-only row ⇒ denied / not offered; and a ``runs.trigger`` holder who is not on the
HR roster stays denied (unchanged).

Two levels, like ``test_tb_perm_runs_door``: ``test_pure_*`` pin the WIRING without a DB
(red when a door goes back to its old ``runs.trigger`` gate); ``test_pg_*`` run the table
on the real schema (PG-only, rules P3.2).
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.auth import Principal
from services.runtime.ai.mcp_tool_choice import McpToolView
from services.runtime.intent import context as intent_context
from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.workers import membership as mb
from services.runtime.workers import membership_access as ma

TENANT = "fptshop"
MEMBER = "member.one"
HOLDER = "finance.holder"
OWNER = "builder.someone"


def _member() -> Principal:
    """A person holding ONLY the implicit ``tenant.member`` (no ``runs.trigger``)."""
    return Principal(username=MEMBER, email="", name="Member", roles=["tenant.member"],
                     groups=[f"/chains/{TENANT}"], kind="human", tenant_id=TENANT)


def _holder() -> Principal:
    """A ``runs.trigger`` holder (``finance.operator``) who is NOT on any HR roster."""
    return Principal(username=HOLDER, email="", name="Holder", roles=["finance.operator"],
                     groups=[f"/chains/{TENANT}"], kind="human", tenant_id=TENANT)


#: name → (principal factory, roster rows (kind, ref, role) | None = no worker, allowed?)
SCENARIOS = {
    "member_by_roster_role": (_member, (("role", "tenant.member", "user"),), True),
    "member_worker_without_roster": (_member, (), False),
    "member_hr_roster": (_member, (("role", "hr.operator", "user"),), False),
    "member_approver_only": (_member, (("role", "tenant.member", "approver"),), False),
    "holder_not_on_hr_roster": (_holder, (("role", "hr.operator", "user"),), False),
}


class _RaisingConn:
    """A connection that fails the test if anything reads through it."""

    def cursor(self, *a, **kw):  # pragma: no cover - must never be reached
        raise AssertionError("no DB access expected")


# ═════════════════════════════════ pure: wiring ══════════════════════════════

def _dep_names(router, path: str, method: str) -> set[str]:
    for route in router.routes:
        if route.path == path and method in route.methods:
            out = set()
            for dep in route.dependant.dependencies:
                name = getattr(dep.call, "__name__", None) or repr(dep.call)
                cells = [c.cell_contents for c in (getattr(dep.call, "__closure__", None) or ())
                         if isinstance(c.cell_contents, str)]
                out.add(f"{name}({','.join(cells)})" if cells else name)
            return out
    raise AssertionError(f"{method} {path} not registered")


@pytest.mark.parametrize("module,path", [
    ("services.api.routes_runs", "/runs"),
    ("services.api.routes_v2_workflows", "/v2/workflows/{wf_id}/run"),
])
def test_pure_run_doors_have_no_runs_trigger_gate_in_front_of_the_row_rule(module, path):
    """RED when ``require_permission("runs.trigger")`` comes back on the decorator: an
    explicitly assigned person without the permission would be refused before R-9."""
    import importlib

    deps = _dep_names(importlib.import_module(module).router, path, "POST")
    assert "dep(runs.trigger)" not in deps
    assert "current_principal" in deps


def test_pure_v2_run_judges_a_non_holder_before_any_caller_side_read(monkeypatch):
    """RED when ``v2_run_workflow`` reaches upload checks / derive (MCP reads as the caller)
    before the row rule for a person without ``runs.trigger`` (the old decorator order)."""
    from services.api import _run_start_service, _v2_upload_access, routes_v2_workflows
    from services.api import routes_workflows
    from services.api.errors import workflow_problem

    async def visible(_wf_id, _p):
        return {"id": "wf_x", "inputs": []}

    def refuse(*_a, **_k):
        raise workflow_problem("PERMISSION_DENIED", detail="no", detail_en="no",
                               scope="run", extensions={"reason": "no_permission"})

    def must_not_run(*_a, **_k):
        raise AssertionError("caller-side read before the run rule")

    monkeypatch.setattr(mb, "has_permission", lambda p, key=mb.PERMISSION_RUN_TRIGGER: False)
    monkeypatch.setattr(routes_workflows, "get_workflow", visible)
    monkeypatch.setattr(routes_v2_workflows, "_get_store", lambda: object())
    monkeypatch.setattr(_run_start_service, "resolve_workflow_for_run", refuse)
    monkeypatch.setattr(_v2_upload_access, "require_owned_uploads", must_not_run)
    body = routes_v2_workflows.V2RunBody(inputs={})
    with pytest.raises(Exception) as exc:
        asyncio.run(routes_v2_workflows.v2_run_workflow("wf_x", body, _member(), None))
    assert exc.value.extensions.get("reason") == "no_permission"


def test_pure_may_run_is_may_trigger(monkeypatch):
    """RED when ``membership.may_run`` keeps its own ``runs.trigger`` conjunct."""
    sentinel = mb.Decision(True, "explicit_role")
    monkeypatch.setattr(ma, "may_trigger", lambda target, principal, row: sentinel)
    assert mb.may_run(object(), _member(), {"worker_id": "wk"}) is sentinel


# ── may_start_plan: the confirm doors' pre-consume rule ───────────────────────

def test_pure_may_start_plan_holder_passes_without_a_db_read(monkeypatch):
    monkeypatch.setattr(mb, "has_permission", lambda p, key=mb.PERMISSION_RUN_TRIGGER: True)
    assert intent_dispatch.may_start_plan(
        _RaisingConn(), _holder(), kind="run_workflow", plan_target="workflow:wf_x",
        tenant_id=TENANT).allowed


@pytest.mark.parametrize("kind,target", [
    ("run_skill", "skill:extractor"), ("action", "action:mcp:jira.get_issue"),
    ("sheet_page_read", "action:sheet"),
])
def test_pure_may_start_plan_non_holder_new_row_plans_stay_closed(monkeypatch, kind, target):
    """Tool / ad-hoc plans run an ephemeral row ⇒ ``runs.trigger`` still required."""
    monkeypatch.setattr(mb, "has_permission", lambda p, key=mb.PERMISSION_RUN_TRIGGER: False)
    decision = intent_dispatch.may_start_plan(
        _RaisingConn(), _member(), kind=kind, plan_target=target, tenant_id=TENANT)
    assert not decision.allowed and decision.via == "no_permission"


def test_pure_may_start_plan_non_holder_workflow_is_judged_on_its_row(monkeypatch):
    """RED when the confirm door goes back to "runs.trigger or nothing"."""
    seen: dict = {}
    monkeypatch.setattr(mb, "has_permission", lambda p, key=mb.PERMISSION_RUN_TRIGGER: False)

    def _fetch_one(target, sql, params):
        seen["sql"], seen["params"] = sql, params
        return {"id": "wf_x", "tenant_id": TENANT, "worker_id": "wk", "ephemeral": False}

    def _may_trigger(target, principal, row):
        seen["row"] = row
        return mb.Decision(True, "explicit_role", worker_id="wk")

    monkeypatch.setattr(mb, "fetch_one", _fetch_one)
    monkeypatch.setattr(ma, "may_trigger", _may_trigger)
    decision = intent_dispatch.may_start_plan(
        object(), _member(), kind="run_workflow", plan_target="workflow:wf_x",
        tenant_id=TENANT)
    assert decision.allowed and decision.via == "explicit_role"
    assert seen["params"] == {"id": "wf_x", "tenant": TENANT}
    assert "ephemeral" in seen["sql"] and seen["row"]["worker_id"] == "wk"


def test_pure_dispatch_effect_door_reads_ephemeral_for_the_rule(monkeypatch):
    """``_assert_assigned`` hands ``ephemeral`` to may_trigger: an ephemeral row is
    refused without ``runs.trigger`` even for an explicit runner."""
    seen: list[str] = []
    monkeypatch.setattr(mb, "has_permission", lambda p, key=mb.PERMISSION_RUN_TRIGGER: False)

    def _fetch_one(target, sql, params):
        seen.append(sql)
        return {"id": "wf_e", "tenant_id": TENANT, "worker_id": "wk", "ephemeral": True}

    monkeypatch.setattr(mb, "fetch_one", _fetch_one)
    with pytest.raises(PermissionError):
        intent_dispatch._assert_assigned(object(), _member(), "wf_e", TENANT)  # noqa: SLF001
    assert "ephemeral" in seen[0]


# ── Cowork POST /chat confirm ──────────────────────────────────────────────────

_STORED = {"task_id": "htask_1", "kind": "run_workflow", "target": "workflow:wf_leave",
           "status": "pending", "plan_hash": "sha256:" + "a" * 16, "turn_id": "turn_1",
           "params": {}, "principal_sub": MEMBER, "worker_id": None,
           "workflow_id": "wf_leave"}


@contextmanager
def _conn_cm():
    yield _RaisingConn()


def _router_client(router, principal) -> TestClient:
    from services.api.auth import bearer
    from services.api.error_handlers import register_error_handlers

    app = FastAPI()
    register_error_handlers(app)
    app.include_router(router)
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            if dependency.call is not bearer:
                app.dependency_overrides[dependency.call] = lambda: principal
    return TestClient(app)


@pytest.fixture
def cowork(monkeypatch):
    from services.api import routes_chat_gateway as routes
    from services.runtime.ai import chat_confirm

    taken: list[str] = []
    started: list[str] = []

    def _consume(conn, **kw):
        taken.append(kw["plan_hash"])
        return _STORED

    async def _start(principal, tenant_id, prepared, *, principal_token=None):
        started.append(principal.username)
        return {"run_id": "run_1"}

    async def _stream(prepared):
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(routes, "_connection", lambda: _conn_cm)
    monkeypatch.setattr(chat_confirm, "find_replay", lambda conn, **kw: None)
    monkeypatch.setattr(chat_confirm, "peek_confirmation", lambda conn, **kw: _STORED)
    monkeypatch.setattr(chat_confirm, "consume_confirmation", _consume)
    monkeypatch.setattr(chat_confirm, "rebuild_plan", lambda stored, turn_id: SimpleNamespace(
        kind="run_workflow", target="workflow:wf_leave"))
    monkeypatch.setattr(routes, "run_context", lambda conn, plan, turn_id, tenant_id, wf=None: {
        "cancelled": False, "workflow_id": "wf_leave", "steps_total": 1})
    monkeypatch.setattr(routes, "start_confirmed_plan", _start)
    monkeypatch.setattr(routes, "remember_run", lambda prepared: None)
    monkeypatch.setattr(routes, "_confirm_stream", _stream)
    return routes, _router_client(routes.router, _member()), taken, started


def _cowork_confirm(client):
    return client.post("/chat", json={
        "surface": "cowork", "conversation_id": "conv_1",
        "message": {"kind": "confirm", "of_turn": "turn_1",
                    "plan_hash": _STORED["plan_hash"], "decision": "approve"}},
        headers={"Idempotency-Key": "k1"})


def test_pure_cowork_confirm_starts_for_an_explicit_member_without_runs_trigger(
        cowork, monkeypatch):
    """RED when ``_prepare_confirm`` goes back to ``authorize(runs.trigger)``."""
    routes, client, taken, started = cowork
    calls: list[dict] = []

    def _rule(conn, principal, **kw):
        calls.append(kw)
        return mb.Decision(True, "explicit_role", worker_id="wk")

    monkeypatch.setattr(routes, "may_start_plan", _rule)
    response = _cowork_confirm(client)
    assert response.status_code == 200, response.text
    assert calls == [{"kind": "run_workflow", "plan_target": "workflow:wf_leave",
                      "tenant_id": TENANT}]
    assert taken and started == [MEMBER]


def test_pure_cowork_confirm_refusal_keeps_its_shape_and_burns_nothing(cowork, monkeypatch):
    routes, client, taken, started = cowork
    monkeypatch.setattr(routes, "may_start_plan", lambda conn, principal, **kw: mb.Decision(
        False, "no_permission"))
    response = _cowork_confirm(client)
    assert response.status_code == 403
    assert response.json()["code"] == "PERMISSION_DENIED"
    assert response.json()["reason"] == "runs_trigger_required"
    assert taken == [] and started == []


# ── Portal /kb/chat/confirm + /kb/chat/recheck ────────────────────────────────

@pytest.fixture
def kb(monkeypatch):
    from services.api import routes_kb_chat_intent as kbr

    started: list[str] = []

    async def _start(principal, tenant_id, prepared, *, principal_token=None):
        started.append(principal.username)
        return {"run_id": "run_2"}

    async def _reply(prepared):
        return None

    monkeypatch.setattr(kbr, "start_confirmed_plan", _start)
    monkeypatch.setattr(kbr, "remember_run", lambda prepared: None)
    monkeypatch.setattr(kbr, "await_tool_reply", _reply)
    monkeypatch.setattr(kbr, "run_role_hint", lambda: "Anh chị chưa có quyền.")
    return kbr, _router_client(kbr.router, _member()), started


def _kb_confirm(client):
    return client.post("/kb/chat/confirm", json={
        "turn_id": "turn_1", "plan_hash": _STORED["plan_hash"], "decision": "approve"},
        headers={"Idempotency-Key": "k1"})


def test_pure_kb_confirm_starts_for_an_explicit_member_without_runs_trigger(kb, monkeypatch):
    """RED when the route goes back to its ``authorize(runs.trigger)`` held-card gate."""
    kbr, client, started = kb
    monkeypatch.setattr(kbr, "_prepare_confirm", lambda p, tenant_id, message, key: {
        "cancelled": False, "workflow_id": "wf_leave", "steps_total": 1})
    response = _kb_confirm(client)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["run_id"] == "run_2" and started == [MEMBER]


def test_pure_kb_confirm_rule_refusal_is_the_held_card(kb, monkeypatch):
    from services.api.routes_chat_gateway import RUN_DENIED_REASON, _problem

    kbr, client, started = kb

    def _refuse(p, tenant_id, message, key):
        raise _problem("PERMISSION_DENIED", "no", reason=RUN_DENIED_REASON)

    monkeypatch.setattr(kbr, "_prepare_confirm", _refuse)
    response = _kb_confirm(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["run_id"] is None and data["card"]["card"] == "held"
    assert started == []


def test_pure_kb_confirm_other_refusals_still_raise(kb, monkeypatch):
    from services.api.routes_chat_gateway import _problem

    kbr, client, _ = kb

    def _refuse(p, tenant_id, message, key):
        raise _problem("CHAT_CONFIRMATION_NOT_FOUND", "no", reason="confirmation_not_found")

    monkeypatch.setattr(kbr, "_prepare_confirm", _refuse)
    assert _kb_confirm(client).status_code == 404


def test_pure_kb_recheck_rule_refusal_is_the_held_card(kb, monkeypatch):
    from services.api.routes_chat_gateway import RUN_DENIED_REASON, _problem

    kbr, client, started = kb

    def _refuse(p, tenant_id, source, key):
        raise _problem("PERMISSION_DENIED", "no", reason=RUN_DENIED_REASON)

    monkeypatch.setattr(kbr, "prepare_recheck", _refuse)
    response = client.post("/kb/chat/recheck", json={"chip_id": "recheck:run_1"},
                           headers={"Idempotency-Key": "k1"})
    assert response.status_code == 200, response.text
    assert '"held"' in response.text and started == []


# ── Rev 3 (#3038): the tool's role again at confirm · re-run follows run (OQ-7) ──

def test_pure_cowork_confirm_rejudges_the_tool_role_before_consuming(cowork, monkeypatch):
    """RED when the confirm door trusts the role check made when the card was parked."""
    from services.runtime.ai import chat_confirm, mcp_chat_plan

    routes, client, taken, started = cowork
    tool = _view("mcp:inside.list_employee_changes", ("hr.operator",))
    stored = {**_STORED, "kind": "action", "target": f"action:{tool.name}"}
    monkeypatch.setattr(chat_confirm, "peek_confirmation", lambda conn, **kw: stored)
    monkeypatch.setattr(routes, "may_start_plan", lambda conn, principal, **kw: mb.Decision(
        True, "runs_trigger"))
    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", lambda conn, tenant_id: {
        tool.name: tool})
    response = _cowork_confirm(client)
    assert response.status_code == 403, response.text
    body = response.json()
    assert body["reason"] == "tool_not_allowed" and body["tool_error"] == "ERR_MCP_TOOL_ROLE"
    assert taken == [] and started == []


def test_pure_cowork_confirm_replay_is_rejudged_too(cowork, monkeypatch):
    """RED when an ``Idempotency-Key`` replay answers before the tool role is judged."""
    from services.runtime.ai import chat_confirm, mcp_chat_plan

    routes, client, taken, started = cowork
    tool = _view("mcp:inside.list_employee_changes", ("hr.operator",))
    replay = {**_STORED, "kind": "action", "target": f"action:{tool.name}", "run_id": "run_0"}
    monkeypatch.setattr(chat_confirm, "find_replay", lambda conn, **kw: replay)
    monkeypatch.setattr(routes, "may_start_plan", lambda conn, principal, **kw: mb.Decision(
        True, "runs_trigger"))
    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", lambda conn, tenant_id: {
        tool.name: tool})
    response = _cowork_confirm(client)
    assert response.status_code == 403 and response.json()["tool_error"] == "ERR_MCP_TOOL_ROLE"
    assert taken == [] and started == []


def test_pure_kb_confirm_tool_refusal_is_a_held_card_with_its_own_reason(kb, monkeypatch):
    """RED when a tool refusal is re-raised as a 403 or answered with the run-role hint."""
    from services.api._chat_dispatch import TOOL_REFUSED_REASON
    from services.api.routes_chat_gateway import _problem

    kbr, client, started = kb

    def _refuse(p, tenant_id, message, key):
        raise _problem("PERMISSION_DENIED", "Công cụ này chỉ mở cho người giữ vai «hr.lead».",
                       reason=TOOL_REFUSED_REASON)

    monkeypatch.setattr(kbr, "_prepare_confirm", _refuse)
    response = _kb_confirm(client)
    assert response.status_code == 200, response.text
    card = response.json()["data"]["card"]
    assert card["card"] == "held" and "«hr.lead»" in card["text"] and started == []


def test_pure_v2_run_inputs_door_has_no_runs_trigger_gate():
    """RED when ``GET /v2/runs/{id}/inputs`` gets its ``runs.trigger`` decorator back."""
    from services.api import routes_v2_runs_inputs

    deps = _dep_names(routes_v2_runs_inputs.router, "/v2/runs/{run_id}/inputs", "GET")
    assert "dep(runs.trigger)" not in deps and "current_principal" in deps


@pytest.mark.parametrize("allowed", [True, False])
def test_pure_can_rerun_is_the_run_rule(monkeypatch, allowed):
    """RED when ``can_rerun`` keeps its own ``runs.trigger`` check: a person without it whom
    the run rule admits (explicit roster member) must see the re-run buttons."""
    from services.api import _run_rerun_service as rerun
    from services.api import _run_start_service as start_service
    from services.api.errors import workflow_problem

    seen: list = []

    def _resolve(store, workflow_id, tenant_id, principal=None):
        seen.append((workflow_id, tenant_id, principal.username))
        if not allowed:
            raise workflow_problem("PERMISSION_DENIED", detail="no", detail_en="no",
                                   scope="run", extensions={"reason": "no_permission"})
        return {"id": workflow_id}

    monkeypatch.setattr(mb, "has_permission", lambda p, key=mb.PERMISSION_RUN_TRIGGER: False)
    monkeypatch.setattr(start_service, "resolve_workflow_for_run", _resolve)
    run = {"status": "succeeded", "workflow_id": "wf_x"}
    assert rerun.can_rerun(object(), run, _member()) is allowed
    assert seen == [("wf_x", TENANT, MEMBER)]


# ── intent/context: the suggestion layer ──────────────────────────────────────

class _CaptureConn:
    """Records every statement; answers no rows."""

    def __init__(self):
        self.seen: list[tuple[str, dict]] = []

    @contextmanager
    def cursor(self, *a, **kw):
        conn = self

        class _Cur:
            def execute(self, sql, params=None):
                conn.seen.append((sql, dict(params or {})))

            def fetchall(self):
                return []

        yield _Cur()


def test_pure_workflow_sql_is_the_r9_rule_in_one_statement():
    sql = intent_context._workflow_sql()  # noqa: SLF001
    assert ma.explicit_member_predicate("w") in sql
    assert ma.owner_predicate("w") in sql
    assert mb.assignment_predicate("w") in sql
    assert "%(run_trigger)s AND" in sql
    assert "%(sub)s" not in sql   # the owner clause binds wm_sub (owner_predicate)


@pytest.mark.parametrize("trigger", [False, True])
def test_pure_without_runs_trigger_the_workflow_query_still_runs(monkeypatch, trigger):
    """RED when ``allowed_labels`` skips the workflow query without ``runs.trigger``
    (the pre-R-9 shape): explicit members would never be offered their workflow."""
    monkeypatch.setattr(intent_context, "_may_trigger", lambda p: trigger)
    conn = _CaptureConn()
    intent_context.allowed_labels(conn, _member(), tenant_id=TENANT, include_tools=False)
    wf = [params for sql, params in conn.seen if "FROM workflows w" in sql]
    assert len(wf) == 1 and wf[0]["run_trigger"] is trigger
    assert wf[0]["wm_sub"] == MEMBER


def _view(name: str, roles) -> McpToolView:
    server, tool = name.split(":", 1)[1].split(".", 1)
    return McpToolView(name=name, server=server, tool=tool, description="", effects="read",
                       delegation_level="L1", allowed_roles=roles)


HR_TOOL = "mcp:inside.list_employee_changes"
OPEN_TOOL = "mcp:jira.get_issue"
OTHER_TENANT_TOOL = "mcp:lc-only.lookup"
MALFORMED_MCP = "mcp:Not_A_Server"   # an mcp: name the catalog parser rejects
BUILTIN = "http_get"


@pytest.fixture
def registry(monkeypatch):
    from services.runtime.ai import mcp_tool_choice
    from services.runtime.tools import registry as reg

    catalog = [{"name": n, "description": f"Tra cứu {i}."}
               for i, n in enumerate((HR_TOOL, OPEN_TOOL, OTHER_TENANT_TOOL, MALFORMED_MCP,
                                               BUILTIN))]
    monkeypatch.setattr(reg.ToolRegistry, "get_instance",
                        classmethod(lambda cls: SimpleNamespace(list_tools=lambda: catalog)))
    calls: list[str] = []

    def _tenant_tools(conn, tenant_id, *, catalog=None, resolve=None):
        calls.append(tenant_id)   # the other tenant's server is NOT among this tenant's
        return {HR_TOOL: _view(HR_TOOL, ("hr.operator", "hr.lead")),
                OPEN_TOOL: _view(OPEN_TOOL, None)}

    monkeypatch.setattr(mcp_tool_choice, "tenant_mcp_tools", _tenant_tools)
    return mcp_tool_choice, calls


def _tool_names(principal) -> set[str]:
    return {label.split(":", 1)[1] for label, _ in intent_context._tool_labels(  # noqa: SLF001
        _RaisingConn(), principal, TENANT)}


def test_pure_role_restricted_server_is_hidden_from_a_non_hr_person(registry):
    names = _tool_names(_member())
    assert HR_TOOL not in names
    assert {OPEN_TOOL, BUILTIN} <= names


def test_pure_role_restricted_server_is_offered_to_hr(registry):
    hr = Principal(username="hr.one", email="", name="HR", roles=["hr.operator"],
                   groups=[f"/chains/{TENANT}"], kind="human", tenant_id=TENANT)
    assert {HR_TOOL, OPEN_TOOL, BUILTIN} <= _tool_names(hr)


def test_pure_another_tenants_tool_is_never_offered(registry):
    _, calls = registry
    admin = Principal(username="adm", email="", name="A", roles=["platform.admin"],
                      groups=[f"/chains/{TENANT}"], kind="human", tenant_id=TENANT)
    names = _tool_names(admin)
    assert OTHER_TENANT_TOOL not in names
    assert MALFORMED_MCP not in names   # fail-closed, never treated as "built-in"
    assert calls == [TENANT]


def test_pure_unreadable_tenant_tools_drop_mcp_labels_only(registry, monkeypatch):
    """Fail-CLOSED for ``mcp:`` labels, under a savepoint; built-ins stay offered."""
    mcp_tool_choice, _ = registry
    entered: list[str] = []

    class _TxConn(_RaisingConn):
        @contextmanager
        def transaction(self):
            entered.append("savepoint")
            yield

    def _boom(conn, tenant_id, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(mcp_tool_choice, "tenant_mcp_tools", _boom)
    labels = intent_context._tool_labels(_TxConn(), _member(), TENANT)  # noqa: SLF001
    assert [label for label, _ in labels] == [f"action:{BUILTIN}"]
    assert entered == ["savepoint"]


# ═════════════════════════════════ PG: the table ═════════════════════════════

_WF_SQL = ("INSERT INTO workflows (id, name, description, version, domain, owner_role, "
           "definition_json, status, created_by, owner_sub, created_at, updated_at, "
           "published_at, tenant_id, worker_id, visibility) VALUES "
           "(%s, %s, '', '1.0.0', '', 'finance.tax_lead', %s, 'published', %s, %s, "
           "NOW(), NOW(), NOW(), %s, %s, 'tenant')")


def _definition(wf_id: str) -> str:
    return json.dumps({"id": wf_id, "name": wf_id, "version": "1.0.0",
                       "steps": [{"id": "a", "type": "noop", "title": "A"}],
                       "nodes": [{"id": "a", "type": "fetch", "data": {"label": "A"}}],
                       "edges": []})


def _seed(conn, wf_id: str, roster) -> None:
    """A tenant-visible published workflow owned by someone else, its worker, roster."""
    from services.runtime.migrations.worker_members import apply_postgres
    from services.runtime.workers import membership_store as ms

    apply_postgres(conn)
    worker = f"wk_{wf_id}"
    with conn.cursor() as cur:
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, visibility) "
                    "VALUES (%s, %s, %s, 'tenant') ON CONFLICT DO NOTHING",
                    (worker, TENANT, f"An {worker}"))
        cur.execute(_WF_SQL, (wf_id, wf_id, _definition(wf_id), OWNER, OWNER, TENANT, worker))
    conn.commit()
    for kind, ref, role in roster:
        ms.add_member(conn, worker_id=worker, member_kind=kind, member_ref=ref, role=role,
                      granted_by="boss", tenant_id=TENANT)


@pytest.fixture
def db(pg_conn):
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pg_allowed_labels_offer_exactly_what_may_trigger_allows(db, name):
    make, roster, allowed = SCENARIOS[name]
    wf_id = f"wf_lbl_{name}"
    _seed(db, wf_id, roster)
    labels = intent_context.allowed_labels(db, make(), tenant_id=TENANT,
                                           include_tools=False).labels
    assert (f"workflow:{wf_id}" in labels) is allowed
    assert (f"status:{wf_id}" in labels) is allowed
    row = {"worker_id": f"wk_{wf_id}", "tenant_id": TENANT}
    assert ma.may_trigger(db, make(), row).allowed is allowed   # set ↔ row agree


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pg_confirm_doors_pre_consume_rule(db, name):
    """``may_start_plan`` = the rule both chat confirm doors (Cowork + Portal) apply."""
    make, roster, allowed = SCENARIOS[name]
    wf_id = f"wf_cfm_{name}"
    _seed(db, wf_id, roster)
    decision = intent_dispatch.may_start_plan(
        db, make(), kind="run_workflow", plan_target=f"workflow:{wf_id}", tenant_id=TENANT)
    # A holder passes the PRE-consume check (unchanged); the effect door decides below.
    expect = allowed or name == "holder_not_on_hr_roster"
    assert decision.allowed is expect


class _Store:
    """What ``_assert_assigned`` + ``start_run`` use, over the real test connection."""

    def __init__(self, conn):
        self._raw, self.created = conn, []

    def _conn(self):
        @contextmanager
        def _ctx():
            yield self._raw

        return _ctx()

    def _exec(self, con, sql, params=()):
        cur = con.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur

    def _fetchone(self, con, sql, params=()):
        return self._exec(con, sql, params).fetchone()

    def create_run(self, **kwargs):
        self.created.append(kwargs)
        return "run_spy_1"

    def set_run_status(self, *_a, **_k):
        return None


class _Client:
    def __init__(self):
        self.started: list = []

    async def start_workflow(self, *args, **kwargs):
        self.started.append((args, kwargs))


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pg_dispatch_effect_door(db, name):
    make, roster, allowed = SCENARIOS[name]
    wf_id = f"wf_dsp_{name}"
    _seed(db, wf_id, roster)
    store, client = _Store(db), _Client()
    plan = SimpleNamespace(kind="run_workflow", params={}, plan_hash="sha256:test",
                           to_dict=lambda: {"kind": "run_workflow"})

    def _go():
        return asyncio.run(intent_dispatch.start_run(
            plan, principal=make(), store=store, client=client, workflow_id=wf_id))

    if allowed:
        assert _go() == "run_spy_1"
    else:
        with pytest.raises(PermissionError):
            _go()
        assert store.created == [] and client.started == []


@pytest.fixture
def app_client(pg_store):
    """Fresh app on the cloned PostgreSQL DB (in-process executor), principal injected."""
    import importlib

    from pytest import MonkeyPatch

    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        import services.api.app as app_mod

        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            yield app_mod.app, TestClient(app_mod.app, raise_server_exceptions=False), pg_store
        finally:
            importlib.reload(app_mod)


def _as(app, principal) -> None:
    from services.api.auth import current_principal

    app.dependency_overrides[current_principal] = lambda: principal


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pg_post_runs_door(app_client, name):
    app, client, store = app_client
    make, roster, allowed = SCENARIOS[name]
    wf_id = f"wf_run_{name}"
    with store._conn() as c:  # noqa: SLF001
        _seed(c, wf_id, roster)
    _as(app, make())
    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    if allowed:
        assert resp.status_code == 200, resp.text
        assert "run_id" in resp.json()
    else:
        assert resp.status_code == 403, resp.text
        assert resp.json()["code"] == "PERMISSION_DENIED"


#: v2 reads the workflow first (R-7): a row the person may not even SEE is a 404 (AD-7).
V2_STATUS = {"member_by_roster_role": 200, "member_worker_without_roster": 403,
             "member_hr_roster": 404, "member_approver_only": 403,
             "holder_not_on_hr_roster": 404}


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pg_v2_run_door(app_client, name):
    app, client, store = app_client
    make, roster, _allowed = SCENARIOS[name]
    wf_id = f"wf_v2_{name}"
    with store._conn() as c:  # noqa: SLF001
        _seed(c, wf_id, roster)
    _as(app, make())
    resp = client.post(f"/v2/workflows/{wf_id}/run", json={"inputs": {}})
    assert resp.status_code == V2_STATUS[name], resp.text


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pg_rerun_doors_follow_the_run_rule(app_client, name):
    """OQ-7 (B 2026-12-11): who may re-run = who may run. RED when ``can_rerun`` or
    ``GET /v2/runs/{id}/inputs`` keep a ``runs.trigger`` gate of their own."""
    from services.api._run_rerun_service import can_rerun

    app, client, store = app_client
    make, roster, allowed = SCENARIOS[name]
    wf_id = f"wf_rerun_{name}"
    with store._conn() as c:  # noqa: SLF001
        _seed(c, wf_id, roster)
    principal = make()
    run_id = store.create_run(workflow_id=wf_id, workflow_version="", inputs={"chain": TENANT},
                              workspace="/tmp", initiator=principal.username)
    with store._conn() as c:  # noqa: SLF001
        store._exec(c, "UPDATE runs SET status='succeeded' WHERE run_id=%s", (run_id,))
    assert can_rerun(store, store.get_run(run_id), principal) is allowed
    _as(app, principal)
    resp = client.get(f"/v2/runs/{run_id}/inputs")
    assert resp.status_code == (200 if allowed else 403), resp.text
