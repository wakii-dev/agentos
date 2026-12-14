"""``GET /skill-catalog`` (spec skill-catalog-api R-1…R-5) on the real PG test DB.

Synthetic rows only. One tenant with a general skill, skills calling MCP systems in every
state the catalog must report (not in the tenant, disabled tool, tool outside
``allow_tools``, role-restricted system, a ``runner_pat`` system with and without the
caller's PAT, an aegis system, an external system, an endpoint not ready here), plus
skills the caller must NOT see (personal of another owner, another tenant, a draft).
Every blocker code has one test that turns red when its rule is removed.
"""
from __future__ import annotations

import contextlib
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_skill_catalog
from services.runtime.capabilities import skill_catalog
from services.tests._capability_support import Caller

TENANT, OTHER = "fptshop", "long_chau"
ME, STRANGER = "cat.caller", "cat.stranger"


def _spec(skill_id: str, skill_type: str, calls: list[tuple[str, str]]) -> dict:
    ops = [{"id": f"op{i}", "kind": "fetch", "description": "Đọc.",
            "params": {"source": "mcp", "server": s, "tool": t, "idempotency": "none"}}
           for i, (s, t) in enumerate(calls)]
    if not ops:
        ops = [{"id": "op0", "kind": "derive_column", "description": "Tính cột.",
                "params": {}}]
    return {"skill_id": skill_id, "name": skill_id, "skill_type": skill_type,
            "mission": f"Việc của {skill_id}.",
            "inputs": [{"name": "order_code", "type": "string", "required": True,
                        "description": "Mã đơn"}],
            "outputs": [{"name": "status", "type": "string"}], "operations": ops}


def _skill(cur, sid: str, skill_type: str, calls, *, tenant=TENANT, owner=STRANGER,
           visibility="ho", status="published") -> None:
    from services.runtime.skills.versioning import definition_hash

    spec = _spec(sid.split(".")[0], skill_type, calls)
    cur.execute(
        "INSERT INTO skills (id, tenant_id, skill_type, name, description, owner_sub, "
        "visibility, status, current_version_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (sid, tenant, skill_type, f"Kỹ năng {sid}", "Mô tả.", owner, visibility, status,
         f"sv_{sid}"))
    cur.execute(
        "INSERT INTO skill_versions (id, skill_id, tenant_id, version, spec_json, "
        "definition_hash) VALUES (%s,%s,%s,'1.0.0',%s::jsonb,%s)",
        (f"sv_{sid}", sid, tenant, json.dumps(spec), definition_hash(spec)))


def _server(cur, key: str, *, tenant=TENANT, enabled=True, transport=None, zone="internal",
            token_strategy="user", allow_tools=None, allowed_roles=None,
            base_url="https://x.example.test", tools=("read_x",), disabled_tools=()):
    cur.execute(
        "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, display_name, enabled,"
        " transport, zone, token_strategy, allow_tools, allowed_roles) VALUES "
        "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)",
        (f"srv_{tenant}_{key}", tenant, key, base_url, f"Hệ thống {key}", enabled, transport,
         zone, token_strategy, None if allow_tools is None else json.dumps(allow_tools),
         allowed_roles))
    for tool in (*tools, *disabled_tools):
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, description,"
            " input_schema, enabled) VALUES (%s,%s,%s,%s,'Công cụ.','{}'::jsonb,%s)",
            (f"t_{tenant}_{key}_{tool}", tenant, key, tool, tool not in disabled_tools))


