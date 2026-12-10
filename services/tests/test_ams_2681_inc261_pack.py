"""INC-26.01 in the shared SR-13.1 workflow (#2681, spec ams-inc-26-1-aegis).

INC-26.01 (khách đã thao tác nhưng không nhận được OTP, TADS Incident) runs ``wf_ams_sr_13_1``:
the use case comes from DATA (``ams_w2_use_case_variants``: project + issue type), the decision
rules carry the use case, every PTT outcome goes to the Notify team (PL2.3 + the assignee of the
conclusion rows, epic TADS-2610 (tester 10/12), no requester reply). SR-13.1 keeps its behaviour — its golden
expectations are unchanged. Behaviour is scored by the golden (``test_s3_w2_golden.py``); this file
pins the data, the expressions that a golden cannot isolate, and the INC-26.01 golden cases.
INC-26.01 dùng chung workflow SR-13.1; file này ghim dữ liệu + biểu thức + ca golden INC-26.01.

Offline: the checked-in pack, no DB.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_sr_13_1"
STEM = "ams-w2-order-payment-investigation"
#: Jira username of the Notify assignee (AMS inc-26.1-Q-2) / username Jira người nhận team Notify
NOTIFY_ASSIGNEE = "67442"  # ThoaNTT (Jira [~67442])
#: Epic «2.3.14.AMS. Lỗi KH không nhận được tin nhắn SMS/ZMS» (tester 10/12, TADS-68616) / Epic SMS/ZMS
EPIC = "TADS-2610"


def _pack() -> dict:
    return json.loads((PACKS / f"{STEM}.json").read_text("utf-8"))


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


def _steps() -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(sid: str, rows: list[dict]) -> list[dict]:
    """``column_derive`` of step ``sid`` over ``rows`` — the pack's derivations, real op.
    Chạy column_derive thật của bước ``sid``."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[sid]["params"], pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")


# ------------------------------------------------------------------------------------ the data (R-1, R-4) / dữ liệu
def test_the_variant_table_has_exactly_the_tads_incident_row():
    """The variant table holds one row: TADS · Incident ⇒ INC-26.01. / Bảng biến thể chỉ có một dòng TADS · Incident ⇒ INC-26.01."""
    rows = _table("ams_w2_use_case_variants")["rows"]
    assert [(r["project"], r["issue_type"], r["variant_use_case"], r["ok_statuses"]) for r in rows] == [
        ("TADS", "Incident", "INC-26.01", "delivered, sent")]


def test_every_inc26_transfer_goes_to_pl_2_3_the_notify_assignee_and_the_sms_epic_with_no_reply():
    rows = [r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == "INC-26.01"]
    assert {(r["project"], r["conclusion"], r["pl"], r["assignee"], r["epic"]) for r in rows} == {
        ("TADS", "notify_sent", "PL2.3", NOTIFY_ASSIGNEE, EPIC),
        ("TADS", "notify_not_sent", "PL2.3", NOTIFY_ASSIGNEE, EPIC),
        ("TADS", "noti_not_received", "PL2.3", NOTIFY_ASSIGNEE, EPIC),  # #2762 noti, INC-26.01 rule / noti theo luật INC-26.01
        ("TADS", "need_info", "", "", "")}
    for r in rows:
        if r["conclusion"] != "need_info":
            assert (r["requester_reply_result"], r["requester_reply_cause"]) == ("", "")
    # The Notify assignee lives only in the INC-26.01 rows / Người nhận Notify chỉ ở dòng INC-26.01
    assert {r["use_case"] for r in _table("ams_w2_conclusions")["rows"] if r["assignee"] == NOTIFY_ASSIGNEE} == {
        "INC-26.01"}
    # need_info is the SR-13.1 TADS row, copied / need_info chép đúng dòng SR-13.1 TADS
    sr = next(r for r in _table("ams_w2_conclusions")["rows"]
              if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", "TADS", "need_info"))
    inc = next(r for r in rows if r["conclusion"] == "need_info")
    assert {k: v for k, v in inc.items() if k != "use_case"} == {k: v for k, v in sr.items() if k != "use_case"}


def test_the_finished_conclusions_keep_the_rows_of_other_use_cases():
    """Rebase guard (#2837 SR-03.1 rows lived only in the finished pack): the overlay declares them and the shipped
    table holds every overlay row. / Mọi dòng overlay (gồm 5 dòng SR-03.1) có trong bảng đã ship."""
    overlay = json.loads((PACKS / "authoring/ams-w2-order-payment-investigation.json").read_text("utf-8"))
    declared = next(t for t in overlay["pack"]["tables"] if t["name"] == "ams_w2_conclusions")["rows"]
    shipped = _table("ams_w2_conclusions")["rows"]
    key = lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False)  # noqa: E731
    assert {key(r) for r in declared} <= {key(r) for r in shipped}
    assert {r["conclusion"] for r in declared if (r["use_case"], r["project"]) == ("SR-03.1", "VADS")} == {
        "has_reward_rule", "no_reward_rule", "order_not_completed", "order_not_found", "missing_info"}


