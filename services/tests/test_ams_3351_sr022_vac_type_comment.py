"""#3351 SR-02.2 VAC (VADS-35845 / VADS-35849): Type về Support Request ở cả Bước 5 và Bước 8, comment chỉ dùng CTKM mới
nhất theo mẫu, câu nhờ Requester sửa phiếu (CTKM không tồn tại / thiếu CTKM / lệch mã đơn).

Gốc (đã tái hiện trên CI, run_673032d6856b481d và run_698207b5900a478b, DB đọc-chỉ):
* 1a ``s03e_handoff`` không truyền ``issue_type_to`` (W1-02 run_0128fd8986f044a7: inputs ``issue_type_to=None``) và nhánh Bước 8
  đi lane W1-04 (``s03f_reply_handoff``) mà W1-04 không có ô Type ⇒ ticket vẫn Incident.
* 1b ``ticket_note`` ghép nguyên Mô tả (còn KM-1126-9999) và W1-02 tự viết đoạn tóm tắt ⇒ mã cũ còn trong comment.
* 1d ``s00l_line_values.order_all`` = [..914, ..915] (mã Tiêu đề + mã SO) ⇒ coi 2 đơn, không có luật lệch mã.

Mỗi hành vi có mutant riêng: pack với đúng một chỗ sửa bị gỡ ⇒ ca thật (golden hoặc lượt chạy thật trên fake engine) đỏ.
Dữ liệu = phiếu thật của hai lượt trên (tên người thay bằng tên giả, mã đơn / mã KM giữ nguyên). Offline, không DB.
"""
from __future__ import annotations

import asyncio
import json
import re

import pandas as pd
import pytest

from services.tests._golden_fake_agent_comments import LEDGER_STORE, Ledger
from services.tests.test_ams_2087_sr022_vac_pack import (
    GOLDEN, ORDER_SERVER, PROMO_SERVER, TENANT, W1, W2, WF, GoldenEngine, GoldenMocks, _failing, _load, _mutant, _platform_evidence_filenames,
    _steps, _wf, compile_workflows)

PROMO_TOOL_OK = "KM-1126-0029"          # có thật trên Promotion Thuốc, đang áp trên đơn …914
PROMO_BAD = "KM-1126-9999"              # mã Description của VADS-35845 / 35849: không tồn tại (HTTP 200, code null)
ORDER_A, ORDER_B, ORDER_C = "58002486461795769764914", "58002486461795769764915", "58002613731795850222234"
HEAD = "Dear [~31184], chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và chỉnh sửa/bổ sung lên Description các thông tin như sau:\n"
MISMATCH = f"Thông tin mã đơn hàng chưa khớp ở Tiêu đề ({ORDER_B}) và Description ({ORDER_A})"
BASE = {"attachments": [], "labels": [], "links": [], "status": "0. OPEN", "reporter": "Reporter Mau", "reporter_name": "31184",
        "monitor": "Monitor Mau", "monitor_name": "39668", "monitor_email": "monitor.mau@mock.example", "issuetype": "Incident"}


def _desc(so: str, km: str) -> str:
    body = f"Nhờ AMS kiểm tra giúp vì sao đơn này không chọn được khuyến mãi{(' ' + km) if km else ''}."
    return f" \r\n||Shop|58002|\r\n||SO/Chứng từ|{so}|\r\n||Mô tả|{body}|\r\n||Người báo|Shop 58002|"