@pytest.fixture
def seeded(pg_conn, monkeypatch):
    monkeypatch.delenv("AGENTOS_PLATFORM_ENVIRONMENT", raising=False)
    with pg_conn.cursor() as cur:
        _server(cur, "sys-ok")
        _server(cur, "sys-aegis", transport="aegis")
        _server(cur, "sys-ext", zone="external")
        _server(cur, "sys-off", enabled=False)
        _server(cur, "sys-tools", tools=("read_x",), disabled_tools=("old_x",),
                allow_tools=["read_x", "old_x"])
        _server(cur, "sys-narrow", tools=("read_x", "write_x"), allow_tools=["read_x"])
        _server(cur, "sys-hr", allowed_roles=["hr.manager"])
        _server(cur, "sys-pat", token_strategy="runner_pat")
        _skill(cur, "sk_general.fptshop", "transform", [])
        _skill(cur, "sk_ok.fptshop", "fetch", [("sys-ok", "read_x")])
        _skill(cur, "sk_aegis.fptshop", "fetch", [("sys-aegis", "read_x")])
        _skill(cur, "sk_ext.fptshop", "fetch", [("sys-ext", "read_x")])
        _skill(cur, "sk_mixed.fptshop", "fetch", [("sys-ok", "read_x"), ("sys-ext", "read_x")])
        _skill(cur, "sk_ghost.fptshop", "fetch", [("sys-ghost", "read_x")])
        _skill(cur, "sk_off.fptshop", "fetch", [("sys-off", "read_x")])
        _skill(cur, "sk_missing_tool.fptshop", "fetch", [("sys-ok", "nope_x")])
        _skill(cur, "sk_disabled_tool.fptshop", "fetch", [("sys-tools", "old_x")])
        _skill(cur, "sk_narrow.fptshop", "action", [("sys-narrow", "write_x")])
        _skill(cur, "sk_hr.fptshop", "fetch", [("sys-hr", "read_x")])
        _skill(cur, "sk_pat.fptshop", "fetch", [("sys-pat", "read_x")])
        _skill(cur, "sk_mine.fptshop", "transform", [], owner=ME, visibility="personal")
        _skill(cur, "sk_private.fptshop", "transform", [], visibility="personal")
        _skill(cur, "sk_draft.fptshop", "transform", [], status="draft")
        _skill(cur, "sk_foreign.long_chau", "transform", [], tenant=OTHER)
        cur.execute("UPDATE mcp_server_tools SET effects='write' WHERE server_key='sys-narrow'"
                    " AND tool_name='write_x'")
    pg_conn.commit()
    return pg_conn


def _catalog(conn, **kw) -> dict:
    caller = kw.pop("caller", Caller(username=ME, tenant_id=TENANT))
    return skill_catalog.build_catalog(conn, caller, tenant_id=TENANT, **kw)


def _items(doc: dict) -> dict[str, dict]:
    return {s["skill_id"]: s for c in doc["categories"] for s in c["skills"]}


def _codes(item: dict) -> list[str]:
    return [b["code"] for b in item["blockers"]]


# ── R-1 · R-2 ────────────────────────────────────────────────────────────────

def test_the_skill_set_is_exactly_what_get_skills_shows_published(seeded, pg_store):
    from services.runtime.skills import store as skills_store

    page = skills_store.list_skills(pg_store, TENANT, actor_sub=ME, is_admin=False,
                                    status="published", limit=200)
    assert set(_items(_catalog(seeded))) == {s["skill_id"] for s in page["items"]}
    shown = set(_items(_catalog(seeded)))
    assert "sk_mine.fptshop" in shown  # own personal skill
    assert not shown & {"sk_private.fptshop", "sk_draft.fptshop", "sk_foreign.long_chau"}


