"""Per-item actor PAT (``item_actor_pat``) — spec ams-w1-03-monitor-pat-auto.

One auto run comments on many tickets, each as ITS OWN Monitor: the acting person is a
per-item value (``_item_actor_sub``, stamped by ``step_for_each.child_step`` from the
``for_each.actor_from`` field), not the run's initiator/approver. Real PostgreSQL clone +
real DDL + the in-memory vault double; the only stub is the wire.

Red when reverted:
  * hub branch picks item_actor_pat        → test_item_actor_pat_presents_that_persons_pat
  * actor is the ITEM's value, not the run → test_each_item_uses_its_own_actor
  * no actor named ⇒ fail-closed           → test_item_actor_without_subject_is_refused
  * consent gate (auto-comment only)       → test_pat_without_auto_consent_is_not_used
  * no fallback to another person          → test_actor_without_pat_never_borrows_another
  * for_each stamps _item_actor_sub        → test_child_step_stamps_item_actor_sub
  * reserved input, authored value refused → test_item_actor_sub_is_a_reserved_call_input
"""
from __future__ import annotations

import json

import pytest

from services.runtime.step_for_each import actor_sub_of, child_step
from services.runtime.tools import mcp_client_hub, mcp_policy, mcp_wire, http_gateway
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_gate import ITEM_ACTOR_SUB_INPUT, RESERVED_CALL_INPUTS
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_person_pat import (
    AUTO_COMMENT_CONSENT_VERSION,
    ITEM_ACTOR_PAT,
    PersonPatMissing,
)

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    HEADER,
    OWNER,
    REQUESTER,
    RUN,
    SERVER,
    TENANT,
    WORKER,
    future,
    mcp_step,
    seed,
    vault,
)

MON_A = "giamsatmau"      # Jira username = platform sub (dạng chữ)
MON_B = "110199"          # username dạng SỐ cũng hợp lệ (field .name, không suy diễn)
COMMENT = "comment-write"
PAT_A = "pat-monitor-a-AAAA1111AAAA2222"
PAT_B = "pat-monitor-b-BBBB3333BBBB4444"


def _comment_step(step_id: str) -> dict:
    step = mcp_step(step_id, "search", "tracker-search")
    step["inputs"]["server"] = COMMENT
    return step


DEFINITION = {"steps": [_comment_step("s_cmt")]}


@pytest.fixture
def db(pg_conn):
    seed(pg_conn, strategy="skill_owner_secret", definition=DEFINITION)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers, transport, "
            " credential_system) VALUES (%s, %s, %s, 'Tracker (write)', "
            " 'http://tracker.svc.cluster.local:8000', %s, 'L0', 30, %s::jsonb, 'aegis', %s)",
            (f"mcps_{COMMENT}", TENANT, COMMENT, ITEM_ACTOR_PAT,
             json.dumps({HEADER: "secret"}), "tracker"))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, input_schema,"
            " output_schema, effects, delegation_level, idempotency) SELECT %s, tenant_id, %s,"
            " tool_name, input_schema, output_schema, effects, delegation_level, idempotency "
            " FROM mcp_server_tools WHERE tenant_id = %s AND server_key = %s",
            (f"mcpt_{COMMENT}", COMMENT, TENANT, SERVER))
        # the read server shares the system, so a PAT registered on it serves COMMENT (R-12)
        cur.execute("UPDATE mcp_servers SET credential_system = 'tracker' "
                    "WHERE tenant_id = %s AND server_key = %s", (TENANT, SERVER))
    pg_conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def wire(monkeypatch):
    """The network stub: the JSON-RPC post AND the platform service-JWT mint. The COMMENT
    server rides ``transport='aegis'`` so ``item_actor_identity`` presents the tenant's
    service JWT (113b9dcf); minting it needs a Keycloak client secret no test env has —
    stubbed as the sibling suites do (test_mcp_person_pat, test_mcp_credentials_call)."""
    from services.runtime.tools import mcp_gateway_identity

    sent: list[dict] = []
    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt-" + tenant)

    async def _post_once(endpoint, body, headers, *, timeout_s):
        sent.append(dict(headers))
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return sent


def _register_auto_pat(conn, vault, person: str, secret: str) -> str:
    """Register ``person``'s PAT WITH the auto-comment consent (R-3)."""
    return mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=person, server_key=SERVER, secret=secret,
        expires_at=future(), consent_text_version=AUTO_COMMENT_CONSENT_VERSION,
        actor=person)["id"]


async def _call(conn, vault, *, item_actor_sub, **kw):
    args = dict(tenant_id=TENANT, server_key=COMMENT, tool_name="search",
                arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id="s_cmt",
                principal_sub=REQUESTER, worker_id=WORKER, item_actor_sub=item_actor_sub)
    args.update(kw)
    return await mcp_client_hub.call_tool(conn, **args)


@pytest.mark.asyncio
async def test_item_actor_pat_presents_that_persons_pat(db, vault, wire):
    cred = _register_auto_pat(db, vault, MON_A, PAT_A)
    outcome = await _call(db, vault, item_actor_sub=MON_A)
    assert wire[0][HEADER] == PAT_A
    assert wire[0]["Authorization"] == "Bearer svc-jwt-" + TENANT  # service JWT, no human bearer
    assert (outcome.identity.kind, outcome.identity.sub,
            outcome.identity.credential_id) == ("user", MON_A, cred)
    assert PAT_A not in repr(outcome)


