"""Tenant-scoped access through the production pack-table routes and installer."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import services.api.app as app_module
from services.api.app import app
from services.api.auth import Principal, current_principal
from services.runtime.workforce_seed.pack_tables import install_tables, table_problems

URL = "/admin/pack-tables"
TABLE = "ams_title_policy_ict"
LC_TABLE = "ams_title_policy_lc"
DELEGATED_TABLES = (TABLE, LC_TABLE)
PRIVATE_TABLE = "admin_only_table"
CAPABILITY = "pack_tables.edit"
LEAD = Principal("fixture.lead", "", "", ["ams.lead"], [], tenant_id="long_chau")
ADMIN = replace(LEAD, username="fixture.admin", roles=["platform.admin"])
OPERATOR = replace(LEAD, username="fixture.operator", roles=["ams.operator"])
ROWS = [{"code": "00656", "no_approval_needed": False}]
EDITED = [{"code": "00656", "no_approval_needed": True}]
PACK = {
    "pack_id": "fixture-table-access",
    "tables": [
        {
            "name": name,
            "version": "1.0.0",
            "columns": [
                {"name": "code", "type": "string"},
                {"name": "no_approval_needed", "type": "boolean"},
            ],
            "rows": ROWS,
            **access,
        }
        for name, access in [
            (TABLE, {"edit_roles": ["ams.lead"]}),
            (LC_TABLE, {"edit_roles": ["ams.lead"]}),
            (PRIVATE_TABLE, {}),
        ]
    ],
}


@pytest.fixture
def as_principal(pg_store, monkeypatch):
    monkeypatch.setattr(app_module, "_store", pg_store)
    with pg_store._conn() as conn:
        for tenant in ("long_chau", "fptshop"):
            install_tables(pg_store, conn, PACK, tenant)

    client = TestClient(app)

    def use(principal):
        monkeypatch.setitem(app.dependency_overrides, current_principal, lambda: principal)
        return client

    return use


def save(client, name=TABLE, tenant="long_chau", base="1.0.0", rows=EDITED):
    return client.post(f"{URL}/{name}/versions", json={
        "tenant_id": tenant, "base_version": base, "rows": rows,
    })


def test_lead_lists_reads_and_edits_only_granted_tables(as_principal):
    client = as_principal(LEAD)
    response = client.get(URL)
    assert response.status_code == 200, response.text
    assert response.json()["tenant_id"] == "long_chau"
    assert {t["name"] for t in response.json()["tables"]} == set(DELEGATED_TABLES)
    assert CAPABILITY in client.get("/auth/me").json()["capabilities"]

    params = {"tenant_id": "long_chau"}
    for name in DELEGATED_TABLES:
        assert client.get(f"{URL}/{name}", params=params).json()["rows"] == ROWS
        response = save(client, name)
        assert response.status_code == 200, response.text
        assert response.json()["rows"] == EDITED
        assert [v["version"] for v in response.json()["versions"]] == ["1.0.1", "1.0.0"]
    assert save(client, TABLE, base="1.0.1", rows=ROWS).status_code == 200
    assert client.get(f"{URL}/{LC_TABLE}", params=params).json()["rows"] == EDITED
    for name in (PRIVATE_TABLE, "unknown_table"):
        assert client.get(f"{URL}/{name}", params=params).status_code == 403
        assert save(client, name).status_code == 403


@pytest.mark.parametrize(("principal", "tenant"), [
    (LEAD, "fptshop"),
    (OPERATOR, "long_chau"),
    (replace(LEAD, tenant_id=None), "long_chau"),
])
def test_denied_principals_cannot_list_read_or_write(as_principal, principal, tenant):
    client = as_principal(principal)
    params = {"tenant_id": tenant}
    assert client.get(URL, params=params).status_code == 403
    for name in DELEGATED_TABLES:
        assert client.get(f"{URL}/{name}", params=params).status_code == 403
        assert save(client, name, tenant=tenant).status_code == 403
    if principal != LEAD:
        assert CAPABILITY not in client.get("/auth/me").json()["capabilities"]


def test_admin_keeps_cross_tenant_access_to_all_tables(as_principal):
    client = as_principal(ADMIN)
    assert client.get(URL).status_code == 422
    params = {"tenant_id": "fptshop"}
    response = client.get(URL, params=params)
    assert response.status_code == 200, response.text
    assert {t["name"] for t in response.json()["tables"]} == {*DELEGATED_TABLES, PRIVATE_TABLE}
    assert CAPABILITY in client.get("/auth/me").json()["capabilities"]
    for name in (*DELEGATED_TABLES, PRIVATE_TABLE):
        assert client.get(f"{URL}/{name}", params=params).status_code == 200
        assert save(client, name, "fptshop").status_code == 200


def test_new_version_can_revoke_a_previously_granted_role(as_principal, pg_store):
    client = as_principal(LEAD)
    assert save(client).status_code == 200
    with pg_store._conn() as conn:
        install_tables(pg_store, conn, {
            **PACK, "tables": [{**PACK["tables"][0], "version": "1.1.0", "edit_roles": []}],
        }, "long_chau")
    assert [t["name"] for t in client.get(URL).json()["tables"]] == [LC_TABLE]
    assert client.get(f"{URL}/{TABLE}", params={"tenant_id": "long_chau"}).status_code == 403
    assert save(client, base="1.1.0").status_code == 403
    assert CAPABILITY in client.get("/auth/me").json()["capabilities"]


@pytest.mark.parametrize("roles", ["ams.lead", [False], [" "], ["AMS lead"], ["ams.lead"] * 9, None])
def test_invalid_edit_roles_are_rejected(roles):
    table = {**PACK["tables"][0], "edit_roles": roles}
    assert table_problems({"tables": [table]}) == [
        f"table {TABLE}: edit_roles must be an array of up to 8 role names",
    ]