def test_the_shared_w1_masterdata_is_not_touched():
    """W1 master data (assignee by PL) is not changed by this MR. / Dữ liệu dùng chung của W1 (người nhận theo PL) không đổi."""
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    rows = next(t for t in w1["tables"] if t["name"] == "ams_assignee_by_pl")["rows"]
    assert {r["assignee"] for r in rows if (r["project"], r["pl"]) == ("TADS", "PL2.3")} == {"VietHQ3"}


# ------------------------------------------------------------------------------------ the use case (R-1) / mã UC
@pytest.mark.parametrize(("project", "issue_type", "use_case", "matched"), [
    ("TADS", "Incident", "INC-26.01", 1),
    ("TADS", "Support Request", "SR-13.1", 0),
    ("VADS", "Incident", "SR-13.1", 0),
    ("FADS", "Incident", "SR-13.1", 0),
])
def test_the_use_case_comes_from_the_variant_table_and_defaults_to_sr_13_1(project, issue_type, use_case, matched):
    r, = _derive("s00v_use_case", [{"project": project, "issue_type": issue_type,
                                    "variants": _table("ams_w2_use_case_variants")["rows"]}])
    assert (r["use_case"], r["variant_matched"]) == (use_case, matched)
    assert r["applied_label"].startswith(use_case)


def test_without_the_variant_row_a_tads_incident_runs_sr_13_1():
    """Red when the data row is removed: the INC-26.01 branch only exists through the table.
    Bỏ dòng bảng ⇒ ticket Incident chạy SR-13.1."""
    r, = _derive("s00v_use_case", [{"project": "TADS", "issue_type": "Incident", "variants": []}])
    assert (r["use_case"], r["variant_matched"], r["ok_statuses"]) == ("SR-13.1", 0, [])


@pytest.mark.parametrize("cell", ["delivered, sent", "delivered,sent", " Delivered ,SENT "])
def test_the_success_list_reads_with_or_without_spaces(cell):
    """Review P3-2: the table cell is split on ',' and each part trimmed + folded.
    Danh sách thành công đọc được dù có hay không dấu cách."""
    rows = [{"project": "TADS", "issue_type": "Incident", "variant_use_case": "INC-26.01", "label": "x",
             "ok_statuses": cell}]
    r, = _derive("s00v_use_case", [{"project": "TADS", "issue_type": "Incident", "variants": rows}])
    assert r["ok_statuses"] == ["delivered", "sent"]


# ------------------------------------------------------------------------------------ the status split (R-3) / đếm trạng thái
@pytest.mark.parametrize(("statuses", "bad"), [
    (["delivered", "sent"], 0),
    (["Delivered", "SENT"], 0),
    (["delivered", "failed"], 1),
    (["pending"], 1),      # OQ-1: waiting counts as failed / đang chờ gửi tính như lỗi
    (["error", ""], 2),
    (["rejected_by_carrier"], 1),  # unknown status ⇒ failed / trạng thái lạ ⇒ lỗi
    ([], 0),
])
def test_bad_count_is_every_status_outside_the_tables_success_list(statuses, bad):
    """bad_count counts every status not in ok_statuses, after folding. / bad_count đếm mọi trạng thái ngoài ok_statuses, sau khi chuẩn hoá chữ."""
    kept = [{"at": "2026-10-19T09:00:00+07:00", "channel": "sms", "from_sys": "PTT", "status": s} for s in statuses]
    r, = _derive("s02c_status_split", [{"kept": kept, "ok_statuses": ["delivered", "sent"]}])
    assert r["bad_count"] == bad


def test_the_status_split_runs_only_for_a_variant_and_after_the_ptt_read():
    step = _steps()["s02c_status_split"]
    assert step["guard"] == ("s00c_ticket_fields.rows_derived.0.state == 'ready' and "
                             "s00v_use_case.rows_derived.0.variant_matched == 1")
    assert set(step["depends_on"]) == {"s02b_count", "s00v_use_case"}


