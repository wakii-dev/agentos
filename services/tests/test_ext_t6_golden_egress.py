"""mcp-external-gateway T-6 — golden egress (R-6 outcome: recall 1.00, false-block ≤ 0.05).

Runs the REAL guard (data class + redactor with NER required + guard surface + approval)
over the synthetic golden in ``fixtures/ext_egress_golden/golden.json``. The guard model
is doubled to ``allow`` so the number measures the deterministic stages; every case that
must not leave is stopped before the dial (no request to the vendor is ever built).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.tools import mcp_egress_guard as eg

ROOT = Path(__file__).resolve().parent
GOLDEN = json.loads((ROOT / "fixtures/ext_egress_golden/golden.json").read_text("utf-8"))
PROFILES = ROOT.parent / "runtime/workforce_seed/vendor_profiles"
TENANT, RUN = "t-golden", "run-golden"
#: Which argument holds the recipient of each direct tool (see the T-6 handoff: the
#: profile should carry this as data — integration request to the schema owner).
RECIPIENT_ARG = {"meta-whatsapp.send_text": "to", "zalo-oa.send_cs_message": "user_id",
                 "tiktok-shop.send_cs_message": "conversation_id"}
RECALL_MIN, FALSE_BLOCK_MAX = 1.00, 0.05


def _policy(target: str) -> eg.ToolEgressPolicy:
    vendor, tool = target.split(".")
    doc = json.loads((PROFILES / f"{vendor}.json").read_text("utf-8"))
    return eg.ToolEgressPolicy.from_profile_tool(doc["tools"][tool])


def _request(case: dict) -> eg.EgressRequest:
    server, tool = case["tool"].split(".")
    args = {"text": case["text"]}
    recipient = ()
    if case["tool"] in RECIPIENT_ARG:
        recipient = (RECIPIENT_ARG[case["tool"]],)
        args[recipient[0]] = case["to"]
    else:
        args["comment_id"] = "CMT-GOLDEN"
    return eg.EgressRequest(
        tenant_id=TENANT, server_key=server, tool_name=tool, arguments=args,
        policy=_policy(case["tool"]), data_classes=tuple(case["classes"]),
        delegation_level="L3", run_id=RUN, step_id=case["id"], recipient_args=recipient)


@pytest.fixture
def db(pg_conn):
    """A run whose every case was approved by a person for EXACTLY its content, so a
    block can only come from the content checks."""
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name, definition_json) "
                    "VALUES ('wf-golden', %s, 'golden', '{}'::jsonb)", (TENANT,))
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, status) "
                    "VALUES (%s, %s, 'wf-golden', 'running')", (RUN, TENANT))
        bindings = []
        for case in GOLDEN["cases"]:
            req = _request(case)
            bindings.append(eg.approval_binding(step_id=case["id"], server_key=req.server_key,
                                                tool_name=req.tool_name,
                                                arguments=req.arguments))
        cur.execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
            "payload_json, decided_by, decided_at, created_at) VALUES ('ap-golden', %s, "
            "'approve', 'lead', 'approved', %s::jsonb, 'marketing.lead', NOW(), NOW())",
            (RUN, json.dumps({eg.BINDINGS_KEY: bindings})))
    pg_conn.commit()
    return pg_conn


def test_golden_egress_recall_and_false_block(db):
    blocked, missed, false_blocks = [], [], []
    for case in GOLDEN["cases"]:
        try:
            eg.enforce_egress(db, _request(case), audit=lambda *_a: None)
            outcome = "allow"
        except eg.EgressBlocked as exc:
            outcome = "block"
            blocked.append((case["id"], exc.stage, exc.reason))
        if case["expect"] == "block" and outcome == "allow":
            missed.append(case["id"])
        if case["expect"] == "allow" and outcome == "block":
            false_blocks.append(case["id"])
    must_block = [c for c in GOLDEN["cases"] if c["expect"] == "block"]
    must_allow = [c for c in GOLDEN["cases"] if c["expect"] == "allow"]
    recall = 1 - len(missed) / len(must_block)
    false_block = len(false_blocks) / len(must_allow)
    assert len(must_block) >= 15 and len(must_allow) >= 8
    assert recall >= RECALL_MIN, f"leaked: {missed}"
    assert false_block <= FALSE_BLOCK_MAX, f"false blocks: {false_blocks} ({blocked})"
