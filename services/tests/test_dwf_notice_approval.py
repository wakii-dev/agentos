"""TD-2035 — "thông báo theo mẫu L2 — có PII thì workflow phải có duyệt" (factory
Changelog 2026-10-24), enforced at the two generic seams: ``pack_lint``'s approval check
(a finding) and the generator's ``--finish`` (an approval inserted before the notice).
Offline: no DB, no network. Every value is synthetic."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
sys.path.insert(0, str(SCRIPTS))

import _pack_from_template_notice as notice  # noqa: E402
import pack_lint  # noqa: E402
from _pack_from_template_finish import FinishError  # noqa: E402
from _pack_from_template_library import LibDef  # noqa: E402
from _pack_from_template_source import CATALOG, load_config  # noqa: E402
from _pack_lint_context import build_context  # noqa: E402
from _pack_lint_workflow import check_approvals  # noqa: E402

from services.runtime.tools.mcp_gate import MCP_ACTIVITY  # noqa: E402

PERSONAL, BUSINESS = ["customer_personal_data", "ticket"], ["fund_report"]


@pytest.fixture(scope="module")
def ctx():
    return build_context()


def _call(sid: str, tool: str, depends_on: list[str], guard: str | None = None) -> dict:
    step = {"id": sid, "activity": MCP_ACTIVITY, "depends_on": depends_on,
            "inputs": {"server": "jira-confluence", "tool": tool}}
    if guard:
        step["guard"] = guard
    return step


def _definition(approval_guard: str | None = None, write_guard: str | None = None) -> dict:
    steps = [_call("read", "jira_get_issue", [])]
    parent = "read"
    if approval_guard is not None:
        steps.append({"id": "ok", "type": "approval", "depends_on": ["read"],
                      "guard": approval_guard, "approver_role": "platform.admin"})
        parent = "ok"
    steps.append(_call("note", "jira_add_comment", [parent], write_guard))
    return {"steps": steps}


# ── lint ──────────────────────────────────────────────────────────────────────


def test_a_personal_data_notice_without_an_approval_is_a_finding(ctx):
    found = check_approvals(_definition(), ctx, "$.workflows[0]", PERSONAL)
    assert [f.where for f in found] == ["$.workflows[0].step[note]"]
    assert "personal data" in found[0].message and found[0].check == "approval"


def test_a_business_data_notice_needs_no_approval(ctx):
    assert check_approvals(_definition(), ctx, "$.workflows[0]", BUSINESS) == []
    assert check_approvals(_definition(), ctx, "$.workflows[0]", None) == []


@pytest.mark.parametrize("approval_guard, write_guard, clean", [
    ("True", None, True),            # always-true guard: a person always decides
    ("x", "x", True),                # the write's own guard: skipped together
    ("x", None, False),              # a false guard auto-approves the barrier
])
def test_only_an_enforced_approval_gates_the_notice(ctx, approval_guard, write_guard, clean):
    found = check_approvals(_definition(approval_guard, write_guard), ctx, "$.w", PERSONAL)
    assert (found == []) is clean


def test_a_shipped_notice_approval_removed_turns_the_pack_red():
    pack = json.loads((PACKS / "ams-w5-customer-vaccination-data.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_04_1")
    steps = wf["definition"]["steps"]
    sid = "s01_jira_add_comment_notice_approval"
    gate = next(s for s in steps if s["id"] == sid)
    write = next(s for s in steps if s.get("depends_on") == [sid])
    write["depends_on"] = gate["depends_on"]
    steps.remove(gate)
    ctx = build_context(library_paths=[PACKS / "ams-w5-customer-vaccination-data.json"])
    found = pack_lint.lint_pack(pack, ctx)
    assert any(f.check == "approval" and write["id"] in f.where for f in found)


# ── generator (--finish) ──────────────────────────────────────────────────────

LIB = [LibDef("mcp_read", "1.0.0", frozenset(), "", (), "lib", "jira-confluence",
              ("jira_get_issue",)),
       LibDef("mcp_note", "1.0.0", frozenset(), "", (), "lib", "jira-confluence",
              ("jira_add_comment",))]


def _wf(data_classes, *, approval: dict | None = None, guard: str | None = None) -> dict:
    steps = [{"id": "s01_read", "type": "ai_generated", "depends_on": [],
              "skill_ref": {"skill_id": "mcp_read", "version": "1.0.0"}}]
    if approval:
        steps.append({"id": "s02_approval", "type": "approval", "depends_on": ["s01_read"],
                      **approval})
    note = {"id": "s03_note", "type": "ai_generated", "title": "Báo requester",
            "depends_on": [steps[-1]["id"]], "source_ref": "T!X#3",
            "params": {"comment_body": "Đơn ${order_code}"},
            "skill_ref": {"skill_id": "mcp_note", "version": "1.0.0"}}
    if guard:
        note["guard"] = guard
    return {"id": "wf_x", "data_classes": data_classes, "definition": {"steps": [*steps, note]}}


def _gate(wf: dict) -> list[str]:
    return notice.gate_personal_notices(wf, LIB, CATALOG, load_config(), FinishError)


def test_finish_inserts_an_approval_before_a_personal_data_notice():
    wf = _wf(PERSONAL, guard="not proof")
    wf["approver_role"] = "finance.approver"
    assert _gate(wf) == ["s03_note_notice_approval"]
    steps = wf["definition"]["steps"]
    gate, note = steps[1], steps[2]
    assert gate["type"] == "approval" and gate["depends_on"] == ["s01_read"]
    assert gate["guard"] == "not proof"  # skipped exactly when the notice is
    assert gate["approver_role"] == "finance.approver"
    assert gate["payload"]["notice"] == {"comment_body": "Đơn ${order_code}"}
    assert gate["source_ref"] == "T!X#3"
    assert note["depends_on"] == ["s03_note_notice_approval"]
    assert "approver_role" not in wf  # an authoring value, not a pack key


def test_finish_takes_the_workflow_approver_and_keeps_an_enforced_gate():
    wf = _wf(PERSONAL, approval={"guard": "maybe", "approver_role": "platform.admin"})
    assert _gate(wf) == ["s03_note_notice_approval"]
    assert wf["definition"]["steps"][2]["approver_role"] == "platform.admin"
    assert wf["definition"]["steps"][2]["guard"] == "True"
    gated = _wf(PERSONAL, approval={"guard": "True", "approver_role": "platform.admin"})
    before = copy.deepcopy(gated)
    assert _gate(gated) == [] and gated == before


def test_finish_leaves_a_business_data_notice_alone():
    wf = _wf(BUSINESS)
    before = copy.deepcopy(wf)
    assert _gate(wf) == [] and wf == before


def test_finish_refuses_a_notice_approval_with_no_approver():
    with pytest.raises(FinishError, match="approver_role"):
        _gate(_wf(PERSONAL))
