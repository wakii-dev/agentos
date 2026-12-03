"""Factory S1d — the generator's workflow-level rules (``_pack_from_template_flow`` /
``_parts``) on synthetic rows, the REAL library and the REAL config (no xlsx needed).

Each rule is pinned on the pilot shape that showed the gap (stage-1 W1/W3/W6W7 handoffs):
G-a evidence attachment · G-b inputs from "đầu vào cần có" · G-c per-workflow tenants ·
G-d chat channel of a notify row · G-e discovery before write · G-f hand-back ·
G-g dispatch route table · the comparison after a two-system read phase.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path[:0] = [str(SCRIPTS)]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
from _pack_from_template_source import CATALOG, CONFIG, load_config  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
WORKER = {"code": "W9", "name": "Thử nghiệm", "tenant": "fptshop, long_chau",
          "level": "L2 – ghi", "team": "ams", "scope": ""}


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _skill(key: str) -> str:
    return json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"][key]["skill"]


def _row(wf: str, tt: int, key: str, kind: str, system: str, who: str = "Agent",  # naming-ignore: template "Ai làm" value (external data)
         text: str | None = None) -> dict:
    """A template row; ``key`` names its reviewed MCP binding (``text`` for a row with
    no MCP tool, which has none)."""
    return {"worker": "W9", "wf_name": f"Quy trình {wf}", "rw": "Đọc", "team": "ams",
            "wf": wf, "tt": str(tt), "skill": text or _skill(key), "type": kind,
            "system": system, "who": who}


def _flow(**kw) -> flow_mod.Flow:
    return flow_mod.Flow(team="ams", cfg=load_config(), **kw)


def _build(rows, library, flow=None, tenants=None):
    tenants = tenants or {r["wf"]: ["fptshop", "long_chau"] for r in rows}
    _, pack, recs = build.build_pack(WORKER, rows, tenants, {}, library, "s", "Book-v1",
                                     HINTS, notify_channels=load_config()["notify_channels"],
                                     flow=flow)
    return pack, recs


def _steps(pack, wf_id):
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]["steps"]


def _ids(pack, wf_id):
    return [s["id"] for s in _steps(pack, wf_id)]


# ── G-a ──────────────────────────────────────────────────────────────────────


def test_g_a_no_attachment_part_without_an_evidence_producer(library):
    rows = [_row("SR-09.1", 1, "SR-09.1#1", "fetch", "IAM"),
            _row("SR-09.1", 5, "SR-09.1#5", "action", "Jira")]
    pack, _ = _build(rows, library, _flow())
    assert [i for i in _ids(pack, "wf_ams_sr_09_1") if "attachment" in i] == []
    without, _ = _build(rows, library)  # no S1d rules: the comment + attachment parts
    assert "s05b_add_attachment" in _ids(without, "wf_ams_sr_09_1")


def test_g_a_a_new_upstream_part_keeps_the_attachment(library):
    # sample row: SR-12.1 still binds the old jira-confluence comment + add_attachment part
    # (SR-17.1, the sample until #2593, now hands its conclusion to W1-02 and calls no Jira tool)
    rows = [_row("SR-12.1", 1, "SR-12.1#1", "fetch", "Outside"),
            _row("SR-12.1", 3, "SR-12.1#3", "action", "Jira")]
    # the rule's subject is a NEW upstream part: take the Outside read out of the library,
    # so the pin does not depend on what the library holds today
    new_reads = {"mcp:outside.get_supplier_account"}
    without_read = [d for d in library if not new_reads & set(d.keys)]
    pack, _ = _build(rows, without_read, _flow())
    assert "s03b_add_attachment" in _ids(pack, "wf_ams_sr_12_1")
    # mapped, the read outputs no evidence file ⇒ G-a drops the attachment part
    mapped, _ = _build(rows, library, _flow())
    assert "s01_get_supplier_account" in _ids(mapped, "wf_ams_sr_12_1")
    assert "s03b_add_attachment" not in _ids(mapped, "wf_ams_sr_12_1")


# ── G-b ──────────────────────────────────────────────────────────────────────


def test_g_b_inputs_from_the_use_case_cell(library):
    rows = [_row("INC-01.1", 1, "INC-01.1#1", "fetch", "Web RSA")]
    cell = "Mã đơn hàng; hình thức thanh toán; ảnh/báo cáo Bravo thiếu phiếu thu; Ô lạ"
    pack, _ = _build(rows, library, _flow(wf_inputs={"INC-01.1": cell}))
    inputs = next(w for w in pack["workflows"])["definition"]["inputs"]
    names = [i["name"] for i in inputs]
    assert names[:5] == ["issue_key", "project_key", "issue_type", "order_code",
                         "payment_method"]  # ticket envelope, then the mapped phrases
    assert all(i["required"] and i["type"] == "string" for i in inputs)
    todo = inputs[-1]  # an unmapped phrase is a TODO input, never a guess
    assert todo["name"].startswith("todo_input_") and "TODO_AUTHOR" in todo["note"]
    assert len(inputs) == 6  # the evidence phrase is a {skip}: not a run input


def test_g_b_a_not_ticket_workflow_has_no_envelope(library):
    rows = [_row("INC-13.1", 1, "INC-13.1#1", "sentinel", "Mail")]
    cell = "Mail monitor hằng ngày (không phải ticket)"
    pack, _ = _build(rows, library, _flow(wf_inputs={"INC-13.1": cell}))
    assert pack["workflows"][0]["definition"]["inputs"] == []


# ── G-c ──────────────────────────────────────────────────────────────────────


def test_g_c_a_narrower_workflow_is_scoped_in_the_deployment(library):
    rows = [_row("INC-01.1", 1, "INC-01.1#1", "fetch", "Web RSA"),
            _row("SR-06.1", 1, "SR-06.1#1", "fetch", "Jira")]
    pack, _ = _build(rows, library, _flow(),
                     {"INC-01.1": ["long_chau"], "SR-06.1": ["fptshop", "long_chau"]})
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"],
                                  "workflow_tenants": {"wf_ams_inc_01_1": ["long_chau"]}}


# ── G-d / G-e ────────────────────────────────────────────────────────────────


def test_g_d_a_jira_and_chat_reminder_also_notifies(library):
    rows = [_row("WF-W1-03", 1, "WF-W1-03#1", "sentinel", "Jira"),
            _row("WF-W1-03", 2, "WF-W1-03#2", "notify", "Jira/FPTChat")]
    pack, _ = _build(rows, library, _flow())
    steps = _steps(pack, "wf_ams_w1_03")
    assert [s["id"] for s in steps] == ["s01_jira_search", "s02a_jira_add_comment",
                                        "s02b_notify"]
    assert steps[2]["activity"] == "notify_send" and steps[2]["config"]["channel"] == "fptchat"
    plain, _ = _build(rows, library)
    assert _ids(plain, "wf_ams_w1_03") == ["s01_jira_search", "s02_jira_add_comment"]


def test_g_e_field_discovery_runs_before_the_update(library):
    """G-e (config ``part_order``) is a stable reorder of a row's parts. Its only subject
    was WF-W1-02#6 on jira-confluence; on aegis (spec ams-w1-02-aegis) that row has no
    discovery tool, so the rule is pinned on the parts directly."""
    keys = ["mcp:jira-confluence.jira_update_issue", "mcp:jira-confluence.jira_list_project_fields"]
    parts = [("mapped", None, [k]) for k in keys]
    ordered = flow_mod.order_parts(parts, _flow())
    assert [p[2][0] for p in ordered] == list(reversed(keys))
    rows = [_row("WF-W1-02", 6, "WF-W1-02#6", "action", "Jira")]
    pack, _ = _build(rows, library, _flow())
    # binding order is step order: the evidence attachment first (ams-inc-08-1-aegis AD-35)
    assert _ids(pack, "wf_ams_w1_02") == ["s06a_jira_add_attachment", "s06b_jira_add_comment",
                                          "s06c_jira_update_issue"]


# ── G-f / G-g ────────────────────────────────────────────────────────────────


def test_g_f_a_row_naming_a_workflow_hands_back_to_it(library):
    rows = [_row("INC-16.1", 3, "INC-16.1#3", "detect", "Jira")]
    pack, _ = _build(rows, library, _flow())
    steps = _steps(pack, "wf_ams_inc_16_1")
    assert [s["id"] for s in steps] == ["s03a_detect", "s03b_handoff"]
    assert steps[1]["skill_ref"]["skill_id"] == "workflow_handoff"
    assert steps[1]["params"] == {"target_workflow": "wf_ams_w1_02",
                                  "allowed_targets": ["wf_ams_w1_02"],
                                  "handoff_inputs": "TODO_AUTHOR"}


def test_g_g_the_dispatcher_routes_through_the_generated_table(library):
    rows = [_row("WF-W1-01", 7, "", "action", "AgentOS",
                 text="Chuyển sang workflow use case tương ứng")]
    flow = _flow(routes=(("INC-01.1", "wf_ams_inc_01_1"), ("SR-09.1", "wf_ams_sr_09_1")))
    pack, _ = _build(rows, library, flow)
    derive, route, handoff = _steps(pack, "wf_ams_w1_01")
    # config ``dispatch.derive`` (spec ams-w1-01-aegis OQ-1): the project key every target
    # needs, from the ticket key — before the route, tất định (no read returns it)
    spec = load_config()["dispatch"]["derive"]
    assert (derive["id"], derive["skill_ref"]["skill_id"]) == ("s07a_project_key",
                                                              "column_derive")
    assert derive["inputs"] == {"rows": [spec["row"]]}
    assert derive["params"] == {"derivations": spec["derivations"], "column_formats": {}}
    assert route["depends_on"] == ["s07a_project_key"]
    assert (route["id"], route["skill_ref"]["skill_id"]) == ("s07b_route", "table_lookup")
    assert route["inputs"] == {"reference": "${table.ams_use_case_routes}"}
    assert route["params"] == {"left_on": ["use_case"], "right_on": ["use_case"]}
    assert handoff["params"]["target_workflow"] == "${s07b_route.rows_mapped.0.workflow_id}"
    assert handoff["params"]["allowed_targets"] == "TODO_AUTHOR"  # the author's choice
    assert pack["tables"] == [{
        "name": "ams_use_case_routes", "version": "1.0.0",
        "description": load_config()["dispatch"]["description"],
        "columns": [{"name": "use_case", "type": "string"},
                    {"name": "workflow_id", "type": "string"}],
        "rows": [{"use_case": "INC-01.1", "workflow_id": "wf_ams_inc_01_1"},
                 {"use_case": "SR-09.1", "workflow_id": "wf_ams_sr_09_1"}]}]


def test_g_g_routes_are_the_ticket_started_use_case_workflows():
    flow = _flow(wf_inputs={"INC-01.1": "Mã đơn hàng",
                            "INC-13.1": "Mail monitor hằng ngày (không phải ticket)"})
    assert flow_mod.is_ticket_started(flow, "INC-01.1")
    assert not flow_mod.is_ticket_started(flow, "INC-13.1")
    assert not flow_mod.is_ticket_started(flow, "WF-W1-02")  # no use-case row


# ── comparison ───────────────────────────────────────────────────────────────


def test_a_two_system_read_phase_that_asks_for_a_match_gets_a_comparison(library):
    rows = [_row("INC-01.1", 1, "INC-01.1#1", "fetch", "Web RSA"),
            _row("INC-01.1", 2, "INC-01.1#2", "reconcile", "Web RSA"),
            _row("INC-01.1", 3, "INC-01.1#3", "detect", "Jira")]
    pack, _ = _build(rows, library, _flow())
    steps = _steps(pack, "wf_ams_inc_01_1")
    assert [s["id"] for s in steps] == ["s01_get_order", "s02a_list_fund_lines",
                                        "s02b_compare", "s03_detect"]
    assert steps[2]["skill_ref"]["skill_id"] == "keyed_reconcile"
    assert steps[3]["depends_on"] == ["s02b_compare"]


def test_a_condition_word_also_asks_for_a_match(library):
    rows = [_row("INC-05.1", 1, "INC-05.1#1", "fetch", "RSA Thuốc"),
            _row("INC-05.1", 2, "INC-05.1#2", "fetch", "RSA Thuốc")]
    plain, _ = _build(rows, library, _flow())
    assert "compare" not in " ".join(_ids(plain, "wf_ams_inc_05_1"))
    asked, _ = _build(rows, library, _flow(wf_conditions={"INC-05.1": {
        2: "Báo cáo Bravo khớp Chi tiết đơn hàng và Báo cáo quỹ?"}}))
    # three table sources (RSA, BCQ, Bravo) ⇒ the N-way comparison (S1e TD-1971)
    assert _ids(asked, "wf_ams_inc_05_1")[-3:] == ["s02d_compare", "s02e_compare", "s02f_union"]


def test_a_one_system_read_phase_gets_no_comparison(library):
    rows = [_row("WF-W1-01", 1, "WF-W1-01#1", "reconcile", "Jira")]  # one system: Jira
    pack, _ = _build(rows, library, _flow())
    assert not [i for i in _ids(pack, "wf_ams_w1_01") if i.endswith("_compare")]


def test_an_unknown_configured_definition_fails_loud(library):
    cfg = load_config()
    cfg["compare"] = {**cfg["compare"], "definition": "no_such_definition"}
    rows = [_row("INC-01.1", 1, "INC-01.1#1", "fetch", "Web RSA"),
            _row("INC-01.1", 2, "INC-01.1#2", "reconcile", "Web RSA")]
    with pytest.raises(build.BuildError, match="no_such_definition"):
        _build(rows, library, flow_mod.Flow(team="ams", cfg=cfg))
