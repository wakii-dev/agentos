"""#2054 — INC-03.1 after the TADS-66903 / TADS-66931 runs (spec ams-inc-03-1-aegis).

Offline, no DB: the pack's own expressions run through ``specs.expr_engine`` (as the
``column_derive`` op runs them) and its guards through ``specs.guard``.

1. ``ams_use_case_fields.monitor_only`` (DATA, not an ``if`` on a use-case code): W1-01 hands
   W1-02 the Monitor only, W1-02 neither reads ``ams_assignee_by_pl`` nor writes PL/Assignee.
2. INC-03.1 reads the ticket / images with the owner's credential (per-workflow override),
   only the RSA reads keep the Monitor's SSO — see test_s3_w2_inc031_pack.py.
4. A failed attachment download is ``fetch_failed``, never "ảnh không đọc được".
6. W1-04 replies only from real conclusion fields; empty / internal status ⇒ no card, no
   comment, no transition.

Red when reverted: each test below.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W2_OVERLAY = PACKS / "authoring/ams-w2-order-payment-investigation.json"
INC031 = "wf_ams_inc_03_1"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(path: Path, wf_id: str) -> dict:
    return next(w for w in _load(path)["workflows"] if w["id"] == wf_id)


def _steps(path: Path, wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(path, wf_id)["definition"]["steps"]}


def _table(name: str) -> list[dict]:
    return next(t["rows"] for t in _load(W1)["tables"] if t["name"] == name)


def _derive(step: dict, row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _guard(expr: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


# ── 1. monitor_only: W1-01 → W1-02 without PL / Assignee ──────────────────────

def _w1_01_fields(use_case: str, ticket_pl="", monitor="") -> dict:
    route = next(r["workflow_id"] for r in _table("ams_use_case_routes")
                 if r["use_case"] == use_case)
    return _derive(_steps(W1, "wf_ams_w1_01")["s07d_fields"],
                   {"key": "TADS-1", "project_key": "TADS", "use_case": use_case,
                    "route": route, "ticket_monitor": monitor, "ticket_pl": ticket_pl,
                    "fields_cfg": _table("ams_use_case_fields")})


def test_the_monitor_only_flag_is_data_on_the_use_case_row():
    rows = {(r["project"], r["use_case"]): r for r in _table("ams_use_case_fields")}
    assert rows[("TADS", "INC-03.1")]["monitor_only"] is True
    assert rows[("TADS", "SR-10.1")]["monitor_only"] is False
    # generic: no use-case code in the W1-01 / W1-02 expressions that read the flag
    for wf, sid in (("wf_ams_w1_01", "s07d_fields"), ("wf_ams_w1_02", "s00_run_inputs")):
        text = json.dumps(_steps(W1, wf)[sid], ensure_ascii=False)
        assert "monitor_only" in text and "INC-03.1" not in text


def test_a_monitor_only_ticket_hands_w1_02_no_pl_and_no_assignee():
    """TADS-66903: the creator picked a PL; before #2054 W1-01 kept it and W1-02 wrote it
    with an Assignee before INC-03.1 concluded."""
    got = _w1_01_fields("INC-03.1", ticket_pl=["PL1.2"], monitor="")
    assert got["monitor_only"] is True
    assert (got["pl"], got["assignee"], got["assignee_from_monitor"]) == ("", "", False)
    assert got["pl_source"].startswith("chỉ gắn Monitor lúc quét")
    hand = _steps(W1, "wf_ams_w1_01")["s07e_fields_handoff"]["params"]["handoff_inputs"]
    assert hand["monitor_only"] == "${s07d_fields.rows_derived.0.monitor_only}"
    assert hand["pl"] == "${s07d_fields.rows_derived.0.pl || ''}"


def test_a_row_without_the_flag_keeps_pl_and_assignee_as_before():
    got = _w1_01_fields("SR-10.1", ticket_pl=["PL3. Bán hàng"], monitor="66096")
    assert got["monitor_only"] is False
    assert got["pl"] == "PL3. Bán hàng" and got["assignee"] == "66096"
    assert got["assignee_from_monitor"] is True


def _w1_02_inputs(**kw) -> dict:
    row = {"issue_key": "TADS-1", "monitor": "39668", "assignee": "", "duedate": "",
           "labels": None, "fields_only": True, "handoff_parent": "run_p",
           "assignee_from_monitor": "True", "pl": "PL1.2", "monitor_only": ""}
    row.update(kw)
    return _derive(_steps(W1, "wf_ams_w1_02")["s00_run_inputs"], row)


def test_w1_02_monitor_only_reads_no_masterdata_and_writes_no_pl_or_assignee():
    steps = _steps(W1, "wf_ams_w1_02")
    off = _w1_02_inputs(monitor_only=True)
    assert off["monitor_only_run"] is True
    assert off["assignee_in"] is None and off["pl_first"] == "" and off["pl_all"] == ""
    assert _guard(steps["s01_mapping"]["guard"],
                  {"assignee_team": None, "s00_run_inputs": {"rows_derived": [off]}}) is False
    # the same hand-off without the flag still maps PL → assignee (W1-02 1.12.4 behaviour)
    on = _w1_02_inputs()
    assert on["monitor_only_run"] is False
    assert on["assignee_in"] == "39668" and on["pl_first"] == "PL1.2"
    assert _guard(steps["s01_mapping"]["guard"],
                  {"assignee_team": None, "s00_run_inputs": {"rows_derived": [on]}}) is True


def test_w1_02_monitor_only_fields_carry_the_monitor_only():
    from services.runtime.specs.expr_engine import evaluate

    step = _steps(W1, "wf_ams_w1_02")["s02e_transform"]
    assert step["inputs"]["rows"][0]["monitor_only"] == \
        "${s00_run_inputs.rows_derived.0.monitor_only_run}"
    edit = {"customfield_10530": {"id": "customfield_10530", "allowed_values": [
        {"id": "10", "value": "PL1.2"}]}, "customfield_11114": {"id": "customfield_11114"}}
    col = {"assignee": "", "assignee_team": "", "chain_map": [], "pl_rows": [],
           "edit_fields": list(edit.values()),
           "labels": None, "monitor": "39668", "pl": "", "project_key": "TADS",
           "team_assignee": "", "ticket_note": "", "epic": "", "pl_all": "",
           "monitor_only": True, "due_date": "2026-11-20"}
    dates = {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}  # need the op
    for d in step["params"]["derivations"]:
        if d["as"] not in dates:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    assert set(col["fields"]) == {"duedate", "customfield_11114"}
    assert col["fields"]["customfield_11114"] == {"name": "39668"}
    assert col["note_pl"].startswith("chỉ gắn Monitor lúc quét")   # said, not silent
    assert col["skip_note"].startswith("chỉ gắn Monitor lúc quét")


# ── 1b. monitor_only: W1-02 writes due date, labels, Monitor but never transitions ──

TRANSITION_STEPS = ("s07a_jira_get_transitions", "s07b_transition", "s07c_jira_transition")


def _transition_vars(monitor_only: bool, status: str = "0. OPEN") -> dict:
    return {"s02a_jira_get_issue": {"status": status},
            "s00_run_inputs": {"rows_derived": [_w1_02_inputs(monitor_only=monitor_only)]},
            "s07b_transition": {"matched": [{"id": "161"}]},
            "s02e_transform": {"rows_derived": [{"fields": {"duedate": "2026-11-20"}}]}}


def test_w1_02_monitor_only_does_not_transition_the_ticket():
    """B 2026-11-13 (#2054): at scan time the ticket keeps its status (no '1. Confirm');
    the transition belongs to the hand-off after INC-03.1's conclusion."""
    steps = _steps(W1, "wf_ams_w1_02")
    for monitor_only, want in ((True, False), (False, True)):
        vars_ = _transition_vars(monitor_only)
        assert {sid: _guard(steps[sid]["guard"], vars_) for sid in TRANSITION_STEPS} == \
            {sid: want for sid in TRANSITION_STEPS}, monitor_only
    # a skipped transition under monitor_only is expected, not a degraded run
    unless = steps["s07c_jira_transition"]["degrade_when_skipped"]["unless"]
    assert _guard(unless, _transition_vars(True)) is True
    assert _guard(unless, _transition_vars(False)) is False
    # a non-open ticket still keeps its status and says why, as before
    assert _guard(steps["s07c_jira_transition"]["guard"],
                  _transition_vars(False, status="1. Confirm")) is False


def test_w1_02_monitor_only_still_writes_due_date_labels_and_monitor():
    steps = _steps(W1, "wf_ams_w1_02")
    vars_ = _transition_vars(True)
    assert _guard(steps["s06c_jira_update_issue"]["guard"], vars_) is True
    assert "monitor_only" not in steps["s06c_jira_update_issue"]["guard"]
    got = _w1_02_inputs(monitor_only=True, labels=["Data_Bravo"], duedate="2026-11-20")
    assert got["labels_in"] == ["Data_Bravo"] and got["duedate_in"] == "2026-11-20"
    assert got["monitor_in"] == "39668"


def test_w1_02_declares_the_monitor_only_input_and_the_versions_moved():
    from services.runtime.triggers.targets import check_declared_inputs

    w2 = _wf(W1, "wf_ams_w1_02")
    item = next(i for i in w2["definition"]["inputs"] if i["name"] == "monitor_only")
    assert (item["type"], item["required"], item["handoff_only"]) == ("boolean", False, True)
    check_declared_inputs(w2["definition"], {
        "issue_key": "TADS-1", "project_key": "TADS", "issue_type": "Incident", "pl": "",
        "epic": "", "monitor": "", "assignee": "", "fields_only": True,
        "assignee_from_monitor": False, "monitor_only": True})
    versions = {w["id"]: w["version"] for w in _load(W1)["workflows"]}
    assert (versions["wf_ams_w1_01"], versions["wf_ams_w1_02"], versions["wf_ams_w1_04"]) == (
        "1.41.0", "1.19.1", "1.8.0")  # merge of #2154/#2135 with #2140/#2141/#2145: W1-01 1.41.0, W1-02 1.19.0; #2145 W1-02 1.18.0; #2141 W1-01 1.40.0 + W1-02 1.17.0; #2140 W1-01 1.39.0; #2132 W1-01 1.38.0 (+ wf_ams_sr_22_1 target, keywords 1.9.0); #2090 W1-01 1.37.0 (keywords 1.8.0: voucher + KM row), 1.36.0 (+ wf_ams_sr_22_2 target); #2126 W1-01 1.35.0 (+ wf_ams_sr_23_1 target); #2120 W1-02 re-binds ams_assignee_by_pl 1.3.0 / ams_team_pic 1.2.0; #2066 table rebinds; #2077 SR-22.3, #2084 SR-23.2, #2091 INC-11.1,
    # #2055 INC-15.2 tables, #2085 SR-23.3 (+ review Pass 5 routing; 1.34.3 = fields 1.9.0, review F-1)
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_use_case_fields")
    assert tuple(map(int, table["version"].split("."))) >= (1, 3, 0)  # #2063, #2065 1.4.0
    assert {"name": "monitor_only", "type": "boolean"} in table["columns"]


# ── 6. W1-04: reply gate, reply only from conclusion fields ────────────────────

def _reply(**kw) -> dict:
    row = {"issue_key": "TADS-1", "result": None, "cause": None, "requester_action": None}
    row.update(kw)
    return _derive(_steps(W1, "wf_ams_w1_04")["s01b_reply_check"], row)


def test_w1_04_no_conclusion_fields_means_no_reply():
    """TADS-66931 (a): an empty conclusion was drafted and sent anyway."""
    got = _reply()
    assert got["ready"] == 0 and got["reply_text"] == ""
    assert got["stop_reason"] == "thiếu kết quả, nguyên nhân của kết luận"
    assert _reply(result="Đã xử lý xong.", cause="   ")["stop_reason"] == \
        "thiếu nguyên nhân của kết luận"


@pytest.mark.parametrize("cause", [
    "Ticket đang ở trạng thái \"1. Confirm\", chờ đội dự án.",
    "đã chuyển 2. In Progress",
    "chuyển sang 3.Testing để requester kiểm tra",
    "trạng thái 0. OPEN",
])
def test_w1_04_an_internal_status_name_is_never_sent(cause):
    """TADS-66931 (b): the reply quoted the Jira status '1. Confirm'."""
    got = _reply(result="Chưa có kết quả.", cause=cause)
    assert got["ready"] == 0 and got["reply_text"] == ""
    assert got["stop_reason"] == "có tên trạng thái Jira nội bộ trong nguyên nhân"


@pytest.mark.parametrize("text", [
    "Đơn 12300000000000000000001: số tiền 1.500.000đ khớp.",
    "Theo mục 2. Kết quả kiểm tra, đơn đã thanh toán.",
    "Đã xử lý trong 3 ngày.",
])
def test_w1_04_ordinary_numbers_are_not_status_names(text):
    assert _reply(result=text, cause="Đã kiểm tra trên hệ thống.")["ready"] == 1


def test_w1_04_reply_is_built_from_the_fields_only():
    got = _reply(result="  Chưa xác nhận được thanh toán của đơn X. ",
                 cause="Đơn X: ảnh thanh toán không đọc được số tiền hoặc mã giao dịch.",
                 requester_action="Nhờ [~nv.mau] gửi lại ảnh thanh toán rõ nét (PNG/JPEG).")
    assert got["ready"] == 1 and got["stop_reason"] == ""
    assert got["reply_text"] == (
        "Kết quả: Chưa xác nhận được thanh toán của đơn X.\n"
        "Nguyên nhân: Đơn X: ảnh thanh toán không đọc được số tiền hoặc mã giao dịch.\n"
        "Nhờ [~nv.mau] gửi lại ảnh thanh toán rõ nét (PNG/JPEG).")


def test_w1_04_not_ready_skips_the_card_the_comment_and_every_transition():
    wf = _wf(W1, "wf_ams_w1_04")["definition"]
    steps = {s["id"]: s for s in wf["steps"]}
    assert not [s for s in wf["steps"] if s.get("skill_ref", {}).get("skill_id") == "text_draft"]
    assert steps["s04_jira_add_comment"]["params"]["comment_body"] == \
        "${s01b_reply_check.rows_derived.0.reply_text}"
    # #2135: the reason with ${…} lives in a case (run_terminal renders cases, not the plain
    # reason — the plain one used to reach runs.error with the template unrendered)
    declared = steps["s04_jira_add_comment"]["degrade_when_skipped"]
    assert "${" not in declared["reason"]
    assert [c["when"] for c in declared["cases"]] == ["s01b_reply_check.rows_derived.0.ready != 1"]
    assert "${s01b_reply_check.rows_derived.0.stop_reason}" in declared["cases"][0]["reason"]
    gated = ("s03_approval", "s04_jira_add_comment", "s05a_jira_get_transitions",
             "s05b_transition", "s05c_jira_transition", "s06a_jira_get_transitions",
             "s06b_transition", "s06c_jira_transition", "s07a_jira_get_transitions",
             "s07b_transition", "s07c_jira_transition")
    matched = {"matched": [{"id": "161"}]}
    for ready, want in ((0, False), (1, True)):
        vars_ = {"s01b_reply_check": {"rows_derived": [{"ready": ready}]},
                 "s05b_transition": matched, "s06b_transition": matched,
                 "s07b_transition": matched}
        assert {sid: _guard(steps[sid]["guard"], vars_) for sid in gated} == \
            {sid: want for sid in gated}, ready
    # the 3. Testing reason is not added on top of the gate's own reason
    unless = steps["s07c_jira_transition"]["degrade_when_skipped"]["unless"]
    assert _guard(unless, {"s01_jira_get_issue": {"status": "1. Confirm"},
                           "s01b_reply_check": {"rows_derived": [{"ready": 0}]}}) is True


def test_w1_04_declares_the_conclusion_inputs_inc_03_1_hands_over():
    from services.runtime.triggers.targets import check_declared_inputs

    hand = _steps(W2, INC031)["s06j_handoff"]["params"]["handoff_inputs"]
    assert hand == {
        "cause": "${s06f_ticket_text.rows_derived.0.reply_cause}",
        "issue_key": "${issue_key}",
        "requester_action": "${s06f_ticket_text.rows_derived.0.reply_action}",
        "result": "${s06f_ticket_text.rows_derived.0.reply_result}"}
    check_declared_inputs(_wf(W1, "wf_ams_w1_04")["definition"], {
        "issue_key": "TADS-1", "result": "r", "cause": "c", "requester_action": "a"})


# ── 4. a failed download is fetch_failed, never "ảnh không đọc được" ──────────

IMAGES = [{"id": "1", "filename": "a.png", "mime": "image/png", "size": 10},
          {"id": "2", "filename": "b.png", "mime": "image/png", "size": 10}]
OCR_A = {"document": {"text": "Số tiền: 100.000đ"}}
ERR_500 = ("McpCallError: jira-files.jira_get_attachment báo lỗi: call failed, status: 500, "
           "response: {}")


def _image_text(ocr, fetch, ocr_report=None) -> dict:
    return _derive(_steps(W2, INC031)["s02c_image_text"],
                   {"images": IMAGES, "ocr": ocr, "fetch": fetch, "ocr_report": ocr_report})


def test_a_500_on_download_is_fetch_failed_not_unreadable():
    """TADS-66931: jira_get_attachment answered 500 ⇒ the run said 'ảnh không đọc được' and
    W1-04 asked the requester for a new image."""
    got = _image_text([OCR_A, None], [{"index": 0, "status": "succeeded"},
                                      {"index": 1, "status": "failed", "error": ERR_500}])
    assert got["fetch_failed"] == [{"file": "b.png", "why": "tải ảnh từ Jira lỗi (HTTP 500) — "
                                    "lỗi hệ thống, không phải lỗi ảnh của requester"}]
    assert got["fetch_failed_count"] == 1
    assert got["ocr_unread"] == []
    assert [t["file"] for t in got["read_items"]] == ["a.png"]


def test_a_transport_error_without_status_is_fetch_failed_too():
    got = _image_text([None, None], [{"index": 0, "status": "failed",
                                      "error": "ActivityError: connection reset"},
                                     {"index": 1, "status": "skipped"}])
    assert [f["file"] for f in got["fetch_failed"]] == ["a.png"]
    assert got["fetch_failed"][0]["why"].startswith("tải ảnh từ Jira lỗi — ")
    assert [u["file"] for u in got["ocr_unread"]] == ["b.png"]     # downloaded, no text


def test_a_downloaded_but_blank_image_is_still_unreadable():
    got = _image_text([OCR_A, {"document": {"text": ""}}],
                      [{"index": 0, "status": "succeeded"}, {"index": 1, "status": "succeeded"}])
    assert got["fetch_failed"] == [] and [u["file"] for u in got["ocr_unread"]] == ["b.png"]


# ── 4b. the OCR SERVICE failing is a system fault too (B 2026-11-13) ──────────

def _ocr_error(code: str) -> str:
    return f"OperationError: [read_text:read_ref] read_ref (document): [{code}] …"


def test_an_ocr_service_failure_is_fetch_failed_not_unreadable():
    from services.runtime.operations._ref_document import IMAGE_NO_TEXT, OCR_SERVICE_FAILED

    got = _image_text([None, None], [{"index": 0, "status": "succeeded"},
                                     {"index": 1, "status": "succeeded"}],
                      [{"index": 0, "status": "failed",
                        "error": _ocr_error(f"{OCR_SERVICE_FAILED}:model_failed")},
                       {"index": 1, "status": "failed", "error": _ocr_error(IMAGE_NO_TEXT)}])
    assert got["ocr_failed"] == [{"file": "a.png", "why": "đọc chữ ảnh lỗi (dịch vụ OCR: "
                                  "model_failed) — lỗi hệ thống, không phải lỗi ảnh của requester"}]
    assert got["fetch_failed"] == got["ocr_failed"] and got["fetch_failed_count"] == 1
    assert [u["file"] for u in got["ocr_unread"]] == ["b.png"]       # read, no text: requester


@pytest.mark.parametrize("error", [
    "ActivityError: activity StartToClose timeout",       # the vision call never answered
    "RuntimeError: worker lost",                          # anything without a file code
])
def test_an_uncoded_ocr_failure_is_a_system_fault(error):
    got = _image_text([OCR_A, None], [{"index": 0, "status": "succeeded"},
                                      {"index": 1, "status": "succeeded"}],
                      [{"index": 0, "status": "succeeded"},
                       {"index": 1, "status": "failed", "error": error}])
    assert [f["file"] for f in got["fetch_failed"]] == ["b.png"]
    assert got["fetch_failed"][0]["why"].startswith("đọc chữ ảnh lỗi (dịch vụ OCR) — ")
    assert got["ocr_unread"] == []


def test_a_bad_image_file_stays_unreadable():
    from services.runtime.operations._ref_document import IMAGE_BAD

    got = _image_text([OCR_A, None], [{"index": 0, "status": "succeeded"},
                                      {"index": 1, "status": "succeeded"}],
                      [{"index": 0, "status": "succeeded"},
                       {"index": 1, "status": "failed", "error": _ocr_error(IMAGE_BAD)}])
    assert got["fetch_failed"] == [] and [u["file"] for u in got["ocr_unread"]] == ["b.png"]


def test_the_pack_reads_the_ops_own_codes():
    from services.runtime.operations import _ref_document as rd

    exprs = {d["as"]: d["expr"] for d in
             _steps(W2, INC031)["s02c_image_text"]["params"]["derivations"]}
    assert f"({rd.IMAGE_NO_TEXT}|{rd.IMAGE_BAD})" in exprs["ocr_failed_idx"]
    assert f"{rd.OCR_SERVICE_FAILED}:" in exprs["ocr_failed"]
    assert _steps(W2, INC031)["s02c_image_text"]["inputs"]["rows"][0]["ocr_report"] == \
        "${s02b_image_ocr.report?}"


@pytest.mark.parametrize(("reason", "code"), [
    ("model_failed", "ocr_service_failed"), ("image_undelivered", "ocr_service_failed"),
    ("store_failed", "ocr_service_failed"), ("pymupdf_missing", "ocr_service_failed"),
    ("open_failed", "image_bad")])
def test_the_ocr_op_codes_why_it_could_not_read(monkeypatch, reason, code):
    """Generic tier (operations/_ref_document): every refusal names its cause by a stable
    code, so a consumer never has to read the Vietnamese sentence. Red when reverted."""
    from types import SimpleNamespace

    from services.runtime.knowledge import pdf_ocr, pdf_pages
    from services.runtime.operations import _ref_document as rd
    from services.runtime.operations.base import OpContext, OperationError
    from services.runtime.specs.expr_engine import ExprEngine

    def boom(*_a, **_k):
        raise pdf_ocr.OcrUnavailable("mẫu", reason=reason)

    monkeypatch.setattr(pdf_pages, "inspect_pdf_pages",
                        lambda _b, _n: [SimpleNamespace(number=1, text="")])
    monkeypatch.setattr(pdf_pages, "thin_text_pages", lambda _p: [1])
    monkeypatch.setattr(rd, "_require_self_hosted_vision", lambda: None)
    monkeypatch.setattr(pdf_ocr, "ocr_pdf_to_markdown", boom)
    with pytest.raises(OperationError) as err:
        rd._pdf_pages(b"%PDF", "a.pdf", OpContext(expr=ExprEngine(), extra={"run_id": "r"}),
                      "long_chau")
    assert f"[{code}:{reason}]" in str(err.value)


def test_the_ocr_op_codes_a_non_self_hosted_vision_tier_and_an_empty_image(monkeypatch):
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.operations import _ref_document as rd
    from services.runtime.operations.base import OpContext, OperationError
    from services.runtime.specs.expr_engine import ExprEngine

    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda _t: False)
    with pytest.raises(OperationError, match=f"\\[{rd.OCR_SERVICE_FAILED}:"
                                             "vision_not_self_hosted\\]"):
        rd._require_self_hosted_vision()
    # the vision tier answered, the image has no text ⇒ the FILE code, never the service one
    monkeypatch.setattr(object_refs, "read_ref_bytes", lambda *_a, **_k: b"\x89PNG-mau")
    monkeypatch.setattr(rd, "_image_to_pdf", lambda _b, _f: b"%PDF")
    monkeypatch.setattr(rd, "_pdf_pages", lambda *_a: [(1, "", "ocr")])
    with pytest.raises(OperationError) as err:
        rd.read_document([{"ref": "minio://b/k/anh.png", "mime": "image/png"}], {},
                         OpContext(expr=ExprEngine(), extra={"run_id": "r"}))
    assert f"[{rd.IMAGE_NO_TEXT}]" in str(err.value)
    assert rd.OCR_SERVICE_FAILED not in str(err.value)