@pytest.mark.parametrize("who", ["head", "admin"])
def test_department_head_and_admin_see_the_same_set_as_get_skills(seeded, pg_store, who):
    from services.runtime.skills import store as skills_store

    with seeded.cursor() as cur:
        cur.execute("INSERT INTO org_units (id, tenant_id, slug, name, head_sub) "
                    "VALUES ('ou_cat', %s, 'ou-cat', 'Phòng thử', %s)", (TENANT, ME))
        _skill(cur, "sk_dept.fptshop", "transform", [], visibility="department")
        cur.execute("UPDATE skills SET org_unit_id = 'ou_cat' WHERE id = 'sk_dept.fptshop'")
    seeded.commit()
    roles = ("platform.admin",) if who == "admin" else ("finance.operator",)
    caller = Caller(username="cat.admin" if who == "admin" else ME, tenant_id=TENANT,
                    roles=roles)
    page = skills_store.list_skills(pg_store, TENANT, actor_sub=caller.username,
                                    is_admin=caller.is_admin, status="published", limit=200)
    shown = set(_items(_catalog(seeded, caller=caller)))
    assert shown == {s["skill_id"] for s in page["items"]}
    assert "sk_dept.fptshop" in shown and "sk_foreign.long_chau" not in shown
    assert ("sk_private.fptshop" in shown) is (who == "admin")


def test_skills_are_grouped_by_the_category_of_their_type_in_pipeline_order(seeded):
    doc = _catalog(seeded)
    cats = [c["category"] for c in doc["categories"]]
    assert cats == sorted(cats, key=list(skill_catalog.CATEGORIES).index)
    by_cat = {c["category"]: {s["skill_id"] for s in c["skills"]} for c in doc["categories"]}
    assert "sk_general.fptshop" in by_cat["transform"] and "sk_ok.fptshop" in by_cat["ingest"]
    assert "sk_narrow.fptshop" in by_cat["decide"]
    assert {c["label"] for c in doc["categories"]} >= {"Thu thập", "Chuẩn hoá"}
    en = _catalog(seeded, locale="en")
    assert {c["label"] for c in en["categories"]} >= {"Ingest", "Transform"}


# ── R-3 ──────────────────────────────────────────────────────────────────────

def test_each_skill_says_its_source_tools_effects_inputs_and_outputs(seeded):
    items = _items(_catalog(seeded))
    assert items["sk_general.fptshop"]["source"] == "general"
    assert items["sk_general.fptshop"]["effects"] == "none"
    assert items["sk_general.fptshop"]["usable"] is True
    assert items["sk_aegis.fptshop"]["source"] == "aegis"
    assert items["sk_ext.fptshop"]["source"] == "external_mcp"
    assert items["sk_ok.fptshop"]["source"] == "internal_mcp"
    assert items["sk_mixed.fptshop"]["source"] == "mixed"
    assert items["sk_ghost.fptshop"]["source"] == "unknown"
    narrow = items["sk_narrow.fptshop"]
    assert narrow["effects"] == "write"
    assert narrow["tools"] == [{"server_key": "sys-narrow", "tool": "write_x",
                                "effects": "write", "delegation_level": "L3"}]
    ok = items["sk_ok.fptshop"]
    assert ok["library_id"] == "sk_ok" and ok["version"] == "1.0.0"
    assert ok["inputs"] == [{"name": "order_code", "type": "string", "required": True,
                             "description": "Mã đơn"}]
    assert ok["outputs"] == [{"name": "status", "type": "string"}]
    assert ok["mission"] == "Việc của sk_ok."


# ── R-4: one test per blocker ────────────────────────────────────────────────

@pytest.mark.parametrize(("skill", "code", "owner"), [
    ("sk_ghost.fptshop", "system_not_in_tenant", "admin"),
    ("sk_off.fptshop", "system_disabled", "admin"),
    ("sk_missing_tool.fptshop", "tool_missing", "mcp_team"),
    ("sk_disabled_tool.fptshop", "tool_disabled", "admin"),
    ("sk_narrow.fptshop", "tool_not_allowed", "admin"),
    ("sk_hr.fptshop", "role_denied", "admin"),
    ("sk_pat.fptshop", "credential_missing", "user"),
])
def test_every_blocker_names_its_owner(seeded, skill, code, owner):
    item = _items(_catalog(seeded))[skill]
    assert item["usable"] is False
    assert [(b["code"], b["owner"]) for b in item["blockers"]] == [(code, owner)]
    assert item["blockers"][0]["message"]


