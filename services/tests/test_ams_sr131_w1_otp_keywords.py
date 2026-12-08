"""#2599 (spec ams-sr-13-1, trace TADS-67886): W1-01 keyword rows that route OTP / SMS / ZNS tickets to SR-13.1.

Before ams_use_case_keywords 1.27.0, SR-13.1 only had the single words SMS / ZNS / OTP (0.25 each),
so the real title «KH có SĐT … nhận được OTP» tied with SR-04.1 «SĐT» 0.25 (AMS picked by hand) and
«cài app nhưng không nhận được SMS OTP» went to SR-22.1 through «user thao tác» 1.
Fixtures are synthetic: masked phone numbers, mock ticket keys.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed.pack_tables import table_problems
from services.tests.test_ams_2578_inc12_w1_keywords import _fold_pattern
from services.tests.test_s1_w1_pack import _pack, _table, effective_step

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
NEW_PATTERNS = (
    ("(?i)(?<!xác\\s)(?<!tiếp\\s)nhận\\s+(được\\s+)?(mã\\s+)?(OTP|SMS|ZNS)",),
    ("(?i)nguồn\\s+(gửi|phát\\s+sinh)", "(?i)(OTP|SMS|ZNS|tin\\s+nhắn)"),  # #2670: + «phát sinh»
)

TITLE_OTP = "[AI TEST] KH có SĐT 090****131 nhận được OTP"
DESC_OTP = (
    "QA tiếp nhận Call Log 4970000, KH báo không đăng nhập hay thao tác nhưng nhận được OTP "
    "06/11 vào lúc 17:10.\nNhờ anh/chị hỗ trợ check giúp em nguồn gửi otp cho KH là nguồn nào vậy ạ."
)
NOT_RECEIVED = (
    "[80000] KH 090****131 cài app nhưng không nhận được SMS OTP ||*Shop*|80000|\n"
    "||*Mô tả*|user thao tác cài app khách lúc 16g58 ngày 10/11/2026 thông tin không nhận được "
    "OTP gửi qua SMS \\\\ Nhờ anh chị kiểm tra giúp em.|"
)

# #2670 (trace TADS-68073 run_e765240c8b5141cb): «nguồn phát sinh OTP» + «khiếu nại» tied SR-04.1 1.25.
TITLE_SRC = "[AI TEST] KH phản ánh nhận được OTP dù không thao tác đăng nhập"
DESC_SRC = (
    "Dear anh chị,\r\nHiện tại QA nhận được nhiều khiếu nại liên quan đến vấn đề khách không thao tác gì "
    "tại Long Châu nhưng nhận được nhiều tin nhắn OTP.\r\nEm gửi thông tin KH KN: SĐT nhận OTP 090****138, "
    "ngày nhận: 26/11\r\nNhờ anh chị kiểm tra nguồn phát sinh OTP KH nhận là từ nguồn nào (đăng nhập, "
    "đổi trả hàng,...), IP đăng nhập từ đâu và địa chỉ đó có trùng với IP shop LC, VX, FPT shop nào không "
)


def _new_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["use_case"] == "SR-13.1" and tuple(r["all_of"]) in NEW_PATTERNS]


def _score(text: str, rules: list, *, project: str = "TADS") -> tuple[str, dict[str, float]]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    step = effective_step(next(st for st in wf["steps"] if st["id"] == "s07a_project_key"))
    row = {"key": f"{project}-1", "text": text, "use_case_code": "", "target_user": "",
           "comments": None, "attachments": None, "kw_rules": rules}
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    r = out.iloc[0]
    return r["use_case"] or "", dict(r["kw_scores"] or [])


def test_sr131_rows_versions_and_regex_bounds():
    pack = _pack()
    table = next(t for t in pack["tables"] if t["name"] == "ams_use_case_keywords")
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    auth = json.loads((ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json")
                      .read_text("utf-8"))
    assert table["version"] == "1.41.0"
    assert wf["version"] == "1.105.0" and auth["workflows"]["wf_ams_w1_01"]["version"] == "1.105.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    assert table_problems(table) == []

    new = _new_rows(table["rows"])
    assert len(new) == 2
    assert all(r["weight"] == 1 and r["project"] == "" and r["none_of"] == [] for r in new)
    for r in new:
        for pat in r["all_of"]:
            re.compile(pat)
            re.compile(_fold_pattern(pat))
            assert len(_fold_pattern(pat)) <= 200
    # «tin nhắn» alone is not a rule: OmniSupport tickets talk about «tin nhắn» too.
    assert not any(r["all_of"] == ["(?i)tin\\s+nhắn"] for r in table["rows"])


def test_sr131_otp_titles_route_to_sr131():
    rules = _table(_pack(), "ams_use_case_keywords")
    cases = [
        TITLE_OTP + "\n" + DESC_OTP,                          # TADS-67886 shape (tie before)
        "[QA] KH có SĐT 090****132 nhận được OTP",            # real title shape, title only (tie before)
        "[QA] KH phản ánh nhận được OTP dù không thao tác đăng nhập",
        "KH 090****133 không nhận được mã OTP khi đăng nhập app",
        "Nhờ kiểm tra nguồn gửi tin nhắn ZNS tới KH 090****134",
        "kh co sdt 090****135 nhan duoc otp",                 # typed without accents (folded match)
        NOT_RECEIVED,                                          # SR-22.1 «user thao tác» 1 before
    ]
    for txt in cases:
        uc, sc = _score(txt, rules)
        assert uc == "SR-13.1", (txt, uc, sc)
    _, sc = _score(TITLE_OTP + "\n" + DESC_OTP, rules)
    assert sc == {"SR-04.1": 0.25, "SR-13.1": 2.25}


def test_sr131_rows_leave_other_tickets_alone():
    rules = _table(_pack(), "ams_use_case_keywords")
    # OTP entry error (no «nhận … OTP»): SR-13.1 keeps only the single-word 0.25.
    _, sc = _score("090****136: Cài app NTLC nhập OTP báo lỗi mã không chính xác", rules)
    assert sc.get("SR-13.1") == 0.25
    # «xác nhận» / «tiếp nhận» are not «nhận … OTP/SMS»: no +1 for SR-13.1.
    _, sc = _score("Nhập mã xác nhận OTP báo sai", rules)
    assert sc.get("SR-13.1") == 0.25
    _, sc = _score("Đã tiếp nhận SMS brandname của KH", rules)
    assert sc.get("SR-13.1") == 0.25
    # Chat tool messages without «nguồn gửi» or «nhận … OTP/SMS/ZNS» get nothing from SR-13.1.
    _, sc = _score("[OmniSupport] Lỗi gửi tin nhắn text/hình ảnh chậm", rules)
    assert "SR-13.1" not in sc
    # SR-04.1 own wording still wins.
    uc, _ = _score("Nhờ ẩn lịch sử mua hàng của KH SĐT 090****137", rules)
    assert uc == "SR-04.1"


def test_sr131_rows_removed_bring_back_tie_and_sr221():
    """Mutation proof: without the two rows the same tickets tie / go to SR-22.1 again."""
    rules = _table(_pack(), "ams_use_case_keywords")
    old = [r for r in rules if r not in _new_rows(rules)]
    assert len(old) == len(rules) - 2
    uc, sc = _score(TITLE_OTP + "\n" + DESC_OTP, old)
    assert uc == "" and sc == {"SR-04.1": 0.25, "SR-13.1": 0.25}
    uc, _ = _score(NOT_RECEIVED, old)
    assert uc == "SR-22.1"


@pytest.mark.parametrize("key,title,desc", [
    ("TADS-96788", TITLE_OTP.replace("090****131", "090 1234 567"), DESC_OTP),
    # #2670: TADS-68073 shape («khiếu nại» + «nguồn phát sinh OTP») / Phiếu dạng TADS-68073
    ("TADS-96789", TITLE_SRC, DESC_SRC.replace("090****138", "090 1234 568")),
])
def test_sr131_w1_01_e2e_routes_otp_ticket(tmp_path, key, title, desc):
    """Full W1-01 run on the fake engine: the TADS-67886-shaped ticket routes to wf_ams_sr_13_1.

    The ticket carries a readable phone like the real one, so the SR-13.1 required field is present
    and the routed run does not park on s04_approval (a masked phone would be «thiếu SĐT khách hàng»
    ⇒ ask-back approval, as designed). It is written with spaces («090 1234 567»): the required-field
    pattern accepts separators, while the golden PII gate (10 contiguous digits) does not count it.
    """
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant
    from services.tests.test_ams_w1_access_confirmation import _model

    pack = _pack()
    header = GOLDEN.read_text("utf-8").splitlines()[0]
    ticket = {"key": key, "summary": title, "status": "To Do", "priority": "High", "duedate": None,
              "updated": "2026-11-30T15:30:00.000+0700", "assignee": None, "reporter": "nv.mau02"}
    issue = {"key": key, "summary": title, "issuetype": "Support Request", "status": "Open",
             "priority": "High", "assignee": None, "reporter": "nv.mau02",
             "created": "2026-11-30T15:22:00.000+0700", "updated": "2026-11-30T15:30:00.000+0700",
             "duedate": "2026-12-07", "labels": [], "description": desc, "comments": [],
             "attachments": [], "links": [], "reporter_name": "nvmau02", "monitor_name": "70480",
             "monitor_email": "monitor.mau23@mock.example", "pl": []}
    case = {
        "id": "sr131_otp_title_routes", "kind": "routing", "tenant": "long_chau",
        "trigger": {"type": "run", "inputs": {"ticket": ticket}}, "as_user": "requester",
        "mock": {"fixtures": {}, "records": {"jira": [{"key": key, "outputs": {"jira_get_issue": issue}}]}},
        "approvals": [],
        "expect": {
            "decisions": {
                "writes_before_approval": 0,
                "outputs.s07a_project_key.rows_derived.0.use_case": "SR-13.1",
                "outputs.s07a_project_key.rows_derived.0.route_reason": "",
                "outputs.s07b_route.rows_mapped.0.workflow_id": "wf_ams_sr_13_1",
                "outputs.s03_evaluator.verdict.blocked": 0,
                "steps.s04_approval.status": "skipped",
            },
            "evidence": [{"conclusion": "outputs.s07a_project_key.rows_derived.0.use_case",
                          "tools": ["jira.jira_get_issue"]}],
        },
    }
    res = run_golden_by_tenant([header, json.dumps(case, ensure_ascii=False)], tmp_path / key, pack,
                               model=_model)
    failed_gates = [g for _, (_, scores, _) in res.items() for g in scores["gates"] if not g["pass"]]
    assert failed_gates == []
    assert_all_strict(res)


def test_sr131_otp_source_ticket_beats_sr041_complaint():
    """#2670: the TADS-68073 shape («khiếu nại» + «nguồn phát sinh OTP») routes to SR-13.1, no tie."""
    rules = _table(_pack(), "ams_use_case_keywords")
    uc, sc = _score(TITLE_SRC + " " + DESC_SRC, rules)
    assert uc == "SR-13.1", sc
    assert sc["SR-13.1"] == 2.25 and sc["SR-04.1"] == 1.25
    # Typed without accents (folded match) / Gõ không dấu
    uc, _ = _score("nho kiem tra nguon phat sinh otp cua kh khieu nai", rules)
    assert uc == "SR-13.1"
    # «phát sinh» alone (no OTP/SMS/ZNS/tin nhắn) earns nothing from this row / Không có OTP thì không cộng
    _, sc = _score("Nhờ kiểm tra nguồn phát sinh công nợ của shop", rules)
    assert "SR-13.1" not in sc
    # Mutation: the 1.30.0 row («nguồn gửi» only) brings the tie back / Bỏ «phát sinh» thì hoà lại
    old = [dict(r, all_of=["(?i)nguồn\\s+gửi", r["all_of"][1]]) if r in _new_rows(rules) and len(r["all_of"]) == 2
           else r for r in rules]
    uc, sc = _score(TITLE_SRC + " " + DESC_SRC, old)
    assert uc == "" and sc["SR-13.1"] == sc["SR-04.1"] == 1.25