def run_ticket(summary, description, comments=(), ledger=(), pack=None, key="VADS-35849", order=ORDER_A):
    """Chạy thật workflow trên fake engine (mock đơn / khuyến mãi của nền tảng) cho một phiếu."""
    issue = dict(BASE, key=key, summary=summary, description=description, comments=list(comments))
    mocks = GoldenMocks({"jira-requester-read": "http://mcp-mock-jira-requester-read.agentos.svc.cluster.local:8000",
                         ORDER_SERVER: f"http://mcp-mock-{ORDER_SERVER}.agentos.svc.cluster.local:8000",
                         PROMO_SERVER: f"http://mcp-mock-{PROMO_SERVER}.agentos.svc.cluster.local:8000"})
    mocks.state("jira-requester-read").seed_records([{"key": key, "outputs": {"jira_get_issue": issue}}])
    mocks.states[LEDGER_STORE] = Ledger(list(ledger), tenant=TENANT)
    engine = GoldenEngine(compile_workflows(pack or _load(W2), TENANT), mocks, tenant=TENANT)
    with _platform_evidence_filenames():
        r = engine._start({"workflow_id": f"{WF}.{TENANT}", "inputs": {"issue_key": key, "issue_type": "Incident", "order_code": order,
                                                                       "project_key": "VADS"}}, "finance.lead")
    assert r.status_code == 200, r.text
    run = engine.runs[r.json()["run_id"]]
    run["order_calls"] = sum(mocks.state(ORDER_SERVER).stats()["calls"].values())
    run["promo_calls"] = sum(mocks.state(PROMO_SERVER).stats()["calls"].values())
    return run


def row(run, step):
    t = run["outputs"][step]["rows_derived"]
    return (t["records"] if isinstance(t, dict) else t)[0]


def handoff(run):
    return (run["outputs"].get("s03e_handoff") or {}).get("inputs") or {}


# ----------------------------------------------------------------------------------------- phiếu thật (đã che tên)
def _bot_row(created, key="VADS-35845"):
    return {"tenant_id": TENANT, "tool_name": "jira_add_comment", "status": "succeeded", "server_key": "jira-write",
            "request_redacted": {"issue_key": key}, "response_redacted": {"id": created, "created": created}}


def _35845(new_km=PROMO_TOOL_OK):
    """VADS-35845 sau khi Requester sửa CTKM: Description còn KM-1126-9999, bot đã hỏi lại 2 lần, comment cuối đổi mã."""
    comments = [
        {"author": "Monitor Mau", "author_name": "39668", "created": "2026-12-17T17:01:23.726+0700",
         "body": "[~31184] AMS đã tiếp nhận ticket VADS-35845. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: ghi một mã đơn tiêm chủng (23 chữ số) "
                 "ở dòng SO/Chứng từ hoặc cùng dòng với nhãn Mã đơn."},
        {"author": "Reporter Mau", "author_name": "66096", "created": "2026-12-17T17:05:34.640+0700", "body": f"{ORDER_A}\r\nChị gửi nha "},
        {"author": "Monitor Mau", "author_name": "39668", "created": "2026-12-17T17:07:06.608+0700",
         "body": f"Chào anh/chị [~31184],\nKết quả: AMS chưa tìm thấy chương trình khuyến mãi {PROMO_BAD} trên hệ thống khuyến mãi.\n"
                 f"Nguyên nhân: Hệ thống khuyến mãi không có mã này.\n\nAnh/chị vui lòng kiểm tra lại mã khuyến mãi {PROMO_BAD}."},
        {"author": "Reporter Mau", "author_name": "66096", "created": "2026-12-17T17:09:57.417+0700", "body": f"{new_km}\r\nChị chỉnh lại CTKM nha "}]
    ledger = [_bot_row("2026-12-17T17:01:23.726+0700"), _bot_row("2026-12-17T17:07:06.608+0700")]
    return dict(summary="[AI TEST] Check thông tin khuyến mãi trên đơn hàng - E2E #2571 (chat trước bộ quét)", description=_desc(" ", PROMO_BAD),
                comments=comments, ledger=ledger, key="VADS-35845")


def _35849():
    """VADS-35849: tiêu đề …915, Description (SO) …914, CTKM không tồn tại."""
    return dict(summary=f"[AI TEST] Check thông tin khuyến mãi trên đơn hàng {ORDER_B}", description=_desc(ORDER_A, PROMO_BAD), key="VADS-35849")