def test_a_usable_skill_has_no_blocker(seeded):
    items = _items(_catalog(seeded))
    for sid in ("sk_ok.fptshop", "sk_aegis.fptshop", "sk_ext.fptshop", "sk_mixed.fptshop",
                "sk_general.fptshop"):
        assert items[sid]["usable"] is True and items[sid]["blockers"] == [], sid


def test_the_role_gate_follows_the_caller(seeded):
    hr = Caller(username=ME, tenant_id=TENANT, roles=("hr.manager",))
    assert _items(_catalog(seeded, caller=hr))["sk_hr.fptshop"]["usable"] is True


def test_the_callers_own_live_pat_clears_the_credential_blocker(seeded):
    with seeded.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, vault_ref, "
            "expires_at, consent_at, consent_text_version, created_by) VALUES "
            "('cred_pat', %s, %s, 'sys-pat', 'vault://x', NOW() + interval '30 days', NOW(),"
            " 'v1', %s)", (TENANT, ME, ME))
    seeded.commit()
    item = _items(_catalog(seeded))["sk_pat.fptshop"]
    assert item["usable"] is True
    other = Caller(username=STRANGER, tenant_id=TENANT)
    assert _codes(_items(_catalog(seeded, caller=other))["sk_pat.fptshop"]) == [
        "credential_missing"]  # someone else's PAT never counts


def test_a_home_tenant_pat_under_a_grant_clears_the_credential_blocker(seeded, monkeypatch):
    # the run uses the HOME-tenant PAT when the run tenant has none (person_identity → _home)
    from services.runtime.tools import mcp_person_pat_home

    seen = {}

    def ready(conn, **kw):
        seen.update(kw)
        return True

    monkeypatch.setattr(mcp_person_pat_home, "home_ready", ready)
    assert _items(_catalog(seeded))["sk_pat.fptshop"]["usable"] is True
    assert seen == {"tenant_id": TENANT, "person": ME, "server_key": "sys-pat",
                    "system": "sys-pat", "consent": None}


def test_a_malformed_allow_tools_denies_like_the_run_policy(seeded):
    # a JSON string, not an array: mcp_policy refuses (malformed_policy); never a substring
    with seeded.cursor() as cur:
        _server(cur, "sys-bad", allow_tools="read_x_and_more")
        _skill(cur, "sk_bad.fptshop", "fetch", [("sys-bad", "read_x")])
    seeded.commit()
    assert _codes(_items(_catalog(seeded))["sk_bad.fptshop"]) == ["tool_not_allowed"]


def test_a_destructive_write_reports_the_level_the_run_gate_applies(seeded):
    # declared L0, but a write without destructiveHint=false runs at L3 (mcp_policy)
    with seeded.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET delegation_level='L0' "
                    "WHERE server_key='sys-narrow' AND tool_name='write_x'")
    seeded.commit()
    tool = _items(_catalog(seeded))["sk_narrow.fptshop"]["tools"][0]
    assert (tool["effects"], tool["delegation_level"]) == ("write", "L3")


def test_an_endpoint_not_ready_in_this_environment_blocks(seeded, monkeypatch):
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    with seeded.cursor() as cur:
        cur.execute("INSERT INTO mcp_endpoints (server_key, environment, status, updated_by) "
                    "VALUES ('sys-ok', 'ci', 'planned', 'test')")
    seeded.commit()
    item = _items(_catalog(seeded))["sk_ok.fptshop"]
    assert [(b["code"], b["owner"]) for b in item["blockers"]] == [
        ("endpoint_not_ready", "mcp_team")]


def test_an_unregistered_skill_type_is_listed_with_a_blocker_not_dropped(seeded):
    with seeded.cursor() as cur:  # a DB type row the code registry does not register
        cur.execute("INSERT INTO skill_types (type_id) VALUES ('legacy_kind') "
                    "ON CONFLICT DO NOTHING")
        _skill(cur, "sk_legacy.fptshop", "legacy_kind", [])
    seeded.commit()
    doc = _catalog(seeded)
    item = _items(doc)["sk_legacy.fptshop"]
    assert item["category"] is None and _codes(item) == ["skill_type_unknown"]
    assert doc["categories"][-1]["category"] is None