@pytest.mark.asyncio
async def test_each_item_uses_its_own_actor(db, vault, wire):
    _register_auto_pat(db, vault, MON_A, PAT_A)
    _register_auto_pat(db, vault, MON_B, PAT_B)     # username dạng số
    await _call(db, vault, item_actor_sub=MON_A, run_id="run_a")
    await _call(db, vault, item_actor_sub=MON_B, run_id="run_b")
    assert [h[HEADER] for h in wire] == [PAT_A, PAT_B]  # mỗi lượt đúng PAT của actor item


@pytest.mark.asyncio
async def test_item_actor_without_subject_is_refused(db, vault, wire):
    _register_auto_pat(db, vault, MON_A, PAT_A)
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault, item_actor_sub=None)
    assert getattr(caught.value, "final", False) is True
    assert wire == []                                # no actor ⇒ no network


@pytest.mark.asyncio
async def test_pat_without_auto_consent_is_not_used(db, vault, wire):
    # A PAT the person registered under the OWNER consent (not auto-comment) is invisible
    # here — TD-2089: that consent forbids unattended use.
    mc.register_credential(db, vault, tenant_id=TENANT, owner_sub=MON_A, server_key=SERVER,
                           secret=PAT_A, expires_at=future(),
                           consent_text_version="mcp-owner-consent-v1", actor=MON_A)
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault, item_actor_sub=MON_A)
    assert caught.value.person == MON_A
    assert wire == []


@pytest.mark.asyncio
async def test_actor_without_pat_never_borrows_another(db, vault, wire):
    _register_auto_pat(db, vault, MON_B, PAT_B)     # someone else's, same system
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault, item_actor_sub=MON_A)
    assert caught.value.person == MON_A
    assert wire == []


# ── R-10: the actor reference is the Monitor's EMAIL (Jira username may differ) ──────

@pytest.fixture
def directory(monkeypatch):
    """Keycloak double: ``anhhh30`` holds MON_EMAIL (its Jira username is ``75986``)."""
    from services.runtime import directory_subject as ds

    users = {"anhhh30@fpt.com": "anhhh30"}
    monkeypatch.setattr(ds, "find_enabled_user_by_email",
                        lambda e: {"username": users[e.lower()]} if e.lower() in users else None)
    return users


MON_EMAIL = "AnhHH30@fpt.com"


@pytest.mark.asyncio
async def test_email_actor_uses_the_pat_of_the_agentos_user_with_that_email(
        db, vault, wire, directory):
    cred = _register_auto_pat(db, vault, "anhhh30", PAT_A)
    outcome = await _call(db, vault, item_actor_sub=MON_EMAIL)
    assert wire[0][HEADER] == PAT_A
    assert (outcome.identity.sub, outcome.identity.credential_id) == ("anhhh30", cred)


@pytest.mark.asyncio
async def test_email_matching_no_single_user_is_refused_without_borrowing(
        db, vault, wire, directory):
    _register_auto_pat(db, vault, "anhhh30", PAT_A)      # someone else's PAT exists
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault, item_actor_sub="nobody@fpt.com")
    assert getattr(caught.value, "final", False) is True
    assert "nobody@fpt.com" in str(caught.value)
    assert wire == []


@pytest.mark.asyncio
async def test_directory_outage_is_retryable_not_a_wrong_person(db, vault, wire, monkeypatch):
    from services.runtime import directory_subject as ds
    from services.runtime import keycloak_client as kc

    def _down(_email):
        raise kc.DirectoryUnavailableError("keycloak directory not reachable")
    monkeypatch.setattr(ds, "find_enabled_user_by_email", _down)
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault, item_actor_sub=MON_EMAIL)
    assert caught.value.retryable is True and getattr(caught.value, "final", False) is False
    assert wire == []


# ── for_each stamping (T-2) ─────────────────────────────────────────────────────────

def _for_each_step(actor_from: str | None):
    step = {"id": "s_cmt", "for_each": {"over": "${s.rows}", "as": "item"},
            "inputs": {"step_id": "s_cmt", "server": COMMENT, "tool": "x"}}
    if actor_from is not None:
        step["for_each"]["actor_from"] = actor_from
    return step


def test_child_step_stamps_item_actor_sub():
    step = _for_each_step("${item.monitor_name}")
    child = child_step(step, 0, {"key": "AMS-1", "monitor_name": MON_A})
    assert child["inputs"][ITEM_ACTOR_SUB_INPUT] == MON_A
    assert child["inputs"]["usage_id"] == "s_cmt" and child["inputs"]["step_id"] == "s_cmt[0]"


def test_child_step_without_actor_from_stamps_nothing():
    child = child_step(_for_each_step(None), 0, {"monitor_name": MON_A})
    assert ITEM_ACTOR_SUB_INPUT not in child["inputs"]


def test_actor_sub_of_empty_field_is_none():
    step = _for_each_step("${item.monitor_name}")
    assert actor_sub_of(step, {"key": "AMS-9"}) is None          # missing ⇒ None
    assert actor_sub_of(step, {"monitor_name": "  "}) is None    # blank ⇒ None


def test_item_actor_sub_is_a_reserved_call_input():
    # The platform-only stamp: a pack/user input of this name must be refused like usage_id.
    assert ITEM_ACTOR_SUB_INPUT in RESERVED_CALL_INPUTS