# ----------------------------------------------------------------------------------------- (a) Type, (b) không còn W1-04
def test_every_conclusion_reaches_w1_02_with_issue_type_to_and_the_golden_pins_it():
    pack = _load(W2)
    steps = _steps()
    hand = [s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in hand] == ["s03e_handoff"]
    inputs = hand[0]["params"]["handoff_inputs"]
    assert inputs["issue_type_to"] == "${s03d_ticket_text.rows_derived.0.issue_type_to}"
    assert next(d for d in steps["s03d_ticket_text"]["params"]["derivations"] if d["as"] == "issue_type_to")["expr"] == "'Support Request'"
    cases = [json.loads(ln) for ln in GOLDEN.read_text("utf-8").splitlines()[1:]]
    via = [c for c in cases if c["expect"]["decisions"].get("outputs.s03e_handoff.target_workflow") == "wf_ams_w1_02"]
    assert len(via) >= 20 and all(c["expect"]["decisions"].get("outputs.s03e_handoff.inputs.issue_type_to") == "Support Request" for c in via)
    # đỏ khi gỡ: bỏ issue_type_to khỏi handoff ⇒ mọi ca có handoff đỏ
    mutant = json.loads(json.dumps(pack))
    step = next(s for s in _wf(mutant)["definition"]["steps"] if s["id"] == "s03e_handoff")
    del step["params"]["handoff_inputs"]["issue_type_to"]
    ids = [c["id"] for c in via if c["id"].startswith("vac_3351_")]
    assert ids and _failing(mutant, ids) == set(ids)


def test_no_lane_to_w1_04_is_left_and_the_requester_reply_goes_through_w1_02():
    steps = _steps()
    assert "s03f_reply_handoff" not in steps
    assert "wf_ams_w1_04" not in json.dumps(_wf(_load(W2))["definition"], ensure_ascii=False)
    assert steps["s03e_handoff"]["params"]["allowed_targets"] == ["wf_ams_w1_02"]
    lane = next(d for d in steps["s03b_ticket_lane"]["params"]["derivations"] if d["as"] == "lane")["expr"]
    assert set(re.findall(r"'(stop|ask|w1_02|w1_04)'", lane)) == {"stop", "ask", "w1_02"}
    assert steps["s03e_handoff"]["guard"] == "s03d_ticket_text.rows_derived.0.handoff_ready == 1"
    assert "unless" not in steps["s03e_handoff"]["degrade_when_skipped"]


def test_a_conclusion_for_the_project_team_and_a_request_to_the_requester_both_carry_the_type():
    for ticket in (_35845(), _35849()):
        run = run_ticket(**ticket)
        got = handoff(run)
        assert run["outputs"]["s03e_handoff"]["target_workflow"] == "wf_ams_w1_02" and got["issue_type_to"] == "Support Request"
        assert got["issue_type"] == "Incident"  # loại hiện tại giữ nguyên làm đầu vào; W1-02 ghi khi khác loại đích
        assert "s03f_reply_handoff" not in run["outputs"] or not run["outputs"]["s03f_reply_handoff"].get("target_workflow")


# ----------------------------------------------------------------------------------------- 1b: chỉ CTKM mới nhất
EXPECTED_1B = (
    "Dear {assignee}, Reporter cần kiểm tra: Nhờ AMS kiểm tra giúp vì sao đơn này không chọn được khuyến mãi " + PROMO_TOOL_OK + ".\n"
    f"Thông tin đơn: {ORDER_A}, 27/11/2026 15:56:04, chưa hoàn tất, 42118, chưa có\n"
    f"CTKM cần kiểm tra (user cung cấp): {PROMO_TOOL_OK}, có trên đơn và còn hiệu lực lúc tạo đơn\n"
    f"CTKM đối chiếu (hiện có trên đơn): {PROMO_TOOL_OK}, có trên đơn và còn hiệu lực lúc tạo đơn")


def test_1b_the_new_km_of_the_comment_is_the_only_km_of_the_whole_comment_in_the_template():
    run = run_ticket(**_35845(), order=ORDER_A)
    facts = row(run, "s00b_ticket_facts")
    assert facts["km_all"] == [PROMO_TOOL_OK] and PROMO_BAD in facts["request_text"]   # mã mới đã thắng, Mô tả vẫn còn mã cũ
    comment = handoff(run)["team_comment"]
    assert comment == EXPECTED_1B and PROMO_BAD not in comment
    assert handoff(run)["pl"] == "Vaccine" and handoff(run)["assignee_team"] == "rsa_vaccine" and "ticket_note" not in handoff(run)


def test_1b_red_when_the_request_text_keeps_the_old_code():
    pack = _mutant("s00b_ticket_facts", "request_clean", "if len(col['req_old']) > 0 else cell_text(col['request_text'])",
                   "if False else cell_text(col['request_text'])")
    comment = handoff(run_ticket(**_35845(), pack=pack))["team_comment"]
    assert PROMO_BAD in comment


