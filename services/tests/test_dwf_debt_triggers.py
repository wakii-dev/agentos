"""Factory debt TD-1958 / TD-1960 / TD-1961 — trigger calls and lifecycle transitions.

Real PostgreSQL; the Temporal client is the id-keyed double of ``_dwf_wire_support``.

* TD-1958 — a ticket-poll MCP call is ledgered in ``tool_invocations`` like a step call
  (claimed before the call, closed after it), under a trigger-scoped key.
* TD-1960 — deprecating a workflow disarms its pack triggers (one reconcile).
* TD-1961 — a schedule a pack trigger owns (``trg_``) does not block an archive; a
  schedule a person made still does.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    OWNER, TENANT, rows, store, temporal, wire_pack,
)

WF = "wf_dwf_wire"
TPOLL = f"tpoll:{TENANT}:{WF}#ticket0"
ADMIN = "admin.sub-debt"


# ── TD-1958: the poll call is in the tool ledger ─────────────────────────────


_SEEN_CURSOR: list[dict] = []


def _poll_search(store, monkeypatch, *, fail: bool = False):  # noqa: F811
    """Run ``ticket_poll._search`` once with the hub and the policy doubled."""
    from services.runtime.tools import mcp_client_hub, mcp_policy
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.triggers import ticket_poll
    from services.runtime.triggers.targets import load_target

    fixture = json.loads(open("tools/mcp_mock/fixtures/jira-confluence.json").read())
    tool = next(t for t in fixture["tools"] if t["name"] == "jira_search")

    class Policy:
        is_write = False
        input_schema = tool["input_schema"]

    class Identity:
        kind, sub, credential_id, skill_id = "user", OWNER, None, None

    class Outcome:
        output = tool["fixtures"]["default"]
        identity = Identity()
        latency_ms = 12

    async def fake_call(conn, **kw):
        if fail:
            raise McpCallError("upstream down", reason="http")
        return Outcome()

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", lambda conn, **kw: Policy())
    monkeypatch.setattr(mcp_client_hub, "call_tool", fake_call)
    cursor = ticket_poll._cursor(store, TENANT, f"{WF}#ticket0")
    _SEEN_CURSOR.append(cursor)
    return asyncio.run(ticket_poll._search(store, cursor, load_target(store, WF)))


def _ledger(store):  # noqa: F811
    return rows(store, "SELECT idempotency_key, tenant_id, run_id, step_id, server_key, "
                       "tool_name, status, principal_sub, identity_sub, latency_ms, "
                       "error_reason, request_redacted FROM tool_invocations "
                       "WHERE step_id = %s ORDER BY started_at", (f"{WF}#ticket0",))


def test_a_ticket_poll_call_is_ledgered_under_a_trigger_scoped_key(store, temporal,  # noqa: F811
                                                                    monkeypatch):
    seed_worker_pack(store, wire_pack())
    out, _ = _poll_search(store, monkeypatch)
    assert out["issues"]
    assert _SEEN_CURSOR[-1]["_ordered"] is True  # jql ⇒ ORDER BY updated ASC (full-page rule)
    assert isinstance(_SEEN_CURSOR[-1]["_page_limit"], int)  # jira_search caps top_k
    _poll_search(store, monkeypatch)  # a second firing is a second read, never collapsed
    ledger = _ledger(store)
    assert len(ledger) == 2 and ledger[0]["idempotency_key"] != ledger[1]["idempotency_key"]
    row = ledger[0]
    assert row["idempotency_key"].startswith(f"trigger:{WF}#ticket0:")
    assert (row["tenant_id"], row["run_id"], row["server_key"], row["tool_name"]) == \
        (TENANT, None, "jira-confluence", "jira_search")
    assert (row["status"], row["principal_sub"], row["identity_sub"], row["latency_ms"]) == \
        ("succeeded", OWNER, OWNER, 12)
    assert "jql" in row["request_redacted"]


def test_a_failed_ticket_poll_call_is_ledgered_as_failed(store, temporal,  # noqa: F811
                                                         monkeypatch):
    from services.runtime.tools.mcp_client_hub import McpCallError

    seed_worker_pack(store, wire_pack())
    with pytest.raises(McpCallError):  # transient: the activity retry policy retries it
        _poll_search(store, monkeypatch, fail=True)
    assert [(r["status"], r["error_reason"]) for r in _ledger(store)] == [("failed", "http")]


# ── TD-1960: deprecate disarms ───────────────────────────────────────────────


def test_deprecating_a_workflow_disarms_its_pack_triggers(store, temporal):  # noqa: F811
    from services.api._workflows_lifecycle_state import deprecate_workflow

    seed_worker_pack(store, wire_pack())
    assert TPOLL in temporal.schedules
    out = deprecate_workflow(store, TENANT, WF, actor_sub=ADMIN, reason="thay bản mới",
                             is_admin=True)
    assert out["status"] == "deprecated"
    assert temporal.schedules == {}
    assert rows(store, "SELECT status FROM trigger_cursor WHERE workflow_id = %s",
                (WF,)) == [{"status": "disabled"}]
    assert rows(store, "SELECT enabled FROM workflow_schedules WHERE workflow_id = %s",
                (WF,)) == [{"enabled": False}]


def test_the_split_keeps_one_import_surface():
    """TD-1960 split: the grace/blocker helpers still import from the state module."""
    from services.api import _workflows_lifecycle_grace as grace
    from services.api import _workflows_lifecycle_state as state

    for name in ("GRACE_DAYS", "active_blockers", "deprecated_at", "grace_deadline"):
        assert getattr(state, name) is getattr(grace, name)


# ── TD-1961: archive is not blocked by a pack-owned schedule ─────────────────


def _archive(store, temporal, monkeypatch):  # noqa: F811
    from unittest.mock import AsyncMock

    from services.api import routes_workflows
    from services.api._workflows_lifecycle_state import archive_workflow_guarded

    monkeypatch.setattr(routes_workflows, "_get_store", lambda: store)
    monkeypatch.setattr(routes_workflows, "_get_temporal_client",
                        AsyncMock(return_value=temporal))
    return asyncio.run(archive_workflow_guarded(store, TENANT, WF, actor_sub=ADMIN,
                                                reason="dọn", is_admin=True))


def test_a_pack_owned_schedule_does_not_block_the_archive(store, temporal,  # noqa: F811
                                                          monkeypatch):
    from services.api._workflows_lifecycle_state import active_blockers

    seed_worker_pack(store, wire_pack())
    assert rows(store, "SELECT enabled FROM workflow_schedules WHERE workflow_id = %s",
                (WF,)) == [{"enabled": True}]
    assert active_blockers(store, WF)["schedules"] == []
    out = _archive(store, temporal, monkeypatch)
    assert (out["status"], out["forced"]) == ("archived", False)
    assert temporal.schedules == {}  # the archive disarmed both triggers itself
    assert rows(store, "SELECT status FROM trigger_cursor WHERE workflow_id = %s",
                (WF,)) == [{"status": "disabled"}]


def test_a_schedule_a_person_made_still_blocks_the_archive(store, temporal,  # noqa: F811
                                                           monkeypatch):
    from services.api._workflows_lifecycle_state import WorkflowConflict

    seed_worker_pack(store, wire_pack(triggers=[]))
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, "
                          "cron_expression, timezone, enabled, schedule_mode, created_by) "
                          "VALUES ('sched_debt_1', %s, %s, '0 8 * * *', '0 8 * * *', "
                          "'Asia/Ho_Chi_Minh', TRUE, 'auto', %s)", (TENANT, WF, OWNER))
    with pytest.raises(WorkflowConflict, match="1 lịch"):
        _archive(store, temporal, monkeypatch)
