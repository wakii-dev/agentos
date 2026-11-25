"""#2077 (spec ams-sr-22-3-aegis) — wf_ams_sr_22_3, the W2 data of SR-22.3 (offline, no DB).

TADS ticket + order code → order facts (lc-rsa-order-read.getOrderHistory) → e-invoice facts
(lc-rsa-order-invoice-read.getOrderInvoice) → ONE conclusion of a closed set
(rule_table_decision) → one evidence image → WF-W1-02. Every rule is pack data (P1.2):

* AD-3 — no ``numBill`` is "chưa đọc được HĐ chính thức", never "not issued";
* AD-4 — status / invoiceFormType / nature are decoded by the table ``ams_einvoice_codes``,
  an unknown code says so, statusCQT / invoiceType stay raw codes;
* AD-5 — official ⇔ invoiceFormType 2 AND a numBill;
* AD-8 — the completion time is the timeline step of status 4 only (never modifiedDate,
  never commitTime, which is "giờ chốt đơn");
* AD-9 — the invoice answer's ``orderCode`` (may carry 24 digits) is never read;
* R-9 — a ticket asking who did it gets a sentence. Bản sửa 2 (#2108: buyer read, R-12 Bước 8,
  the evidence form) is pinned in ``test_ams_2108_sr223_rev2``; here only what it changed.

The golden (``wf_ams_sr_22_3.jsonl``) runs on the fake engine once per module here; the
R-8 gate itself is ``test_s3_w2_golden``. Red when reverted: each test below.
"""
from __future__ import annotations

import itertools
import json
import re
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_sr_22_3.jsonl"
INVOICE_FIXTURE = ROOT / "tools/mcp_mock/fixtures/lc-rsa-order-invoice-read.json"
WF = "wf_ams_sr_22_3"
SERVERS = {"lc-rsa-order-read": "getOrderHistory",
           "lc-rsa-order-invoice-read": "getOrderInvoice",
           "lc-rsa-order-invoice-buyer-read": "getOrderInvoiceBuyer"}  # + buyer: #2108
STEPS = ["s00a_jira_get_issue", "s00b_ticket_facts", "s01a_get_order_history",
         "s01b_order_facts", "s02a_get_order_invoice", "s02b_invoice_facts", "s02c_check_table",
         "s02d_get_order_invoice_buyer", "s02e_buyer_facts", "s03a_detect", "s03b_conclusion", "s03c_evidence", "s03d_ticket_text", "s03e_handoff"]
CONCLUSIONS = {"missing_info", "order_not_found", "order_not_completed", "einvoice_not_read",
               "mismatch_found", "einvoice_issued"}
#: words that would claim the e-invoice was NOT issued (AD-3 forbids them)
NOT_ISSUED = re.compile(r"(?i)chưa\s+(được\s+)?(cấp|xuất)|not issued")


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict, wf_id: str = WF) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_load(W2))["definition"]["steps"]}


def _derivation(step: str, name: str) -> str:
    return next(d["expr"] for d in _steps()[step]["params"]["derivations"] if d["as"] == name)


def _cases() -> dict[str, dict]:
    rows = GOLDEN.read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


@lru_cache(maxsize=1)
def _views() -> dict[str, dict]:
    """Every golden case run once on the fake engine (the finished pack, tenant long_chau)."""
    from services.runtime.ai.eval.workflow_golden_data import build_view
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    out = Path(tempfile.mkdtemp())
    code, _scores, _ = run_golden(GOLDEN, out, compile_workflows(
        load_pack_file(W2.name), "long_chau"), tenant="long_chau")
    assert code == 0
    views = {}
    for line in (out / "results.jsonl").read_text("utf-8").splitlines():
        record = json.loads(line)
        views[record.get("case_id") or record.get("id")] = build_view(record)
    return views


def _value(case: str, path: str):
    from services.runtime.ai.eval.workflow_golden_data import resolve_view

    found, value = resolve_view(_views()[case], path)
    return value if found else None


