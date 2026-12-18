"""#2536 — INC-24.01 handoffs, W1-02 approval and Jira outcomes on the shipped packs."""
from __future__ import annotations

import copy
import json
from functools import cache
from pathlib import Path

import pytest

from services.tests import test_ams_2536_inc241_aegis as inc
from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, _record, compile_workflows, run_golden

TENANT = "long_chau"
W1_01 = inc.GOLDEN / "wf_ams_w1_01.jsonl"
W1_02 = inc.GOLDEN / "wf_ams_w1_02.jsonl"
ASK = "thiếu ảnh lỗi đính kèm (đơn hàng, màn Quản lý phân công); thiếu mã đơn hàng ecom (23 chữ số)"
ORDER = "99001000000000000002411"  # the golden's synthetic order code (case A)


def _w1() -> dict:
    return inc._json(inc.W1)


@cache
def _compiled_w1() -> dict:
    return compile_workflows(_w1(), TENANT)


def _lines(path: Path) -> tuple[str, dict[str, dict]]:
    header, *rows = path.read_text("utf-8").splitlines()
    return header, {c["id"]: c for c in map(json.loads, rows)}


# ── the W1 table is bound into the published step (no KeyError at s00b) ────────────────────────────────────


def test_inc241_is_republished_and_binds_both_required_rows():
    """1.0.1 exists only to bind the newest ``ams_required_fields`` (#2536, CI run_2fa4650676344c86); the compiled
    step carries the shipped rows, so s00b finds exactly one order-code row for INC-24.1."""
    # 1.1.0: + intake block ams_ticket_fields (Monitor card on a MANUAL run) / + khối tiếp nhận (phiếu gắn Monitor lượt tay)
    # 1.2.0: times keep the system offset, isCOD Y/N, assignment_not_found (TADS-68666) / giờ giữ offset, isCOD Y/N, luật không thấy phiếu
    # 1.3.0: paid order with 0 ticket ⇒ not an error + template 11; RSA 403 ⇒ «không có trên hệ thống bán hàng ecom»
    assert inc._wf()["version"] == "1.6.1"
    table = next(t for t in _w1()["tables"] if t["name"] == "ams_required_fields")
    step = next(s for s in inc.compiled()[f"{inc.WF}.{TENANT}"].definition["steps"] if s["id"] == "s00r_required")
    required = step["inputs"]["rows"][0]["required"]
    assert required == table["rows"]  # bound by name from W1, the whole table
    mine = [r for r in required if r["use_case"] == inc.UC]
    assert mine == inc.W1_ROWS
    assert [r["field"] for r in mine].count("order_code") == 1


# ── case D: W1-01 asks the Requester once ───────────────────────────────────────────────────────────────────


def _w1_01_case(cid: str, key: str, *, description: str, attachments: list, comments: list, approvals: list,
                expect: dict) -> dict:
    _, cases = _lines(W1_01)
    case = copy.deepcopy(cases["route_inc241_ams_monitor_hands_to_inc_24_1"])  # INC-24.1 text, Monitor set
    case["id"] = cid
    case["trigger"]["inputs"]["ticket"]["key"] = key
    record = case["mock"]["records"]["jira"][0]
    record["key"] = key
    record["outputs"]["jira_get_issue"].update(key=key, description=description, attachments=attachments,
                                               comments=comments)
    case["approvals"] = approvals
    case["expect"] = {"decisions": {"outputs.s07a_project_key.rows_derived.0.use_case": inc.UC,
                                    "writes_before_approval": 0, **expect},
                      "evidence": case["expect"]["evidence"]}
    return case


def _ask_body(key: str) -> str:
    return (f"[~nvmau02] AMS đã tiếp nhận ticket {key}. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: {ASK}.")