# ── R-5 ──────────────────────────────────────────────────────────────────────

def test_systems_list_what_skills_call_and_what_the_tenant_could_connect(seeded, monkeypatch):
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")
    with seeded.cursor() as cur:
        cur.execute("INSERT INTO mcp_endpoints (server_key, environment, base_url, status, "
                    "updated_by) VALUES ('sys-new', 'ci', 'https://n.example.test', 'ready',"
                    " 'test')")
    seeded.commit()
    systems = {s["server_key"]: s for s in _catalog(seeded)["systems"]}
    assert systems["sys-new"] == {
        "server_key": "sys-new", "display_name": "sys-new", "source": "internal_mcp",
        "tenant_status": "not_in_tenant", "reachable": False, "endpoint_status": "ready",
        "your_credential": "not_needed", "skills": 0}
    assert systems["sys-ghost"]["tenant_status"] == "not_in_tenant"
    assert systems["sys-ghost"]["skills"] == 1
    assert systems["sys-off"]["tenant_status"] == "disabled"
    assert systems["sys-ok"]["tenant_status"] == "connected"
    assert systems["sys-ok"]["skills"] == 3  # sk_ok, sk_mixed, sk_missing_tool
    assert systems["sys-pat"]["your_credential"] == "missing"
    assert "sys-narrow" in systems and systems["sys-aegis"]["source"] == "aegis"


# ── filters ──────────────────────────────────────────────────────────────────

def test_filters_narrow_skills_but_not_systems(seeded):
    full = _catalog(seeded)
    only = _catalog(seeded, category="decide")
    assert set(_items(only)) == {"sk_narrow.fptshop"}
    assert only["systems"] == full["systems"]
    assert set(_items(_catalog(seeded, source="aegis"))) == {"sk_aegis.fptshop"}
    assert "sk_ghost.fptshop" not in _items(_catalog(seeded, usable=True))
    assert set(_items(_catalog(seeded, q="SYS-HR"))) == {"sk_hr.fptshop"}
    with pytest.raises(ValueError):
        _catalog(seeded, category="nope")
    with pytest.raises(ValueError):
        _catalog(seeded, source="nope")


# ── HTTP ─────────────────────────────────────────────────────────────────────

def test_route_path_gate_and_no_api_prefix():
    from services.api.permissions import PERMISSIONS

    paths = {r.path: r.methods for r in routes_skill_catalog.router.routes}
    assert paths == {"/skill-catalog": {"GET"}}
    assert routes_skill_catalog.READ_PERMISSION in PERMISSIONS
    route = routes_skill_catalog.router.routes[0]
    assert "permission" in " ".join(str(d.call) for d in route.dependant.dependencies).lower()


def test_the_real_app_requires_a_token():
    from services.api.app import app

    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/skill-catalog").status_code == 401


@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setattr(routes_skill_catalog, "_connection",
                        lambda: lambda: contextlib.nullcontext(seeded))
    app = FastAPI()
    app.include_router(routes_skill_catalog.router)
    caller = Caller(username=ME, tenant_id=TENANT)
    for route in routes_skill_catalog.router.routes:
        for dep in route.dependant.dependencies:
            app.dependency_overrides[dep.call] = lambda: caller
    with TestClient(app) as c:
        yield c


def test_the_response_matches_the_contract(client):
    from contracts.generated.python.openapi_models import SkillCatalog

    resp = client.get("/skill-catalog")
    assert resp.status_code == 200
    SkillCatalog.model_validate(resp.json())
    assert client.get("/skill-catalog", params={"category": "nope"}).status_code == 422
    assert client.get("/skill-catalog", params={"locale": "fr"}).status_code == 422