def test_a_published_read_only_long_chau_workflow_on_the_two_rsa_aegis_servers():
    pack = _load(W2)
    wf = _wf(pack)
    assert (wf["version"], wf["status"]) == ("1.2.6", "published")  # #2259: 1.2.4 (W1-02 hand-off keyed + single_card); 1.1.0: #2082, 1.2.0: #2108,  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    # 1.2.1: #2110, 1.2.2: #2116 (giờ VN), 1.2.3: #2085 review F-2 (Jira unreadable degrades)
    assert pack["deployment"]["workflow_tenants"][WF] == ["long_chau"]
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert [s["id"] for s in wf["definition"]["steps"]] == STEPS
    assert not [s for s in wf["definition"]["steps"] if s["type"] == "approval"]
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    for key, tool in SERVERS.items():
        assert tool in servers[key]["allow_tools"]
        assert (servers[key]["transport"], servers[key]["token_strategy"]) == ("aegis", "user")
        assert servers[key]["delegation_level"] == "L0"
    steps = _steps()
    assert steps["s02a_get_order_invoice"]["skill_ref"] == {
        "skill_id": "mcp_lc_rsa_order_invoice_read_get_order_invoice", "version": "1.0.0"}
    assert steps["s01a_get_order_history"]["skill_ref"] == {
        "skill_id": "mcp_lc_rsa_order_read_get_order_history", "version": "1.0.0"}


def test_every_rsa_lookup_runs_as_the_ticket_s_monitor_and_a_failed_item_is_reported():
    """ADR-0103 like INC-15.1; an item failure is carried to the facts by its bounded
    ``report[]`` status / reason / code (#2082, never its text), never swallowed into an empty
    order — the classification itself is ``test_ams_2082_sr223_errors``."""
    wf = _wf(_load(W2))
    assert wf["definition"]["mcp_server_strategies"] == {k: "item_actor_sso" for k in SERVERS}
    steps = _steps()
    for sid, item in (("s01a_get_order_history", "lookup"), ("s02a_get_order_invoice", "invoice"),
                      ("s02d_get_order_invoice_buyer", "buyer")):
        each = steps[sid]["for_each"]
        assert each["actor_from"] == "${%s.monitor_email}" % item
        assert (each["as"], each["max_items"], each["on_item_error"]) == (item, 1, "continue")
    assert steps["s01b_order_facts"]["inputs"]["rows"][0]["item_status"] == \
        "${s01a_get_order_history.report.0.status?}"
    assert steps["s02b_invoice_facts"]["inputs"]["rows"][0]["item_status"] == \
        "${s02a_get_order_invoice.report.0.status?}"
    assert "col['read_failed'] == 0" in _derivation("s01b_order_facts", "order_found")


def test_the_rules_conclude_exactly_once_on_every_reachable_fact_row():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == CONCLUSIONS
    names = ("code_valid", "order_found", "completed", "official", "mismatch")
    for values in itertools.product((0, 1), repeat=len(names)):
        row = dict(zip(names, values))
        if ((row["order_found"] and not row["code_valid"]) or
                (row["completed"] and not row["order_found"]) or
                (row["official"] and not row["order_found"]) or
                (row["mismatch"] and not row["official"])):
            continue  # unreachable: s01b / s02b / s02c derive them in this order
        hits = [r["id"] for r in rules
                if all(row[c["column"]] == c["value"] for c in r["conditions"])]
        assert len(hits) == 1, (row, hits)


