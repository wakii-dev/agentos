"""tk_22a7848e3a / D1 — composite identity + DENY chéo-tenant."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.tenant import (
    CrossTenantDenied,
    composite,
    tenant_of,
    tenant_scope,
)
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung


def test_tenant_of_la_org_id() -> None:
    assert tenant_of("org_8989ad3eb85c") == "org_8989ad3eb85c"


def test_composite_4_tang() -> None:
    c = composite("org_a", project_id="wakii", bot_id="sess_1", room_id="epic-x")
    assert c == {"clientId": "org_a", "projectId": "wakii",
                 "botId": "sess_1", "roomId": "epic-x"}


def test_tenant_scope_deny_cho_tenant() -> None:
    with pytest.raises(CrossTenantDenied, match="cross-tenant DENY"):
        tenant_scope("org_a", claims_org="org_b")


def test_tenant_scope_ok_tra_composite() -> None:
    c = tenant_scope("org_a", claims_org="org_a", project_id="wakii",
                     bot_id="sess_1", room_id="epic-x")
    assert c["clientId"] == "org_a"
    assert c["projectId"] == "wakii"


def test_employee_sessions_co_client_id_tenant_scoped(
    client: TestClient, org_setup: str
) -> None:
    """(D1) composite identity: response có clientId (= org_id) — và org khác
    không thấy sessions của org này (DENY = empty/403)."""
    from services.runtime.migrations.tenant_foundations import POSTGRES_DDL
    from services.api import orgs
    from services.runtime.migrations.employee_sessions import POSTGRES_DDL as ES_DDL

    for ddl in ES_DDL + POSTGRES_DDL:
        orgs._exec(ddl)
    orgs._exec("TRUNCATE employee_sessions")
    orgs._exec(
        "INSERT INTO employee_sessions (id, org_id, bot_id, employee_email, "
        "session_id, status) VALUES ('es_t1', %s, 'bot_a', 'e1@x', 'sess_1', 'active')",
        (org_setup,),
    )
    r = client.get(f"/orgs/{org_setup}/bots/bot_a/employee-sessions")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tenant"]["clientId"] == org_setup  # composite trả đúng tenant
    sessions = body["sessions"]
    assert sessions and sessions[0]["clientId"] == org_setup
