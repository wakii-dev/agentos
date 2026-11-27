"""mcp-external-gateway T-10 — the approval names the external content it lets out (R-6),
seed refuses a write fed by external data with no person after the read (R-7), and a pack
puts a vendor server on the external gateway only (T-9 IR-2).

Red when reverted:
  * ``egress_candidates`` / ``bindings_for`` → ``test_approval_binds_the_downstream_external_write``
  * the workflow body handing candidates → ``test_record_governed_approval_writes_bindings``
  * loader untrusted check → ``test_seed_refuses_an_untrusted_write_without_a_person``
  * writers zone → ``test_pack_server_row_for_a_vendor_goes_to_the_external_gateway``
"""
from __future__ import annotations

import json

import pytest

from services.runtime.tools import mcp_egress_guard as eg
from services.runtime.tools.mcp_egress_bindings import (
    CANDIDATES_KEY, bindings_for, egress_candidates,
)
from services.runtime.workflow_resolve import _resolve

from ._ext_t10_support import DEFINITION, RUN, SERVER, TENANT, WRITE_ARGS, seed

STEPS = [dict(s) for s in DEFINITION["steps"]]
STEPS[2] = {**STEPS[2], "inputs": {**STEPS[2]["inputs"],
                                   "arguments": {"comment_id": "${read.first_id}",
                                                 "text": "${draft}"}}}


def test_candidates_are_the_downstream_writes_resolved_now():
    vars_ = {"read": {"first_id": WRITE_ARGS["comment_id"]}, "draft": WRITE_ARGS["text"]}
    [cand] = egress_candidates(STEPS, "approve", vars_, _resolve)
    assert cand == {"step_id": "reply", "server": SERVER, "tool": "reply_comment",
                    "arguments": WRITE_ARGS, "conditional": False}  # #1722 (a2388a18): guarded?
    assert egress_candidates(STEPS, "read", vars_, _resolve)[0]["step_id"] == "reply"
    assert egress_candidates(STEPS, "reply", vars_, _resolve) == []   # nothing below


def test_an_unresolvable_write_gets_no_binding():
    assert egress_candidates(STEPS, "approve", {"read": {}}, _resolve) == []


def test_approval_binds_the_downstream_external_write(pg_conn):
    seed(pg_conn)
    cand = {"step_id": "reply", "server": SERVER, "tool": "reply_comment",
            "arguments": WRITE_ARGS}
    internal = {**cand, "step_id": "x", "server": "inside"}
    [binding] = bindings_for(pg_conn, tenant_id=TENANT, run_id=RUN,
                             candidates=[cand, internal])
    assert binding["content_hash"] == eg.egress_content_hash(SERVER, "reply_comment",
                                                             WRITE_ARGS)
    assert binding["external_content"] is True   # read (external) is in its lineage


@pytest.mark.asyncio
async def test_record_governed_approval_writes_bindings(pg_store, monkeypatch):
    from services.runtime import workflow as wf_mod

    with pg_store._conn() as conn:
        seed(conn)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    cand = {"step_id": "reply", "server": SERVER, "tool": "reply_comment",
            "arguments": WRITE_ARGS}
    rec = await wf_mod.record_governed_approval_step(
        RUN, "approve", "lead", "Duyệt trả lời", False, None,
        {"summary": "Duyệt", CANDIDATES_KEY: [cand]})
    with pg_store._conn() as conn:
        row = pg_store._fetchone(conn, "SELECT payload_json FROM approvals WHERE "
                                       "approval_id = %s", (rec["approval_id"],))
    payload = row["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert CANDIDATES_KEY not in payload
    assert payload[eg.BINDINGS_KEY][0]["step_id"] == "reply"


def test_seed_refuses_an_untrusted_write_without_a_person():
    from services.runtime.tools.mcp_provenance import untrusted_write_findings
    from services.runtime.workforce_seed.pack_tools import contract_zone

    no_gate = {"steps": [STEPS[0], {**STEPS[2], "depends_on": ["read"]}]}
    findings = untrusted_write_findings(no_gate, contract_zone)
    # T-13 A9: the flat ``${draft}`` beside the external read is refused as well
    assert {f.code for f in findings} == {"ERR_MCP_UNTRUSTED_WRITE_UNAPPROVED",
                                          "ERR_MCP_UNTRUSTED_FLAT_REF"}
    finding = next(f for f in findings if f.code == "ERR_MCP_UNTRUSTED_WRITE_UNAPPROVED")
    assert finding.step_id == "reply" and "ERR_MCP_UNTRUSTED_WRITE_UNAPPROVED" in finding.message
    assert untrusted_write_findings(DEFINITION, contract_zone) == []


def test_loader_raises_the_untrusted_finding(monkeypatch):
    from services.runtime.workforce_seed import loader

    no_gate = {"steps": [STEPS[0], {**STEPS[2], "depends_on": ["read"]}]}
    monkeypatch.setattr(loader, "published_definition", lambda *a, **k: no_gate)
    monkeypatch.setattr(loader, "assert_mcp_gate", lambda *a, **k: None)
    tools = {(SERVER, "list_comments"): {}, (SERVER, "reply_comment"): {}}
    with pytest.raises(loader.PackValidationError, match="UNTRUSTED_WRITE"):
        loader._validate_workflow({"pack_id": "p"}, {"id": "w", "definition": no_gate},
                                  no_gate["steps"], tools)


def test_pack_server_row_for_a_vendor_goes_to_the_external_gateway(pg_store, monkeypatch):
    from services.runtime.workforce_seed import writers
    from services.runtime.workforce_seed.pack_v2 import SCHEMA_V2

    ext = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", ext)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://agentos-mcp-gateway.agentos.svc."
                                                  "cluster.local/mcp")
    pack = {"schema": SCHEMA_V2, "pack_id": "p",
            "mcp_servers": [{"server_key": SERVER, "token_strategy": "skill_owner_secret",
                             "credential_headers": ["X-Vendor-Token"]}]}
    with pg_store._conn() as conn:
        writers._seed_servers(pg_store, conn, pack, "t-ext10-seed", {})
        row = pg_store._fetchone(conn, "SELECT base_url, zone FROM mcp_servers WHERE "
                                       "tenant_id = 't-ext10-seed'", ())
        assert (row["base_url"], row["zone"]) == (ext, "external")
        pg_store._exec(conn, "UPDATE mcp_servers SET zone = 'internal' WHERE tenant_id = "
                             "'t-ext10-seed'", ())
        with pytest.raises(Exception, match="zone"):
            writers._seed_servers(pg_store, conn, pack, "t-ext10-seed", {})