# #3356 (E2E VADS-35858, run_547cf6099fc44afb): SO đủ, Description KM-1126-9999 ⇒ CHÍNH UC hỏi 1c (W1-01 không thay mã nên
# s00l superseded rỗng); Requester trả lời bằng comment mã mới ⇒ chỉ mã của comment người mới nhất được kiểm.
ASK_1C = ("Dear [~31184], mã CTKM cung cấp không tồn tại, nhờ anh/chị kiểm tra và chỉnh sửa/bổ sung đầy đủ lên Description giúp em.")


def _35858(*later):
    comments = [{"author": "Monitor Mau", "author_name": "39668", "created": "2026-12-18T00:52:11.100+0700", "body": ASK_1C},
                {"author": "Reporter Mau", "author_name": "31184", "created": "2026-12-18T00:56:12.862+0700",
                 "body": f"{PROMO_TOOL_OK}\nChị chỉnh lại CTKM nha"}, *later]
    return dict(summary="[AI TEST] Check thông tin khuyến mãi trên đơn hàng - E2E #3351 C1", description=_desc(ORDER_A, PROMO_BAD),
                comments=comments, ledger=[_bot_row("2026-12-18T00:52:11.100+0700", "VADS-35858")], key="VADS-35858")


def test_3356_a_km_the_requester_comments_after_the_1c_ask_replaces_the_km_of_the_description():
    run = run_ticket(**_35858())
    facts = row(run, "s00b_ticket_facts")
    assert facts["km_cmt"] == [PROMO_TOOL_OK] and facts["km_all"] == [PROMO_TOOL_OK] and facts["promo_asked"] == [PROMO_TOOL_OK]
    assert handoff(run)["team_comment"] == EXPECTED_1B and handoff(run).get("reply_only") in (None, False, "", 0)


def test_3356_the_latest_human_comment_with_a_km_wins_and_a_bot_comment_never_counts():
    later = [{"author": "Monitor Mau", "author_name": "39668", "created": "2026-12-18T01:10:00.000+0700",
              "body": f"Chào anh/chị, AMS chưa tìm thấy {PROMO_BAD}."},
             {"author": "Reporter Mau", "author_name": "31184", "created": "2026-12-18T01:12:00.000+0700", "body": "em bổ sung thêm ảnh"}]
    t = _35858(*later)
    t["ledger"] = t["ledger"] + [_bot_row("2026-12-18T01:10:00.000+0700", "VADS-35858")]
    facts = row(run_ticket(**t), "s00b_ticket_facts")
    assert facts["km_cmt"] == [PROMO_TOOL_OK] and facts["km_all"] == [PROMO_TOOL_OK]


def test_3356_a_malformed_km_left_in_the_description_is_not_reported_once_a_comment_gives_a_valid_one():
    t = _35858()
    t["description"] = _desc(ORDER_A, "KM1126-9999")      # sai dạng (thiếu gạch) ⇒ trước đây «chưa được tra» dù comment đã sửa
    facts = row(run_ticket(**t), "s00b_ticket_facts")
    assert facts["promo_asked"] == [PROMO_TOOL_OK] and facts["promo_malformed"] == [] and facts["km_missing"] == 0
    pack = _mutant("s00b_ticket_facts", "km_any", "col['km_scan']", "col['km_text']")
    assert row(run_ticket(**t, pack=pack), "s00b_ticket_facts")["promo_malformed"] != []


def test_3356_no_comment_with_a_valid_km_keeps_the_description_scan():
    t = _35858()
    t["comments"][1]["body"] = "KM 1226 0033 chị chỉnh lại nha"   # sai dạng ⇒ không có mã hợp lệ trong comment
    facts = row(run_ticket(**t), "s00b_ticket_facts")
    assert facts["km_cmt"] == [] and facts["promo_asked"] == [PROMO_BAD]