def test_pl_comes_from_the_conclusion_table_and_the_person_from_w1_02_mapping():
    """R-7 / OQ-3: PL1.1 for the 'Bước 5' conclusions (data; 2 since #2108 R-12); assignee empty
    ⇒ WF-W1-02 maps PL1.1 TADS through ams_assignee_by_pl (the existing row)."""
    table = next(t for t in _load(W2)["tables"] if t["name"] == "ams_w2_conclusions")
    rows = {r["conclusion"]: r for r in table["rows"] if r["use_case"] == "SR-22.3"}
    assert set(rows) == {"mismatch_found", "einvoice_issued"}  # the rest: Bước 8, no PL (R-12)
    assert all((r["project"], r["pl"], r["assignee"], r["in_masterdata"]) ==
               ("TADS", "PL1.1", "", True) for r in rows.values())
    w1 = _load(W1)
    mapping = next(t for t in w1["tables"] if t["name"] == "ams_assignee_by_pl")
    assert [r["assignee"] for r in mapping["rows"]
            if (r["project"], r["pl"]) == ("TADS", "PL1.1")] == [
        "DungDV18", "TrungTM7", "KhiemHT"]  # #2451: one row per module SM (#2138 127f93f2, #2139 34b8179c)
    w1_02 = _wf(w1, "wf_ams_w1_02")
    # #2451: #2139 (34b8179c) — W1-02 reads every PL row and assigns only a single owner
    assert "${s01_mapping.rows_mapped?}" in json.dumps(w1_02["definition"]["steps"])
    hand = _steps()["s03e_handoff"]
    declared = {i["name"] for i in w1_02["definition"]["inputs"]}
    assert set(hand["params"]["handoff_inputs"]) <= declared
    assert hand["params"]["target_workflow"] == "wf_ams_w1_02"
    assert _value("d_einvoice_issued", "outputs.s03d_ticket_text.rows_derived.0.handoff_pl") == \
        "PL1.1"
    assert _value("d_einvoice_issued",
                  "outputs.s03d_ticket_text.rows_derived.0.handoff_assignee") is None
    assert _value("a_missing_info", "outputs.s03d_ticket_text.rows_derived.0.handoff_pl") is None


def test_w1_01_can_hand_every_ticket_input_to_sr_22_3():
    """W1-01's dispatcher passes the SAME keys to every target; an undeclared key is refused at
    hand-off (#1845) — SR-22.3 declares all of them (the order code optional: missing ⇒
    missing_info, never a refused hand-off)."""
    w1_01 = _wf(_load(W1), "wf_ams_w1_01")
    action = next(s for s in w1_01["definition"]["steps"] if s["id"] == "s07c_action")
    assert WF in action["params"]["allowed_targets"]
    inputs = {i["name"]: i for i in _wf(_load(W2))["definition"]["inputs"]}
    assert set(action["params"]["handoff_inputs"]) <= set(inputs)
    assert [n for n, i in inputs.items() if i.get("required")] == [
        "issue_key", "project_key", "issue_type"]


def test_ad4_codes_are_decoded_by_table_data_and_an_unknown_code_says_so():
    table = next(t for t in _load(W2)["tables"] if t["name"] == "ams_einvoice_codes")
    rows = {(r["field"], r["code"]): r["label"] for r in table["rows"]}
    assert rows[("invoiceFormType", "2")] == "HĐ chính thức"
    assert {c for f, c in rows if f == "status"} == {"1", "2", "3", "4", "6"}
    assert {c for f, c in rows if f == "nature"} == {str(n) for n in range(1, 8)}
    assert {f for f, _ in rows} == {"invoiceFormType", "status", "nature"}  # CQT / type: raw
    for name in ("status_text", "form_type_text", "nature_text"):
        assert "col['codes']" in _derivation("s02b_invoice_facts", name)
    assert _value("h_unknown_status_code",
                  "outputs.s02b_invoice_facts.rows_derived.0.status_text") == "mã 9 chưa có nghĩa"
    assert _value("j_buyer_and_who_asked", "outputs.s02b_invoice_facts.rows_derived.0.status_text"
                  ) == "đã huỷ"
    assert _value("d_einvoice_issued", "outputs.s02b_invoice_facts.rows_derived.0.cqt_text") == \
        "0 (chưa có bảng nghĩa)"


