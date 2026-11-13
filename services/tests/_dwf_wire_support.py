"""Shared builders for the stage-0c-wire tests (test_dwf_wire_*.py).

A v2 worker pack derived from the shipped ``hr-leave-request`` pack (synthetic data)
plus a ``jira-confluence`` server and declared ``ticket`` + ``schedule`` triggers, and a
Temporal client double that keeps schedules by id (create / update / delete with the
SDK's real exception types), so "armed exactly once" is a count, not a guess.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests._dwf_lib_support import GATEWAY_URL
from services.tests._legacy_leave_pack import legacy_leave_pack

TENANT = "fptshop"
OWNER = "owner.sub-wire"
JIRA = "jira-confluence"
TICKET = {"kind": "ticket", "server": JIRA, "tool": "jira_search",
          "query": "project = AMS AND status = Open", "interval_s": 120}
SCHEDULE = {"kind": "schedule", "cron": "0 8 * * 1-5", "time_zone": "Asia/Ho_Chi_Minh"}
HEADER = "X-Jira-Token"


def wire_pack(*, strategy: str = "user", triggers: list | None = None,
              status: str = "published", version: str = "3.0.0") -> dict:
    """``hr-leave-request`` as a v2 pack whose workflow declares the triggers."""
    pack = copy.deepcopy(legacy_leave_pack())
    pack["schema"] = 2
    pack["pack_id"] = "dwf-wire-demo"
    pack["pack_version"] = version
    # A ``transport='aegis'`` server is operator registry config with no v2 pack shape
    # (same rule as ``_dwf_lib_support``); these steps never call it.
    pack["mcp_servers"] = [s for s in pack["mcp_servers"] if not s.get("transport")]
    for server in pack["mcp_servers"]:
        if server.get("transport") != "aegis":  # a v2 aegis server keeps its own URL (D-4)
            server.pop("base_url")
        server.pop("tools")
    jira = {"server_key": JIRA, "token_strategy": strategy, "allow_tools": ["jira_search"]}
    if strategy == "skill_owner_secret":
        jira["credential_headers"] = [HEADER]  # pack shape: header names (schema)
    pack["mcp_servers"].append(jira)
    pack["worker"]["worker_id"] = "wk_dwf_wire"
    pack["worker"]["owner_sub"] = OWNER
    workflow = pack.pop("workflow")
    workflow.update({"id": "wf_dwf_wire", "version": version, "status": status,
                     "triggers": [{"kind": "chat"}] + (
                         [TICKET, SCHEDULE] if triggers is None else triggers)})
    workflow["definition"]["inputs"] = list(workflow["definition"].get("inputs") or []) + [
        {"name": "ticket", "type": "object"}]
    pack["workflows"] = [workflow]
    pack["intent_labels"] = []
    return pack


class FakeHandle:
    def __init__(self, client: "FakeTemporal", sid: str) -> None:
        self.client, self.id = client, sid

    async def update(self, updater):
        self.client.calls.append(("update", self.id))
        self.client.schedules[self.id] = updater(None).schedule

    async def delete(self):
        from temporalio.service import RPCError, RPCStatusCode

        self.client.calls.append(("delete", self.id))
        if self.id not in self.client.schedules:
            raise RPCError("schedule not found", RPCStatusCode.NOT_FOUND, b"")
        del self.client.schedules[self.id]


class FakeTemporal:
    """``create_schedule`` / ``get_schedule_handle`` with the SDK's error types."""

    def __init__(self) -> None:
        self.schedules: dict[str, object] = {}
        self.calls: list[tuple[str, str]] = []

    async def create_schedule(self, sid: str, schedule) -> None:
        from temporalio.client import ScheduleAlreadyRunningError

        self.calls.append(("create", sid))
        if sid in self.schedules:
            raise ScheduleAlreadyRunningError()
        self.schedules[sid] = schedule

    def get_schedule_handle(self, sid: str) -> FakeHandle:
        return FakeHandle(self, sid)


@pytest.fixture
def temporal(monkeypatch) -> FakeTemporal:
    """The arming path's client seam (``arming.client_factory``) → the double."""
    from services.runtime.triggers import arming

    fake = FakeTemporal()

    async def factory():
        fake.calls.append(("connect", ""))
        return fake

    monkeypatch.setattr(arming, "client_factory", factory)
    return fake


@pytest.fixture
def store(pg_store, monkeypatch):
    from services.runtime.migrations.mcp_credentials import apply_postgres as apply_cred
    from services.runtime.migrations.trigger_cursor import apply_postgres as apply_cursor
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GATEWAY_URL)
    with pg_store._conn() as conn:
        apply_to(conn)
        apply_cred(conn)
        apply_cursor(conn)
    mcp_policy.invalidate_policy_cache()
    return pg_store


def rows(store, sql: str, params: tuple = ()) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(conn, sql, params)]