def test_3356_red_when_the_comment_km_does_not_win():
    pack = _mutant("s00b_ticket_facts", "km_all", "col['km_scan']", "col['km_text']")
    run = run_ticket(**_35858(), pack=pack)
    assert row(run, "s00b_ticket_facts")["km_all"] == [PROMO_BAD, PROMO_TOOL_OK]
    assert "team_comment" not in handoff(run) or handoff(run)["team_comment"] != EXPECTED_1B


def test_1b_w1_02_writes_the_team_comment_verbatim_and_swaps_the_placeholder_for_the_tag_of_the_assignee():
    wf = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_02")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s04e_comment_text")
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    data = {"assignee": "thanhtv", "assignee_placeholder": "{assignee}", "old_body": "đoạn tóm tắt của mô hình", "team_comment": EXPECTED_1B,
            "uc_note": "", "nc_text": "", "no_conclusion": "", "existing_comments": [], "reply_text": ""}
    out = asyncio.run(derive_column.execute(json.loads(json.dumps(step["params"])), pd.DataFrame([data]), OpContext(expr=ExprEngine())))
    body = out.to_dict("records")[0]["comment_body"]
    assert body == EXPECTED_1B.replace("{assignee}", "[~thanhtv]") and body.startswith("Dear [~thanhtv], Reporter cần kiểm tra:")
    assert "tóm tắt của mô hình" not in body


# ----------------------------------------------------------------------------------------- 1c / 1d: nhờ Requester sửa phiếu
def test_1c_only_a_km_that_does_not_exist_is_the_exact_sentence():
    run = run_ticket(summary=f"Check KM đơn {ORDER_A}", description=_desc(ORDER_A, PROMO_BAD), key="VADS-35850")
    got = handoff(run)
    assert got["team_comment"] == ("Dear [~31184], mã CTKM cung cấp không tồn tại, nhờ anh/chị kiểm tra và chỉnh sửa/bổ sung đầy đủ lên Description giúp em.")
    assert (got["assignee"], got["confirmed"], got["pl"], got["assignee_team"], got["issue_type_to"]) == ("39668", False, "", "", "Support Request")
    assert row(run, "s03d_ticket_text")["lane"] == "ask" and run["order_calls"] == 1 and run["promo_calls"] >= 1


def test_1d_the_clone_of_35849_is_one_comment_of_two_lines_and_never_two_orders():
    run = run_ticket(**_35849())
    facts = row(run, "s00b_ticket_facts")
    assert (facts["order_mismatch"], facts["pre_stop"], facts["summary_order_codes"], facts["desc_order_codes"]) == (1, "order_mismatch", [ORDER_B], [ORDER_A])
    assert run["order_calls"] == 0 and run["promo_calls"] == 1     # không tra đơn nào, VẪN tra mã CTKM (để biết «không tồn tại»)
    assert handoff(run)["team_comment"] == HEAD + f"1) {MISMATCH}\n2) Chương trình khuyến mãi không tồn tại"
    assert run["outputs"]["s03e_handoff"]["target_workflow"] == "wf_ams_w1_02" and "s03f_reply_handoff" not in run["outputs"]
    assert row(run, "s03d_ticket_text")["lane"] == "ask" and row(run, "s00b_ticket_facts")["pre_stop"] == "order_mismatch"


def test_1d_red_when_the_mismatch_rule_is_removed_the_two_orders_come_back():
    pack = _mutant("s00b_ticket_facts", "order_mismatch", "== 0 and len(col['comment_order_codes']) == 0 else 0", "== 0 and False else 0")
    run = run_ticket(**_35849(), pack=pack)
    assert run["order_calls"] == 2 and "chưa khớp" not in (handoff(run).get("team_comment") or "")


def test_a_mismatch_and_a_missing_km_are_one_comment_of_two_numbered_lines_and_a_clean_line_is_not_printed():
    run = run_ticket(summary=f"Check KM đơn {ORDER_B}", description=_desc(ORDER_A, ""), key="VADS-35851")
    assert handoff(run)["team_comment"] == HEAD + f"1) {MISMATCH}\n2) Thiếu thông tin Mã CTKM"
    assert run["order_calls"] == 0 and run["promo_calls"] == 0