IMAGE = [{"id": "92411", "filename": "phan-cong-mau.png", "mime_type": "image/png", "size": 68}]
ASKED = [{"author": "AMS Bot Mẫu", "created": "2026-12-01T09:05:00.000+0700", "body": _ask_body("TADS-92412")}]
D_CASES = [
    _w1_01_case(
        "d_missing_order_and_image_asks_once", "TADS-92411",
        description="Màn Quản lý phân công RSA Ecom vẫn giao đơn cho sale ecom (mẫu).", attachments=[], comments=[],
        approvals=[{"step_id": "s04_approval", "decision": "approved", "as_user": "approver"}],
        expect={"run.status": "degraded", "outputs.s03_evaluator.verdict.blocked": 1,
                "outputs.s03_evaluator.verdict.by_check.missing_fields": 1,
                "outputs.s03r_required.rows_derived.0.missing_text":
                    "ảnh lỗi đính kèm (đơn hàng, màn Quản lý phân công), mã đơn hàng ecom (23 chữ số)",
                "outputs.s05a_ask_text.rows_derived.0.posted_before": 0,
                "outputs.s05a_ask_text.rows_derived.0.body": _ask_body("TADS-92411"),
                "calls.jira-write.jira_add_comment": 1, "calls.jira-write.jira_update_issue": 0,
                "human_approvals": 1, "steps.s07c_action.status": "skipped",
                "steps.s07e_fields_handoff.status": "skipped"}),
    _w1_01_case(
        "d_next_scan_does_not_ask_again", "TADS-92412",
        description="Màn Quản lý phân công RSA Ecom vẫn giao đơn cho sale ecom (mẫu).", attachments=[],
        comments=ASKED, approvals=[],
        expect={"run.status": "degraded", "outputs.s03_evaluator.verdict.blocked": 1,
                "outputs.s05a_ask_text.rows_derived.0.posted_before": 1,
                "calls.jira-write.jira_add_comment": 0, "human_approvals": 0,
                "steps.s07c_action.status": "skipped", "steps.s07e_fields_handoff.status": "skipped"}),
    _w1_01_case(
        "d_requester_adds_both_hands_to_inc241", "TADS-92412",
        description=f"Mã đơn hàng: {ORDER}. Màn Quản lý phân công RSA Ecom vẫn giao đơn cho sale ecom (mẫu).",
        attachments=IMAGE, comments=ASKED, approvals=[],
        expect={"outputs.s03r_required.rows_derived.0.complete": 1, "outputs.s03_evaluator.verdict.blocked": 0,
                "calls.jira-write.jira_add_comment": 0, "outputs.s07c_action.target_workflow": inc.WF,
                "steps.s07e_fields_handoff.status": "skipped"}),
]


def test_case_d_w1_01_asks_the_requester_once_then_hands_over(tmp_path):
    from services.tests.test_ams_w1_access_confirmation import _model

    header, _ = _lines(W1_01)
    golden = tmp_path / "wf_ams_w1_01.jsonl"
    golden.write_text("\n".join([header, *(json.dumps(c, ensure_ascii=False) for c in D_CASES)]) + "\n",
                      encoding="utf-8")
    code, scores, _ = run_golden(golden, tmp_path / "run", _compiled_w1(), tenant=TENANT,
                                 model=_model)
    failed = {c["id"]: c.get("failed_fields") for c in scores["cases"] if not c["strict"]}
    assert code == 0 and not failed, failed


# ── cases A / B / C: the real INC-24.1 hand-off through W1-02 ───────────────────────────────────────────────


@pytest.fixture(scope="module")
def handoffs(tmp_path_factory):
    _, _, got = inc._run(tmp_path_factory.mktemp("g241flow"))
    return {cid: outputs[inc.HANDOFF]["inputs"] for cid, outputs in got.items() if inc.HANDOFF in outputs}