def test_ad3_no_numbill_is_not_read_never_not_issued():
    """A reduced answer (…2202) or a preview (…2203) concludes einvoice_not_read with
    'chưa đọc được HĐ chính thức'; no text of the workflow or of any expected note claims
    the invoice was not issued."""
    assert not NOT_ISSUED.search(json.dumps(_wf(_load(W2)), ensure_ascii=False))
    for case_id in ("e_einvoice_not_read_reduced", "f_einvoice_not_read_preview"):
        assert _value(case_id, "outputs.s03a_detect.decisions.0.check_id") == "einvoice_not_read"
        note = _value(case_id, "outputs.s03d_ticket_text.rows_derived.0.ticket_note")
        assert "chưa đọc được HĐ chính thức" in note
    for case_id in _views():
        note = _value(case_id, "outputs.s03d_ticket_text.rows_derived.0.ticket_note") or ""
        assert not NOT_ISSUED.search(note), case_id
    # AD-5: official needs BOTH the official form and a number
    expr = _derivation("s02b_invoice_facts", "official")
    assert "cell_text(col['form_type']) == '2'" in expr and "col['has_number'] == 1" in expr


def test_ad8_completion_time_is_the_status_4_timeline_step_only():
    row = _steps()["s01b_order_facts"]["inputs"]["rows"][0]
    assert "modifiedDate" not in json.dumps(_wf(_load(W2)))
    assert row["commit"] == "${s01a_get_order_history.items.0.commitTime?}"
    assert "commit" not in _derivation("s01b_order_facts", "completed_raw")
    reduced = "outputs.s01b_order_facts.rows_derived.0."
    # …2202: modifiedDate + commitTime present, the status-4 step has no originTime
    assert _value("e_einvoice_not_read_reduced", reduced + "completed_text") == \
        "hệ thống không trả giờ hoàn tất"
    assert _value("e_einvoice_not_read_reduced", reduced + "commit_text") == "02/11/2026 02:10"
    assert _value("d_einvoice_issued", reduced + "completed_text") == "02/11/2026 03:00"


def test_ad9_the_invoice_is_matched_by_the_code_sent_not_the_answer_s_order_code():
    answer = _load(INVOICE_FIXTURE)["tools"][0]["fixture_overrides"]["99001000000000000002201"]
    assert len(answer["orderCode"]) == 24
    assert "s02a_get_order_invoice.items.0.orderCode" not in json.dumps(_wf(_load(W2)))
    assert _value("d_einvoice_issued", "outputs.s03a_detect.decisions.0.check_id") == \
        "einvoice_issued"


def test_mismatch_is_the_requester_s_number_or_date_against_the_official_invoice():
    for case_id, check, mismatch in (("d_einvoice_issued", "einvoice_issued", 0),
                                     ("g_mismatch_found", "mismatch_found", 1)):
        assert _value(case_id, "outputs.s03a_detect.decisions.0.check_id") == check
        assert _value(case_id, "outputs.s02c_check_table.rows_derived.0.mismatch") == mismatch
    # leading zeros do not make a mismatch (123 ⇔ 0000123), the date is compared as a day
    assert _value("d_einvoice_issued", "outputs.s02c_check_table.rows_derived.0.number_ok") == 1
    assert _value("d_einvoice_issued", "outputs.s02c_check_table.rows_derived.0.date_ok") == 1