def test_red_when_a_missing_km_is_taken_for_optional_again():
    pack = _mutant("s00b_ticket_facts", "km_missing", "1 if len(col['promo_asked']) == 0 and", "0 if len(col['promo_asked']) == 0 and")
    run = run_ticket(summary=f"Check KM đơn {ORDER_B}", description=_desc(ORDER_A, ""), key="VADS-35851", pack=pack)
    assert handoff(run)["team_comment"] == HEAD + f"1) {MISMATCH}"


def test_a_missing_km_alone_asks_for_it_and_the_order_is_not_judged():
    run = run_ticket(summary=f"Check KM đơn {ORDER_A}", description=_desc(ORDER_A, ""), key="VADS-35854")
    assert handoff(run)["team_comment"] == HEAD + "1) Thiếu thông tin Mã CTKM"
    assert handoff(run)["pl"] == "" and handoff(run)["confirmed"] is False


def test_an_order_that_does_not_exist_is_named_with_its_code_and_listed_before_the_km_lines():
    gone = "58002999991799999999999"
    run = run_ticket(summary=f"Check KM đơn {gone}", description=_desc(gone, PROMO_TOOL_OK), key="VADS-35852", order=gone)
    assert handoff(run)["team_comment"] == HEAD + f"1) Đơn hàng {gone} không tồn tại"


def test_only_some_of_the_km_do_not_exist_the_line_names_them():
    run = run_ticket(summary=f"Check KM đơn {ORDER_A}", description=_desc(ORDER_A, f"{PROMO_TOOL_OK}, {PROMO_BAD}"), key="VADS-35855")
    assert handoff(run)["team_comment"] == HEAD + f"1) Chương trình khuyến mãi {PROMO_BAD} không tồn tại"


# ----------------------------------------------------------------------------------------- lệch mã: những chỗ KHÔNG phải lệch
def test_a_title_code_that_is_in_the_description_is_a_ticket_of_two_orders_not_a_mismatch():
    run = run_ticket(summary=f"Check KM đơn {ORDER_C}", description=_desc(ORDER_A, PROMO_TOOL_OK) + f"\r\n{ORDER_C}", key="VADS-35853")
    facts = row(run, "s00b_ticket_facts")
    assert facts["order_mismatch"] == 0 and facts["codes"] == [ORDER_A, ORDER_C] and run["order_calls"] == 2
    comment = handoff(run)["team_comment"]
    assert comment.count("Thông tin đơn: ") == 2 and "Đơn …764914: CTKM cần kiểm tra" in comment and "Đơn …222234: CTKM đối chiếu" in comment


def test_a_description_with_one_code_and_a_title_without_a_code_is_as_before():
    run = run_ticket(summary="Check KM", description=_desc(ORDER_A, PROMO_TOOL_OK), key="VADS-35856")
    assert row(run, "s00b_ticket_facts")["order_mismatch"] == 0 and run["order_calls"] == 1


def test_a_requester_comment_that_names_a_code_ends_the_mismatch_and_only_that_code_is_looked_up():
    comment = [{"author": "Reporter Mau", "author_name": "66096", "created": "2026-12-17T17:05:34.640+0700", "body": f"Đúng là đơn {ORDER_A} ạ"}]
    ticket = dict(summary=f"Check KM đơn {ORDER_C}", description=_desc(ORDER_A, PROMO_TOOL_OK), comments=comment, key="VADS-35857")
    run = run_ticket(**ticket)
    facts = row(run, "s00b_ticket_facts")
    assert (facts["order_mismatch"], facts["comment_settles"], facts["pre_stop"], facts["codes"]) == (0, 1, "", [ORDER_A])
    assert run["order_calls"] == 1 and "…222234" not in handoff(run)["team_comment"] and handoff(run)["team_comment"].count("Thông tin đơn: ") == 1
    # red when the comment no longer narrows the codes: the rejected title code is looked up again
    pack = _mutant("s00b_ticket_facts", "codes", "col['comment_order_codes'][:3] if col['comment_settles'] == 1 else ", "")
    assert run_ticket(**ticket, pack=pack)["order_calls"] == 2


