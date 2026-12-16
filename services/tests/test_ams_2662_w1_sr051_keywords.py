"""#2662 (spec ams-sr-05-1-go-live, trace TADS-68071): W1-01 keyword rows that route KSNH tickets to SR-05.1.

Before ams_use_case_keywords 1.30.0 a real KSNH ticket (title «Tạo, Cập nhật code shop mới Long Châu …»,
no «SR-05.1» text) only scored SR-05.1 «Mã shop» 1 from the table header, which tied with INC-05.1
«Vaccine» 1 (column «Kho tổng Vaccine» / «Loại shop» Vaccine) and SR-12.1 «MRP» 1 (sentence «kéo data
MRP»), so W1-01 picked no use case and no SR-05.1 card was opened.
Fixtures are synthetic: shop codes 8999x, made-up addresses and accounts, mock ticket keys.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from services.runtime.workforce_seed.pack_tables import table_problems
from services.tests.test_ams_2578_inc12_w1_keywords import _fold_pattern
from services.tests.test_ams_sr131_w1_otp_keywords import _score
from services.tests.test_s1_w1_pack import _pack, _table

ROOT = Path(__file__).resolve().parents[2]
NEW_PATTERNS = (
    ("(?i)tạo,?\\s+(cập\\s+nhật\\s+)?code\\s+shop\\s+mới",),
    ("(?i)tạo\\s+trên\\s+inside\\s+kéo\\s+data",),
)

INTRO = (
    "Dear anh chị,\r\nNhờ team Hệ thống update địa chỉ thông tin shop và tạo trên inside kéo data MRP.. "
    "theo thông tin bên dưới giúp em ạ.\r\nEm cảm ơn!\r\n"
)
HEAD_16 = ("|Pháp nhân công ty|ASM|Khu Vực|Mã shop|Tên Long Châu|Tên viết tắt|Địa chỉ|Địa chỉ viết tắt|"
           "Kho tổng quản lý|Kho tổng chia tồn|Kho tổng Vaccine|TK TM FPT|Tên TK FPT|Vùng BH|Loại shop|Ghi chú|")
HEAD_13 = ("|Pháp nhân công ty|ASM|Khu Vực|Mã shop|Tên Long Châu|Tên viết tắt|Địa chỉ|Địa chỉ viết tắt|"
           "Kho tổng quản lý|Kho tổng chia tồn|TK TM FPT|Tên TK FPT|Vùng BH|")
ROW_LS = ("| HCM|ASM A|Hồ Chí Minh 2 - KV1|89991|LC HCM 12 Đường Mẫu, P. Mẫu|LC9991-HCM-12ĐM,M|"
          "12 Đường Mẫu, P. Mẫu, TP. Hồ Chí Minh|12 Đường Mẫu, P. Mẫu, TP. HCM|80001|80001| |111100189991|"
          "Tiền Việt Nam_LC9991-HCM-12ĐM,M|I|LifeStyle|Shop 2.0|")
ROW_VX = ("| HCM|ASM C|Miền Trung - KV22|58991|VX HTH 25 Đường Mẫu, P. Mẫu|VX991-HTH-25ĐM,M|"
          "25 Đường Mẫu, P. Mẫu, Tỉnh Hà Tĩnh|25 Đường Mẫu, P. Mẫu, Tỉnh Hà Tĩnh|80002|80002|57002|111100158991|"
          "Tiền Việt Nam_VX991-HTH-25ĐM,M|II|Vaccine|Shop 2.0|")
ROW_13 = ("| HCM|ASM D|Miền Bắc 2 - KV9|89992|LC HYN Thôn Mẫu, X. Mẫu|LC9992-HYN-TM,M|Thôn Mẫu, X. Mẫu, "
          "Tỉnh Hưng Yên|Thôn Mẫu, X. Mẫu, Hưng Yên|80002|80002|111100189992|Tiền Việt Nam_LC9992-HYN-TM,M|II|")
TITLE = "[AI TEST] Tạo, Cập nhật code shop mới Long Châu 89991-58991"
KSNH_16 = TITLE + "\n" + "Ticket kiểm thử AI, AMS không xử lý.\r\n\r\n" + INTRO + HEAD_16 + "\r\n" + ROW_LS + "\r\n" + ROW_VX
DESC_13 = INTRO + HEAD_13 + "\r\n" + ROW_13


def _new_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["use_case"] == "SR-05.1" and tuple(r["all_of"]) in NEW_PATTERNS]


def test_sr051_rows_versions_and_regex_bounds():
    pack = _pack()
    table = next(t for t in pack["tables"] if t["name"] == "ams_use_case_keywords")
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    auth = json.loads((ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json")
                      .read_text("utf-8"))
    assert table["version"] == "1.51.1"
    assert wf["version"] == "1.159.1" and auth["workflows"]["wf_ams_w1_01"]["version"] == "1.159.1"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    assert table_problems(table) == []

    new = _new_rows(table["rows"])
    assert [r["weight"] for r in new] == [2, 1]
    assert all(r["project"] == "" and r["none_of"] == [] for r in new)
    for r in new:
        for pat in r["all_of"]:
            re.compile(pat)
            re.compile(_fold_pattern(pat))
            assert len(_fold_pattern(pat)) <= 200


def test_ksnh_tickets_route_to_sr051():
    rules = _table(_pack(), "ams_use_case_keywords")
    cases = [
        KSNH_16,                                                    # TADS-68071 shape (3-way tie before)
        "Tạo, Cập nhật code shop mới Long Châu 89992\n" + DESC_13,  # 13-column sample (tie with SR-12.1 before)
        DESC_13,                                                    # description only, title lost
        "Tạo, Cập nhật code shop mới Long Châu 89993_Shop LIFESTYLE",  # title only
        "Tạo code shop mới Long Châu 89994",
        "tao, cap nhat code shop moi long chau 89995",              # typed without accents (folded match)
    ]
    for txt in cases:
        uc, sc = _score(txt, rules)
        assert uc == "SR-05.1", (txt[:60], uc, sc)
    _, sc = _score(KSNH_16, rules)
    # spec ams-sr-12-1-aegis OQ-6: SR-12.1 rows are FADS-locked — a TADS ticket no longer scores it
    assert sc["SR-05.1"] == 4.0 and sc["INC-05.1"] == 1.0 and "SR-12.1" not in sc


def test_sr051_rows_leave_other_tickets_alone():
    rules = _table(_pack(), "ams_use_case_keywords")
    # INC-05.1 / SR-12.1 own wording still wins; the new rows add nothing there.
    for txt, want, project in (
        ("Shop 89991 phiếu thu không đẩy qua Bravo", "INC-05.1", "TADS"),
        ("Nhờ kiểm tra MRP không chạy cho NCC 100200", "SR-12.1", "FADS"),  # FADS-locked (OQ-6)
    ):
        uc, sc = _score(txt, rules, project=project)
        assert uc == want and "SR-05.1" not in sc, (txt, uc, sc)
    # «tạo trên inside» without «kéo data» (e.g. an Inside account) and «code shop» without «tạo … mới».
    for txt in ("Nhờ tạo trên inside tài khoản cho nhân viên mới", "Code shop 89991 báo lỗi đăng nhập POS"):
        _, sc = _score(txt, rules)
        assert "SR-05.1" not in sc, (txt, sc)


def test_sr051_rows_removed_bring_back_tie():
    """Mutation proof: without the two rows the same tickets tie again (no use case picked)."""
    rules = _table(_pack(), "ams_use_case_keywords")
    old = [r for r in rules if r not in _new_rows(rules)]
    assert len(old) == len(rules) - 2
    uc, sc = _score(KSNH_16, old)
    # SR-12.1 is FADS-locked (OQ-6): the KSNH tie on TADS is SR-05.1 / INC-05.1 only
    assert uc == "" and sc["SR-05.1"] == sc["INC-05.1"] == 1.0 and "SR-12.1" not in sc
    uc, sc = _score(DESC_13, old)
    # without the FADS-locked SR-12.1 «MRP» hit (OQ-6) the old 1–1 tie is gone:
    # the 13-column sample routes to SR-05.1 outright — still never a wrong UC.
    assert uc == "SR-05.1" and sc["SR-05.1"] == 1.0 and "SR-12.1" not in sc


def test_sr051_w1_01_e2e_routes_ksnh_ticket(tmp_path):
    """Full W1-01 run on the fake engine: the TADS-68071-shaped ticket routes to wf_ams_sr_05_1."""
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant
    from services.tests.test_ams_w1_access_confirmation import _model

    pack = _pack()
    golden = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
    header = golden.read_text("utf-8").splitlines()[0]
    key = "TADS-96789"
    desc = KSNH_16.split("\n", 1)[1]
    ticket = {"key": key, "summary": TITLE, "status": "To Do", "priority": "High", "duedate": None,
              "updated": "2026-12-02T15:30:00.000+0700", "assignee": None, "reporter": "nv.mau02"}
    issue = {"key": key, "summary": TITLE, "issuetype": "Support Request", "status": "Open",
             "priority": "High", "assignee": None, "reporter": "nv.mau02",
             "created": "2026-12-02T15:22:00.000+0700", "updated": "2026-12-02T15:30:00.000+0700",
             "duedate": "2026-12-09", "labels": ["AI-TEST"], "description": desc, "comments": [],
             "attachments": [], "links": [], "reporter_name": "nvmau02", "monitor_name": "70480",
             "monitor_email": "monitor.mau23@mock.example", "pl": []}
    case = {
        "id": "sr051_ksnh_ticket_routes", "kind": "routing", "tenant": "long_chau",
        "trigger": {"type": "run", "inputs": {"ticket": ticket}}, "as_user": "requester",
        "mock": {"fixtures": {}, "records": {"jira": [{"key": key, "outputs": {"jira_get_issue": issue}}]}},
        "approvals": [],
        "expect": {
            "decisions": {
                "writes_before_approval": 0,
                "outputs.s07a_project_key.rows_derived.0.use_case": "SR-05.1",
                "outputs.s07a_project_key.rows_derived.0.route_reason": "",
                "outputs.s07b_route.rows_mapped.0.workflow_id": "wf_ams_sr_05_1",
            },
            "evidence": [{"conclusion": "outputs.s07a_project_key.rows_derived.0.use_case",
                          "tools": ["jira.jira_get_issue"]}],
        },
    }
    res = run_golden_by_tenant([header, json.dumps(case, ensure_ascii=False)], tmp_path / "sr051", pack,
                               model=_model)
    failed_gates = [g for _, (_, scores, _) in res.items() for g in scores["gates"] if not g["pass"]]
    assert failed_gates == []
    assert_all_strict(res)
