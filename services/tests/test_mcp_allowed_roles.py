"""Tool access is DATA: ``mcp_servers.allowed_roles`` (spec kb-chat-intent-access R-11).

RED when reverted:

* ``tools/mcp_access.tool_allowed`` — NULL/empty open, admin always, else a shared role;
* ``tools/mcp_access.validate_roles`` — a role outside ``auth.VALID_ROLES`` is refused;
* ``ai/mcp_tool_choice.tenant_mcp_tools`` — each view carries its server's roles;
* ``ai/mcp_tool_choice.check_tool_choice(principal=…)`` — ``ERR_MCP_TOOL_ROLE`` for a
  person without the role; ``mcp_chat_plan.compile_tool_plan`` passes the principal;
* ``tools/mcp_schema_ddl`` — the column, migration twice (PG);
* ``api/routes_mcp_servers`` PATCH → GET round trip, explicit null clears, 422 (PG).

Pure tests run without the PG harness: every test touching Postgres has ``pg`` in its
name (``-k "not pg"`` + ``--noconftest`` on a box without a database).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import mcp_chat_plan
from services.runtime.ai.mcp_tool_choice import (
    ERR_TOOL_ROLE,
    McpToolView,
    ToolChoiceError,
    check_tool_choice,
    tenant_mcp_tools,
)
from services.runtime.tools.mcp_access import (
    RoleValidationError,
    principal_may_use,
    server_roles,
    tool_allowed,
    validate_roles,
)

TENANT = "long_chau_r11"
HR_ROLES = ("hr.approver", "hr.auditor", "hr.lead", "hr.operator")
_SCHEMA = {"type": "object", "properties": {"from_date": {"type": "string"}}}
HR_TOOL = McpToolView("mcp:inside.list_employee_changes", "inside", "list_employee_changes",
                      "Danh sách thay đổi nhân sự.", "read", "L0", _SCHEMA,
                      allowed_roles=HR_ROLES)
OPEN_TOOL = McpToolView("mcp:lc-leave.balance", "lc-leave", "balance", "Số ngày phép.",
                        "read", "L0", _SCHEMA)
ALLOWED = {HR_TOOL.name: HR_TOOL, OPEN_TOOL.name: OPEN_TOOL}
MEMBER = SimpleNamespace(username="member", tenant_id=TENANT, domain="hr",
                         roles=["tenant.member"], is_admin=False)
HR = SimpleNamespace(username="hr", tenant_id=TENANT, domain="hr",
                     roles=["tenant.member", "hr.operator"], is_admin=False)
ADMIN = SimpleNamespace(username="admin", tenant_id=TENANT, domain="hr",
                        roles=["platform.admin"], is_admin=True)


# ── THE rule ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("roles", "is_admin", "allowed", "expected"), [
    (["tenant.member"], False, None, True),            # NULL ⇒ open (behaviour before R-11)
    (["tenant.member"], False, [], True),              # empty ⇒ open, never "deny all"
    (["tenant.member"], False, ["hr.operator"], False),
    (["hr.operator"], False, ["hr.operator", "hr.lead"], True),
    ([], True, ["hr.operator"], True),                 # admin
    (None, False, ["hr.operator"], False),
])
def test_tool_allowed_rule(roles, is_admin, allowed, expected):
    assert tool_allowed(roles, is_admin, allowed) is expected


def test_principal_may_use_reads_roles_and_admin_and_fails_closed_without_them():
    assert principal_may_use(HR, HR_ROLES) and principal_may_use(ADMIN, HR_ROLES)
    assert not principal_may_use(MEMBER, HR_ROLES)
    assert not principal_may_use(SimpleNamespace(), HR_ROLES)   # no roles attribute
    assert principal_may_use(SimpleNamespace(), None)


def test_validate_roles_normalises_and_refuses_unknown_roles():
    assert validate_roles([" hr.lead", "hr.operator", "hr.lead"]) == ["hr.lead", "hr.operator"]
    assert validate_roles(None) is None
    assert validate_roles([]) is None                  # stored as NULL (open)
    with pytest.raises(RoleValidationError) as exc:
        validate_roles(["hr.operator", "hr.boss"])
    assert exc.value.code == "invalid_role" and "hr.boss" in str(exc.value)


# ── the run door ─────────────────────────────────────────────────────────────

def test_check_tool_choice_refuses_a_person_without_the_servers_role():
    with pytest.raises(ToolChoiceError) as exc:
        check_tool_choice(HR_TOOL.name, ALLOWED, principal=MEMBER)
    assert exc.value.code == ERR_TOOL_ROLE and str(exc.value).startswith(ERR_TOOL_ROLE)
    assert check_tool_choice(HR_TOOL.name, ALLOWED, principal=HR) is HR_TOOL
    assert check_tool_choice(HR_TOOL.name, ALLOWED, principal=ADMIN) is HR_TOOL
    assert check_tool_choice(OPEN_TOOL.name, ALLOWED, principal=MEMBER) is OPEN_TOOL
    # No person yet (Dạy việc composing for the tenant): the tenant-level check only.
    assert check_tool_choice(HR_TOOL.name, ALLOWED) is HR_TOOL


def test_compile_tool_plan_refuses_the_hr_tool_for_a_member(monkeypatch):
    from services.runtime.intent import dispatch

    monkeypatch.setattr(dispatch, "insert_ephemeral_workflow",
                        lambda conn, **kw: kw["workflow_id"])
    plan = SimpleNamespace(kind="action", target=f"action:{HR_TOOL.name}",
                           params={"from_date": "2026-12-01"})
    with pytest.raises(ToolChoiceError) as exc:
        mcp_chat_plan.compile_tool_plan(None, plan=plan, principal=MEMBER,
                                        tenant_id=TENANT, allowed=ALLOWED)
    assert exc.value.code == ERR_TOOL_ROLE
    ctx = mcp_chat_plan.compile_tool_plan(None, plan=plan, principal=HR,
                                          tenant_id=TENANT, allowed=ALLOWED)
    assert ctx["definition"]["steps"]


# ── #3038: judged AGAIN at confirm; the held card names the role ─────────────

def _tenant_tools(monkeypatch):
    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", lambda conn, tenant_id: ALLOWED)


def test_recheck_tool_plan_refuses_a_role_removed_after_parking(monkeypatch):
    """RED when the confirm side trusts the check made when the card was parked."""
    _tenant_tools(monkeypatch)
    target = f"action:{HR_TOOL.name}"
    with pytest.raises(ToolChoiceError) as exc:
        mcp_chat_plan.recheck_tool_plan(None, kind="action", target=target,
                                        principal=MEMBER, tenant_id=TENANT)
    assert exc.value.code == ERR_TOOL_ROLE and exc.value.roles == HR_ROLES
    mcp_chat_plan.recheck_tool_plan(None, kind="action", target=target, principal=HR,
                                    tenant_id=TENANT)


def test_recheck_tool_plan_leaves_a_workflow_plan_alone(monkeypatch):
    def _boom(*_a, **_k):
        raise AssertionError("no tool lookup for a workflow plan")

    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", _boom)
    mcp_chat_plan.recheck_tool_plan(None, kind="run_workflow", target="workflow:wf_x",
                                    principal=MEMBER, tenant_id=TENANT)


def test_confirm_refusal_is_a_403_carrying_the_tool_error(monkeypatch):
    from services.api._chat_dispatch import TOOL_REFUSED_REASON, assert_tool_still_allowed
    from services.api.errors import AppException

    _tenant_tools(monkeypatch)
    stored = {"kind": "action", "target": f"action:{HR_TOOL.name}"}
    with pytest.raises(AppException) as exc:
        assert_tool_still_allowed(None, MEMBER, stored, TENANT)
    assert exc.value.definition.status == 403
    assert exc.value.extensions["reason"] == TOOL_REFUSED_REASON
    assert exc.value.extensions["tool_error"] == ERR_TOOL_ROLE
    assert "«hr.operator»" in exc.value.safe_detail
    assert_tool_still_allowed(None, MEMBER, stored, TENANT, "cancel")  # never judged
    assert_tool_still_allowed(None, HR, stored, TENANT)


def test_confirm_refuses_a_tool_withdrawn_from_the_tenant_after_parking(monkeypatch):
    """Fail-closed (review Pass 3): the tool left the tenant's allowed set while the card
    waited ⇒ 403 with the "not open here" code and copy, never the role one."""
    from services.api._chat_dispatch import TOOL_REFUSED_REASON, assert_tool_still_allowed
    from services.api.errors import AppException
    from services.runtime.ai.mcp_tool_choice import ERR_TOOL_NOT_ALLOWED

    monkeypatch.setattr(mcp_chat_plan, "tenant_mcp_tools", lambda conn, tenant_id: {})
    stored = {"kind": "action", "target": f"action:{HR_TOOL.name}"}
    with pytest.raises(AppException) as exc:
        assert_tool_still_allowed(None, HR, stored, TENANT)
    assert exc.value.definition.status == 403
    assert exc.value.extensions == {"reason": TOOL_REFUSED_REASON,
                                    "tool_error": ERR_TOOL_NOT_ALLOWED}
    assert "chưa được mở cho đơn vị" in exc.value.safe_detail


def test_held_card_gives_the_role_reason_not_the_tenant_one(monkeypatch):
    """RED when a role refusal is told as "chưa được mở cho đơn vị" (the old copy)."""
    from services.runtime.ai import surface_cowork
    from services.runtime.ai.mcp_tool_choice import ERR_TOOL_NOT_ALLOWED

    _tenant_tools(monkeypatch)
    plan = SimpleNamespace(kind="action", target=f"action:{HR_TOOL.name}", params={})
    task_id, card = surface_cowork.park_confirmation(None, plan=plan, principal=MEMBER,
                                                     tenant_id=TENANT)
    assert task_id is None and card["card"] == "held"
    assert "«hr.operator»" in card["text"] and "đơn vị" not in card["text"]
    other = mcp_chat_plan.tool_refusal_text(ToolChoiceError(ERR_TOOL_NOT_ALLOWED, "x"))
    assert "chưa được mở cho đơn vị" in other


# ── the tenant source carries each server's roles ────────────────────────────

class _Cursor:
    def __init__(self, rows):
        self.rows, self.sql = rows, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.sql.append((sql, params))

    def fetchall(self):
        return self.rows


def test_tenant_views_carry_the_server_allowed_roles():
    cursor = _Cursor([{"server_key": "inside", "allowed_roles": list(HR_ROLES)},
                      {"server_key": "lc-leave", "allowed_roles": None}])
    conn = SimpleNamespace(cursor=lambda: cursor)
    catalog = [{"name": HR_TOOL.name, "input_schema": _SCHEMA},
               {"name": OPEN_TOOL.name, "input_schema": _SCHEMA}]
    views = tenant_mcp_tools(conn, TENANT, catalog=catalog, resolve=lambda s, t: SimpleNamespace(
        effects="read", delegation_level="L0", destructive=False))
    assert views[HR_TOOL.name].allowed_roles == HR_ROLES
    assert views[OPEN_TOOL.name].allowed_roles is None
    assert cursor.sql[0][1] == (TENANT,)               # tenant-scoped read
    assert server_roles(None, TENANT) == {}            # pure callers: open


def test_tenant_views_skip_servers_the_tenant_has_no_row_for_without_a_policy_read():
    """R-12 perf: another tenant's server (no row here) is dropped before ``resolve`` —
    ``mcp_policy`` would refuse it anyway, but one uncached query per such tool per turn."""
    cursor = _Cursor([{"server_key": "lc-leave", "allowed_roles": None}])
    conn = SimpleNamespace(cursor=lambda: cursor)
    asked: list = []

    def resolve(server, tool):
        asked.append(server)
        return SimpleNamespace(effects="read", delegation_level="L0", destructive=False)

    catalog = [{"name": HR_TOOL.name, "input_schema": _SCHEMA},
               {"name": OPEN_TOOL.name, "input_schema": _SCHEMA}]
    views = tenant_mcp_tools(conn, TENANT, catalog=catalog, resolve=resolve)
    assert set(views) == {OPEN_TOOL.name}
    assert asked == ["lc-leave"]


# ── PG: migration + admin door ───────────────────────────────────────────────

def test_pg_migration_adds_allowed_roles_and_runs_twice(pg_conn):
    from services.runtime.tools.mcp_schema_ddl import apply_to

    apply_to(pg_conn)
    apply_to(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT data_type, is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'mcp_servers' AND column_name = 'allowed_roles'")
        row = cur.fetchone()
    assert row is not None
    assert (row["data_type"], row["is_nullable"]) == ("ARRAY", "YES")


def test_pg_tenant_tools_carry_roles_and_the_rule_refuses(pg_conn):
    from services.runtime.tools import mcp_catalog_sync as sync
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_access import set_allowed_roles
    from services.runtime.tools.mcp_schema_ddl import apply_to

    apply_to(pg_conn)
    mcp_policy.invalidate_policy_cache()
    sync.apply_refresh(pg_conn, tenant_id=TENANT, endpoint=_GW, actor="admin",
                       tools=[{"name": "inside_list_employee_changes", "description": "d",
                               "inputSchema": {"type": "object"},
                               "annotations": {"readOnlyHint": True}}])
    assert set_allowed_roles(pg_conn, tenant_id=TENANT, server_key="inside",
                             roles=["hr.operator"], actor="admin")
    pg_conn.commit()
    catalog = [d.to_dict() for d in sync.registry_descriptors(pg_conn)]
    view = tenant_mcp_tools(pg_conn, TENANT, catalog=catalog)[HR_TOOL.name]
    assert view.allowed_roles == ("hr.operator",)
    with pytest.raises(ToolChoiceError):
        check_tool_choice(view.name, {view.name: view}, principal=MEMBER)
    assert not set_allowed_roles(pg_conn, tenant_id=TENANT, server_key="nope",
                                 roles=None, actor="admin")


_GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
_NEW = {"tenant_id": "fptshop", "server_key": "hrr11", "display_name": "HR",
        "base_url": "https://hr.example.test/mcp", "reason": "onboard HR"}


@pytest.fixture
def pg_client(monkeypatch):
    from fastapi.testclient import TestClient

    from services.api.app import app

    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def test_pg_patch_allowed_roles_round_trips_and_null_clears(pg_client):
    h, url = _hdr("admin.platform"), "/admin/mcp/servers/hrr11"
    created = pg_client.post("/admin/mcp/servers", json=_NEW, headers=h)
    assert created.status_code == 201, created.text
    assert created.json()["allowed_roles"] is None

    body = {"tenant_id": "fptshop", "reason": "HR data only",
            "allowed_roles": ["hr.operator", "hr.lead", "hr.operator"]}
    patched = pg_client.patch(url, json=body, headers=h)
    assert patched.status_code == 200, patched.text
    assert patched.json()["allowed_roles"] == ["hr.lead", "hr.operator"]
    listing = pg_client.get("/admin/mcp/servers?tenant_id=fptshop", headers=h).json()
    server = next(s for s in listing["servers"] if s["server_key"] == "hrr11")
    assert server["allowed_roles"] == ["hr.lead", "hr.operator"]

    # Another edit without the field leaves the roles untouched.
    renamed = pg_client.patch(url, json={"tenant_id": "fptshop", "display_name": "HR 2",
                                         "reason": "rename it"}, headers=h)
    assert renamed.json()["allowed_roles"] == ["hr.lead", "hr.operator"]

    cleared = pg_client.patch(url, json={"tenant_id": "fptshop", "allowed_roles": None,
                                         "reason": "open it again"}, headers=h)
    assert cleared.status_code == 200 and cleared.json()["allowed_roles"] is None


def test_pg_patch_unknown_role_or_server_is_422_and_writes_nothing(pg_client):
    h, url = _hdr("admin.platform"), "/admin/mcp/servers/hrr11"
    pg_client.post("/admin/mcp/servers", json=_NEW, headers=h)
    bad = pg_client.patch(url, json={"tenant_id": "fptshop", "allowed_roles": ["hr.boss"],
                                     "display_name": "never", "reason": "typo role"},
                          headers=h)
    assert bad.status_code == 422, bad.text
    listing = pg_client.get("/admin/mcp/servers?tenant_id=fptshop", headers=h).json()
    server = next(s for s in listing["servers"] if s["server_key"] == "hrr11")
    assert server["allowed_roles"] is None and server["display_name"] == "HR"
    missing = pg_client.patch("/admin/mcp/servers/nope", json={
        "tenant_id": "fptshop", "allowed_roles": ["hr.lead"], "reason": "no server"},
        headers=h)
    assert missing.status_code == 422
    assert pg_client.patch(url, json={"tenant_id": "fptshop", "allowed_roles": ["hr.lead"],
                                      "reason": "member"},
                           headers=_hdr("finance.approver")).status_code == 403