def test_the_requester_editing_the_ticket_after_an_ask_changes_the_version_so_the_next_conclusion_is_not_deduped():
    """P3-3: :conclusion is the item key of the ask card and of the later conclusion; item_version (content) must move on a requester edit."""
    before = run_ticket(**_35849())
    edited = dict(_35849(), description=_desc(ORDER_B, PROMO_TOOL_OK))
    after = run_ticket(**edited)
    assert row(before, "s00v_requester_version")["version"] != row(after, "s00v_requester_version")["version"]
    comment = [{"author": "Reporter Mau", "author_name": "66096", "created": "2026-12-17T18:10:00.000+0700", "body": f"Đúng là đơn {ORDER_A} ạ"}]
    assert row(run_ticket(**dict(_35849(), comments=comment)), "s00v_requester_version")["version"] != row(before, "s00v_requester_version")["version"]
    assert _steps()["s03e_handoff"]["params"]["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    # red when the version ignores the content
    pack = json.loads(json.dumps(_load(W2)))
    step = next(x for x in _wf(pack)["definition"]["steps"] if x["id"] == "s00v_requester_version")
    step["params"]["mode"] = "constant"
    try:
        same = row(run_ticket(**_35849(), pack=pack), "s00v_requester_version")["version"] == row(run_ticket(**edited, pack=pack), "s00v_requester_version")["version"]
    except Exception:  # an unknown mode fails loud: also red
        same = True
    assert same


def test_the_code_that_the_requester_replaced_after_the_bot_asked_is_not_a_mismatch_again():
    """Bot đã nêu cả hai mã lệch, Requester trả lời một mã mới ⇒ hai mã cũ bị thay (s00l superseded), không lệch lại."""
    asked = ("Chào anh/chị [~31184], chưa đủ cơ sở để kiểm tra:\n1) Thông tin mã đơn hàng chưa khớp ở Tiêu đề (" + ORDER_B + ") và Description ("
             + ORDER_A + ")")
    comments = [{"author": "Monitor Mau", "author_name": "39668", "created": "2026-12-17T18:00:00.000+0700", "body": asked},
                {"author": "Reporter Mau", "author_name": "66096", "created": "2026-12-17T18:10:00.000+0700", "body": f"Đúng là đơn {ORDER_C} ạ"}]
    ledger = [dict(_bot_row("2026-12-17T18:00:00.000+0700"), request_redacted={"issue_key": "VADS-35849"})]
    run = run_ticket(**dict(_35849(), comments=comments, ledger=ledger), order=ORDER_C)
    facts = row(run, "s00b_ticket_facts")
    assert facts["order_mismatch"] == 0 and facts["codes"] == [ORDER_C] and run["order_calls"] == 1


@pytest.mark.parametrize("so,title", [("12345678901234567890123", "98765432109876543210987")])
def test_a_23_digit_code_not_starting_with_58_is_still_read_and_still_compared(so, title):
    """#3217 (!1577) giữ xanh: mã 23 số bất kỳ được nhận; lệch mã cũng so theo mã 23 số bất kỳ."""
    same = run_ticket(summary=f"Check KM {so}", description=_desc(so, PROMO_TOOL_OK), key="VADS-35858", order=so)
    f = row(same, "s00b_ticket_facts")
    assert f["code"] == so and f["code_valid"] == 1 and f["order_mismatch"] == 0 and f["pre_stop"] == ""
    diff = run_ticket(summary=f"Check KM {title}", description=_desc(so, PROMO_TOOL_OK), key="VADS-35859", order=so)
    g = row(diff, "s00b_ticket_facts")
    assert g["order_mismatch"] == 1 and g["summary_order_codes"] == [title] and g["desc_order_codes"] == [so]


# ----------------------------------------------------------------------------------------- phiên bản
def test_versions_and_the_pack_is_the_fragment():
    pack = _load(W2)
    fragment = _load(W2.parent / "authoring/fragments/wf_ams_sr_02_2_vac.json")
    assert fragment["workflow"] == _wf(pack) and _wf(pack)["version"] == "1.5.2"
    assert pack["pack_version"] == _load(W2.parent / "authoring/ams-w2-order-payment-investigation.json")["pack"]["pack_version"] == "0.7.114"
    # the newest pack note goes first (#3352 came after); the #3351 note must still be there, once
    assert sum(c.startswith("#3351 ") for c in pack["_comment"]) == 1 and "#3401" in fragment["_comment"][0] and "#3400" in fragment["_comment"][1] and "#3351" in fragment["_comment"][2]