# ------------------------------------------------------------------------------------ the rules (R-3, R-7) / luật
def test_sr_13_1_rules_are_bound_to_their_use_case_and_inc26_has_two_rules():
    """SR-13.1 rules keep their use case; INC-26.01 has two notify rules. / Luật SR-13.1 gắn đúng UC; INC-26.01 có hai luật notify."""
    s03 = _steps()["s03_detect"]
    assert s03["inputs"]["facts"][0]["use_case"] == "${s00v_use_case.rows_derived.0.use_case}"
    assert set(s03["inputs"]["facts"][0]) == {"use_case", "project", "state", "message_count"}  # no new fact column
    rules = {r["id"]: r["conditions"] for r in s03["params"]["rules"]}
    uc = {"column": "use_case", "op": "=="}
    for rid in ("system_sent", "not_sent"):
        assert {**uc, "value": "SR-13.1"} in rules[rid]
    for rid, op in (("notify_sent", ">"), ("notify_not_sent", "==")):
        assert rules[rid] == [{**uc, "value": "INC-26.01"}, {"column": "state", "op": "==", "value": "ready"},
                              {"column": "message_count", "op": op, "value": 0}]
    assert not any(c["column"] == "use_case" for rid in ("out_of_scope", "need_info") for c in rules[rid])


# ------------------------------------------------------------------------------------ the note (R-5) / ghi chú
def _note(check_id: str, msg_count: int, bad: int, excluded: int = 0) -> dict:
    row = next(r for r in _table("ams_w2_conclusions")["rows"]
               if (r["use_case"], r["project"], r["conclusion"]) == ("INC-26.01", "TADS", check_id))
    out, = _derive("s05_text", [{
        "check_id": check_id, "use_case": "INC-26.01", "pl_row": row["pl"], "assignee_row": row["assignee"], "epic_row": row["epic"],
        "msg_count": msg_count, "window_label": "2026-10-19 00:00 – 2026-10-19 23:59 (giờ VN)",
        "lines": "", "sources": "PTT", "need_text": "", "reply_result_row": row["requester_reply_result"],
        "reply_cause_row": row["requester_reply_cause"], "status_counts": "1 đã tới máy khách",
        "reporter_user": "nv.mau13", "excluded_count": excluded, "unchecked_count": 0, "bad_count": bad}])
    return out


def test_the_notify_hand_off_has_pl_assignee_epic_no_reply_no_testing():
    """Notify hand-off: PL2.3 + 67442 + epic, no reply, no testing; the comment opens with the tag.
    Phiếu chuyển Notify: PL2.3 + 67442 + epic, không trả lời, không testing; comment mở đầu bằng tag."""
    for cid, n in (("notify_sent", 1), ("notify_not_sent", 0)):
        o = _note(cid, n, 0)
        assert (o["handoff_pl"], o["handoff_assignee"], o["handoff_epic"], o["handoff_to_testing"],
                o["handoff_confirmed"], o["reply_result"], o["reply_cause"]) == (
            "PL2.3", NOTIFY_ASSIGNEE, EPIC, None, None, "", "")
        # W1-02 replaces {assignee} with the tag of the Assignee it wrote (#2383) / W1-02 thay bằng tag người vừa gán
        assert o["handoff_team_comment"] == "{assignee} " + o["ticket_note"]
    noti = _note("noti_not_received", 0, 0)
    assert (noti["handoff_epic"], noti["handoff_team_comment"]) == (EPIC, "{assignee} " + noti["ticket_note"])
    need = _note("need_info", 0, 0)
    assert (need["handoff_epic"], need["handoff_team_comment"]) == (None, None)  # goes to the reporter / về Requester


def test_the_note_says_sent_failed_or_not_found_and_keeps_the_dropped_messages():
    ok = _note("notify_sent", 1, 0)["ticket_note"]
    assert ok.startswith("Đã kiểm tra log PTT trong khoảng 2026-10-19 00:00 – 2026-10-19 23:59 (giờ VN): hệ thống đã gửi")
    assert ok.endswith("Khách vẫn báo không nhận được tin. " + TEMPLATE_INC)  # AMS template row 5 (09/12)
    bad = _note("notify_sent", 2, 1)["ticket_note"]
    assert "trong đó 1 tin gửi lỗi hoặc chưa gửi được" in bad and bad.endswith(" " + TEMPLATE_INC)
    none = _note("notify_not_sent", 0, 0, excluded=2)["ticket_note"]
    assert "Ngoài khoảng giờ này PTT còn 2 tin khác, không tính." in none
    assert none.endswith("Không tìm thấy tin nhắn phù hợp với hình ảnh Khách hàng cung cấp trên PTT. " + TEMPLATE_INC)


