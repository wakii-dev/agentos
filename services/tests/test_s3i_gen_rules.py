"""Factory S3i-gen — the generator rules that close the Stage 3 integration requests, on
synthetic rows, the REAL library, config, catalog and reviewed bindings (no xlsx).

Each test goes red when its rule is reverted (handoff ``digital-worker-factory-stage-3i-gen``):

* placeholder rows — a "cần skill mới" part is a PERSON step carrying the stated reason;
* phrases — every template phrase maps to an input name (no ``todo_input_*`` left), a pair
  phrase ("2 mã KH") to two inputs;
* logic rows — a logic-type row bound to READS keeps the reads AND gains its logic part;
* split writes — a write row naming two changes gets its write part twice;
* reply hand-back — a use case concluding "Bước 8" also hands back to the reply workflow;
* device rows — a no-API portal row becomes the machine step (recording NOT generated);
* planned servers — FPTShop Web/App and Facebook rows bind to planned MCP tools;
* list → table + declared projection — a column select before the table step / the tool;
* file part — a sink row's file-taking write gets the rows → file part first;
* notify after approval — the person concerned is told after the decision;
* HITL approval — a workflow with no approval row but a HITL cell gets one at the end.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
from _pack_from_template_source import CATALOG, CONFIG, load_config  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
WORKER = {"code": "W9", "name": "Thử nghiệm", "tenant": "fptshop, long_chau",
          "level": "L2 – ghi", "team": "ams", "scope": ""}
HR = {**WORKER, "code": "H9", "team": "hr"}
AI = "AI/Agent"  # naming-ignore: template "Ai làm" value (external data)


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _skill(key: str) -> str:
    return json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"][key]["skill"]


def _row(key: str, kind: str, system: str, *, text: str | None = None, who: str = AI,
         team: str = "ams") -> dict:
    wf, tt = key.split("#")
    return {"worker": "W9", "wf_name": f"Quy trình {wf}", "rw": "Đọc", "team": team,
            "wf": wf, "tt": tt, "skill": text or _skill(key), "type": kind,
            "system": system, "who": who}


def _build(rows, library, *, worker=WORKER, team="ams", cfg=None, **flow_kw):
    cfg = cfg or load_config()
    flow = flow_mod.Flow(team=team, cfg=cfg, **flow_kw)
    tenants = {r["wf"]: ["fptshop", "long_chau"] for r in rows}
    _, pack, recs = build.build_pack(worker, rows, tenants, {}, library, "s", "Book-v1",
                                     HINTS, notify_channels=cfg["notify_channels"], flow=flow)
    return pack, recs


def _steps(pack, wf_id):
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]["steps"]


def _wf(team: str, code: str) -> str:
    return build.workflow_id(team, code)


# ── placeholder rows (H5 WF-HR-06, H1) ─────────────────────────────────────────


def test_a_pending_channel_row_is_a_person_step_with_the_stated_reason(library):
    rows = [{"worker": "H9", "wf_name": "Đánh giá", "rw": "Đọc", "team": "hr",
             "wf": "WF-HR-06", "tt": "8", "skill": "Thu kết quả survey", "type": "fetch",
             "system": "Công cụ survey (chưa nêu)", "who": AI}]
    pack, recs = _build(rows, library, worker=HR, team="hr")
    (step,) = _steps(pack, "wf_hr_06")
    assert step["id"] == "s08_human_task" and step["type"] == "approval"
    assert "chờ sub-system khảo sát của AgentOS" in step["payload"]["summary"]
    assert "chờ sub-system khảo sát của AgentOS" in step["degrade_when_skipped"]["reason"]
    assert "skill_ref" not in step and "TODO_NEW_SKILL" not in json.dumps(step)
    assert recs[0]["status"] == build.NEW  # the mapping report still lists the backlog key


def test_without_the_rule_the_row_is_still_the_new_skill_placeholder(library):
    cfg = load_config()
    cfg.pop("placeholder_rows")
    rows = [{"worker": "H9", "wf_name": "Đánh giá", "rw": "Đọc", "team": "hr",
             "wf": "WF-HR-06", "tt": "8", "skill": "Thu kết quả survey", "type": "fetch",
             "system": "Công cụ survey (chưa nêu)", "who": AI}]
    pack, _ = _build(rows, library, worker=HR, team="hr", cfg=cfg)
    assert _steps(pack, "wf_hr_06")[0]["skill_ref"]["skill_id"] == "todo_new_skill"


# ── phrases (W2, W5, W6) ───────────────────────────────────────────────────────


def test_every_shipped_draft_has_named_inputs_only():
    for path in sorted((PACK_DIR / "drafts").glob("*.json")):
        text = path.read_text(encoding="utf-8")
        assert "todo_input_" not in text, path.name


def test_a_pair_phrase_becomes_two_inputs():
    flow = flow_mod.Flow(team="ams", cfg=load_config(),
                         wf_inputs={"SR-01.1": "2 mã KH; mã TCQG; ảnh minh chứng; ảnh lỗi"})
    names = [i["name"] for i in flow_mod.workflow_inputs(flow, "SR-01.1")]
    assert names == ["issue_key", "project_key", "issue_type", "customer_code",
                     "customer_code_other", "tcqg_code", "attachment_id"]  # ảnh lỗi = skip


def test_a_phrase_and_the_ticket_envelope_carry_their_input_pattern():
    """#1825: chat reads a code input out of the sentence only through its ``pattern``
    (``intent/slots``), so the ticket key and the order code keep theirs on every draft."""
    flow = flow_mod.Flow(team="ams", cfg=load_config(),
                         wf_inputs={"INC-08.1": "Mã đơn hàng; ảnh lỗi"})
    got = {i["name"]: i for i in flow_mod.workflow_inputs(flow, "INC-08.1")}
    for name in ("issue_key", "order_code"):
        assert got[name]["pattern"] and got[name]["x-agentos-pattern-reason"], name
    assert "pattern" not in got["project_key"]


# ── logic rows (H1 HR-15) ──────────────────────────────────────────────────────


def test_a_logic_row_bound_to_a_read_keeps_the_read_and_gains_its_logic(library):
    rows = [_row("WF-HR-15#1", "fetch", "SSC", team="hr"),
            _row("WF-HR-15#2", "detect", "—", team="hr"),
            _row("WF-HR-15#3", "sentinel", "SSC", team="hr"),
            _row("WF-HR-15#4", "report", "—", team="hr")]
    pack, _ = _build(rows, library, worker=HR, team="hr")
    by = {s["id"]: s for s in _steps(pack, "wf_hr_15")}
    assert by["s02a_get_ticket"]["skill_ref"]["skill_id"] == "mcp_ssc_get_ticket"
    assert by["s02b_human_task"]["type"] == "approval"  # classification: no definition yet
    assert by["s03b_sentinel"]["skill_ref"]["skill_id"] == "row_rule_check"
    assert by["s04b_report"]["skill_ref"]["skill_id"] == "table_report_file"


def test_an_ams_logic_row_is_left_alone_teams_scope_the_rule(library):
    rows = [_row("WF-W1-03#1", "sentinel", "Jira")]
    pack, _ = _build(rows, library)
    assert [s["id"] for s in _steps(pack, "wf_ams_w1_03")] == ["s01_jira_search"]


# ── split writes (W5) ─────────────────────────────────────────────────────────────────


def test_a_two_change_write_row_gets_two_write_parts(library):
    # #2724: SR-01.1 2.2.0 is read-only and its row bindings carry no write any more (the old rule word «gỡ khỏi» matched its #4 text),
    # so the generic rule is shown on the one W5 row still bound to ``rsa-vaccine.update_customer`` (SR-01.2#4) with a rule word of its text
    cfg = load_config()
    cfg["split_writes"] = {**cfg["split_writes"], "text_words": ["giữ mã KH chính"]}
    rows = [_row("SR-01.2#3", "approval", "AgentOS", who="Người duyệt (AMS trên AgentOS)"),
            _row("SR-01.2#4", "action", "RSA Vaccine", who="Agent sau duyệt")]  # naming-ignore: template value
    pack, _ = _build(rows, library, cfg=cfg)
    writes = [s for s in _steps(pack, "wf_ams_sr_01_2")
              if (s.get("skill_ref") or {}).get("skill_id") == "mcp_rsa_update_customer"]
    assert [s["id"] for s in writes] == ["s04a_update_customer", "s04b_update_customer"]


# ── reply hand-back (W4 INC-18.1, W2 Bước 8) ───────────────────────────────────


def test_a_use_case_concluding_bước_8_also_hands_back_to_the_reply_workflow(library):
    rows = [_row("INC-18.1#1", "fetch", "Web RSA/ App mRSA"),
            _row("INC-18.1#3", "detect", "Jira")]
    pack, _ = _build(rows, library, replies=frozenset({"INC-18.1"}))
    handoffs = [s["params"]["target_workflow"] for s in _steps(pack, "wf_ams_inc_18_1")
                if s["id"].endswith("_handoff")]
    assert handoffs == ["wf_ams_w1_02", "wf_ams_w1_04"]
    pack, _ = _build(rows, library)  # no "Bước 8" conclusion ⇒ one hand-back
    assert len([s for s in _steps(pack, "wf_ams_inc_18_1") if s["id"].endswith("_handoff")]) == 1


def test_the_reply_marker_is_read_from_the_conclusion_cell():
    flow = flow_mod.Flow(team="ams", cfg=load_config())
    assert flow_mod.concludes_with_reply("Bước 8: phản hồi Requester (khớp); Bước 5: gán PL", flow)
    assert not flow_mod.concludes_with_reply("Bước 5: PL=Data, Label=Data_Bravo", flow)


# ── device rows (W4 INC-06.1 — the NVC portal has no API) ──────────────────────


def test_a_no_api_portal_read_becomes_a_machine_step_with_no_recording(library):
    rows = [_row("INC-06.1#2", "fetch", "RSA Thuốc"),
            _row("INC-06.1#3", "reconcile", "Portal của từng NVC",
                 text="Đối chiếu: Trạng thái vận đơn trên portal NVC")]
    pack, recs = _build(rows, library)
    by = {s["id"]: s for s in _steps(pack, "wf_ams_inc_06_1")}
    device = by["s03a_device"]
    assert device["activity"] == "edge_dispatch" and device["inputs"]["kind"] == "replay_web"
    assert "recording_id" not in device["inputs"]  # only a real session records one
    assert device["recording"]["required"] is True and "NVC" in device["recording"]["reason"]
    assert device["retry_policy"]["max_attempts"] == 0
    assert by["s03b_read_rows"]["inputs"] == {"ref": "${s03a_device.object_key}"}
    assert by["s03c_reconcile"]["inputs"]["right"] == "${s03b_read_rows.rows}"
    assert any(r["status"] == "device" for r in recs)


# ── planned servers (B 2026-10-25: FPTShop Web/App, Facebook) ──────────────────


def test_fptshop_web_and_facebook_rows_bind_to_planned_mcp_tools(library):
    # INC-02.1#1 is no_step since #2321; INC-02.2#1 binds the aegis reads since #2389 (no row binds
    # fptshop-web any more — the catalogue keeps it planned for the published skill)
    rows = [_row("INC-04.1#2", "fetch", "Facebook")]
    pack, _ = _build(rows, library)
    refs = [s["skill_ref"]["skill_id"] for w in pack["workflows"]
            for s in w["definition"]["steps"]]
    assert refs == ["mcp_facebook_get_post_comments"]
    assert CATALOG.ZONE["facebook"] == "external" and "fptshop-web" not in CATALOG.ZONE
    assert {"fptshop-web", "facebook"} <= set(CATALOG.PLANNED)
    assert "mcp-external-gateway" in CATALOG.PLANNED["facebook"]


# ── list → table (H8 HR-14, H2) + declared projection (W4 INC-09.1) ─────────────


def test_a_per_item_read_gets_a_column_select_before_the_table_step(library):
    rows = [_row("WF-HR-14#1", "fetch", "SSC", team="hr"),
            _row("WF-HR-14#2", "detect", "—", team="hr",
                 text="Phân loại lý do nghỉ việc theo bảng nhóm")]
    pack, _ = _build(rows, library, worker=HR, team="hr")
    by = {s["id"]: s for s in _steps(pack, "wf_hr_14")}
    assert by["s02a_select"]["skill_ref"]["skill_id"] == "template_columns_select"
    assert by["s02b_detect"]["inputs"]["rows"] == "${s02a_select.rows_templated}"


def test_a_declared_projection_feeds_the_narrower_tool_input(library, monkeypatch):
    # #2176: INC-09.1#5 no longer calls check_return in the reviewed bindings and no other row does,
    # so the rule is exercised on a synthetic binding of that row.
    reviewed = json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"]
    row = {"skill": _skill("INC-09.1#5"), "tools": {"rsa-ict": ["check_return"]}, "verdict_pass1": "ok"}
    monkeypatch.setattr(CATALOG, "_BINDINGS", {**reviewed, "INC-09.1#5": row})
    rows = [_row("INC-09.1#4", "approval", "AgentOS", who="Người duyệt (AMS trên AgentOS)"),
            _row("INC-09.1#5", "action", "mRSA ICT", who="Agent sau duyệt")]  # naming-ignore: template value
    pack, _ = _build(rows, library)
    by = {s["id"]: s for s in _steps(pack, "wf_ams_inc_09_1")}
    assert by["s05a_select"]["params"]["columns"] == [{"as": "sku", "field": "sku"},
                                                      {"as": "qty", "field": "qty"}]
    assert by["s05b_check_return"]["skill_ref"]["version"] == "1.0.1"
    assert by["s05b_check_return"]["params"]["lines"] == "${s05a_select.rows_templated}"


# ── file part (H7 HR-11) ───────────────────────────────────────────────────────


def test_a_sink_rows_file_taking_write_gets_the_file_part_first(library):
    rows = [_row("WF-HR-11#4", "dataset_sink", "EHO", team="hr")]
    pack, _ = _build(rows, library, worker=HR, team="hr")
    ids = [(s["id"], s["skill_ref"]["skill_id"]) for s in _steps(pack, "wf_hr_11")]
    assert ids == [("s04a_dataset_sink", "table_report_file"),
                   ("s04b_upload_content", "mcp_eho_upload_content")]


# ── notify after approval (H7 HR-10) + HITL approval (H1 HR-15, H8 HR-13) ──────


def test_the_person_concerned_is_told_after_the_decision(library):
    rows = [_row("WF-HR-10#4", "notify", "Long Chill / FPT Chat", team="hr"),
            _row("WF-HR-10#5", "approval", "Inside", who="HR làm", team="hr")]
    pack, _ = _build(rows, library, worker=HR, team="hr")
    ids = [s["id"] for s in _steps(pack, "wf_hr_10")]
    assert ids.index("s05_approval") < ids.index("s04_send_employee_message")


def test_a_hitl_cell_without_an_approval_row_becomes_a_final_approval(library):
    rows = [_row("WF-HR-15#1", "fetch", "SSC", team="hr")]
    cell = "Đề xuất TA xác nhận ticket bị đánh dấu trùng/quá SLA"
    pack, _ = _build(rows, library, worker=HR, team="hr", hitl={"WF-HR-15": cell})
    last = _steps(pack, "wf_hr_15")[-1]
    assert (last["id"], last["type"], last["title"]) == ("s02_approval", "approval", cell)
    rows.append(_row("WF-HR-14#3", "approval", "AgentOS Portal", who="HR xác nhận",
                     team="hr", text="HRBP kiểm tra mẫu phân loại"))
    pack, _ = _build(rows, library, worker=HR, team="hr", hitl={"WF-HR-14": cell})
    assert [s["type"] for s in _steps(pack, "wf_hr_14")] == ["approval"]  # has its own