def _w1_02(sent: dict, *, amendments: dict | None = None, status: str = "0. OPEN") -> tuple[dict, GoldenMocks]:
    """Start the real W1-02 definition and exercise its single human decision."""
    from services.tests.test_s1_w1_pack import _model

    header, cases = _lines(W1_02)
    mocks = GoldenMocks(json.loads(header)["golden_config"]["mock_servers"])
    record = copy.deepcopy(cases["conclusion_run_sets_pl_due_and_responsible_assignee"]["mock"]["records"]["jira"][0])
    issue = record["outputs"]["jira_get_issue"]
    record["key"] = issue["key"] = sent["issue_key"]
    issue.update(monitor_name=sent["monitor"], assignee="nv.previous", reporter="nv.mau24", status=status,
                 summary="Đơn ecom đã thanh toán online vẫn phân công về sale ecom")
    for server in ("jira", "jira-requester-read"):
        mocks.state(server).seed_records([record])
    engine = GoldenEngine(_compiled_w1(), mocks, tenant=TENANT, model=_model)
    started = engine._start({"workflow_id": f"wf_ams_w1_02.{TENANT}", "inputs": {
        **sent, "_handoff": {"parent_run_id": "run_inc241", "step_id": inc.HANDOFF, "requester": "ams.approver",
                             "depth": 1}}}, "finance.lead")
    run = engine.runs[started.json()["run_id"]]
    (approval,) = run["approvals"]
    for server in ("jira-write", "jira-files-write"):  # the Monitor approves before anything is written
        assert not mocks.state(server).stats()["writes"], server
    assert approval["step_id"] in {"s05_approval", "s05c_conclusion_approval"}
    decision = {"status": "approved", "amendments": amendments or {}}
    response = engine._decide(approval["approval_id"], decision, "ams.approver")
    assert response.status_code == 200, response.text
    human_approvals = sum(a.get("decided_by") == "ams.approver" for a in run["approvals"])
    assert human_approvals == 1
    assert run["status"] != "awaiting_approval"
    return run, mocks


def _fields(run: dict) -> dict:
    derived = run["outputs"]["s02e_transform"]["rows_derived"]
    return (derived["records"] if isinstance(derived, dict) else derived)[0]["fields"]


def _calls(mocks: GoldenMocks) -> dict:
    return {**mocks.state("jira-write").stats()["calls"], **mocks.state("jira-files-write").stats()["calls"]}


def test_case_a_assigned_after_push_goes_to_pl12_trungtm7_with_two_images(handoffs):
    sent = handoffs["a_assigned_after_push"]
    assert ORDER in sent["ticket_note"] and "sau giờ đẩy đơn" in sent["ticket_note"]
    run, mocks = _w1_02(sent)
    assert run["status"] == "succeeded", run.get("error")
    assert _calls(mocks) == {"jira-write.jira_add_comment": 1, "jira-write.jira_update_issue": 1,
                             "jira-write.jira_transition": 1, "jira-files-write.jira_add_attachment": 2}
    fields = _fields(run)
    assert fields["assignee"] == {"name": "TrungTM7"}  # ams_team_pic TADS · rsa_ecom_be
    assert fields["customfield_10530"] == [{"id": "31002"}]  # PL1.2 in the mock edit fields
    assert "issuetype" not in fields
    transition = run["outputs"].get("s07kb_transition") or run["outputs"]["s07b_transition"]  # card lane
    assert transition["matched"][0]["id"] == "161"  # 1. Confirm
    assert "s08_reply_handoff" not in run["outputs"]  # no Requester sentence yet (OQ-6)


@pytest.mark.parametrize("case_id", ["b_assigned_before_push", "f_no_ticket"])
def test_no_error_assigns_the_monitor_and_moves_to_testing(handoffs, case_id):
    sent = handoffs[case_id]
    run, mocks = _w1_02(sent)
    assert run["status"] in {"succeeded", "degraded"}
    assert _calls(mocks) == {"jira-write.jira_add_comment": 1, "jira-write.jira_update_issue": 1,
                             "jira-files-write.jira_add_attachment": 2}
    fields = _fields(run)
    assert fields["issuetype"] == {"name": "Support Request"}  # OQ-7
    assert fields["assignee"] == fields["customfield_11114"] == {"name": sent["monitor"]} == {"name": "90005"}
    assert "customfield_10530" not in fields
    _replies_to_w1_04(run, sent)

    inputs = _reply(run)["inputs"]
    assert inputs["keep_status"] is False
    _exercise_auto_reply(case_id, inputs)


