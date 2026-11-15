"""#2085 (spec ams-sr-23-ict-order-checks) — wf_ams_sr_23_3 «Check log cấp phát hóa đơn điện tử».

Ticket → RSA ICT order (getOrderCheckSnapshot) → the order's e-invoice through ict-einvoice-read
(official, then the temporary one when the official read failed / has no number) → a check table
"đạt / không đạt / không đối chiếu + lý do" → ONE conclusion → evidence image → WF-W1-02.
Pinned (red when reverted):

* AD-1 hand-written fragment, carried verbatim into the finished pack;
* AD-2 ONE source — the HĐĐT reads / texts live only in SR-23.3 (moved out of SR-02.1 2.0.2);
  error reasons, OMS step labels and the sheet's Bước 4.1 fields are W2 tables read by SR-23.2
  and SR-23.3 alike;
* owner OQ-3 «đọc dữ liệu + hỏi lại»; OQ-4 analogue: an order not completed (ICT status ∉ 3/4/5)
  is «không đối chiếu» with the invoice still shown;
* a revoked Console grant is VISIBLE («chờ cấp quyền Console») and decides nothing (#1916);
* chat result tables within the card caps; a closed set of exclusive conclusions.
"""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_sr_23_3.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_sr_23_3.jsonl"
WF = "wf_ams_sr_23_3"
CONCLUSIONS = {"missing_info", "order_not_found", "info_incomplete", "order_not_completed",
               "einvoice_not_read", "mismatch_found", "einvoice_temp_only", "einvoice_issued"}
BUOC_8 = {"missing_info", "order_not_found", "info_incomplete"}
KEY, NOTE = "outputs.s03a_detect.decisions.0.check_id", "outputs.s03d_ticket_text.rows_derived.0.ticket_note"
EINVOICE_FACTS = {"einvoice_state", "einvoice_doc", "einvoice_detail", "einvoice_text", "einv_date_vn"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict, wf_id: str = WF) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_load(W2), wf_id)["definition"]["steps"]}


def _table(name: str) -> dict:
    return next(t for t in _load(W2)["tables"] if t["name"] == name)


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def _d(case: str) -> dict:
    return _cases()[case]["expect"]["decisions"]


def _rows(case: str) -> dict[str, dict]:
    return {v["item"]: v for k, v in _d(case).items()
            if k.startswith("outputs.s02f_check_table.rows_templated.") and "$present" not in v}


def test_the_finished_workflow_is_the_fragment():
    from services.tests._dwf_finish_support import finished_text

    finished = json.loads(finished_text(W2.stem))
    assert _wf(finished) == _load(FRAGMENT)["workflow"] == _wf(_load(W2))
    assert finished["deployment"]["workflow_tenants"][WF] == ["fptshop"]
    assert f"workflow:{WF}" in _load(W2)["intent_labels"]


def test_one_source_for_the_einvoice_reads_and_the_shared_tables():
    pack = _load(W2)
    owners = {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
              for d in (s.get("params") or {}).get("derivations") or [] if d.get("as") in EINVOICE_FACTS}
    assert owners == {WF}  # SR-02.1 2.0.2 carried them (red on the old pack)
    callers = {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
               if (s.get("skill_ref") or {}).get("skill_id", "").startswith("mcp_ict_einvoice_read_")}
    assert callers == {WF}

    def readers(table):
        return {w["id"] for w in pack["workflows"] for s in w["definition"]["steps"]
                if f"${{table.{table}}}" in json.dumps(s.get("inputs"))}

    assert readers("ams_tool_error_labels") == readers("ams_ticket_required_fields") == {
        "wf_ams_sr_23_2", WF}
    assert readers("ams_oms_employee_steps") == {"wf_ams_sr_02_1", "wf_ams_sr_23_2", WF}
    fields = _table("ams_ticket_required_fields")["rows"]
    assert [r["label"] for r in fields if r["use_case"] == "SR-23.3"] == [
        "thời gian tạo, hoàn tất đơn hàng", "thông tin hoá đơn điện tử",
        "mã user thao tác tạo / hoàn tất đơn", "mong muốn"]  # the sheet's Bước 4.1