def test_only_a_labelled_invoice_number_is_the_requester_s_number():
    """Review pass 2: a count after the label ("số hoá đơn 2 lần") or the 23-digit order code
    is no invoice number (else a false mismatch_found); "hoá đơn số N" is one. Real op."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = _steps()["s00b_ticket_facts"]["params"]
    expect = {"kiểm tra số hóa đơn 2 lần bị trùng": "",
              "số hoá đơn 99001000000000000002201": "",
              "Hóa đơn số 0000123 của đơn": "0000123",
              "hoá đơn điện tử số 124": "124",
              "số HĐ: 0000456": "0000456"}
    rows = [{"summary": t, "description": "", "order_code": "", "monitor_email": "",
             "ticket_error": None}
            for t in expect]
    out = asyncio.run(derive_column.execute(params, pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    assert dict(zip(expect, out["asked_number"])) == expect


def test_buyer_and_who_questions_get_their_sentences_and_no_buyer_data():
    note = _value("j_buyer_and_who_asked", "outputs.s03d_ticket_text.rows_derived.0.ticket_note")
    assert "Thông tin người mua: xem ảnh bằng chứng. (Ticket hỏi thông tin người mua" in note
    assert "cần Truy vết thao tác — chưa tra được log" in note
    plain = _value("d_einvoice_issued", "outputs.s03d_ticket_text.rows_derived.0.ticket_note")
    assert "Ticket hỏi thông tin người mua" not in plain and "Truy vết" not in plain


def test_no_monitor_means_no_rsa_call_and_a_degraded_run_but_missing_info_still_concludes():
    assert _value("i_no_monitor", "run.status") == "degraded"
    assert "Monitor" in _value("i_no_monitor", "run.error")
    assert not {t for t in (_views()["i_no_monitor"].get("calls") or {}) if t.startswith("lc-")}
    assert _value("a2_bad_code_no_monitor", "outputs.s03a_detect.decisions.0.check_id") == \
        "missing_info"
    assert not {t for t in (_views()["a2_bad_code_no_monitor"].get("calls") or {})
                if t.startswith("lc-")}


def test_one_evidence_image_built_from_the_run():
    step = _steps()["s03c_evidence"]
    assert step["inputs"]["filename"] == "einvoice-evidence-${run_id}.png"
    assert step["params"]["columns"] == ["Trường", "Giá trị"]  # the R-11 form (#2108)
    assert "không phải ảnh chụp màn hình" in _steps()["s01b_order_facts"]["inputs"]["rows"][0][
        "source"]
    frame = _value("d_einvoice_issued", "outputs.s03c_evidence.report.frame")
    form = {r["Trường"]: r["Giá trị"] for r in frame}
    assert form["Số hóa đơn đỏ"] == "0000123" and form["Hình thức hóa đơn"] == "HĐ chính thức"
    assert _value("b_order_not_found", "outputs.s03c_evidence.report") is None


def test_the_finished_workflow_is_the_draft_plus_the_overlay():
    from services.tests._dwf_finish_support import finished_text

    assert _wf(json.loads(finished_text(W2.stem))) == _wf(_load(W2))


def test_the_golden_covers_every_conclusion_and_the_lane_runs_it():
    kinds = {c["kind"] for c in _cases().values()}
    assert CONCLUSIONS <= kinds and "no_monitor" in kinds
    lane = _load(ROOT / "scripts/e2e/fixtures/pack_goldens.json")
    assert {(r["workflow_id"], r["tenant"]) for r in lane["goldens"]} >= {(WF, "long_chau")}


def test_the_comment_is_the_lean_note_alone_without_a_conclusion_line_nor_a_model_summary():
    """#2434 (playbook / BU expect, as #2428 for INC-15.x): the ticket note carries no «Kết luận …
    Chuyển PL …» line, and the hand-off sends the SAME text as ``team_comment`` so W1-02 comments it
    verbatim (no model summary on top). The PL / assignee still go to the hand-off inputs."""
    steps = _steps()
    assert "conclusion_sentence" not in _derivation("s03d_ticket_text", "ticket_note")
    inputs = steps["s03e_handoff"]["params"]["handoff_inputs"]
    assert inputs["team_comment"] == inputs["ticket_note"]
    assert inputs["pl"] and inputs["assignee"]
    notes = [_value(c, "outputs.s03d_ticket_text.rows_derived.0.ticket_note") for c in _views()]
    assert any(notes) and not any("Kết luận" in (n or "") for n in notes)


def test_w1_01_gates_the_23_digit_order_code_of_sr_22_3_from_the_one_required_table():
    """#2434 (spec ams-use-case-contract R-2): the one required-data table has the SR-22.3 order
    code, same 23-digit pattern as INC-03.x / 07.1 / 19.1 — the only mandatory input of the sheet."""
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_required_fields")
    rows = [r for r in table["rows"] if r["use_case"] == "SR-22.3"]
    assert [r["field"] for r in rows] == ["order_code"]
    twin = next(r for r in table["rows"] if r["use_case"] == "INC-19.1" and r["field"] == "order_code")
    assert rows[0]["pattern"] == twin["pattern"] and rows[0]["source"] == "text"
