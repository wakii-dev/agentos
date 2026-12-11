"""#2536 — INC-24.1 end to end offline: W1-01 → wf_ams_inc_24_1 1.0.1 → W1-02 (→ W1-04) on the shipped packs.

The owner stopped the CI test (no valid Jira PAT for the Monitor); this file walks the same chain the tester will
run on CI, on the fake golden engine with the mock MCP fixtures (no DB, no Jira, no CI):

* table binding — the compiled ``s00r_required`` carries the shipped W1 ``ams_required_fields`` rows, the two
  INC-24.1 rows included (the CI ``KeyError`` of s00b came from a version bound to a table without them);
* case D — an INC-24.1 ticket without order code and image: W1-01 asks the Requester ONCE, the next scan does not
  ask again, and once the Requester adds both the ticket goes to ``wf_ams_inc_24_1``;
* cases A / B / C — the REAL hand-off of the INC-24.1 golden cases ``a_assigned_after_push`` (assigned after push
  ⇒ PL1.2 · TrungTM7 + 2 images), ``b_assigned_before_push`` (no error ⇒ Support Request + reply) and
  ``i_rsa_403`` (order not found ⇒ back to the Requester) run through W1-02: nothing is written before the
  Monitor's card is approved, then exactly the comment / fields / transition / attachments of the conclusion, and
  the reply goes to W1-04 with inputs W1-04 declares.

Tests only (no logic change). Texts and codes are synthetic. Red when reverted: each assertion names the rule.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.tests import test_ams_2536_inc241_aegis as inc
from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows, run_golden

TENANT = "long_chau"
W1_01 = inc.GOLDEN / "wf_ams_w1_01.jsonl"
W1_02 = inc.GOLDEN / "wf_ams_w1_02.jsonl"
ASK = "thiếu ảnh lỗi đính kèm (đơn hàng, màn Quản lý phân công); thiếu mã đơn hàng ecom (23 chữ số)"
ORDER = "99001000000000000002411"  # the golden's synthetic order code (case A)


def _w1() -> dict:
    return inc._json(inc.W1)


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
    assert inc._wf()["version"] == "1.3.0"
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
    code, scores, _ = run_golden(golden, tmp_path / "run", compile_workflows(_w1(), TENANT), tenant=TENANT,
                                 model=_model)
    failed = {c["id"]: c.get("failed_fields") for c in scores["cases"] if not c["strict"]}
    assert code == 0 and not failed, failed


# ── cases A / B / C: the real INC-24.1 hand-off through W1-02 ───────────────────────────────────────────────


@pytest.fixture(scope="module")
def handoffs(tmp_path_factory):
    _, _, got = inc._run(tmp_path_factory.mktemp("g241flow"))
    return {cid: got[cid][inc.HANDOFF]["inputs"] for cid in ("a_assigned_after_push", "b_assigned_before_push",
                                                            "i_rsa_403", "f_no_ticket")}


def _w1_02(sent: dict) -> tuple[dict, GoldenMocks]:
    """Run W1-02 on ``sent`` as the INC-24.1 run would start it; approve the Monitor's card."""
    from services.tests.test_s1_w1_pack import _model

    header, cases = _lines(W1_02)
    mocks = GoldenMocks(json.loads(header)["golden_config"]["mock_servers"])
    record = copy.deepcopy(cases["conclusion_run_sets_pl_due_and_responsible_assignee"]["mock"]["records"]["jira"][0])
    issue = record["outputs"]["jira_get_issue"]
    record["key"] = issue["key"] = sent["issue_key"]
    issue.update(monitor_name=sent["monitor"], assignee=sent["monitor"], reporter="nv.mau24",
                 summary="Đơn ecom đã thanh toán online vẫn phân công về sale ecom")
    for server in ("jira", "jira-requester-read"):
        mocks.state(server).seed_records([record])
    engine = GoldenEngine(compile_workflows(_w1(), TENANT), mocks, tenant=TENANT, model=_model)
    started = engine._start({"workflow_id": f"wf_ams_w1_02.{TENANT}", "inputs": {
        **sent, "_handoff": {"parent_run_id": "run_inc241", "step_id": inc.HANDOFF, "requester": "ams.approver",
                             "depth": 1}}}, "finance.lead")
    run = engine.runs[started.json()["run_id"]]
    (approval,) = run["approvals"]
    for server in ("jira-write", "jira-files-write"):  # the Monitor approves before anything is written
        assert not mocks.state(server).stats()["writes"], server
    assert engine._decide(approval["approval_id"], {"status": "approved"}, "ams.approver").status_code == 200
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


def test_case_b_no_error_becomes_a_support_request_and_replies(handoffs):
    sent = handoffs["b_assigned_before_push"]
    run, mocks = _w1_02(sent)
    assert run["status"] == "degraded"  # no PL / team ⇒ status kept (W1-02 design, as no_error_conclusion_*)
    assert _calls(mocks) == {"jira-write.jira_add_comment": 1, "jira-write.jira_update_issue": 1,
                             "jira-files-write.jira_add_attachment": 2}
    fields = _fields(run)
    assert fields["issuetype"] == {"name": "Support Request"}  # OQ-7
    assert "assignee" not in fields and "customfield_10530" not in fields
    _replies_to_w1_04(run, sent)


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
    run, mocks = _w1_02(sent)
    assert run["status"] == "degraded"  # no PL / team ⇒ status kept
    calls = _calls(mocks)
    assert calls.get("jira-write.jira_add_comment") == 1 and "jira-write.jira_transition" not in calls
    fields = _fields(run)
    assert fields["issuetype"] == {"name": "Support Request"}
    assert "customfield_10530" not in fields
    reply = run["outputs"]["s08_reply_handoff"]
    assert reply["inputs"]["reply_body"] == sent["reply_text"]
    for word in ("Bước", "assignment", "phiếu phân công"):  # reads as a person, no step names / codes
        assert word not in sent["reply_text"]


def _replies_to_w1_04(run: dict, sent: dict) -> None:
    from services.runtime.triggers.targets import check_declared_inputs

    reply = run["outputs"]["s08_reply_handoff"]
    assert reply["target_workflow"] == f"wf_ams_w1_04.{TENANT}"
    assert (reply["inputs"]["result"], reply["inputs"]["cause"], reply["inputs"]["requester_action"]) == (
        sent["reply_result"], sent["reply_cause"], sent["reply_action"])
    w1_04 = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_04")["definition"]
    check_declared_inputs(w1_04, {k: v for k, v in reply["inputs"].items() if v is not None})
