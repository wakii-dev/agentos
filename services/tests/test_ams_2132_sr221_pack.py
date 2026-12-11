"""#2132 (spec ams-sr-22-1-aegis) — wf_ams_sr_22_1 «Check log thao tác của user trên đơn hàng», Long Châu / TADS.

The LC twin of SR-23.1 (FADS): ticket → «đủ thông tin» gate (ONE table ``ams_ticket_required_fields``, the order code a
hard stop) → RSA order (lc-rsa-order-read.getOrderHistory as the ticket's Monitor) → user per step + times + the last
edit → ONE conclusion → evidence image → WF-W1-02 (the only hand-off, the only write path). Every rule is pack data:

* R-1 / OQ-3 — W1 routes the TADS «log thao tác» tickets to SR-22.1, HĐĐT stays SR-22.3, a ticket asking both ties;
* R-2 — the gate is SR-23.1's (same patterns, same ticket-reading expressions), the order code is 23 digits (SR-22.3's);
* R-3 / AD-6 — the order read is SR-22.3's (Monitor SSO, RSA 403 / empty ⇒ order_not_found, other failure ⇒ degraded);
* R-4 — step labels from ``ams_order_employee_steps``; a step outside the table says so; times VN wall clock as sent;
* R-5 / AD-3 — only the user code the requester WRITES is matched (the ticket's «User» field is the sender);
* AD-5 — the system keeps only the last edit, never which field: the note says so, never names who edited a field;
* R-6 — four closed conclusions; ``order_read`` → PL1.1 (a suggestion for AMS).

Offline: the real ``derive_column`` op / the fake engine (golden once per module), no DB. Red when reverted: each test.
"""
from __future__ import annotations

import json
import re
import tempfile
from functools import lru_cache
from pathlib import Path

import pytest

from services.tests.test_ams_2077_sr223_routing import _route
from services.tests.test_ams_2121_sr23_gapfix import _derive, _pack, _steps, _table

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, SR223, SR231, UC = "wf_ams_sr_22_1", "wf_ams_sr_22_3", "wf_ams_sr_23_1", "SR-22.1"
STEPS = ["s00a_jira_get_issue", "s00m_monitor_email", "s00r_required_agent_comments", "s00r_required", "s00b_ticket_facts", "s01a_get_order_history", "s01b_order_facts", "s01e_log_scope",
         "s02a_people_table", "s02b_check", "s03a_detect", "s03b_conclusion", "s03ba_team_pic", "s03c_evidence", "s03d_ticket_text",
         "s03e_handoff"]
NOTE = "outputs.s03d_ticket_text.rows_derived.0.ticket_note"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(wf_id: str = WF) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _expr(wf_id: str, step: str, name: str) -> str:
    return next(d["expr"] for d in _steps(wf_id)[step]["params"]["derivations"] if d["as"] == name)


def _cases(name: str = WF) -> dict[str, dict]:
    rows = (GOLDEN / f"{name}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _pinned(case: str, path: str):
    return _cases()[case]["expect"]["decisions"][path]


@lru_cache(maxsize=1)
def _views() -> dict[str, dict]:
    """Every golden case once on the fake engine (the finished pack, tenant long_chau)."""
    from services.runtime.ai.eval.workflow_golden_data import build_view
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    out = Path(tempfile.mkdtemp())
    code, _scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", out, compile_workflows(
        load_pack_file("ams-w2-order-payment-investigation.json"), "long_chau"), tenant="long_chau")
    assert code == 0
    return {(r := json.loads(line)).get("case_id") or r.get("id"): build_view(r)
            for line in (out / "results.jsonl").read_text("utf-8").splitlines()}


def _value(case: str, path: str):
    from services.runtime.ai.eval.workflow_golden_data import resolve_view

    found, value = resolve_view(_views()[case], path)
    return value if found else None