class _CiW104Engine(GoldenEngine):
    """Model CI's already enabled policy without calling the human decision endpoint."""

    def _advance(self, run: dict) -> None:
        from services.runtime.approval_auto_rules import AUTO_DECIDER, step_refusal

        super()._advance(run)
        if run["status"] != "awaiting_approval":
            return
        (approval,) = run["approvals"]
        sid = approval["step_id"]
        state = self._state[run["run_id"]]
        assert run["workflow_id"] == f"wf_ams_w1_04.{TENANT}" and sid == "s03_approval"
        assert step_refusal(state["compiled"].definition, sid) is None
        approval.update(status="approved", decided_by=AUTO_DECIDER)
        state["vars"][sid] = {"status": "approved", "decided_by": AUTO_DECIDER}
        _record(run, sid, "succeeded", {"decision": "approved", "decided_by": AUTO_DECIDER})
        state["cursor"] += 1
        run["status"] = "running"
        super()._advance(run)


def _exercise_auto_reply(case_id: str, inputs: dict) -> None:
    """Use the INC-24.01 Jira fixture to replay W1-04 under the existing CI policy."""
    from services.runtime.approval_auto_rules import AUTO_DECIDER

    w1_header, _ = _lines(W1_02)
    mocks = GoldenMocks(json.loads(w1_header)["golden_config"]["mock_servers"])
    record = copy.deepcopy(inc._cases()[case_id]["mock"]["records"]["jira"][0])
    mocks.state("jira").seed_records([record])
    engine = _CiW104Engine(_compiled_w1(), mocks, tenant=TENANT)
    started = engine._start({"workflow_id": f"wf_ams_w1_04.{TENANT}", "inputs": inputs}, "finance.lead")
    run = engine.runs[started.json()["run_id"]]
    assert run["status"] == "succeeded", run.get("error")
    human_approvals = sum(a.get("decided_by") != AUTO_DECIDER for a in run["approvals"])
    assert human_approvals == 0
    assert [a["step_id"] for a in run["approvals"]] == ["s03_approval"]
    calls = _calls(mocks)
    assert calls.get("jira-write.jira_add_comment") == 1
    if inputs["keep_status"]:
        assert calls.get("jira-write.jira_transition", 0) == 0
    else:
        assert calls.get("jira-write.jira_transition") == 3
        assert run["outputs"]["s07b_transition"]["matched"][0]["id"] == "181"


def test_no_error_uses_monitor_amendment_on_the_w1_02_card(handoffs):
    sent = handoffs["s_outside_monitor_no_error"]
    assert sent["assignee_from_monitor"] is True and sent["assignee"] is None
    run, _ = _w1_02(sent, amendments={"monitor": "MonitorMau25"}, status="1. Confirm")
    fields = _fields(run)
    assert fields["assignee"] == fields["customfield_11114"] == {"name": "MonitorMau25"}


def test_monitor_prerequisite_creates_no_card_before_the_conclusion(handoffs):
    assert "k_no_monitor" not in handoffs  # the chosen Monitor has no Jira email: no lookup, no card
    # A completed lookup, with the Monitor AMS picked on W1-01's first card, has only the conclusion card.
    run, _ = _w1_02(handoffs["a_assigned_after_push"])
    assert len(run["approvals"]) == 1


@pytest.mark.parametrize("case_id", ["r_missing_order_and_image", "p_order_fields_missing", "l_push_time_missing",
                                     "g_many_tickets_no_match"])