#: AMS template row 5 (Incident, phase Chuyển dự án Bước 6); the person is tagged at the head of the comment
#: (tester 10/12), so the sentence says «anh/chị» / Câu mẫu AMS dòng 5, người đã được tag ở đầu comment
TEMPLATE_INC = "Nhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS case này ạ."

#: Workflow internals that must never reach a Jira comment (owner 07/12) / Thông tin nội bộ không được lên comment
INTERNAL = ("Bước", "Kết quả", "s0", "ams_", "wf_", "INC-26", "SR-13", "PL2", "check_id", "rows_", "None", "{", "}",
            "[", "]", "__", "  ", "..", " .", "Dear", "xxx", "~~", "notify_")


@pytest.mark.parametrize(("check_id", "msg", "bad", "excluded", "unchecked"), [
    ("notify_sent", 1, 0, 0, 0), ("notify_sent", 3, 1, 1, 0), ("notify_sent", 2, 2, 0, 1),
    ("notify_not_sent", 0, 0, 0, 0), ("notify_not_sent", 0, 0, 2, 0), ("need_info", 0, 0, 0, 0),
])
def test_every_inc26_ticket_note_reads_like_a_person_wrote_it(check_id, msg, bad, excluded, unchecked):
    """Owner 07/12: only the result and what the reader must do; no step names, versions, tables, codes,
    greeting or blank template slot. / Chỉ nêu kết quả + việc cần làm, không tên bước / bảng / mã."""
    row = next(r for r in _table("ams_w2_conclusions")["rows"]
               if (r["use_case"], r["project"], r["conclusion"]) == ("INC-26.01", "TADS", check_id))
    out, = _derive("s05_text", [{
        "check_id": check_id, "use_case": "INC-26.01", "pl_row": row["pl"], "assignee_row": row["assignee"],
        "epic_row": row["epic"], "msg_count": msg, "window_label": "2026-10-19 07:33 – 2026-10-19 11:33 (giờ VN)",
        "lines": "", "sources": "WebVaccine", "need_text": "Ticket chưa có ngày nhận tin",
        "reply_result_row": row["requester_reply_result"], "reply_cause_row": row["requester_reply_cause"],
        "status_counts": "1 đã tới máy khách", "reporter_user": "nv.mau13", "excluded_count": excluded,
        "unchecked_count": unchecked, "bad_count": bad}])
    note = out["ticket_note"]
    assert note and note[0].isupper() and note.endswith("."), note
    bare = note.replace(f"[~{NOTIFY_ASSIGNEE}]", NOTIFY_ASSIGNEE)  # the AMS template tags the person (owner 09/12): the only brackets allowed
    assert not [w for w in INTERNAL if w in bare], (note, [w for w in INTERNAL if w in bare])
    assert "Tra log PTT: khung" not in note and "Chưa tra log PTT." not in note  # the old machine wording / câu cũ


