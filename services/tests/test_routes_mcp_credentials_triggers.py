"""Binding routes re-arm triggers (C-wire integration, mcp-enabler R-7): binding the
``trigger:*`` usage of a PUBLISHED workflow arms its ticket poll at once (no wait for a
publish or a worker boot); unbinding disarms it. Single bind, bulk bind and unbind all go
through ``_mcp_credentials_view.resync_after_binding`` → ``arming.resync_triggers``.
Real PostgreSQL, the Temporal double of the wire suite, the in-memory vault."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod
from services.api import routes_sessions
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    JIRA, TENANT, store, temporal, wire_pack,
)

WF, WORKER = "wf_dwf_wire", "wk_dwf_wire"
USAGE = "trigger:ticket0"
POLL = f"tpoll:{TENANT}:{WF}#ticket0"
ADMIN = "admin.platform"
OWNER = "finance.lead"  # a dev user of tenant fptshop owns the wire worker here
#: Synthetic, test-only "PAT" value (not a secret).
PAT = "pat-route-GGGG7777HHHH8888"


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client(store, temporal, monkeypatch):  # noqa: F811
    from services.runtime.tools import mcp_credentials as mc
    from services.tests.conftest import TestSessionVault

    vault = TestSessionVault()
    monkeypatch.setattr(app_mod, "_store", store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    pack = wire_pack(strategy="skill_owner_secret")
    pack["worker"]["owner_sub"] = OWNER
    assert seed_worker_pack(store, pack)["published"] == [WF]
    assert POLL not in temporal.schedules  # unbound trigger ⇒ not armed
    with store._conn() as conn:
        cred = mc.register_credential(
            conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=JIRA, secret=PAT,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            consent_text_version="consent-v1", actor=OWNER)
    return TestClient(app_mod.app, raise_server_exceptions=False), cred["id"]


def test_binding_the_trigger_usage_arms_it_and_unbinding_disarms_it(client, temporal):  # noqa: F811
    http, cred = client
    bound = http.put(f"/mcp/credentials/workflows/{WF}/usages/{USAGE}", headers=_hdr(OWNER),
                     json={"server_key": JIRA, "credential_id": cred})
    assert bound.status_code == 200, bound.text
    assert POLL in temporal.schedules
    assert PAT not in bound.text

    unbound = http.delete(f"/mcp/credentials/workflows/{WF}/usages/{USAGE}?server_key={JIRA}",
                          headers=_hdr(ADMIN))
    assert unbound.status_code == 200, unbound.text
    assert POLL not in temporal.schedules
    assert ("delete", POLL) in temporal.calls


def test_bulk_bind_arms_the_trigger_too(client, temporal):  # noqa: F811
    http, cred = client
    resp = http.put(f"/mcp/credentials/workers/{WORKER}/servers/{JIRA}", headers=_hdr(ADMIN),
                    json={"credential_id": cred})
    assert resp.status_code == 200, resp.text
    assert resp.json()["bound"] >= 1
    assert POLL in temporal.schedules


@pytest.mark.parametrize("door", ["owner", "admin"])
def test_revoking_the_credential_disarms_the_trigger(client, temporal, door):  # noqa: F811
    http, cred = client
    http.put(f"/mcp/credentials/workflows/{WF}/usages/{USAGE}", headers=_hdr(OWNER),
             json={"server_key": JIRA, "credential_id": cred})
    assert POLL in temporal.schedules
    if door == "owner":
        resp = http.delete(f"/mcp/credentials/{cred}", headers=_hdr(OWNER))
    else:
        resp = http.post(f"/admin/mcp/credentials/{cred}/revoke", headers=_hdr(ADMIN),
                         json={"tenant_id": TENANT, "reason": "nhân sự nghỉ việc"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["bindings_revoked"] == 1
    assert POLL not in temporal.schedules