def test_missing_information_asks_the_requester_after_one_w1_02_approval(handoffs, case_id):
    sent = handoffs[case_id]
    run, mocks = _w1_02(sent)
    assert sent["reply_only"] is True and sent["confirmed"] is False
    reply = _reply(run)["inputs"]
    assert reply["keep_status"] is True
    assert reply["reply_body"] == sent["reply_text"]
    assert reply["reply_body"].startswith("AMS đã tiếp nhận yêu cầu. Nhờ [~nv.mau24] bổ sung giúp em ")
    assert all(word not in reply["reply_body"] for word in ("Dear", "Bước", "assignment", "W1-02"))
    assert "jira-write.jira_transition" not in _calls(mocks)
    _exercise_auto_reply(case_id, reply)


def test_every_other_conclusion_waits_for_exactly_one_w1_02_decision(handoffs):
    covered = {"a_assigned_after_push", "b_assigned_before_push", "f_no_ticket", "i_rsa_403",
               "s_outside_monitor_no_error", "r_missing_order_and_image",
               "p_order_fields_missing", "l_push_time_missing", "g_many_tickets_no_match"}
    for cid, sent in handoffs.items():
        if cid not in covered:
            _w1_02(sent)


def test_case_c_order_not_found_goes_back_to_the_requester(handoffs):
    sent = handoffs["i_rsa_403"]
    assert sent["reply_result"] == "Đơn 99001000000000000002209 không có trên hệ thống bán hàng ecom."  # 1.3.0: 403 OMSAPI:00602
    assert "đơn không có trên hệ thống bán hàng ecom" in sent["ticket_note"]
    assert "lỗi" not in sent["reply_result"] + sent["reply_cause"]  # not a system error / không phải lỗi hệ thống
    run, mocks = _w1_02(sent)
    assert run["status"] == "degraded"  # confirmed false ⇒ no transition
    assert _calls(mocks) == {"jira-write.jira_add_comment": 1, "jira-write.jira_update_issue": 1}
    fields = _fields(run)
    assert fields["assignee"] == {"name": "nv.mau24"}  # the ticket's creator (INC-14.1 AD-21)
    assert "customfield_10530" not in fields and "issuetype" not in fields
    _replies_to_w1_04(run, sent)


def test_case_e_no_ticket_of_a_paid_order_is_not_an_error_and_says_done(handoffs):
    """1.3.0 (owner 11/12, rule 1): paid / pushed order with 0 ticket on Quản lý phân công ⇒ not an error;
    W1-02 turns the ticket into a Support Request and comments AMS template 11 tagging the reporter.
    / Đơn đã thanh toán, không có phiếu phân công ⇒ không lỗi, đổi Support Request, phản hồi mẫu 11."""
    sent = handoffs["f_no_ticket"]
    assert "không lỗi phân công" in sent["ticket_note"]
    assert "không có phiếu phân công nào của đơn" in sent["ticket_note"]
    assert sent["reply_text"] == "Yêu cầu đã được hỗ trợ hoàn tất. Nhờ [~nv.mau24] kiểm tra lại giúp em nhé."
    run, _ = _w1_02(sent)
    reply = _reply(run)
    assert reply["inputs"]["reply_body"] == sent["reply_text"]
    for word in ("Bước", "assignment", "phiếu phân công"):  # reads as a person, no step names / codes
        assert word not in sent["reply_text"]


def _reply(run: dict) -> dict:
    return run["outputs"].get("s08k_reply_handoff") or run["outputs"]["s08_reply_handoff"]


def _replies_to_w1_04(run: dict, sent: dict) -> None:
    from services.runtime.triggers.targets import check_declared_inputs

    reply = _reply(run)
    assert reply["target_workflow"] == f"wf_ams_w1_04.{TENANT}"
    assert (reply["inputs"]["result"], reply["inputs"]["cause"], reply["inputs"]["requester_action"]) == (
        sent["reply_result"], sent["reply_cause"], sent["reply_action"])
    w1_04 = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_04")["definition"]
    check_declared_inputs(w1_04, {k: v for k, v in reply["inputs"].items() if v is not None})
