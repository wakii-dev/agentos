"""stage-0c-wire item 2 — a ticket trigger is its OWN skill usage for owner credentials.

B's rule: the credential is registered on the exact usage. ``usage_id =
"trigger:<trigger_id>"`` on the trigger's server, in ``skill_credential_bindings``; the
ONE readiness rule (``missing_credentials`` → ``assert_bindings_ready`` /
``assert_run_ready``) includes it, so an unbound trigger keeps the workflow ``tested``
at publish and the poll refuses BEFORE any call. Real PostgreSQL, in-memory vault.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    JIRA, OWNER, TENANT, rows, store, temporal, wire_pack,
)

WF = "wf_dwf_wire"
USAGE = "trigger:ticket0"
#: Synthetic, test-only "PAT" value (not a secret).
PAT = "pat-wire-EEEE5555FFFF6666"


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _install(store):  # noqa: F811
    return seed_worker_pack(store, wire_pack(strategy="skill_owner_secret"))


def _bind(store, vault, usage: str = USAGE):  # noqa: F811
    from services.runtime.tools import mcp_credentials as mc

    with store._conn() as conn:
        cred = mc.register_credential(
            conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=JIRA, secret=PAT,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            consent_text_version="consent-v1", actor=OWNER)
        return mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WF,
                                  usage_id=usage, server_key=JIRA,
                                  credential_id=cred["id"], actor=OWNER)


def test_the_trigger_is_a_usage_of_the_one_reading():
    from services.runtime.tools.mcp_credentials_resolve import definition_usages

    definition = {"steps": [], "triggers": [
        {"kind": "ticket", "server": JIRA, "tool": "jira_search", "query": "q"},
        {"kind": "schedule", "cron": "0 8 * * *"}]}
    assert definition_usages(definition) == [{
        "usage_id": USAGE, "server_key": JIRA, "skill_id": None, "trigger_id": "ticket0",
        "label": "quét ticket jira_search"}]


def test_unbound_trigger_publishes_but_that_trigger_is_not_armed(store, temporal):  # noqa: F811
    """Scope: a trigger usage gates only ITS arming/firing — never publish."""
    summary = _install(store)
    assert summary["published"] == [WF]
    assert f"tpoll:{TENANT}:{WF}#ticket0" not in temporal.schedules  # blocked
    assert len(temporal.schedules) == 1  # the schedule trigger needs no credential


def test_binding_the_trigger_usage_arms_it(store, temporal, vault):  # noqa: F811
    from services.runtime.triggers.arming import resync_triggers

    _install(store)
    bound = _bind(store, vault)
    assert bound["usage_id"] == USAGE and bound["skill_id"] is None
    assert rows(store, "SELECT usage_id, status FROM skill_credential_bindings "
                       "WHERE workflow_id = %s", (WF,)) == [{"usage_id": USAGE,
                                                             "status": "active"}]
    resync_triggers(store, [WF])  # what the binding route calls after a bind
    assert f"tpoll:{TENANT}:{WF}#ticket0" in temporal.schedules


def test_a_step_binding_is_never_borrowed_by_the_trigger(store, vault):  # noqa: F811
    from services.runtime.tools.mcp_credential_gate import missing_for

    _install(store)
    with store._conn() as conn:
        definition = rows(store, "SELECT definition_json FROM workflows WHERE id = %s",
                          (WF,))[0]["definition_json"]
        missing = missing_for(conn, tenant_id=TENANT, workflow_id=WF, definition=definition,
                              scope="all")
    assert [m["usage_id"] for m in missing] == [USAGE]


def test_unbound_trigger_poll_refuses_with_no_call(store, temporal, vault,  # noqa: F811
                                                   monkeypatch, tmp_path):
    from services.runtime.tools import mcp_client_hub, mcp_credentials
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.triggers.ticket_poll import poll_once

    _install(store)
    _bind(store, vault)
    _install(store)  # published + armed
    with store._conn() as conn:  # the owner revokes the TRIGGER binding
        mcp_credentials.unbind_credential(conn, tenant_id=TENANT, workflow_id=WF,
                                          usage_id=USAGE, server_key=JIRA, actor=OWNER)
    calls: list = []

    async def must_not_call(*a, **kw):
        calls.append(kw)
        raise AssertionError("the poll called the server with an unbound trigger")

    monkeypatch.setattr(mcp_client_hub, "call_tool", must_not_call)
    with pytest.raises(SpawnRefused) as exc:
        asyncio.run(poll_once(store, tenant_id=TENANT, key=f"{WF}#ticket0",
                              workspace=str(tmp_path)))
    assert exc.value.code == "CredentialNotReady" and calls == []
    assert "Bộ kích hoạt 'quét ticket jira_search'" in str(exc.value)


def test_a_revoked_trigger_credential_stops_the_poll_but_not_a_chat_run(  # noqa: F811
        store, temporal, vault, monkeypatch, tmp_path):
    """Orchestrator decision (scope): revoke the trigger's credential ⇒ the chat door's
    readiness check passes, the poll refuses with no call, the status view reports it."""
    from services.runtime.intent import dispatch
    from services.runtime.tools import mcp_client_hub, mcp_credentials
    from services.runtime.tools.mcp_credentials_resolve import missing_credentials
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.triggers.ticket_poll import poll_once

    _install(store)
    cred = _bind(store, vault)
    _install(store)
    with store._conn() as conn:
        mcp_credentials.revoke_credential(conn, vault, tenant_id=TENANT,
                                          credential_id=cred["credential_id"], actor=OWNER)
    row = rows(store, "SELECT worker_id, definition_json FROM workflows WHERE id = %s",
               (WF,))[0]
    dispatch._assert_credentials_ready(store, row, tenant_id=TENANT, workflow_id=WF)  # chat
    with store._conn() as conn:
        status = missing_credentials(conn, tenant_id=TENANT, workflow_id=WF,
                                     definition=row["definition_json"])
    assert [(m["usage_id"], m["reason"]) for m in status] == [(USAGE, "binding_revoked")]

    async def must_not_call(*a, **kw):
        raise AssertionError("polled with a revoked trigger credential")

    monkeypatch.setattr(mcp_client_hub, "call_tool", must_not_call)
    with pytest.raises(SpawnRefused) as exc:
        asyncio.run(poll_once(store, tenant_id=TENANT, key=f"{WF}#ticket0",
                              workspace=str(tmp_path)))
    assert exc.value.code == "CredentialNotReady"
