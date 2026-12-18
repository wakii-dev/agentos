"""#3354 SR-23.1 (FADS) như SR-22.1 / SR-02.2: mọi kết luận qua W1-02 với Type Support Request, comment Bước 5 theo mẫu SR-22.1, lệch mã đơn
Tiêu đề / Description, UC tự hỏi MỘT comment gộp; có hơn một mã đơn mà người dùng đã comment mã đúng ⇒ mã trong comment gần nhất thắng.
Mỗi hành vi có mutant (ca golden đỏ khi gỡ). Offline, không DB."""
from __future__ import annotations

import json

from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames
from services.tests.test_ams_3354_sr021_vac import (
    GOLDEN_DIR, W2, _load, golden_fails, mutate, steps_of, wf_of)

WF, TENANT = "wf_ams_sr_23_1", "fptshop"
SERVERS = ("jira", "ict-order-read")
C1, C2, C3 = "58000000000000000000123", "58000000000000000000124", "58000000000000000000125"
BODY = "Hành động: hủy đơn sau khi chốt.\nUser: 106119\nMong muốn: xác nhận ai chốt đơn."
BASE = {"status": "Open", "issuetype": "Service Request", "priority": "Medium", "assignee": "nv.mau01", "reporter": "nv.mau02",
        "reporter_name": "nvmau02", "created": "2026-11-27T08:00:00.000+0700", "updated": "2026-11-27T09:00:00.000+0700", "labels": [],
        "links": [], "monitor_name": "70480", "monitor_email": "monitor.mau23@mock.example", "attachments": []}


def run_ticket(summary, description, comments=(), key="FADS-9701", pack=None, ledger=()):
    issue = dict(BASE, key=key, summary=summary, description=description, comments=list(comments))
    mocks = GoldenMocks({s: f"http://mcp-mock-{s}.agentos.svc.cluster.local:8000" for s in SERVERS})
    mocks.state("jira").seed_records([{"key": key, "outputs": {"jira_get_issue": issue}}])
    if ledger:
        mocks.state("agentos-tool-invocations").seed_records(list(ledger))
    engine = GoldenEngine(compile_workflows(pack or _load(W2), TENANT), mocks, tenant=TENANT)
    with _platform_evidence_filenames():
        r = engine._start({"workflow_id": f"{WF}.{TENANT}", "inputs": {"issue_key": key, "project_key": "FADS", "issue_type": "Service Request",
                                                                       "as_of": "2026-11-28"}}, "finance.lead")
    assert r.status_code == 200, r.text
    run = engine.runs[r.json()["run_id"]]
    run["order_calls"] = sum(mocks.state("ict-order-read").stats()["calls"].values())
    return run


def handoff(run):
    return (run["outputs"].get("s03e_handoff") or {}).get("inputs") or {}


def text(run):
    return handoff(run).get("team_comment") or ""


def cm(body, who="nv.mau02"):
    return {"author": who, "author_name": who, "created": "2026-12-17T10:00:00.000+0700", "body": body}


def _ids():
    return [json.loads(ln)["id"] for ln in (GOLDEN_DIR / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:] if "3354" in json.loads(ln)["id"]]


def test_no_w1_04_lane_and_every_conclusion_carries_support_request():
    steps = steps_of(_load(W2), WF)
    assert "s03f_reply_handoff" not in steps and steps["s03e_handoff"]["params"]["allowed_targets"] == ["wf_ams_w1_02"]
    assert steps["s03e_handoff"]["params"]["handoff_inputs"]["issue_type_to"] == "${s03d_ticket_text.rows_derived.0.issue_type_to}"
    assert "wf_ams_w1_04" not in json.dumps(wf_of(_load(W2), WF)["definition"], ensure_ascii=False)


def test_enough_info_gives_the_step_5_template_one_comment_image_type_and_team():
    run = run_ticket("Log thao tác", f"{C1}\n{BODY}")
    got = handoff(run)
    assert run["order_calls"] == 1 and run["outputs"]["s03e_handoff"]["target_workflow"] == "wf_ams_w1_02"
    assert got["team_comment"] == ("Dear {assignee}, Reporter cần kiểm tra thông tin như sau:\nUser cần kiểm tra: 106119\n"
                                   f"Mã đơn hàng: {C1}\nThời gian: ticket không nêu\nMong muốn: xác nhận ai chốt đơn.")
    assert got["issue_type_to"] == "Support Request" and got["assignee_team"] == "ict" and got["pl"] == "ICT1"
    assert got["evidence_filename"] and got["evidence_ref"] and not got.get("reply_result")


def test_missing_info_is_one_merged_ask_by_the_monitor_without_reading_the_order():
    run = run_ticket("Log thao tác", f"{C1}\nUser: 106119")
    got = handoff(run)
    assert run["order_calls"] == 0 and got["issue_type_to"] == "Support Request" and got["assignee"] == "70480" and got["confirmed"] is False
    assert got["team_comment"] == "Dear [~nvmau02], nhờ anh/chị bổ sung thêm thông tin còn thiếu: mô tả hành động thao tác trên đơn, mong muốn."
    assert not got.get("pl") and not got.get("assignee_team")
    assert text(run_ticket("Log thao tác", f"{C1}\nUser: 106119")) == text(run)  # same version ⇒ same single comment