def _order_state(**kw) -> str:
    step = _steps(W2, INC031)["s04i_order_facts"]
    order = {"orderCode": "LC-1", "found": 1, "permission_denied": 0, "not_found": 0,
             "error_text": "", "order_status": "x", "total_bill": 100000,
             "created_at": "", "payment_code": "P1", "order_is_payment": True,
             "order_txns": [{"code": "TX-1", "amounts": [100000]}], "h": None}
    row = {"orders": [order], "usable": [], "unusable_count": 0, "fetch_failed_count": 0,
           "matched": None, "windows": None, "amb_rows": None, "multi": 0,
           "tolerance": 5000, "use_case": "INC-03.1", "project": "TADS"}
    row.update(kw)
    return _derive(step, row)["facts"][0]["state"]


def test_the_order_state_names_the_failed_download():
    assert _order_state(fetch_failed_count=1) == "fetch_failed"
    assert _order_state(fetch_failed_count=1, unusable_count=1) == "fetch_failed"
    wrong = [{"file": "a.png", "txn_ref": "TX-9", "amount": 100000}]
    assert _order_state(usable=wrong, fetch_failed_count=1) == "fetch_failed"
    assert _order_state(usable=wrong) == "txn_missing"                    # unchanged
    assert _order_state(unusable_count=1) == "unreadable"                 # unchanged
    good = [{"file": "a.png", "txn_ref": "TX-1", "amount": 100000}]
    assert _order_state(usable=good, fetch_failed_count=1) == "ok"        # a match stands