# ------------------------------------------------------------------------------- the workflow (R-3, R-6)
def test_a_fragment_carried_verbatim_equal_to_the_generator_long_chau_only():
    from services.tests._dwf_finish_support import finished_text

    frag = _load(PACKS / f"authoring/fragments/{WF}.json")
    pack = _pack()
    assert _wf() == frag["workflow"] and frag["tenants"] == ["long_chau"]
    gen = next(w for w in json.loads(finished_text("ams-w2-order-payment-investigation"))["workflows"] if w["id"] == WF)
    assert json.dumps(_wf(), ensure_ascii=False, indent=2) == json.dumps(gen, ensure_ascii=False, indent=2)
    assert pack["deployment"]["workflow_tenants"][WF] == ["long_chau"]
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert (_wf()["version"], _wf()["status"]) == ("1.5.0", "published")  # 1.4.14: bổ sung intent.examples «hỗ trợ kiểm tra thông tin đơn hàng» để SR-22.1 lọt top-3 gợi ý trên chat; 1.4.12: TADS-68474 truyền issue_type_to='Support Request' ở cả Bước 5 và Bước 8; 1.4.10: kèm mã đơn lệch ở Tiêu đề (...) và Description (...) để edit vẫn báo lệch lại (TADS-68316); 1.4.9: gộp đủ thông tin thiếu (gồm Mã đơn hàng) vào 1 comment + goal nhận xem/tra (ams_required_fields 1.10.1); 1.4.8: chỉ tạo/đính kèm ảnh check log ở Bước 5 (order_read); 1.4.7: chặn lệch mã đơn 23 số giữa Tiêu đề và Description + câu hỏi thiếu User thao tác kèm ví dụ; 1.4.6: mở rộng 17 từ khóa nhận diện Mã inside / Acc name (ams_required_fields 1.7.2); 1.4.5: nhận thêm Mã inside / Acc name (ams_required_fields 1.7.1) và hỏi lại «Mã inside / Acc name»; 1.4.4: bỏ dòng «Giờ xác nhận thu tiền» trên ảnh bằng chứng (giữ «Giờ hoàn tất»); 1.4.3: trạng thái tiếng Việt (Completed → Hoàn tất), bỏ «Giờ chốt đơn» và dòng Nguồn/Lấy lúc trên ảnh (table_evidence_image@1.3.0 show_source_line=false); 1.4.2: missing_info / info_incomplete reply_only + reply_text «Dear [~reporter], nhờ anh/chị bổ sung thêm thông tin còn thiếu: ...»; 1.4.1: fallback lấy mã đơn 23 số duy nhất từ text/comment khi input order_code rỗng/chưa hợp lệ; 1.4.0: #2543 Dear @Assignee (ams_team_pic) + bỏ comment 2 (reply_result/reply_cause rỗng mọi nhánh); 1.3.0: FB-0055 comment Bước 5 theo mẫu AMS; 1.2.2: «Tra log» không trỏ bảng; 1.2.1: rà độc lập (ảnh / phiếu «chỉ lần cuối mỗi bước»); 1.2.0: Monitor chọn khi chạy + comment #2474 (#2502); 1.1.1: assignee_team (#2485); 1.1.0: reply_* + evidence_ref (#2132)
    assert _wf()["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert [s["id"] for s in _wf()["definition"]["steps"]] == STEPS
    assert not [s for s in _wf()["definition"]["steps"] if s["type"] == "approval"]


def test_reads_jira_and_the_lc_order_only_as_the_monitor():
    skills = {s["skill_ref"]["skill_id"] for s in _steps(WF).values()}
    assert {s for s in skills if s.startswith("mcp_")} == {"mcp_jira_jira_get_issue",
                                                            "mcp_jira_jira_get_user_access",  # #2502: s00m (Monitor chọn khi chạy)
                                                            "mcp_lc_rsa_order_read_get_order_history"}
    assert _wf()["definition"]["mcp_server_strategies"] == {"lc-rsa-order-read": "item_actor_sso"}
    s01a = _steps(WF)["s01a_get_order_history"]
    assert s01a["for_each"] == {**_steps(SR223)["s01a_get_order_history"]["for_each"], "max_items": 10}  # actor_from the Monitor, up to 10 orders (1.5.0)
    assert "customer_personal_data" not in _wf()["data_classes"]


def test_the_only_hand_off_is_w1_02_and_w1_01_hands_over_nothing_undeclared():
    steps = _steps(WF)
    hands = [sid for sid, s in steps.items() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert hands == ["s03e_handoff"]
    hand = steps["s03e_handoff"]
    assert hand["params"]["allowed_targets"] == ["wf_ams_w1_02"] == [hand["params"]["target_workflow"]]
    assert "wf_ams_log_trace" not in json.dumps(_wf(), ensure_ascii=False)
    w1 = _load(W1)
    w1_02 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    assert set(hand["params"]["handoff_inputs"]) <= {i["name"] for i in w1_02["definition"]["inputs"]}
    send = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01" for s in w["definition"]["steps"]
                if s["id"] == "s07c_action")
    declared = {i["name"] for i in _wf()["definition"]["inputs"]}
    assert set(send["params"]["handoff_inputs"]) <= declared and {"requester_goal", "as_of"} <= declared


def test_four_closed_conclusions_and_order_read_goes_to_pl1_1():
    rules = _steps(WF)["s03a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == ["missing_info", "order_not_found", "info_incomplete", "order_read"]
    assert {c["column"] for r in rules for c in r["conditions"]} == {"code_valid", "order_found", "complete"}
    rows = [r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == UC]
    # #2132 (1.1.0): one TADS row per conclusion, PL only for order_read; the requester reply is DATA
    assert [(r["project"], r["conclusion"], r["pl"]) for r in rows] == [
        ("TADS", "order_read", "PL1.1"), ("TADS", "order_not_found", ""), ("TADS", "info_incomplete", ""),
        ("TADS", "missing_info", "")]
    assert all(r["requester_reply_result"] and r["requester_reply_cause"] for r in rows)
    w1_tbl = next(t for t in _load(W1)["tables"] if t["name"] == "ams_assignee_by_pl")
    assert [r["assignee"] for r in w1_tbl["rows"] if (r["project"], r["pl"]) == ("TADS", "PL1.1")] == ["DungDV18", "TrungTM7", "KhiemHT"]  # #2139: one row per SM


def test_step_5_hands_the_rsa_offline_team_so_w1_02_assigns_one_person():
    """#2485 (khuôn SR-22.2 #2433): ams_assignee_by_pl TADS·PL1.1 có 3 người ⇒ chỉ PL thì W1-02 không chọn được
    Assignee. Sheet: «Bước 5: PL1.1, Assignee RSA TrungTM7» ⇒ dòng có PL mang team rsa_offline, s03d tính
    handoff_team từ dòng đó, s03e truyền assignee_team; W1-02 tra người theo Project + đội ở ams_team_pic.
    Dòng không PL không mang team (Bước 8, không giao người).
    Đỏ khi hoàn lại: team rỗng / thiếu handoff_team / thiếu assignee_team."""
    rows = [r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == UC]
    assert {(r["conclusion"], r["team"]) for r in rows if r["pl"]} == {("order_read", "rsa_offline")}
    assert all(r["team"] == "" for r in rows if not r["pl"])
    # W1-02: assignee_team given ⇒ the person comes from ams_team_pic (Project + team), not from the PL's three
    w1_team = next(t for t in _load(W1)["tables"] if t["name"] == "ams_team_pic")
    assert [r["assignee"] for r in w1_team["rows"] if (r["project"], r["team"]) == ("TADS", "rsa_offline")] == ["TrungTM7"]
    team = _expr(WF, "s03d_ticket_text", "handoff_team")
    assert team == _expr("wf_ams_sr_22_2", "s03d_ticket_text", "handoff_team")  # one rule for both LC use cases
    assert _steps(WF)["s03d_ticket_text"]["inputs"]["rows"][0]["team_row"] == "${s03b_conclusion.rows_mapped.0.team?}"
    hand = _steps(WF)["s03e_handoff"]["params"]
    assert hand["handoff_inputs"]["assignee_team"] == "${s03d_ticket_text.rows_derived.0.handoff_team?}"
    assert "assignee_team" in hand["business_keys"]


# ------------------------------------------------------------------------------- one source (R-2, R-3, R-4)
def test_the_gate_keeps_shared_user_goal_patterns_and_reads_the_same_ticket_text():
    """SR-23.1 has stricter action, employee and goal rules for its four ticket fields.
    SR-22.1 retains the employee and goal patterns used by its other siblings.
    """
    rows = _table("ams_required_fields")["rows"]

    def patterns(use_case):
        return {r["field"]: r["pattern"] for r in rows if r["use_case"] == use_case}

    mine, fads = patterns(UC), patterns("SR-23.1")
    assert list(mine) == ["order_code", "action", "user", "goal"]
    assert list(fads) == ["order_code", "action", "user", "goal"]
    for field in ("user", "goal"):
        assert mine[field] not in (fads[field], patterns("SR-23.3")[field])
        for sibling in ("SR-22.2", "SR-23.2"):
            if field == "user":
                assert field not in patterns(sibling)  # #2488 SR-22.2, #2646 SR-23.2
            else:
                assert patterns(sibling)[field] == mine[field]
    from services.tests.test_ams_2121_sr23_gapfix import _text_exprs

    assert _text_exprs(WF) == _text_exprs(SR231)


def test_the_log_scope_is_sr_23_1_s_with_rsa_lc_times_and_the_lc_hint():
    """Review F-5: «Tra log» (s01e) is SR-23.1's expressions. Intended differences only: RSA LC times are already
    VN wall clock (no ``hours=7``, AD-6 / SR-22.3 AD-16), and the hint does not send AMS to the log trace — the
    LC log carries no employee code (AD-1, review F-4).
    Review F-5: s01e dùng biểu thức của SR-23.1; chỉ khác giờ LC không cộng 7 và câu gợi ý (log LC không có mã NV)."""
    same = ("retention_days", "found", "as_of_label", "log_age_days", "retention", "log_expired")
    for name in same:
        assert _expr(WF, "s01e_log_scope", name) == _expr(SR231, "s01e_log_scope", name), name
    for name in ("as_of_eff", "log_from"):
        assert _expr(WF, "s01e_log_scope", name) == _expr(SR231, "s01e_log_scope", name).replace(
            "dt_add(col['created'], hours=7)", "col['created']"), name
    mine, theirs = _expr(WF, "s01e_log_scope", "log_note"), _expr(SR231, "s01e_log_scope", "log_note")
    assert "Truy vết thao tác nếu cần" in theirs and "Truy vết thao tác nếu cần" not in mine
    assert mine.split(" else 'không dùng Truy vết")[0] == theirs.split(" else 'dùng Truy vết")[0]


def test_the_order_code_monitor_and_read_failure_are_sr_22_3_s():
    for name in ("code_valid", "monitor_email", "has_monitor", "can_conclude"):
        assert _expr(WF, "s00b_ticket_facts", name) == _expr(SR223, "s00b_ticket_facts", name), name
    # #2502 AD-18 + 1.5.0 multi-order: lookup iterates col['order_codes'] with the same unread/monitor/code_valid guard
    assert _expr(WF, "s00b_ticket_facts", "lookup") == (
        "[{'order_code': c, 'monitor_email': col['monitor_email']} for c in col['order_codes']] "
        "if col['ticket_unread'] == 0 and col['has_monitor'] == 1 and col['code_valid'] == 1 else []"
    )
    for name in ("looked", "done_steps", "pay_times", "pay_raw", "completed_raw", "pay_text",
                 "created_text", "completed_text", "commit_text", "created_by_text"):
        assert _expr(WF, "s01b_order_facts", name) == _expr(SR223, "s01b_order_facts", name), name
    for name in ("read_failed", "rsa_refused", "lookup_failed", "order_found"):
        assert _expr(SR223, "s01b_order_facts", name) in _expr(WF, "s01b_order_facts", name), name
    # #2502 R-12: the evidence image shows the status name only, no «(mã n)» (SR-22.3 keeps its own text)
    assert "(mã " in _expr(SR223, "s01b_order_facts", "status_text")
    assert "(mã " not in _expr(WF, "s01b_order_facts", "status_text")
    mine = _steps(WF)["s01b_order_facts"]["degrade_when_skipped"]
    theirs = _steps(SR223)["s01b_order_facts"]["degrade_when_skipped"]
    assert [c["when"] for c in mine["cases"]] == [c["when"] for c in theirs["cases"]]
    assert all("${order_code}" in c["reason"] and "RSA" not in c["reason"] for c in mine["cases"])
    assert "Monitor đã chọn" in mine["cases"][1]["reason"]  # #2502: no «Ticket chưa có Monitor» any more


def test_step_labels_come_from_the_one_lc_table_and_an_unknown_step_says_so():
    s01b = _steps(WF)["s01b_order_facts"]
    assert s01b["inputs"]["rows"][0]["steps"] == "${table.ams_order_employee_steps}"
    expr = _expr(WF, "s01b_order_facts", "people_rows")
    assert "chưa có nghĩa" in expr and "'label'" in expr
    # the golden: step 11 is the table's «cập nhật ngày dự sinh», step 99 is not in it
    rows = _pinned("g_open_order_unknown_step_no_payment_step", "outputs.s01b_order_facts.rows_derived.0.people_rows")
    assert [r["step_label"] for r in rows] == ["tạo đơn", "cập nhật ngày dự sinh", "bước 99 chưa có nghĩa"]


def test_times_are_vn_wall_clock_shown_as_sent():
    rows = _pinned("c_complete_ticket_order_read", "outputs.s01b_order_facts.rows_derived.0.people_rows")
    assert rows[0] == {"step_label": "tạo đơn", "employee_code": "NV-MOCK-2101", "ts_vn": "10/11/2026 08:05"}
    assert _pinned("c_complete_ticket_order_read", "outputs.s01b_order_facts.rows_derived.0.pay_details_text") == \
        "10/11/2026 08:15, 10/11/2026 08:18"  # every payment, sorted, no shift


# ------------------------------------------------------------------------------- the asked user (R-5 / AD-3)
def _ticket_facts(text: str) -> dict:
    return _derive(WF, "s00b_ticket_facts", [{"summary": "Check log thao tác (mẫu)", "description": text,
                                              "order_code": "99001000000000000002101", "goal": "", "required":
                                              _table("ams_required_fields")["rows"], "ticket_error": "",
                                              "monitor_email": "m@mock.example"}])[0]


@pytest.mark.parametrize("text,code", [
    ("Mã user thao tác: NV-MOCK-2103.", "nv-mock-2103"),       # the trailing dot is not part of the code
    ("Nhờ kiểm tra user 106119 đã thu tiền đơn", "106119"),
    ("Mã inside: 00017", "00017"),
    ("Mã inside : 42113", "42113"),
    ("Acc name: MoHN2", "mohn2"),
    ("Acc name : baobtg", "baobtg"),
    ("Account: nv.mau21", "nv.mau21"),
    ("Acc name MoHN2", "mohn2"),
    ("Mong muốn: xác nhận user thao tác", ""),                 # a label without a code is no code
    ("Không nêu mã ai.", ""),
    ("nhờ anh/chị bổ sung/làm rõ: Mã inside / Acc name.", ""),
    ("Acc name: ", ""),
    ("Mã inside:", ""),
    # review F-2: the 23-digit order code after «user tạo đơn» is not a user code (AD-3: unsure ⇒ no code)
    # review F-2: mã đơn 23 số đứng sau «user tạo đơn» không phải mã user (AD-3: không chắc ⇒ không có mã)
    ("Nhờ check user tạo đơn 99001000000000000002101 lúc 08:05.", ""),
    ("Đơn 99001000000000000002101, user tạo 99001000000000000002101.", ""),
    ("Mã inside: 99001000000000000002101", ""),
    ("Acc name: 99001000000000000002101", ""),
])
def test_the_asked_user_is_the_code_written_in_the_ticket(text, code):
    assert _ticket_facts(text)["asked_user"] == code


@pytest.mark.parametrize("comment,want_raw,want_norm", [
    ("Mã inside: 00017", "00017", "00017"),
    ("Inside: 42113", "42113", "42113"),
    ("Acc name: MoHN2", "MoHN2", "mohn2"),
    ("Acc name: baobtg", "baobtg", "baobtg"),
    ("NVBH: 00017", "00017", "00017"),
    ("NVBH: baobtg", "baobtg", "baobtg"),
    ("Nhân viên bán hàng: 42113", "42113", "42113"),
    ("NV: 00017", "00017", "00017"),
    ("Nhân viên: MoHN2", "MoHN2", "mohn2"),
    ("QL: 00017", "00017", "00017"),
    ("Quản lý: anndm", "anndm", "anndm"),
    ("Dược sĩ: 42113", "42113", "42113"),
    ("DS: MoHN2", "MoHN2", "mohn2"),
    ("Trưởng ca: 106119", "106119", "106119"),
    ("Nhân viên bán thuốc: 42113", "42113", "42113"),
    ("NV shop: 00017", "00017", "00017"),
    ("Nhân viên shop: MoHN2", "MoHN2", "mohn2"),
    ("CTV: 12345", "12345", "12345"),
    ("NV ecom: 42113", "42113", "42113"),
    ("ecom: MoHN2", "MoHN2", "mohn2"),
])
def test_ma_inside_or_acc_name_in_comment_satisfies_user_field(comment, want_raw, want_norm):
    """1.4.6: supplying a user code or Acc name with any of the 17 role keywords or «Acc name»
    in a follow-up comment satisfies SR-22.1's required user field and populates asked_user / asked_raw."""
    user_row = next(r for r in _table("ams_required_fields")["rows"]
                    if r["use_case"] == UC and r["field"] == "user")
    assert len(user_row["pattern"]) <= 200
    desc = "Mô tả hành động: nhân viên tạo đơn.\nMong muốn: xác nhận"
    missing_before = _facts(desc, order_code="99001000000000000002101")
    assert "mã user thao tác" in missing_before["missing"] and missing_before["complete"] == 0
    got = _facts(desc, order_code="99001000000000000002101", comments=[{"author": "nv.mau21", "body": comment}])
    assert got["complete"] == 1 and got["missing"] == []
    assert (got["asked_raw"], got["asked_user"]) == (want_raw, want_norm)


@pytest.mark.parametrize("bad_comment", [
    "Mã shop: 89901",
    "Nhân viên: chưa rõ",
    "NVBH: bấm nhầm thu tiền",
    "QL: nhờ kiểm tra giúp",
    "đơn ecom 99001000000000000002101",
])
def test_non_user_phrases_do_not_satisfy_sr221_user_field(bad_comment):
    """1.4.6: shop codes, order codes, and prose after role labels must not false-match."""
    desc = "Mô tả hành động: nhân viên tạo đơn.\nMong muốn: xác nhận"
    got = _facts(desc, order_code="99001000000000000002101", comments=[{"author": "nv.mau21", "body": bad_comment}])
    assert "mã user thao tác" in got["missing"] and got["complete"] == 0 and got["asked_user"] == ""


def test_an_order_code_after_a_user_label_leaves_the_user_field_missing():
    """Review F-2: the shared ``user`` row of ``ams_ticket_required_fields`` must not count a 23-digit order code
    as «mã user thao tác» — the ticket is ``info_incomplete``, not complete.
    Review F-2: dòng ``user`` dùng chung không được coi mã đơn 23 số là «mã user thao tác»."""
    facts = _ticket_facts("Nhờ check user tạo đơn 99001000000000000002101 lúc 08:05.\nMong muốn: xác nhận")
    assert "mã user thao tác" in facts["missing"] and facts["complete"] == 0


def test_the_ticket_s_user_field_is_never_read():
    """AD-3: the «User» / reporter field of a TADS ticket is the shop user who SENT it — never read as asked_user
    (s03d_ticket_text reads reporter_name solely for the Dear [~reporter] greeting on missing_info / info_incomplete)."""
    s00b = _steps(WF)["s00b_ticket_facts"]
    assert not {"reporter", "user", "requester"} & set(s00b["inputs"]["rows"][0])
    assert "reporter" not in json.dumps([s for s in _wf()["definition"]["steps"] if s["id"] != "s03d_ticket_text"])


def test_the_match_names_steps_creator_and_last_editor_or_says_not_on_the_order():
    assert _pinned("c_complete_ticket_order_read", "outputs.s02b_check.rows_derived.0.asked_text") == \
        "Mã user ticket nêu (NV-MOCK-2103) có trên đơn: xác nhận thu tiền lúc 10/11/2026 08:20."
    assert _pinned("e_asked_user_not_on_order", "outputs.s02b_check.rows_derived.0.asked_text").endswith(
        "không có trên đơn (không ở bước nào, không phải người tạo hay người sửa đơn lần cuối).")
    assert _pinned("f_asked_user_is_the_last_editor", "outputs.s02b_check.rows_derived.0.asked_text") == \
        "Mã user ticket nêu (NV-MOCK-2109) có trên đơn: người sửa đơn lần cuối lúc 10/11/2026 15:40."
    # the match is a fact line, never a conclusion
    assert "asked" not in json.dumps(_steps(WF)["s03a_detect"]["params"]["rules"])


def test_ad5_the_last_edit_never_names_who_edited_a_field():
    # FB-0055: the order_read note is the AMS template; the fact sentence is still derived (image / card) from s01b
    sentence = _value("f_asked_user_is_the_last_editor", "outputs.s01b_order_facts.rows_derived.0.modified_sentence")
    assert "hệ thống chỉ lưu lần sửa cuối, không cho biết trường nào được sửa" in sentence
    assert "hẹn giao hiện tại: 10/11/2026 17:00" in sentence
    assert "cập nhật thời gian hẹn giao" not in sentence  # the ticket's question is not echoed as a fact


# ------------------------------------------------------------------------------- golden (R-9)
def test_the_golden_covers_every_branch_and_runs_offline():
    cases = _cases()
    kinds = {c["kind"] for c in cases.values()}
    assert kinds == {"missing_info", "order_not_found", "order_read", "info_incomplete", "no_monitor", "lookup_failed"}
    assert len(cases) >= 8
    assert {cid: _value(cid, "run.status") for cid in cases} == {
        cid: c["expect"]["decisions"]["run.status"] for cid, c in cases.items()}
    for cid in ("i_no_monitor_degrades", "j_lookup_504_degrades", "k_jira_unreadable_degrades"):
        assert _value(cid, "run.status") == "degraded" and _value(cid, "outputs.s03e_handoff.target_workflow") is None
    assert _value("i_no_monitor_degrades", "calls.lc-rsa-order-read.getOrderHistory") == 0
    assert _value("b_order_refused_403", "outputs.s03a_detect.decisions.0.check_id") == "order_not_found"
    assert _value("h_log_expired_is_a_note_not_a_conclusion", "outputs.s03a_detect.decisions.0.check_id") == "order_read"
    assert _value("h_log_expired_is_a_note_not_a_conclusion",
                  "outputs.s01e_log_scope.rows_derived.0.log_note").startswith("log đã hết hạn lưu")
    broken = _cases(f"{WF}_broken")
    assert list(broken) == ["c_complete_ticket_order_read"]


def test_the_note_stays_within_the_cap_of_the_approval_card():
    row = {"issue_key": "TADS-99999", "issue_type": "Support", "order_code": "9" * 23, "code_valid": 1,
           "missing": ["mô tả hành động thao tác trên đơn", "mã user thao tác", "mong muốn"],
           "order_sentence": "S" * 900, "people_text": "P" * 900, "asked_text": "A" * 400,
           "modified_sentence": "M" * 300, "log_note": "L" * 200, "order_found": 1, "check_id": "info_incomplete",
           "reason": "R" * 300, "pl_row": "", "assignee_row": "", "evidence_ref": "", "evidence_filename": "x.png",
           "ticket_unread": 0, "ticket_unread_text": "",
           "reply_result_row": "", "reply_cause_row": ""}
    assert len(_derive(WF, "s03d_ticket_text", [row])[0]["ticket_note"]) <= 4000  # W1-02 cuts at 4000


# ------------------------------------------------------------------------------- W1 (R-1)
def _w1_table(name: str) -> dict:
    return next(t for t in _load(W1)["tables"] if t["name"] == name)


def test_w1_routes_fields_and_dispatch_carry_sr_22_1():
    assert {"use_case": UC, "workflow_id": WF, "needs_confirmation": 0, "concludes": True} in _w1_table("ams_use_case_routes")["rows"]
    assert {"project": "TADS", "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": True,
            "monitor_ams_required": True, "ack_comment": "", "required_in_use_case": True, "labels": [], "final_assign_manual": False} in \
        _w1_table("ams_use_case_fields")["rows"]  # #2502: W1-01 trao Monitor đã chọn (khuôn #2218); #2841 ack_comment; #2845 required_in_use_case
    w01 = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")
    act = next(s for s in w01["definition"]["steps"] if s["id"] == "s07c_action")
    # 1.38.0 / keywords 1.9.0: ci shipped 1.37.0 / 1.8.0 with the SR-22.2 voucher row (review F-1)
    # 1.38.0 / keywords 1.9.0: ci đã ship 1.37.0 / 1.8.0 có dòng voucher SR-22.2 (review F-1)
    assert WF in act["params"]["allowed_targets"] and w01["version"] == "1.127.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2377: SR-24.01 image row (ghép ci); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420 (s08d image shrink); #2413 R-11; #2411-#2413; #2367 (code in name); #2414; #2375; #2394 rebind; #2321 INC-02.1 fields row; #2302 INC-12.3 route / keywords / INC-12.x fields (ci sync); #2345: W1-01 1.53.0 (s03v_requester_version); #2357: W1-01 1.52.0 (fields_plan@1.2.0); #2201 K5 (s06_chat_confirm); #2025 W1-01 1.47.1 (+ INC-06.1 target), then #2332 fields_plan@1.1.0, then #2333 s03r_required; #2205 (+ wf_ams_sr_24_1 target, above ci 1.46.1); #2293 route INC-13.1; #2275 library-ams-intake; #2219 monitor chosen (fields 1.19.0); #2177 monitor chosen (fields 1.18.0); #2263 SR-05.1 (fields 1.17.0); #2090 monitor chosen; #2259 (s07e/s07f single_card); #2253; #2091; #2218; #2171; #2190; #2192; #2160
    assert _w1_table("ams_use_case_keywords")["version"] == "1.45.0"  # #2536 INC-24.1 (routes 1.17.0, keywords 1.28.0 two TADS rows, fields 1.32.0); #2321 INC-02.1 five FADS rows (1.25.0); #2389: INC-02.2 three FADS rows (1.16.0); #2413 none_of column + INC-03.1 / 03.2 / 05.1 rows; #2302 INC-12.3 rows (ci sync, above 1.13.0); #2205: + SR-24.01 keyword rows (ci 1.11.0); #2293 INC-13.1 «compare báo cáo quỹ»; #2253 INC-20.1 rows → INC-03.1
    assert any(r["use_case"] == "SR-22.2" and r["all_of"][0] == "(?i)voucher" and r["project"] == "TADS"
               for r in _w1_table("ams_use_case_keywords")["rows"])  # the #2090 row survived the merge
    draft = _load(PACKS / "drafts/ams-w1-ticket-coordination.json")
    assert {"use_case": UC, "workflow_id": WF} in next(t for t in draft["tables"] if t["name"] == "ams_use_case_routes")["rows"]


def test_w1_keyword_rows_of_sr_22_1_are_tads_only():
    rows = [r for r in _w1_table("ams_use_case_keywords")["rows"] if r["use_case"] == UC]
    assert {r["project"] for r in rows} == {"TADS"}
    assert [r["all_of"][0] for r in rows] == ["(?i)log\\ thao\\ tác", "(?i)lịch\\ sử\\ thao\\ tác", "(?i)user\\ thao\\ tác"]
    sr223 = {r["all_of"][0] for r in _w1_table("ams_use_case_keywords")["rows"] if r["use_case"] == "SR-22.3"}
    assert "(?i)log\\ thao\\ tác" not in sr223 and "(?i)log\\ cấp\\ phát" in sr223


@pytest.mark.parametrize("key,text,owner", [
    ("TADS-1", "Check log thao tác của user trên đơn hàng 99001000000000000002101", UC),
    ("TADS-1", "Nhờ xem lịch sử thao tác đơn 99001000000000000002101", UC),
    ("TADS-1", "[RSA] Nhờ kiểm tra log cấp phát hoá đơn điện tử cho đơn 99001000000000000000001", "SR-22.3"),
    ("TADS-1", "Nhờ kiểm tra đơn hàng, hoá đơn điện tử và log thao tác", ""),  # tie ⇒ AMS confirms
    ("FADS-1", "Check log thao tác của user trên đơn hàng ICT", "SR-23.1"),
    ("VADS-1", "Check log thao tác của user trên đơn hàng", "SR-02.1-VAC"),  # #2086: not SR-22.1 (TADS-only rows); the vaccine chain has its own use case now
])
def test_w1_routes_each_project_to_its_own_use_case(key, text, owner):
    assert _route(key, text) == owner


def test_w1_reverting_the_row_gives_the_ticket_back_to_sr_22_3():
    rows = json.loads(json.dumps(_w1_table("ams_use_case_keywords")["rows"]))
    for r in rows:
        if r["use_case"] == UC:
            r["use_case"] = "SR-22.3"
    assert _route("TADS-1", "Check log thao tác của user trên đơn hàng", rules=rows) == "SR-22.3"


# ------------------------------------------------------------------------------- INC-08.1 points 4 + 6 (#2132 1.1.0)
def test_every_conclusion_the_rules_can_reach_has_a_row_with_a_requester_reply():
    """CI run_fb2ae32d13144ed1 (TADS-67457): missing_info handed W1-02 a card with no reply because
    SR-22.1 had a row for order_read only. Removing any row below turns this red."""
    rule_ids = [r["id"] for r in _steps(WF)["s03a_detect"]["params"]["rules"]]
    rows = {r["conclusion"]: r for r in _table("ams_w2_conclusions")["rows"]
            if (r["use_case"], r["project"]) == (UC, "TADS")}
    assert sorted(rows) == sorted(rule_ids)
    for rid in rule_ids:
        assert rows[rid]["requester_reply_result"].strip() and rows[rid]["requester_reply_cause"].strip(), rid
        assert "s0" not in rows[rid]["requester_reply_result"] + rows[rid]["requester_reply_cause"]  # no step codes


def test_the_hand_off_carries_the_reply_and_the_image_like_inc_08_1():
    hand = _steps(WF)["s03e_handoff"]["params"]
    # #2485: + assignee_team (the team picks one person of PL1.1, as SR-22.2 #2433)
    assert hand["business_keys"] == ["assignee", "assignee_team", "issue_type_to", "pl", "monitor", "reply_cause", "reply_result", "reply_only", "reply_text"]
    inputs = hand["handoff_inputs"]
    assert inputs["reply_result"] == "${s03d_ticket_text.rows_derived.0.reply_result}"
    assert inputs["reply_cause"] == "${s03d_ticket_text.rows_derived.0.reply_cause}"
    assert inputs["reply_only"] == "${s03d_ticket_text.rows_derived.0.handoff_reply_only}"
    assert inputs["reply_text"] == "${s03d_ticket_text.rows_derived.0.handoff_reply_text}"
    assert inputs["evidence_ref"] == "${s03c_evidence.report.ref?}"
    assert inputs["evidence_filename"] == "order-log-evidence-${run_id}.png"
    assert "evidence_files" not in inputs
    assert all("${" in str(v) for v in inputs.values())  # path-only
    s03d = _steps(WF)["s03d_ticket_text"]["inputs"]["rows"][0]
    assert s03d["reply_result_row"] == "${s03b_conclusion.rows_mapped.0.requester_reply_result?}"
    assert s03d["reply_cause_row"] == "${s03b_conclusion.rows_mapped.0.requester_reply_cause?}"


@pytest.mark.parametrize("case", ["a_missing_info", "b_order_refused_403", "c_complete_ticket_order_read",
                                  "d_missing_action_asks_back"])
def test_each_conclusion_reaches_w1_02_with_an_empty_reply_so_w1_04_is_skipped(case):
    assert _value(case, "outputs.s03e_handoff.target_workflow") == "wf_ams_w1_02"
    result = _value(case, "outputs.s03d_ticket_text.rows_derived.0.reply_result")
    cause = _value(case, "outputs.s03d_ticket_text.rows_derived.0.reply_cause")
    assert result == "" and cause == ""
    assert result == _pinned(case, "outputs.s03d_ticket_text.rows_derived.0.reply_result")
    assert cause == _pinned(case, "outputs.s03d_ticket_text.rows_derived.0.reply_cause")


def test_a_conclusion_without_a_table_row_degrades_instead_of_an_empty_hand_off():
    """Review P2 (#2132 1.1.0): table_lookup is a LEFT merge — check_id survives a missing row, so the
    hand-off guard reads the row's own ``conclusion``. Runtime path: drop the SR-22.1 missing_info row
    from the finished pack, run golden case a_missing_info on the fake engine ⇒ degraded, no W1-02."""
    from services.runtime.ai.eval.workflow_golden_data import build_view, resolve_view
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    pack = load_pack_file("ams-w2-order-payment-investigation.json")
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    table["rows"] = [r for r in table["rows"] if (r["use_case"], r["conclusion"]) != (UC, "missing_info")]
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    out = Path(tempfile.mkdtemp())
    golden = out / "one.jsonl"
    keep = [ln for ln in lines[1:] if json.loads(ln)["id"] == "a_missing_info"]
    golden.write_text(chr(10).join([lines[0], *keep]) + chr(10), "utf-8")
    run_golden(golden, out / "run", compile_workflows(pack, "long_chau"), tenant="long_chau")
    view = build_view(json.loads((out / "run" / "results.jsonl").read_text("utf-8").splitlines()[0]))
    assert resolve_view(view, "run.status")[1] == "degraded"
    assert resolve_view(view, "outputs.s03e_handoff.target_workflow")[1] is None
    assert "missing_info" in str(resolve_view(view, "run.error")[1])


# ------------------------------------------------------------------------------- #2502 R-11 / R-12 / R-14
# process step numbers («Bước 8:», «(Bước 2.1)») — not RSA's own step label «bước 99 chưa có nghĩa»
TECH_NOTE = re.compile(r"\bbước\s*\d+(?:\.\d+)?\s*[:)/→]|\(\s*bước\s*\d|\brsa\b|\baegis\b|\bapi\b|\brun_[0-9a-f]{3,}|đề\s+nghị\s+requester|chuyển\s+pl|"
                       r"người\s+phụ\s+trách|\bams\s+[^\W\d_]|xem\s+(?:ở\s+)?(?:bảng|ảnh)", re.IGNORECASE)  # rà độc lập P2-2 + phần chênh: no «xem (ở) bảng / ảnh»


def test_the_note_is_data_result_reason_only_on_every_branch():
    """#2502 (E2E TADS-67672 comment 1620825: «Kết luận: Bước 8: …»): per #2474 the comment states the data
    checked, the result and its reason — no step numbers, no request to the Requester, no AMS to-do, no PL /
    person (W1-02 writes PL + Assignee, W1-04 asks the Requester), no system / tool names. Red when reverted:
    any reason / sentence of 1.1.1 is back."""
    notes = {cid: c["expect"]["decisions"][NOTE] for cid, c in _cases().items() if NOTE in c["expect"]["decisions"]}
    assert len(notes) >= 11
    for cid, note in notes.items():
        assert not TECH_NOTE.search(note), (cid, TECH_NOTE.search(note).group(0))
        if _cases()[cid]["expect"]["decisions"].get("outputs.s03a_detect.decisions.0.check_id") == "order_read":
            assert note.startswith("Dear [~") and "\nKết luận: " not in note, cid  # FB-0055: AMS template
            assert [ln.split(": ")[0] for ln in note.split("\n")[1:]] == [
                "User cần kiểm tra", "Mã đơn hàng", "Thời gian", "Mong muốn"], cid
        else:
            assert "\nKết luận: " in note, cid
    for rule in _steps(WF)["s03a_detect"]["params"]["rules"]:
        assert not TECH_NOTE.search(rule["reason"]), rule["id"]
    # R-13: the order_read note is the AMS template now (FB-0055); the user table stays on the other branches
    assert "(chỉ lần cuối mỗi bước, không phải lịch sử)" in notes["d_missing_action_asks_back"]


def test_the_evidence_image_names_no_system_tool_or_run():
    """#2502 R-12 + 1.4.3: the image omits the source/fetched-at footer (table_evidence_image@1.3.0
    show_source_line=false) and «Giờ chốt đơn», and translates RSA order status to Vietnamese."""
    ev = _steps(WF)["s03c_evidence"]
    assert ev["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.3.0"}
    assert ev["inputs"]["source_note"] == ""
    assert ev["params"]["show_source_line"] is False
    labels = [item["label"] for item in ev["params"]["info"]]
    assert "Giờ chốt đơn" not in labels and "Giờ xác nhận thu tiền" not in labels
    assert "Trạng thái đơn" in labels and "Giờ hoàn tất" in labels
    # R-13 (rà độc lập P2-1): the image column and the approval-card table say «chỉ lần cuối mỗi bước», like SR-22.2
    last = "Bước (chỉ lần cuối mỗi bước)"
    params = ev["params"]
    assert params["columns"][0] == last and params["column_map"][0] == {"as": last, "from": "step_label"}
    table = next(r for r in _wf()["definition"]["result_steps"] if r["step"] == "s02a_people_table")
    assert table["labels"]["step_label"] == last
    shown = json.dumps(_wf()["definition"]["result_steps"], ensure_ascii=False)
    assert not re.search(r"\brsa\b|chuyển\s+pl|bước\s*\d", shown, re.IGNORECASE), shown  # P3-3: labels on the card
    # P3-2: the definition says the Monitor is the chosen one, never the ticket's
    wf = _wf()
    shown_wf = [wf["description"], wf["data_purpose"]] + [s["title"] for s in wf["definition"]["steps"]]
    assert not [x for x in shown_wf if re.search(r"Monitor (?:của )?ticket", x)], shown_wf
    assert "Monitor đã chọn" in wf["data_purpose"]


def test_the_hand_off_pins_the_chosen_monitor_the_team_and_the_reply_on_every_branch():
    """#2502 R-14 (rà senior P2-8): the golden pins what W1-02 receives — the Monitor the runner chose, the
    team only where a PL is suggested (order_read → rsa_offline, #2485), and the Requester reply."""
    hand = "outputs.s03e_handoff.inputs."
    pinned = {cid: c["expect"]["decisions"] for cid, c in _cases().items() if hand + "monitor" in c["expect"]["decisions"]}
    assert {"a_missing_info", "b_order_refused_403", "c_complete_ticket_order_read", "d_missing_action_asks_back"} <= set(pinned)
    for cid, dec in pinned.items():
        assert dec[hand + "monitor"] == _cases()[cid]["trigger"]["inputs"]["monitor"], cid
        assert dec[hand + "reply_result"] == "" and dec[hand + "reply_cause"] == "", cid
        read = dec.get("outputs.s03a_detect.decisions.0.reason", "").startswith("Đã đọc đơn")
        assert dec[hand + "assignee_team"] == ("rsa_offline" if read else None), cid


# ------------------------------------------------------------------------------- FB-0055 R-15 … R-18
def _facts(text: str, goal: str = "", **extra) -> dict:
    """s00b on a ticket text through the shared gate (as ``_ticket_facts``), with the chat ``requester_goal``."""
    row = {"summary": "Check log thao tác (mẫu)", "description": text, "order_code": "99001000000000000002101",
           "goal": goal, "required": _table("ams_required_fields")["rows"], "ticket_error": "",
           "monitor_email": "m@mock.example", **extra}
    return _derive(WF, "s00b_ticket_facts", [row])[0]


def _step5(**over) -> dict:
    """s03d on an order_read row, the inputs the workflow hands it (s00b facts + the chosen Monitor)."""
    row = {"issue_key": "TADS-2", "issue_type": "Support", "order_code": "99001000000000000002101", "code_valid": 1,
           "missing": [], "order_found": 1, "check_id": "order_read", "order_sentence": "Đơn tạo.",
           "people_text": "tạo: NV-1", "asked_text": "", "modified_sentence": "", "log_note": "", "reason": "R",
           "pl_row": "PL1.1", "assignee_row": "", "evidence_ref": "", "evidence_filename": "x.png",
           "ticket_unread": 0, "ticket_unread_text": "", "reply_result_row": "r", "reply_cause_row": "c",
           "team_row": "rsa_offline", "monitor": "90005", "assignee_username": "TrungTM7",
           "goal_text": "xác nhận người thu tiền", "time_text": "10/11/2026", "asked_raw": "NV-Mock-2103", **over}
    return _derive(WF, "s03d_ticket_text", [row])[0]


def test_step_5_note_is_the_five_line_ams_template_with_the_assignee_tag():
    """#2543 / R-15 / AD-19: exactly five lines, the Assignee tagged ``[~username]`` (fallback Monitor),
    no data / «Kết luận», and empty reply_result/reply_cause so W1-02 skips W1-04."""
    out = _step5()
    assert out["ticket_note"] == (
        "Dear [~TrungTM7], Reporter cần kiểm tra thông tin như sau:\nUser cần kiểm tra: NV-Mock-2103\n"
        "Mã đơn hàng: 99001000000000000002101\nThời gian: 10/11/2026\nMong muốn: xác nhận người thu tiền")
    assert out["reply_result"] == "" and out["reply_cause"] == ""
    assert _step5(assignee_username="")["ticket_note"].startswith("Dear [~90005],")
    assert _step5(asked_raw="", time_text="")["ticket_note"].split("\n")[1::2] == [
        "User cần kiểm tra: ticket không nêu", "Thời gian: ticket không nêu"]


def test_step_5_other_branches_keep_the_data_result_reason_note():
    for check_id in ("missing_info", "order_not_found", "info_incomplete"):
        out = _step5(check_id=check_id)
        assert not out["ticket_note"].startswith("Dear [~") and "\nKết luận: " in out["ticket_note"], check_id
        assert out["reply_result"] == "" and out["reply_cause"] == "", check_id


@pytest.mark.parametrize("text,date", [
    ("Check log đơn ngày 10/11/2026 và 12/11/2026. Mong muốn: xác nhận", "10/11/2026"),  # the first date wins
    ("Đơn tạo 5/1/2026 lúc 08:05. Mong muốn: xác nhận", "5/1/2026"),                       # d/m/yyyy
    ("Check log đơn không nêu ngày. Mong muốn: xác nhận", ""),                              # none ⇒ template says so
    ("Mã 123/456/78901 không phải ngày. Mong muốn: xác nhận", ""),
])
def test_the_time_is_the_first_date_the_requester_wrote(text, date):
    """R-16: dd/mm/yyyy (or d/m/yyyy) read from the ticket text; none ⇒ «ticket không nêu» in the note."""
    got = _facts(text)["time_text"]
    assert got == date
    assert _step5(time_text=got)["ticket_note"].split("\n")[3] == "Thời gian: " + (date or "ticket không nêu")


def test_the_goal_pattern_is_the_one_w1_row_not_a_copy():
    """R-17 / AD-20: the goal is matched with the ``goal`` row of ``ams_required_fields`` (one source, #2398)."""
    expr = _expr(WF, "s00b_ticket_facts", "goal_rx")
    assert "'goal'" in expr and "req_rules" in expr and "mong" not in expr  # read from the table rows, no literal
    w1_goal = [r["pattern"] for r in _w1_table("ams_required_fields")["rows"] if (r["use_case"], r["field"]) == (UC, "goal")]
    assert len(w1_goal) == 1
    assert _facts("Mong muốn: xác nhận")["goal_rx"] == w1_goal[0]


@pytest.mark.parametrize("text,goal", [
    ("Check log.\nMong muốn: xác nhận user đã thu tiền\nCảm ơn", "xác nhận user đã thu tiền"),  # diacritics kept, to EOL
    ("Check log.\nMong muốn: xác nhận user.  \nCảm ơn", "xác nhận user"),
    ("Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha\nMã đơn 80006523641796138406525.",
     "Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha"),
    ("Nhờ anh/chị check giúp em đơn này", "Nhờ anh/chị check giúp em đơn này"),
    ("Nhờ a/c hỗ trợ kiểm tra đơn", "Nhờ a/c hỗ trợ kiểm tra đơn"),
    ("Nhờ team AMS xác nhận user tạo đơn", "Nhờ team AMS xác nhận user tạo đơn"),
    ("Check log đơn.", ""),                                                                         # no goal, no default
])
def test_the_goal_is_the_requester_s_own_line_after_the_label(text, goal):
    assert _facts(text)["goal_text"] == goal


def test_tads_68133_nho_anh_chi_and_nvbh_satisfy_all_required_fields():
    """TADS-68133: «Nhờ anh/ chị kiểm tra...» satisfies goal and «Nhân viên bán hàng 66096» satisfies user."""
    desc = (
        "Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha\n"
        "Mã đơn 80006523641796138406525.\n"
        "Mô tả hành động: nhân viên tạo đơn và thu tiền đơn trong ngày 12/01/2026.\n"
        "Nhân viên bán hàng 66096 - QuyenLT26"
    )
    goal_rx = next(r["pattern"] for r in _w1_table("ams_required_fields")["rows"]
                   if (r["use_case"], r["field"]) == (UC, "goal"))
    assert len(goal_rx) + 15 <= 200  # SR-22.1 wraps goal_rx in ^([\s\S]*?)(?:...) for goal_at
    got = _facts(desc, order_code="80006523641796138406525")
    assert got["complete"] == 1 and got["missing"] == []
    assert got["asked_raw"] == "66096"
    assert got["goal_text"] == "Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha"


def test_the_goal_is_capped_at_200_characters():
    assert len(_facts("Mong muốn: " + "x" * 400)["goal_text"]) <= 200


def test_the_chat_requester_goal_wins_over_the_ticket():
    assert _facts("Mong muốn: câu trong ticket", goal="câu ở ô chat")["goal_text"] == "câu ở ô chat"
    assert _facts("Mong muốn: câu trong ticket")["goal_text"] == "câu trong ticket"


@pytest.mark.parametrize("text,asked", [
    ("Mã user thao tác: NV-Mock-2103.", "NV-Mock-2103"),   # trailing dot is not part of the code, case kept
    ("Nhờ kiểm tra user 106119 đã thu tiền đơn", "106119"),
    ("Không nêu mã ai.", ""),                              # nothing matched ⇒ the normalised asked_user (empty)
])
def test_the_asked_user_keeps_the_requester_s_case_and_falls_back_to_the_normalised_one(text, asked):
    facts = _facts(text)
    assert facts["asked_raw"] == asked
    if not asked:
        assert facts["asked_raw"] == facts["asked_user"]


def test_the_asked_user_falls_back_to_the_normalised_code_when_it_cannot_be_located():
    """Red when reverted: ``asked_at`` unmatched ⇒ a wrong slice of the ticket text instead of ``asked_user``."""
    out = _derive(WF, "s00b_ticket_facts", [{
        "summary": "x", "description": "", "order_code": "", "goal": "", "ticket_error": "", "monitor_email": "m@x",
        "required": _table("ams_required_fields")["rows"]}])[0]
    assert out["asked_raw"] == out["asked_user"] == ""


def test_step_5_hands_over_without_narrative_and_without_confirmed_false():
    """R-18: only order_read skips W1-02's narrative; the hand-off keeps rsa_offline and never sends
    ``confirmed = false`` ⇒ W1-02 takes ``conclusion_run`` and moves the ticket to «1. Confirm»."""
    assert _step5()["handoff_skip_narrative"] is True and _step5()["handoff_team"] == "rsa_offline"
    for check_id in ("missing_info", "order_not_found", "info_incomplete"):
        assert _step5(check_id=check_id)["handoff_skip_narrative"] is None, check_id
    hand = _steps(WF)["s03e_handoff"]["params"]
    assert hand["handoff_inputs"]["skip_narrative"] == "${s03d_ticket_text.rows_derived.0.handoff_skip_narrative?}"
    assert hand["handoff_inputs"]["assignee_team"] == "${s03d_ticket_text.rows_derived.0.handoff_team?}"
    assert "confirmed" not in hand["handoff_inputs"] and "confirmed" not in hand["business_keys"]
    w1_02 = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_02")
    assert {"skip_narrative", "assignee_team"} <= {i["name"] for i in w1_02["definition"]["inputs"]}
    # the golden pins what W1-02 receives
    hin = "outputs.s03e_handoff.inputs."
    for cid in ("c_complete_ticket_order_read", "e_asked_user_not_on_order"):
        dec = _cases()[cid]["expect"]["decisions"]
        assert dec[hin + "skip_narrative"] is True and dec[hin + "assignee_team"] == "rsa_offline", cid
        assert hin + "confirmed" not in dec
    assert _cases()["a_missing_info"]["expect"]["decisions"].get(hin + "skip_narrative") in (None, False)


def test_order_code_falls_back_to_unique_23_digit_code_in_ticket_comments():
    """When W1-01 hands over an empty or malformed order_code, SR-22.1 recovers a unique
    23-digit code from ticket text (including requester comments)."""
    desc = "Mô tả hành động: nhân viên tạo đơn.\nMã user thao tác: NV-MOCK-2103.\nMong muốn: xác nhận"
    code = "99001000000000000002101"
    other = "99001000000000000002102"

    # Empty input + single 23-digit code in comment -> extracted & lookup ready
    got = _facts(desc, order_code="", comments=[{"author": "nv.mau21", "body": f"Mã đơn: {code}"}])
    assert (got["code"], got["code_valid"], got["complete"]) == (code, 1, 1)
    assert [x["order_code"] for x in got["lookup"]] == [code]

    # Explicit valid 23-digit input wins over comment code
    explicit = _facts(desc, order_code=other, comments=[{"author": "nv.mau21", "body": f"Mã đơn: {code}"}])
    assert explicit["code"] == other and explicit["code_valid"] == 1

    # Malformed input recovers when comment supplies a unique 23-digit code, else keeps malformed for note
    recovered = _facts(desc, order_code="9900121", comments=[{"author": "nv.mau21", "body": code}])
    assert recovered["code"] == code and recovered["code_valid"] == 1
    still_bad = _facts(desc, order_code="9900121", comments=[])
    assert still_bad["code"] == "9900121" and still_bad["code_valid"] == 0 and still_bad["lookup"] == []

    # Two distinct 23-digit codes in comments without an explicit input -> multi-order (1.5.0) looks up both
    multi = _facts(desc, order_code="", comments=[{"author": "nv.mau21", "body": f"Đơn {code} hay {other}"}])
    assert multi["code"] == code and multi["code_valid"] == 1 and [x["order_code"] for x in multi["lookup"]] == [code, other]

    # Golden case m_order_code_from_comment exercises the full end-to-end offline run
    assert _value("m_order_code_from_comment", "outputs.s03a_detect.decisions.0.check_id") == "order_read"
    assert _value("m_order_code_from_comment", "calls.lc-rsa-order-read.getOrderHistory") == 1


def test_missing_info_and_info_incomplete_send_reply_only_tagging_reporter():
    """missing_info, info_incomplete & order_not_found send reply_only + reply_text tagging [~reporter_name];
    only order_read leaves them off."""
    only_code = _step5(check_id="missing_info", code_valid=0, missing=[], reporter_name="baobtg")
    assert only_code["handoff_reply_only"] is True
    assert only_code["handoff_reply_text"] == (
        "Dear [~baobtg], nhờ anh/chị bổ sung thêm thông tin còn thiếu: Mã đơn hàng.")

    all_missing = _step5(
        check_id="missing_info", code_valid=0, reporter_name="baobtg",
        missing=["mô tả hành động thao tác trên đơn", "mã user thao tác", "mong muốn"])
    assert all_missing["handoff_reply_only"] is True
    assert all_missing["handoff_reply_text"] == (
        "Dear [~baobtg], nhờ anh/chị bổ sung thêm thông tin còn thiếu: "
        "Mã đơn hàng, Mô tả hành động thao tác trên đơn, User thao tác, ví dụ User: baobtg, Mong muốn.")

    incomplete = _step5(
        check_id="info_incomplete", code_valid=1, reporter_name="nv.mau21",
        missing=["mã user thao tác"])
    assert incomplete["handoff_reply_only"] is True
    assert incomplete["handoff_reply_text"] == (
        "Dear [~nv.mau21], nhờ anh/chị bổ sung thêm thông tin còn thiếu: User thao tác, ví dụ User: baobtg.")

    no_reporter = _step5(check_id="missing_info", code_valid=0, missing=[], reporter_name="")
    assert no_reporter["handoff_reply_text"] == (
        "Dear anh/chị, nhờ anh/chị bổ sung thêm thông tin còn thiếu: Mã đơn hàng.")

    other = _step5(check_id="order_read", code_valid=1, missing=[], reporter_name="baobtg")
    assert other["handoff_reply_only"] is False and other["handoff_reply_text"] == ""


@pytest.mark.parametrize("raw_status,expected", [
    ("Completed", "Hoàn tất"),
    ("Cancelled", "Đơn hủy"),
    ("Cancel", "Đơn hủy"),
    ("Confirmed", "Chưa hoàn tất"),
    ("FullReturn", "Trả hàng toàn phần"),
    ("PartialReturn", "Trả hàng một phần"),
    ("FinishDeposit", "Hoàn tất cọc"),
    ("VerifyFailed", "Xác thực thất bại"),
    ("CustomUnknown", "CustomUnknown"),
])
def test_order_status_is_translated_to_rsa_vietnamese(raw_status, expected):
    """1.4.3: RSA Long Châu orderStatusName is translated to Vietnamese as shown on the RSA UI."""
    status_vi = _steps(WF)["s01b_order_facts"]["inputs"]["rows"][0]["status_vi"]
    row = {
        "lookup": [{"order_code": "99001000000000000002101"}], "order_code": "99001000000000000002101",
        "found_code": "99001000000000000002101", "item_status": "succeeded", "item_reason": "", "item_code": "",
        "status": 4, "status_name": raw_status, "status_vi": status_vi,
        "created": "2026-11-13T14:37:00+07:00", "created_by": "00103", "commit": "", "modified": "", "modified_by": "",
        "employees": [], "timeline": [], "payment": {}, "delivery_target": "", "steps": [], "monitor_email": "m@x",
        "source": "",
    }
    got = _derive(WF, "s01b_order_facts", [row])[0]
    assert got["status_text"] == expected