def test_not_found_and_mismatch_ask_in_the_agreed_words():
    nf = run_ticket("Log thao tác", f"{C2}\n{BODY}", key="FADS-9702")
    assert text(nf) == (f"Dear [~nvmau02] check thấy đơn hàng {C2} không tồn tại, "
                        "nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em")
    mis = run_ticket(f"Log thao tác đơn {C1}", f"{C2}\n{BODY}", key="FADS-9703")
    assert text(mis) == f"Dear [~nvmau02] Thông tin mã đơn hàng chưa khớp ở Tiêu đề ({C1}) và Description ({C2}), nhờ anh/ chị kiểm tra lại"
    assert mis["order_calls"] == 0
    both = run_ticket(f"Log thao tác đơn {C1}", f"{C2}\n" + BODY.replace("\nMong muốn: xác nhận ai chốt đơn.", ""), key="FADS-9704")
    assert text(both) == (
        "Dear [~nvmau02], chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và chỉnh sửa/bổ sung lên Description các thông tin như sau:\n"
        f"1) Thông tin mã đơn hàng chưa khớp ở Tiêu đề ({C1}) và Description ({C2})\n2) Thiếu thông tin: mong muốn")
    for run in (nf, mis, both):
        assert handoff(run)["assignee"] == "70480" and handoff(run)["confirmed"] is False and handoff(run)["issue_type_to"] == "Support Request"


def test_the_latest_human_comment_code_wins_and_a_repeated_wrong_code_asks_again():
    mis = run_ticket(f"Log thao tác đơn {C1}", f"{C2}\n{BODY}", [cm(f"Số đơn đúng: {C1}")], key="FADS-9705")
    assert mis["order_calls"] == 1 and f"Mã đơn hàng: {C1}\n" in text(mis)
    two = run_ticket("Log thao tác", f"{C2}\n{C3}\n{BODY}", [cm(f"Số đơn đúng: {C1}")], key="FADS-9706")
    assert two["order_calls"] == 1 and f"Mã đơn hàng: {C1}\n" in text(two)
    fixed = run_ticket("Log thao tác", f"{C2}\n{BODY}", [cm(f"Nhập nhầm, số đơn đúng: {C1}")], key="FADS-9707")
    assert f"Mã đơn hàng: {C1}\n" in text(fixed)
    again = run_ticket("Log thao tác", f"{C2}\n{BODY}", [cm(f"Em kiểm tra lại: {C2}")], key="FADS-9708")
    assert "không tồn tại" in text(again) and handoff(again)["confirmed"] is False
    still_two = run_ticket("Log thao tác", f"{C2}\n{C3}\n{BODY}", key="FADS-9709")
    assert "ghi đúng một số đơn" in text(still_two) and still_two["order_calls"] == 0  # no comment ⇒ ask, never guess


def test_goldens_exist_and_mutants_turn_them_red():
    ids = _ids()
    assert len(ids) >= 6
    pack = json.loads(json.dumps(_load(W2)))
    del steps_of(pack, WF)["s03e_handoff"]["params"]["handoff_inputs"]["issue_type_to"]
    assert golden_fails(pack, WF, TENANT, ids + ["c_complete_ticket_reads_the_order_step_5"]) >= {"c_complete_ticket_reads_the_order_step_5"}
    no_mis = mutate(_load(W2), WF, "s00b_ticket_facts", "order_mismatch", "1 if len(col['summary_order_codes'])",
                    "0 if len(col['summary_order_codes'])")
    assert {"f231_3354_title_description_mismatch_asks_once"} <= golden_fails(no_mis, WF, TENANT, ids)
    no_wins = mutate(_load(W2), WF, "s00b_ticket_facts", "comment_wins", "col['comment_last_code'] if", "'' if")
    assert "f231_3354_two_orders_and_a_comment_code_the_comment_wins" in golden_fails(no_wins, WF, TENANT, ids)


# --------------------------------------------------------------------------------------------- review fix: exclusion source (ROOT: red when removed)
from services.tests.test_ams_3354_sr021_vac import BOT_T, HUMAN_T, ledger_row, without_exclusion  # noqa: E402

EXCL = "${s00r_required.rows_derived.0._excluded_indexes?}"


def test_a_bot_comment_with_an_old_code_is_ignored_and_the_human_code_wins():
    key = "FADS-9711"
    led = [ledger_row(key, HUMAN_T, TENANT)]
    # the bot's echo of an OLD code is the latest comment in the list: only the ledger exclusion keeps it from winning
    comments = [cm(f"Số đơn đúng {C2}") | {"created": BOT_T}, cm(f"Số đơn cũ {C3}", who="agentos") | {"created": HUMAN_T}]
    ok = run_ticket("Log thao tác", f"{C1}\n{BODY}", comments, key=key, ledger=led)
    assert ok["status"] == "succeeded" and C2 in text(ok) and C3 not in text(ok)
    bad = run_ticket("Log thao tác", f"{C1}\n{BODY}", comments, key=key, ledger=led, pack=without_exclusion(_load(W2), WF, EXCL))
    assert bad["status"] != "succeeded" or C3 in text(bad) or C2 not in text(bad)