def test_fetch_failed_is_its_own_conclusion_and_never_reaches_the_requester():
    steps = _steps(W2, INC031)
    order_rules = {r["id"]: r for r in steps["s06a_detect"]["params"]["rules"]}
    assert order_rules["image_fetch_failed"]["conditions"] == [
        {"column": "state", "op": "==", "value": "fetch_failed"}]
    rules = steps["s06c_ticket_decision"]["params"]["rules"]
    ids = [r["id"] for r in rules]
    assert ids.index("fetch_failed") < ids.index("needs_requester")
    assert {"column": "n_fetch", "op": ">", "value": 0} in rules[ids.index("fetch_failed")][
        "conditions"]
    for rid in ("needs_requester", "paid", "not_paid", "mixed"):   # mutually exclusive
        assert {"column": "n_fetch", "op": "==", "value": 0} in rules[ids.index(rid)][
            "conditions"], rid
    facts = {d["as"]: d["expr"] for d in steps["s06b_ticket_facts"]["params"]["derivations"]}
    assert "image_fetch_failed" in facts["n_fetch"]
    assert "image_fetch_failed" not in facts["n_problem"]
    j = steps["s06j_handoff"]
    assert j["guard"] == ("s06c_ticket_decision.decisions.0.check_id in "
                          "['needs_requester', 'no_order_code']")
    assert "'fetch_failed'" in j["degrade_when_skipped"]["cases"][0]["when"]


