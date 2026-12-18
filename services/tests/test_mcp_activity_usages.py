"""#3019 (FADS-53496): an activity that calls MCP from its own code (``mail_send``) is a
usage of the servers it calls, so the pack's token strategy for them reaches the workflow.

Before the fix ``definition_usages`` saw only ``mcp_call`` steps: ``wf_mail_send`` had no
usage of ``mail``, ``_seed_usage_strategies`` wrote no ``approver_sso`` row, and the send
ran with the server default another pack had set (``skill_owner_secret``).
"""
from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

from services.runtime.activities import mail_flows
from services.runtime.tools.mcp_activity_usages import ACTIVITY_MCP_SERVERS
from services.runtime.tools.mcp_credentials_resolve import definition_usages

_PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/mail-worker.json"


def _workflow(wf_id: str) -> dict:
    pack = json.loads(_PACK.read_text(encoding="utf-8"))
    return next(w["definition"] for w in pack["workflows"] if w["id"] == wf_id)


def test_mail_send_step_is_a_usage_of_the_servers_it_calls():
    usages = definition_usages(_workflow("wf_mail_send"))
    assert {(u["usage_id"], u["server_key"]) for u in usages} >= {
        ("send", "mail"), ("send", "mail-dispatch")}


def test_table_matches_the_servers_mail_flows_calls():
    # The table is data the workflow sandbox can read; it must not drift from the code.
    called = set(mail_flows._SERVER_OF_TOOL.values())
    declared = {s for name in ("mail_send", "mail_track_replies")
                for s in ACTIVITY_MCP_SERVERS[name]}
    assert declared == called
    send_src = inspect.getsource(mail_flows.send_mail) + inspect.getsource(mail_flows._send)
    send_tools = set(re.findall(r'"(send_tracked_mail|get_mail_dispatch|list_mail_replies)"',
                                send_src))
    assert {mail_flows._SERVER_OF_TOOL[t] for t in send_tools} == set(
        ACTIVITY_MCP_SERVERS["mail_send"])


def test_seed_writes_the_pack_strategy_for_wf_mail_send(pg_store):
    from services.runtime.workforce_seed import writers

    pack = json.loads(_PACK.read_text(encoding="utf-8"))
    tenant, wf_id = "t_3019", "wf_mail_send.t_3019"
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, definition_json) "
                             "VALUES (?, ?, 'mail', '{}') ON CONFLICT DO NOTHING",
                       (wf_id, tenant))
        written = writers._seed_usage_strategies(pg_store, conn, pack, tenant, wf_id,
                                                 _workflow("wf_mail_send"))
        row = pg_store._fetchone(conn, "SELECT token_strategy FROM mcp_usage_strategies "
                                       "WHERE tenant_id = ? AND workflow_id = ? AND "
                                       "server_key = 'mail'", (tenant, wf_id))
    assert written >= 1
    assert row["token_strategy"] == "approver_sso"