def test_every_table_pattern_compiles_within_the_expression_cap():
    """regex_match / regex_extract answer False / '' for a pattern over the cap — silently. The
    patterns are DATA here, so the static expression check never sees them: this test does."""
    from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN

    pats = [r["pattern"] for r in _table("ams_ticket_required_fields")["rows"] if r["pattern"]]
    pats += [r["match"] for r in _table("ams_tool_error_labels")["rows"] if r["match"]]
    for p in pats:
        assert len(p) <= _MAX_REGEX_PATTERN, p
        re.compile(p)


def test_reads_are_the_aegis_tools_and_nothing_is_written():
    steps = _steps()
    tools = {s["skill_ref"]["skill_id"] for s in steps.values() if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert tools == {"mcp_jira_jira_get_issue", "mcp_ict_order_read_get_order_check_snapshot",
                     "mcp_ict_einvoice_read_get_e_invoice_by_trans_code",
                     "mcp_ict_einvoice_read_get_temp_e_invoice_by_trans_code"}
    for sid in ("s01a_get_order_check_snapshot", "s02a_get_einvoice_by_trans_code",
                "s02b_get_temp_einvoice_by_trans_code"):
        assert steps[sid]["for_each"]["on_item_error"] == "continue"  # degrade-to-resolvable
    server = next(s for s in _load(W2)["mcp_servers"] if s["server_key"] == "ict-einvoice-read")
    assert (server["allow_tools"], server["token_strategy"], server["transport"]) == (
        ["getEInvoiceByTransCode", "getTempEInvoiceByTransCode"], "user", "aegis")
    assert steps["s03e_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"
    assert all(c["expect"]["decisions"]["writes"] == 0 for c in _cases().values())


def test_conclusions_are_exclusive_and_cover_every_reachable_fact_row():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == CONCLUSIONS
    for cv, found, complete, completed, state, mism in itertools.product(
            (0, 1), (0, 1), (0, 1), (0, 1), ("issued", "temp_only", "unread"), (0, 1)):
        if (cv == 0 and found == 1) or (found == 0 and completed == 1) or (state != "issued" and mism):
            continue  # unreachable: no code ⇒ no read; mismatches need an issued invoice
        row = {"code_valid": cv, "order_found": found, "complete": complete, "completed": completed,
               "issued": int(state == "issued"), "temp_only": int(state == "temp_only"),
               "unread": int(state == "unread"), "mismatches": mism}
        hit = [r["id"] for r in rules if all(
            row[c["column"]] > c["value"] if c["op"] == ">" else row[c["column"]] == c["value"]
            for c in r["conditions"])]
        assert len(hit) == 1, (row, hit)


def test_conclusion_rows_hand_over_to_ict1():
    rows = {r["conclusion"]: r for r in _table("ams_w2_conclusions")["rows"] if r["use_case"] == "SR-23.3"}
    assert set(rows) == CONCLUSIONS - BUOC_8
    assert {(r["project"], r["pl"], r["assignee"]) for r in rows.values()} == {("FADS", "ICT1", "")}


def test_owner_oq3_missing_fields_read_the_data_and_ask_back_without_a_verdict():
    d = _d("h_ticket_missing_fields_reads_and_asks_back")
    assert d[KEY] == "info_incomplete" and d["outputs.s03b_conclusion.rows_mapped.0.pl"] is None
    assert d["calls.ict-order-read.getOrderCheckSnapshot"] == d["calls.ict-einvoice-read.getEInvoiceByTransCode"] == 1
    assert d["outputs.s03d_ticket_text.rows_derived.0.evidence_files.0.ref"] == {"$present": True}
    assert "Đề nghị Requester bổ sung: thời gian tạo, hoàn tất đơn hàng; thông tin hoá đơn điện tử" in d[NOTE]
    assert "để tham khảo, chưa kết luận" in d[NOTE]
    assert _d("h2_no_invoice_info")["outputs.s00b_ticket_facts.rows_derived.0.missing"] == [
        "thông tin hoá đơn điện tử"]
    miss = _d("a_missing_info")
    assert miss[KEY] == "missing_info" and miss["calls.ict-order-read.getOrderCheckSnapshot"] == 0


def test_owner_oq4_an_order_not_completed_is_not_compared_and_still_shows_the_invoice():
    for case in ("f_open_order_temp_invoice", "f2_cancelled_order"):
        d = _d(case)
        assert d[KEY] == "order_not_completed"
        assert {r["status"] for r in _rows(case).values()} == {"không đối chiếu"}
        assert "Hoá đơn điện tử: " in d[NOTE]  # read and shown anyway
    from services.runtime.specs.expr_engine import evaluate

    ders = _steps()["s01b_order_facts"]["params"]["derivations"]

    def completed(status):
        col = dict.fromkeys(("error", "order_status", "created", "modified", "commit", "created_by", "modified_by"))
        col.update({"lookup": [{"order_code": "X1"}], "order_code": "X1", "found_code": "X1",
                    "order_status_code": status, "err_labels": []})
        for d in ders:
            col[d["as"]] = evaluate(d["expr"], {"col": col, **col})
        return col["completed"]

    # ict-nest-oms OrderStatus (RAI gitlab:1018 order-button.enum.ts:6-7)
    assert {s: completed(s) for s in range(1, 7)} == {1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 0}


def test_number_and_date_compare_with_the_requesters_values():
    ok = _rows("c_issued_number_and_date_match")
    assert (ok["Số hoá đơn"]["expected"], ok["Số hoá đơn"]["actual"], ok["Số hoá đơn"]["status"]) == (
        "201", "0000201", "đạt")  # leading zeros never decide
    assert ok["Ngày hoá đơn (giờ VN)"]["status"] == "đạt"
    assert _rows("d_number_mismatch")["Số hoá đơn"]["status"] == "không đạt"
    assert _rows("d2_date_mismatch")["Ngày hoá đơn (giờ VN)"]["status"] == "không đạt"
    assert {_d(c)[KEY] for c in ("d_number_mismatch", "d2_date_mismatch")} == {"mismatch_found"}
    chat = _d("c3_chat_number_and_date")
    assert (chat["outputs.s00b_ticket_facts.rows_derived.0.asked_no"],
            chat["outputs.s00b_ticket_facts.rows_derived.0.asked_date_text"]) == ("0000201", "04/11/2026")
    temp = _rows("e_completed_temp_only")
    assert (temp["HĐĐT của đơn"]["status"], temp["Số hoá đơn"]["status"]) == ("không đạt", "không đối chiếu")
    assert _d("e_completed_temp_only")[KEY] == "einvoice_temp_only"


def test_a_revoked_console_grant_is_visible_and_decides_nothing():
    d = _d("g2_console_grant_revoked")
    assert d[KEY] == "einvoice_not_read"  # same conclusion as any unread invoice (#1916)
    assert "chờ cấp quyền Console" in d[NOTE]
    assert "chờ cấp quyền Console" in _rows("g2_console_grant_revoked")["HĐĐT của đơn"]["actual"]
    assert "hệ thống HĐĐT trả 403" in _d("g_fis_403_both")[NOTE]  # FIS's own 403 is not a grant
    assert _d("g4_grant_revoked_ticket_incomplete")[KEY] == "info_incomplete"


def test_raw_tool_errors_never_reach_the_ticket_note_or_the_image():
    for case in _cases().values():
        d = case["expect"]["decisions"]
        text = d[NOTE] + json.dumps(d.get("outputs.s03c_evidence.report.frame", []), ensure_ascii=False)
        assert "McpCallError" not in text and "response:" not in text and "not allowed" not in text, case["id"]
        assert "chưa cấp" not in d[NOTE].replace("không kết luận HĐ chưa cấp", "")


def test_the_requesters_invoice_facts_come_from_the_ticket_text_on_the_w1_path():
    w1 = _load(PACKS / "ams-w1-ticket-coordination.json")
    s07c = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01"
                for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    handed = set(s07c["params"]["handoff_inputs"])
    own = {i["name"]: i for i in _wf(_load(W2))["definition"]["inputs"] if not i.get("handoff_only")}
    assert set(own) - handed == {"expected_invoice_number", "expected_invoice_date", "requester_goal"}
    assert all("chat" in own[n]["label"] for n in set(own) - handed)
    case = _cases()["c_issued_number_and_date_match"]
    assert not {"expected_invoice_number", "expected_invoice_date"} & set(case["trigger"]["inputs"])


def test_sr_02_1_no_longer_reads_or_states_the_einvoice():
    wf = _wf(_load(W2), "wf_ams_sr_02_1")
    assert "ict-einvoice-read" not in json.dumps(wf["definition"])
    assert "hóa đơn điện tử" not in wf["description"].lower()
    reply = next(d for s in wf["definition"]["steps"] for d in (s.get("params") or {}).get("derivations") or []
                 if d.get("as") == "reply")["expr"]
    assert "«Check log cấp phát hoá đơn điện tử»" in reply and "einvoice" not in reply


def test_chat_result_tables_fit_the_card():
    from services.runtime.ai.chat_card_run_result import (
        CHAT_RESULT_MAX_COLUMNS, CHAT_RESULT_MAX_ROWS, CHAT_RESULT_MAX_TABLES)

    result = _wf(_load(W2))["definition"]["result_steps"]
    assert len(result) <= CHAT_RESULT_MAX_TABLES
    assert all(len(r["columns"]) <= CHAT_RESULT_MAX_COLUMNS for r in result)
    assert all(len(_rows(c)) <= min(4, CHAT_RESULT_MAX_ROWS) for c in _cases())  # 4 check rows


def test_review_p1_1_an_unreadable_invoice_date_is_never_compared():
    """Pass 5 P1-1: dd/MM/yyyy is not ISO-8601 either — readability is the declared column, not the
    display text (red on 6a81d70b: «không đạt» + mismatch_found)."""
    for case in ("d3_unreadable_invoice_date_not_compared", "d4_slash_invoice_date_not_compared"):
        row = _rows(case)["Ngày hoá đơn (giờ VN)"]
        assert (row["status"], row["note"]) == ("không đối chiếu", "ngày trên HĐĐT không đọc được"), case
        assert _d(case)[KEY] == "einvoice_issued", case
    assert _d("d4_slash_invoice_date_not_compared")[
        "outputs.s02e_einvoice_facts.rows_derived.0.date_readable"] == 0
    exprs = {d["as"]: d["expr"] for d in _steps()["s02e_einvoice_facts"]["params"]["derivations"]}
    assert "einv_date_vn" not in exprs["date_checked"]  # one source: date_readable


def test_review_p1_2_every_vietnamese_spelling_of_the_ticket_reads_the_same():
    """Pass 5 P1-2: «Hóa» / «Hoá» / NFD / no accents — one folded key (fold_text), table patterns
    written once on it (red on 6a81d70b: info_incomplete)."""
    for case in ("h4_hoa_old_tone_counts_as_invoice_info", "h5_nfd_ticket_reads_like_nfc",
                 "h6_unaccented_invoice_words_count"):
        assert _d(case)["outputs.s00b_ticket_facts.rows_derived.0.missing"] == [], case
        assert _d(case)[KEY] == "einvoice_issued", case
    pats = [r["pattern"] for r in _table("ams_ticket_required_fields")["rows"] if r["pattern"]]
    assert all(p.isascii() and p == p.lower() for p in pats)  # written on the folded key
    for wf in ("wf_ams_sr_23_2", WF):
        exprs = {d["as"]: d["expr"] for d in _steps(wf)["s00b_ticket_facts"]["params"]["derivations"]}
        assert exprs["key"] == "fold_text(col['text'])[:10000]", wf  # regex text cap kept
        assert "regex_match(col['key'], cell_text(map_value('pattern', r)))" in exprs["missing"], wf


def test_review_p2_4_a_replacement_invoice_is_shown_never_passed():
    """Pass 5 P2-4 (OQ-10): only an original issuance can be «đạt» (red on 6a81d70b)."""
    row = _rows("d5_replacement_invoice_shown_not_passed")["HĐĐT của đơn"]
    assert row["status"] == "không đối chiếu" and "thay thế" in row["note"] and "OQ-10" in row["note"]
    assert _rows("d_number_mismatch")["HĐĐT của đơn"]["status"] == "đạt"  # tạo mới still passes
    exprs = {d["as"]: d["expr"] for d in _steps()["s02e_einvoice_facts"]["params"]["derivations"]}
    assert "'thay thế'" in exprs["issue_kind_text"] and "'thay thế'" not in exprs["einvoice_detail"]


def test_review_p1_2_folding_does_not_widen_the_invoice_info_pattern():
    """Code review of the P1-2 fix (P2): on the folded key «so» / «da» also spell «so sánh», «đa»,
    «dạ» — the pattern anchors them (số + digits, đã + verb), so these never count as invoice info."""
    from services.runtime.specs.expr_engine import ExprEngine

    pat = next(r["pattern"] for r in _table("ams_ticket_required_fields")["rows"]
               if r["field"] == "invoice_info")

    def counts(text: str) -> bool:
        return ExprEngine().evaluate("regex_match(fold_text(x), p)", {"x": text, "p": pat})

    for text in ["Hoá đơn này so với đơn trước", "Hoá đơn đa số khách lấy", "HĐ của khách dạ vâng",
                 "Hoá đơn chuẩn",
                 # the closing \b of the verb group: «đã có» must not read inside «đã cộng» (red
                 # without it: `da\s+co` matches the first letters of «cong»)
                 "Hoá đơn đã cộng dồn"]:  # cập / cấp fold to one word: an accepted collision (#2105)
        assert not counts(text), text
    for text in ["HĐ số 123", "Hóa đơn đã có", "HĐĐT chưa xuất", "Hoá đơn bị lỗi", "ký hiệu C26TMK",
                 "hoa don dien tu chua xuat"]:
        assert counts(text), text


def test_review_p1_2_a_long_ticket_still_matches_on_its_first_ten_thousand_characters():
    """The regex helpers answer False for a text over 10 000 chars (ReDoS cap), so an uncut key
    would read every required field of a long ticket as missing (silent «chưa đủ thông tin»). The
    key is cut at the cap in BOTH workflows that read the shared table; the invoice info given in
    the first lines is still found (red without the cut)."""
    from services.runtime.specs.expr_engine import ExprEngine

    pat = next(r["pattern"] for r in _table("ams_ticket_required_fields")["rows"]
               if r["field"] == "invoice_info")
    text = "Hóa đơn số 123 chưa xuất.\n" + "Nhật ký trao đổi. " * 800  # ~14 400 chars
    assert len(text) > 10_000
    for wf in ("wf_ams_sr_23_2", WF):
        expr = {d["as"]: d["expr"] for d in
                _steps(wf)["s00b_ticket_facts"]["params"]["derivations"]}["key"]
        key = ExprEngine().evaluate(expr, {"col": {"text": text}})
        assert len(key) <= 10_000 and key.startswith("hoa don so 123"), wf
        assert ExprEngine().evaluate("regex_match(k, p)", {"k": key, "p": pat}), wf


def test_review_p2_4_the_issue_kind_is_decoded_exactly_never_by_truncation():
    """invoiceType is an integer code (contract: 1 tạo mới, 2 thay thế, 3 huỷ, 4 điều chỉnh).
    A value that is not exactly one of the codes (1.5, true, 5, text) is NEVER read as «tạo mới»
    (= «đạt»): it is shown as «loại phát hành …» and not compared. Red with `int(num(...))`, which
    reads 1.5 / true as 1 and 2.9 as 2."""
    from services.runtime.specs.expr_engine import ExprEngine

    expr = {d["as"]: d["expr"] for d in
            _steps()["s02e_einvoice_facts"]["params"]["derivations"]}["issue_kind_text"]

    def kind(doc: object) -> str:
        return ExprEngine().evaluate(expr, {"col": {"einvoice_doc": doc}})

    for code, word in [(1, "tạo mới"), (2, "thay thế"), (3, "huỷ"), (4, "điều chỉnh"),
                       ("2", "thay thế"), (1.0, "tạo mới")]:
        assert kind({"invoiceType": code}) == word, code
    for odd in (1.5, 2.9, True, 5, "abc", ""):
        assert kind({"invoiceType": odd}).startswith("loại phát hành"), odd
    assert kind({"invoiceType": None}) == "" and kind({"numBill": "1"}) == "" and kind(None) == ""