def test_the_sr131_wording_is_untouched_by_the_inc26_rewrite():
    """Same shared step, SR-13.1 keeps the note of ci (#2762), not the INC-26.01 one. / SR-13.1 giữ câu của ci."""
    row = next(r for r in _table("ams_w2_conclusions")["rows"]
               if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", "TADS", "need_info"))
    out, = _derive("s05_text", [{
        "check_id": "need_info", "use_case": "SR-13.1", "pl_row": row["pl"], "assignee_row": row["assignee"],
        "epic_row": row["epic"], "msg_count": 0, "window_label": "", "lines": "", "sources": "",
        "need_text": "Ticket chưa có ngày nhận tin", "reply_result_row": row["requester_reply_result"],
        "reply_cause_row": row["requester_reply_cause"], "status_counts": "", "reporter_user": "nv.mau13",
        "excluded_count": 0, "unchecked_count": 0, "bad_count": 0}])
    # SR-13.1 keeps the sentence of ci (#2762), not the INC-26.01 one / SR-13.1 giữ câu của ci (#2762)
    assert out["ticket_note"] == "Em chưa kiểm tra được log gửi tin: Ticket chưa có ngày nhận tin."


def test_the_card_and_image_also_follow_the_notify_conclusions():
    steps = _steps()
    for sid in ("s05h_evidence", "s06_handoff"):
        for cid in ("notify_sent", "notify_not_sent"):
            assert f"s04_conclusion.rows_mapped.0.check_id == '{cid}'" in steps[sid]["guard"]
    s06 = steps["s06_handoff"]["params"]
    assert s06["single_card"] is True and s06["item_key"] == "${issue_key}:conclusion"


def test_the_monitor_sees_which_use_case_ran():
    """The result card shows which use case was applied. / Thẻ kết quả nêu quy trình đã áp dụng."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    cards = {c["step"]: c for c in wf["definition"]["result_steps"]}
    assert cards["s00v_use_case"]["labels"] == {"applied_label": "Quy trình áp dụng"}
    labels = cards["s03_detect"]["value_labels"]["check_id"]
    assert {"notify_sent", "notify_not_sent", "system_sent", "not_sent", "need_info", "out_of_scope"} <= set(labels)
    assert "headline" not in cards["s00v_use_case"]


# ------------------------------------------------------------------------------------ the golden (§Verification) / golden
def test_the_golden_has_the_inc26_cases_with_the_notify_card():
    """The INC-26.01 cases live in the golden of wf_ams_inc_26_1 (W1 hands Incident tickets there); the SR-13.1
    golden keeps one misrouted Incident case and the VADS one. / Ca INC-26.01 nằm ở golden wf_ams_inc_26_1."""
    rows = (GOLDEN / "wf_ams_inc_26_1.jsonl").read_text("utf-8").splitlines()[1:]
    cases = {c["id"]: c for c in map(json.loads, rows)}
    inc = {cid for cid in cases if cid.startswith("inc26_")}
    assert inc == {"inc26_sent_ok_to_notify", "inc26_failed_to_notify", "inc26_no_message_notify_comment",
                   "inc26_message_outside_window_excluded", "inc26_missing_date_need_info",
                   "inc26_ptt_error_fails_loud", "inc26_noti_only_goes_to_notify_without_ptt"}  # + noti (#2762 rebase)
    sr = {c["id"]: c for c in map(json.loads, (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:])}
    misrouted = sr["incident_misrouted_still_runs_inc26"]["expect"]["decisions"]
    assert misrouted["outputs.s00v_use_case.rows_derived.0.use_case"] == "INC-26.01"
    assert not any(cid.startswith("inc26_") for cid in sr)
    hand = "outputs.s06_handoff.inputs."
    for cid in ("inc26_sent_ok_to_notify", "inc26_failed_to_notify", "inc26_no_message_notify_comment",
                "inc26_message_outside_window_excluded", "inc26_noti_only_goes_to_notify_without_ptt"):
        d = cases[cid]["expect"]["decisions"]
        assert cases[cid]["trigger"]["inputs"]["issue_type"] == "Incident"
        assert (d[hand + "pl"], d[hand + "assignee"], d[hand + "epic"], d[hand + "reply_result"]) == (
            "PL2.3", NOTIFY_ASSIGNEE, EPIC, "")
        assert d[hand + "team_comment"] == "{assignee} " + d[hand + "ticket_note"]
        assert d["outputs.s03_detect.decisions"][0]["use_case"] == "INC-26.01"
    assert cases["inc26_failed_to_notify"]["mock"]["fixtures"]["ptt-notify"]["ptt-notify.list_messages"] == "__failed__"
    assert cases["inc26_ptt_error_fails_loud"]["expect"]["decisions"]["run.status"] == "failed"
    vads = cases["vads_incident_stays_sr131"]["expect"]["decisions"]
    assert vads["outputs.s00v_use_case.rows_derived.0.use_case"] == "SR-13.1"


# ------------------------------------------------------------------------------------ boundaries / ranh giới
def test_the_new_steps_never_touch_the_phone():
    """R-5: the use-case lookup and the status split carry no phone (only the read steps and the PTT call do).
    Bước mới không chạm SĐT."""
    for sid in ("s00v_use_case", "s02c_status_split"):
        body = json.dumps({k: v for k, v in _steps()[sid].items() if k != "title"}, ensure_ascii=False)
        assert "customer_phone" not in body and "rows_derived.0.phone" not in body and "col['phone" not in body, sid


def test_every_hand_off_key_is_a_declared_w1_02_input():
    """The one W1-02 card: every key handed over is an input W1-02 declares (the hub refuses an undeclared key).
    Mọi khoá bàn giao đều là đầu vào W1-02 đã khai."""
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    w102 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    declared = {i["name"] for i in w102["definition"]["inputs"]}
    assert set(_steps()["s06_handoff"]["params"]["handoff_inputs"]) <= declared