# ------------------------------------------------------------------------------------------ #2762 (OQ-I, 2026-12-08)
NOTI_TICKETS = [
    "[AI TEST] KH không nhận được noti trên app Long Châu sau khi đặt đơn",
    "Khách báo không nhận được thông báo đẩy khi đơn đổi trạng thái",
    "App không bắn notification cho KH 090****139",
    "KH không thấy push thông báo về máy",
    "kh khong nhan duoc thong bao tren app",              # typed without accents (folded match)
    "Khách không nhận push từ app Long Châu",
]
NOT_NOTI_TICKETS = [
    "Nhờ kiểm tra push đơn lên OMS bị lỗi cho shop 80000",   # «push đơn» is another job
    "Đã push lại đơn nhưng chưa lên hệ thống",
    "Khách nhận thông báo lỗi khi đặt hàng",                 # a plain «thông báo» is not a push
    "Cần notify cho khách khi đơn xong",                      # not the word «noti» / «notification»
]


def _noti_row(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["use_case"] == "SR-13.1" and any("noti" in p for p in r["all_of"])]


def test_the_noti_row_is_one_weight_1_row_with_bounded_regexes():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_use_case_keywords")
    assert table["version"] == "1.41.0" and table_problems(table) == []
    rows = _noti_row(table["rows"])
    assert len(rows) == 1 and rows[0]["weight"] == 1 and rows[0]["project"] == "" and rows[0]["none_of"] == []
    for pat in rows[0]["all_of"]:
        re.compile(pat)
        re.compile(_fold_pattern(pat))
        assert len(_fold_pattern(pat)) <= 200


@pytest.mark.parametrize("text", NOTI_TICKETS)
def test_a_noti_only_ticket_routes_to_sr131(text):
    """Red when the row is dropped: no SR-13.1 score at all (the words SMS / ZNS / OTP are absent).
    Ticket chỉ nói noti tự vào SR-13.1."""
    uc, sc = _score(text, _table(_pack(), "ams_use_case_keywords"))
    assert uc == "SR-13.1", (text, uc, sc)


@pytest.mark.parametrize("text", NOT_NOTI_TICKETS)
def test_push_orders_and_plain_notices_do_not_route_to_sr131(text):
    _, sc = _score(text, _table(_pack(), "ams_use_case_keywords"))
    assert "SR-13.1" not in sc, (text, sc)


def test_without_the_noti_row_a_noti_ticket_is_not_sr131():
    rules = _table(_pack(), "ams_use_case_keywords")
    old = [r for r in rules if r not in _noti_row(rules)]
    assert len(old) == len(rules) - 1
    uc, _ = _score(NOTI_TICKETS[0], old)
    assert uc != "SR-13.1"