def test_the_finished_pack_matches_the_overlay_for_the_changed_steps():
    """The finished pack is draft + overlay (pack_from_template --finish): the authored
    values changed by #2054 are the same on both sides."""
    overlay = _load(W2_OVERLAY)["workflows"][INC031]
    finished = _steps(W2, INC031)
    for sid in ("s02c_image_text", "s02e_image_rows", "s04i_order_facts", "s06a_detect",
                "s06b_ticket_facts", "s06c_ticket_decision", "s06e_order_lines",
                "s06f_ticket_text", "s06j_handoff"):
        for part in ("params", "inputs"):
            for key, value in (overlay["steps"][sid].get(part) or {}).items():
                assert finished[sid][part][key] == value, (sid, part, key)
    assert overlay["version"] == _wf(W2, INC031)["version"] == "2.1.1"
    # 0.3.0 (#2054); 0.4.0 = SR-02.1 1.3.0 (#2061) — overlay and finished pack stay in step
    assert _load(W2_OVERLAY)["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.4.0"


# ── 6 (producer side): INC-03.1 hands W1-04 the conclusion fields ─────────────

def _ticket_text(decision: str, lines=None, asks=None) -> dict:
    return _derive(_steps(W2, INC031)["s06f_ticket_text"], {
        "note_lines": None, "image_lines": None, "fields": None, "decision": decision,
        "decision_reason": "r", "reporter_name": "nv.mau", "reporter": "nv.mau",
        "unusable_text": "", "fetch_failed_text": "", "requester_lines": lines,
        "asks": asks, "codes_phrase": "đơn LC-1"})


def test_inc031_reply_fields_say_what_the_requester_must_do():
    """TADS-66931 (c): the reply said 'chờ đội dự án' when the requester had to send an
    image."""
    unread = "Đơn LC-1: ảnh thanh toán không đọc được số tiền hoặc mã giao dịch"
    got = _ticket_text("needs_requester", lines=[unread],
                       asks=["gửi lại ảnh thanh toán rõ nét (PNG/JPEG)"])
    assert got["reply_result"] == "Chưa xác nhận được thanh toán của đơn LC-1."
    assert got["reply_cause"] == unread + "."
    assert got["reply_action"] == "Nhờ [~nv.mau] gửi lại ảnh thanh toán rõ nét (PNG/JPEG)."
    # every reply field passes W1-04's own gate
    assert _reply(result=got["reply_result"], cause=got["reply_cause"],
                  requester_action=got["reply_action"])["ready"] == 1


def test_inc031_has_no_reply_fields_outside_the_requester_branches():
    for decision in ("fetch_failed", "lookup_error", "paid", "no_image"):
        got = _ticket_text(decision)
        assert (got["reply_result"], got["reply_cause"], got["reply_action"]) == ("", "", "")


def test_order_lines_name_the_reason_and_the_ask_per_conclusion():
    step = _steps(W2, INC031)["s06e_order_lines"]
    base = {"orderCode": "LC-1", "image_amounts": None, "image_refs": None,
            "matched_ref": None, "is_payment": "true", "total_bill": 1, "error_text": None}
    got = {cid: _derive(step, {**base, "check_id": cid, "mismatch_field": mf})
           for cid, mf in (("image_mismatch", "số tiền"), ("order_not_found", None),
                           ("image_unreadable", None), ("image_fetch_failed", None),
                           ("paid", None))}
    assert got["image_mismatch"]["requester_line"] == \
        "Đơn LC-1: số tiền trên ảnh không khớp với giao dịch của đơn trên hệ thống"
    assert got["image_unreadable"]["requester_ask"] == "gửi lại ảnh thanh toán rõ nét (PNG/JPEG)"
    assert got["order_not_found"]["requester_ask"] == "kiểm tra lại mã đơn"
    assert got["image_fetch_failed"]["conclusion_text"] == "Chưa tải được ảnh"
    for cid in ("image_fetch_failed", "paid"):          # nothing for the requester to do
        assert (got[cid]["requester_line"], got[cid]["requester_ask"]) == ("", ""), cid
