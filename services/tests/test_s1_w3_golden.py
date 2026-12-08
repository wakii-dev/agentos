"""Factory Stage 1 W3 (T-11/T-12) — the W3 golden sets, scored OFFLINE (R-8 gate format).

The B-golden runner (``workflow_golden_run``) drives the shared fake engine
(``_golden_fake_engine``), which EXECUTES the finished pack: bound library definitions,
compiled MCP steps on the real mock contract, the generated ``keyed_reconcile`` comparison,
the pack's own data-flow bindings and tables (S1d — no test-side wiring left), the real
guard evaluator and interpreter; the B-golden scorer gates it. The real run on kind
(through the ingress) is the stage gate, not this file.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.runtime.workforce_seed import load_pack, pack_v2
from services.tests._golden_fake_engine import GoldenEngine, compile_workflows, run_golden
from services.tests._w3_inc121_doubles import INC121, PIS_DIGIT_CODES, doubles as inc121_doubles
from services.tests._w3_inc122_doubles import INC122, doubles as inc122_doubles

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w3-finance-reconciliation"
TENANT = "long_chau"  # the W3 pilot use cases are TADS/VADS (template Project)
#: S4-close: INC-12.1 (fptshop, FADS) finished once Wave L defined its reads; each golden runs
#: in the workflow's own tenant (workflow_tenants). #2219: INC-19.1 moved to W2 (its golden is
#: run by test_ams_2219_inc191_aegis). #2293: INC-13.1 moved to W2 too (test_ams_2293_inc131_lech_quy).
WORKFLOWS = ("wf_ams_inc_01_1", "wf_ams_inc_05_1", "wf_ams_inc_12_1",
             "wf_ams_inc_12_2",  # #2579 (spec ams-inc-12-2-aegis): INC-12.2 1.0.0
             "wf_ams_inc_16_1", "wf_ams_inc_16_2")


def load_w3_pack() -> dict:
    return load_pack(PACK_ID)


def _tenant(workflow: str) -> str:
    return pack_v2.workflow_scope(load_w3_pack(), workflow)[0]


def _run(tmp_path: Path, golden: Path, pack: dict | None = None,
         tenant: str = TENANT, monkeypatch=None) -> tuple[int, dict, GoldenEngine]:
    workflows = compile_workflows(pack or load_w3_pack(), tenant)
    # #2302: INC-12.1 2.0.0 reads the requester's images (OCR + extractor doubles, as INC-03.1)
    kw = (inc121_doubles(monkeypatch) if golden.name.startswith(INC121)
          else inc122_doubles(monkeypatch) if golden.name.startswith(INC122) else {})
    return run_golden(golden, tmp_path, workflows, tenant=tenant, **kw)


def test_every_pilot_workflow_names_its_golden_and_the_files_load():
    pack = load_w3_pack()
    assert [w["id"] for w in pack["workflows"]] == list(WORKFLOWS)
    for wf in pack["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        for name in (wf["id"], f"{wf['id']}_broken"):
            golden = load_golden(GOLDEN / f"{name}.jsonl")
            assert golden.config["workflow_id"] == f"{wf['id']}.{_tenant(wf['id'])}"
            assert golden.config["synthetic"] is True
        assert len(load_golden(GOLDEN / f"{wf['id']}_broken.jsonl").cases) == 1


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_golden_passes_every_r8_gate(tmp_path, monkeypatch, workflow):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}.jsonl", tenant=_tenant(workflow),
                           monkeypatch=monkeypatch)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, monkeypatch, workflow):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}_broken.jsonl",
                           tenant=_tenant(workflow), monkeypatch=monkeypatch)
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def test_a_rule_table_that_drifts_from_the_sheet_is_caught(tmp_path):
    """Invert INC-01.1's comparison rule: the golden (written from sheet Bước) goes red."""
    pack = copy.deepcopy(load_w3_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s03_detect")
    step["params"]["rules"][0]["conditions"][0]["op"] = "=="
    code, scores, _ = _run(tmp_path, GOLDEN / "wf_ams_inc_01_1.jsonl", pack)
    assert code == 1 and scores["metrics"]["decision_strict"] < 0.9


def test_every_conclusion_hands_back_to_w1_02(tmp_path):
    """G-f: the generated hand-back carries the conclusion to WF-W1-02 (ticket envelope +
    PL) — the input contract is checked by lint (test_s1d_handoff_contract). #2302: INC-12.1
    2.0.0 also has the manual-run field card (W1-02 fields_only) and the Bước 8 reply (W1-04)."""
    for wf in load_w3_pack()["workflows"]:
        handoffs = [s for s in wf["definition"]["steps"]
                    if s.get("skill_ref", {}).get("skill_id") == "workflow_handoff"]
        targets = [h["params"]["target_workflow"] for h in handoffs]
        if wf["id"] in (INC121, INC122):  # #2579: INC-12.2 has the same hand-offs
            # #2783: each also reroutes to its sibling (s06h / s04e) on a wrong-family ticket
            expected = {
                INC121: ["wf_ams_w1_02", "wf_ams_w1_04", "wf_ams_w1_02", "wf_ams_inc_12_2"],
                INC122: ["wf_ams_w1_02", "wf_ams_inc_12_1", "wf_ams_w1_04", "wf_ams_w1_02"],
            }
            assert targets == expected[wf["id"]], wf["id"]
            handoffs = [h for h in handoffs if h["id"] == "s06g_handoff"]
        else:
            assert targets == ["wf_ams_w1_02"], wf["id"]
        assert {"issue_key", "project_key", "issue_type", "pl"} <= set(
            handoffs[0]["params"]["handoff_inputs"])


def test_a_missing_bravo_report_degrades_instead_of_concluding(tmp_path):
    """INC-05.1 compares RSA ↔ Báo cáo quỹ line by line; the Bravo leg is not compared,
    so a missing Bravo report never silently hands back 'Data': the run degrades for AMS."""
    _, scores, _ = _run(tmp_path, GOLDEN / "wf_ams_inc_05_1.jsonl")
    case = next(c for c in scores["cases"] if c["id"] == "inc05_bravo_voucher_missing")
    assert case["strict"]


def test_a_rejected_return_with_no_lines_still_concludes(tmp_path):
    """An empty RSA side (no return lines) reconciles to 'nothing missing on BCQ' — the
    reconcile op gives an empty side the declared columns (S1d) instead of failing."""
    _, scores, _ = _run(tmp_path, GOLDEN / "wf_ams_inc_16_2.jsonl")
    case = next(c for c in scores["cases"] if c["id"] == "inc16b_rejected_return_zero_refund")
    assert case["strict"]


# ── #2302 (spec ams-inc-12-1-aegis): INC-12.1 + INC-12.3 2.0.0 ─────────────────

INC121_GOLDEN = GOLDEN / f"{INC121}.jsonl"
FPTSHOP = "fptshop"


def _inc121_pack() -> dict:
    return copy.deepcopy(load_w3_pack())


def _inc121_step(pack: dict, step_id: str) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == INC121)
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def _derivation(step: dict, name: str) -> dict:
    return next(d for d in step["params"]["derivations"] if d["as"] == name)


def test_inc121_every_looked_up_run_hands_off_exactly_once(tmp_path, monkeypatch):
    """R-14: one card per run — W1-02 (ICT5) xor W1-04 (missing info / no match); only a run
    with no code AND no readable ticket ends degraded with none (R-12); a lookup error sends none
    either: the platform holds it and the run fails (#2352 D-2, AD-64) — unless the "error" is
    the system's own 403 with a code that is not "not found" (AD-69): a business answer, so the
    Monitor note on WF-W1-04 is sent and the run ends degraded."""
    code, _scores, _ = _run(tmp_path, INC121_GOLDEN, tenant=FPTSHOP, monkeypatch=monkeypatch)
    assert code == 0
    for line in (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines():
        result = json.loads(line)
        steps = {s["step_id"]: s["status"] for s in result["run"]["steps"]}
        # #2783: the sibling reroute (s06h) is a third conclusion card — still exactly one
        sent = [s for s in ("s06f_reply_handoff", "s06g_handoff", "s06h_reroute_handoff")
                if steps.get(s) == "succeeded"]
        top = _records((result["run"]["outputs"].get("s06a_detect") or {}).get("decisions"))
        if result["id"] in ("c121_order_refused_other_403_code",
                            "c123_online_order_refused_other_403_code"):
            assert top[0]["check_id"] == "lookup_error", result["id"]
            assert (result["run"]["status"], sent) == ("degraded", ["s06f_reply_handoff"]), \
                result["id"]
        elif top and top[0]["check_id"] == "lookup_error":
            # ci #2352 D-2 (spec AD-64): a lookup error is a system fault, so the platform holds
            # the W1-04 hand-off (s06f tried, refused) and the run fails («Chạy lỗi», rerun);
            # was G8 fix4: degraded + the Monitor note on WF-W1-04
            assert (result["run"]["status"], sent, steps.get("s06f_reply_handoff")) == \
                ("failed", [], "failed"), result["id"]
            assert "SystemFaultHeld" in str(result["run"].get("error")), result["id"]
        elif result["run"]["status"] == "degraded":
            # #2783: a rerouted run ends degraded+reviewed having sent ONLY its
            # sibling hand — every other degrade sends nothing at all.
            assert sent in ([], ["s06h_reroute_handoff"]), result["id"]
        else:
            assert len(sent) == 1, (result["id"], sent)


def test_inc121_a_broken_entry_gate_turns_the_golden_red(tmp_path, monkeypatch):
    """Mutation: the gate reads LC-style 23-digit codes ⇒ no SO is found ⇒ red."""
    pack = _inc121_pack()
    _derivation(_inc121_step(pack, "s00b_ticket_facts"), "so_pattern")["expr"] = \
        "'(?<![0-9])[0-9]{23}(?![0-9])'"
    code, scores, _ = _run(tmp_path, INC121_GOLDEN, pack, tenant=FPTSHOP,
                           monkeypatch=monkeypatch)
    assert code == 1 and scores["metrics"]["decision_strict"] < 1.0


def test_inc121_every_hand_off_after_a_lookup_carries_the_evidence_file(tmp_path, monkeypatch):
    """R-8 / R-14 / AD-18: both conclusion hand-offs pass the run's evidence file list (one
    file once the order was read, none before); dropping it from the text step is red."""
    pack = _inc121_pack()
    source = "${s06e_ticket_text.rows_derived.0.evidence_files}"
    for sid in ("s06f_reply_handoff", "s06g_handoff"):
        assert _inc121_step(pack, sid)["params"]["handoff_inputs"]["evidence_files"] == source
    assert _inc121_step(pack, "s06f_reply_handoff")["params"]["handoff_inputs"]["keep_status"] is True
    _derivation(_inc121_step(pack, "s06e_ticket_text"), "evidence_files")["expr"] = "[]"
    code, _scores, _ = _run(tmp_path, INC121_GOLDEN, pack, tenant=FPTSHOP,
                            monkeypatch=monkeypatch)
    assert code == 1


def test_inc121_names_no_person_and_reads_only():
    """R-15: no Monitor / assignee username is written into the workflow (the Monitor comes from
    the ticket and the W1 tables); R-9: every server the workflow calls is an L0 read."""
    pack = load_w3_pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC121)
    text = json.dumps(wf, ensure_ascii=False)
    w1 = load_pack("ams-w1-ticket-coordination")
    monitors = next(t for t in w1["tables"] if t["name"] == "ams_monitors")["rows"]
    assert [m["username"] for m in monitors if f'"{m["username"]}"' in text] == []
    used = {"jira-requester-read", "jira-files", "ict-order-read", "ict-pis-read", "ict-log-read"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert {servers[k]["delegation_level"] for k in used} == {"L0"}
    assert servers["ict-pis-read"]["allow_tools"] == ["getTransactionStatusByOrderCode"]
    # spec ams-inc-12-1-ncc-log (owner 2026-12-08): the provider-call log read is back — one L0
    # read tool behind the skill-owner API key
    assert servers["ict-log-read"]["allow_tools"] == ["searchPisPartnerCallLogs"]
    assert "s04c_search_pis_partner_call_logs" in text


# ── G8 pass 1 (#2302): the fixes pinned beyond the golden's decisions ─────────


def _records(value):
    """A table output as rows (a frame envelope carries them under ``records``)."""
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


def _results(tmp_path: Path, monkeypatch, golden: Path = INC121_GOLDEN, pack: dict | None = None):
    code, scores, _ = _run(tmp_path, golden, pack, tenant=FPTSHOP, monkeypatch=monkeypatch)
    lines = (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()
    return code, scores, [json.loads(line) for line in lines]


def test_inc121_the_log_note_on_the_evidence_says_what_was_read(tmp_path, monkeypatch):
    """F-1 + spec ams-inc-12-1-ncc-log (owner 2026-12-08): the provider-call log read is back —
    every run that looked the order up reads each PIS transaction's partner-call log (~24 h
    around its last update) and the evidence shows what was read: the «Ghi chú log NCC» row
    carries the summary, «Log NCC» rows the masked lines («…7 số cuối», OQ-4); it never claims
    «NCC đã nhận và trả kết quả» unchecked. A run without the lookup (gate stop, no Monitor)
    has no log step."""
    code, _scores, results = _results(tmp_path, monkeypatch)
    assert code == 0
    seen = set()
    for result in results:
        out = result["run"]["outputs"]
        for claim in ("NCC đã nhận và trả kết quả", "log gọi nhà cung cấp và ảnh", "tạm tắt"):
            assert claim not in json.dumps(out, ensure_ascii=False), (result["id"], claim)
        facts = _records((out.get("s04c_facts") or {}).get("rows_derived"))
        # a run that looked nothing up (gate stop, no Monitor) has no PIS facts: no log note to judge
        # (fix4: this IndexError was reported by the plain runner as a missing fixture, i.e. skipped)
        if not facts or not facts[0].get("evidence_rows") or \
                not _records((out.get("s04b_pis_facts") or {}).get("rows_derived")):
            continue
        row = [e["value"] for e in facts[0]["evidence_rows"] if e["item"] == "Ghi chú log NCC"]
        assert row == [facts[0]["log_summary"]], result["id"]
        # OQ-4: never the raw PIS code — «…7 số cuối» only
        assert "PIS-MOCK-" not in json.dumps(facts[0]["evidence_rows"], ensure_ascii=False), \
            result["id"]
        logs = out.get("s04c_search_pis_partner_call_logs") or {}
        kinds = {h.get("kind") for item in logs.get("items") or [] if item
                 for h in item.get("hits") or []}
        answered = "NCC đã trả kết quả" in row[0]
        assert answered == ("partner_response_type" in kinds and "lỗi" not in row[0]), result["id"]
        if not logs.get("count"):  # a failed / empty PIS read says so (never «NCC đã trả kết quả»)
            pis = _records((out.get("s04b_pis_facts") or {}).get("rows_derived"))[0]
            assert row[0] == ("chưa kiểm log NCC (tra giao dịch PIS lỗi)" if pis["pis_error"] == 1
                              else "chưa kiểm log NCC (không có mã giao dịch PIS)"), result["id"]
        # «Log NCC» evidence rows = the masked log lines of s04d
        logs0 = _records((out.get("s04d_log_rows") or {}).get("rows_derived"))
        log_lines = (logs0[0].get("log_lines") if logs0 else []) or []
        assert len([e for e in facts[0]["evidence_rows"] if e["item"] == "Log NCC"]) \
            == len(log_lines), result["id"]
        note = _records((out.get("s06e_ticket_text") or {}).get("rows_derived"))[0].get("ticket_note")
        if note and "Đã kiểm" in note:
            # Đã kiểm: «, log gọi nhà cung cấp.» once read; «; chưa tra log nhà cung cấp.» only
            # when the read itself failed («chưa đọc được log …»)
            want = "chưa tra log nhà cung cấp" if (facts[0].get("log_note") or "") \
                .startswith("chưa") else ", log gọi nhà cung cấp."
            assert want in note, result["id"]
        seen.add("answered" if answered else row[0].split(" ")[0])
    assert {"answered", "chưa", "không", "gọi", "NCC"} <= seen


def test_inc121_no_run_of_nine_digits_outside_the_ocr_step(tmp_path, monkeypatch):
    """F-5: the OCR text is masked before the extractor reads it and no fact row keeps the raw
    OCR text or extraction — a run of 9+ digits (a serial on a partner screen) is left only in
    the OCR step's own output (platform step, ledger G10). G8 pass 2 F-42: a serial glued to
    letters is not masked in the OCR text, so it reaches the extractor (its input row and its own
    output) — and nothing past it: s02e masks every extracted value in every column.
    G8 pass 3 F-80: a PIS transactionCode that is a run of digits (the real form, built at run
    time by the doubles) is no PII — it is the order's own code and may stand in the facts / log
    note; a run on the partner screen that is no code of the order stays in the OCR output only.
    F-81: a phone in GROUPS (``0xx xxx xxxx`` / ``0xx.xxx.xxxx``) is held to the same rule."""
    code, _scores, results = _results(tmp_path, monkeypatch)
    assert code == 0
    long_run = re.compile(r"(?<![0-9])[0-9]{9,}(?![0-9])")
    groups = re.compile(r"(?<![0-9])[0-9]{1,4}(?:(?: ?[.-] ?| )[0-9]{1,4}){2,}(?![0-9]|:[0-9])")

    def text(value) -> str:
        out = json.dumps(value, ensure_ascii=False)
        for c in PIS_DIGIT_CODES:
            out = out.replace(c, "<PIS>")
        return out

    def grouped(value) -> bool:
        return any(len(re.sub(r"[^0-9]", "", g)) >= 9 for g in groups.findall(text(value)))

    where = {(r["id"], step) for r in results for step, value in r["run"]["outputs"].items()
             if long_run.search(text(value))}
    assert where == {("c121_partner_result_digits_masked", "s02b_image_ocr"),
                     ("c121_partner_txn_is_a_serial_masked", "s02b_image_ocr"),
                     ("c121_partner_txn_pis_digits_mismatch", "s02b_image_ocr"),
                     # AD-68: the long chat — its runs and phones stay in the OCR output only
                     ("c121_partner_chat_long_many_digit_runs", "s02b_image_ocr"),
                     *(("c121_partner_txn_lettered_serial_masked", step)
                       for step in ("s02b_image_ocr", "s02c_image_text", "s02d_image_fields"))}
    # the spaced phone (the partner's answer) is masked from s02c on, the dotted one from s02e on
    where = {(r["id"], step) for r in results for step, value in r["run"]["outputs"].items()
             if grouped(value)}
    # 2.1.2 (AD-66): the handler's name with the dotted phone glued to letters stands on the image
    # too (the real extraction check drops a value the image does not carry) — like the lettered
    # serial above it is not a lone run, so it reaches the extractor; s02e masks it
    assert where == {*(("c121_partner_phone_grouped_masked", step)
                       for step in ("s02b_image_ocr", "s02c_image_text", "s02d_image_fields")),
                     ("c121_partner_txn_pis_digits_32_grouped", "s02b_image_ocr"),
                     ("c121_partner_chat_long_many_digit_runs", "s02b_image_ocr")}


def test_inc121_image_labels_pass_the_real_extraction_check():
    """AD-66 (run on a real ticket, 2.1.1): ``image_kind`` / ``is_partner`` were ``string`` fields, so
    the platform asked for a verbatim quote of the label in the image text, found none and nulled
    them — every real image read as ``other``. With the step's OWN fields the platform's Phase-C
    check must keep the labels of a real mRSA order-detail screen and of a partner screen."""
    from services.api.config import settings
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result
    from services.runtime.ai.extraction_contract import validate_field_config

    params = _inc121_step(load_w3_pack(), "s02d_image_fields")["params"]
    fields = validate_field_config(params["fields"], limits=settings)
    assert {f["name"]: f.get("options") for f in fields if f["type"] == "enum"} == {
        "image_kind": ["pending_status", "partner_check", "other"],
        "is_partner": ["yes", "no", "unknown"]}

    def check(doc: str, answer: dict, quotes: dict) -> dict:
        data = {f["name"]: answer.get(f["name"]) for f in fields}
        evidence = {f["name"]: {"source_span": ({"quote": quotes[f["name"]]} if f["name"] in quotes
                                                else None)} for f in fields}
        return validate_extraction_result(doc, {"data": data, "evidence": evidence}, fields)

    mrsa = ("Chi tiết đơn hàng Hoàn tất cọc Mã đơn hàng: 1210001 Thẻ nạp (mẫu) "
            "Trạng thái NCC: Đang xử lý")
    # the self-hosted tier quotes the line that made it choose the label, or gives no quote
    for quotes in ({"image_kind": "Trạng thái NCC: Đang xử lý", "order_suffix": "Mã đơn hàng: 1210001"},
                   {"order_suffix": "Mã đơn hàng: 1210001"}):
        out = check(mrsa, {"image_kind": "pending_status", "order_suffix": "1210001"}, quotes)
        assert out["data"]["image_kind"] == "pending_status", quotes
        assert out["data"]["order_suffix"] == "1210001"
        assert out["validation"] == {"outcome": "pass", "unverified_fields": []}
    partner = "Kiểm tra với đối tác Mã giao dịch: PIS-MOCK-1210001 Phản hồi: còn chờ xử lý (mẫu)"
    out = check(partner, {"image_kind": "partner_check", "is_partner": "yes",
                          "pending_txn_code": "PIS-MOCK-1210001",
                          "partner_result": "còn chờ xử lý (mẫu)"},
                {"pending_txn_code": "Mã giao dịch: PIS-MOCK-1210001",
                 "partner_result": "Phản hồi: còn chờ xử lý (mẫu)"})
    assert (out["data"]["image_kind"], out["data"]["is_partner"]) == ("partner_check", "yes")
    assert out["validation"]["unverified_fields"] == []
    # a label outside the options is never trusted: it reads as no label (⇒ `other` in s02e)
    out = check(mrsa, {"image_kind": "man_hinh_cho"}, {})
    assert out["data"]["image_kind"] is None and out["validation"]["unverified_fields"] == ["image_kind"]


@pytest.mark.parametrize("name", ["image_kind", "is_partner"])
def test_inc121_a_label_declared_as_free_text_turns_the_golden_red(tmp_path, monkeypatch, name):
    """Mutation (AD-66): back to ``string`` ⇒ the extractor double runs the real check, the label
    is nulled and the image cases fail — the 2.1.1 golden could not see this."""
    pack = _inc121_pack()
    field = next(f for f in _inc121_step(pack, "s02d_image_fields")["params"]["fields"]
                 if f["name"] == name)
    field["type"] = "string"
    del field["options"]
    code, scores, _ = _run(tmp_path, INC121_GOLDEN, pack, tenant=FPTSHOP,
                           monkeypatch=monkeypatch)
    assert code == 1 and scores["metrics"]["decision_strict"] < 1.0


def test_inc121_the_evidence_image_of_an_earlier_run_is_no_requester_image(tmp_path, monkeypatch):
    """AD-66: ``pis-check-<run_id>.png`` (s06d names it, W1 attaches it) is dropped by name at the
    entry gate — the pattern is the file name the workflow itself writes; without it the bot's
    own evidence reads as the pending screen of the order (mutation ⇒ red)."""
    pack = _inc121_pack()
    pattern = _derivation(_inc121_step(pack, "s00b_ticket_facts"), "bot_image_pattern")
    regex = re.compile(pattern["expr"].strip("'"))
    for step_id in ("s06d_evidence", "s06e_ticket_text"):
        names = set(re.findall(r"pis-check-\$\{run_id\}[.]png",
                               json.dumps(_inc121_step(pack, step_id))))
        assert names == {"pis-check-${run_id}.png"}, step_id
    assert regex.search("pis-check-run_" + "0a1b" * 4 + ".png")
    for requester_file in ("pis-check.png", "pis-check-run_.png", "anh-pis-check-run_" + "0a1b" * 4
                           + ".png", "pis-check-run_" + "0a1b" * 4 + ".png.jpg"):
        assert not regex.search(requester_file), requester_file
    pattern["expr"] = "'^$'"
    code, scores, _ = _run(tmp_path, INC121_GOLDEN, pack, tenant=FPTSHOP,
                           monkeypatch=monkeypatch)
    assert code == 1
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert failed == {"c121_only_bot_evidence_image_asks_both",
                      "c121_bot_evidence_ignored_beside_requester_images"}


def test_inc121_seven_digits_in_order_code_are_the_order_suffix(tmp_path, monkeypatch):
    """AD-67 (real run of 2.1.2): the mRSA screen labels the 7 digits «Mã đơn hàng», so the model
    returns them in ``order_code`` with ``order_suffix`` empty. s02e reads exactly-7-digit codes as
    the suffix; without that rule the three mRSA cases fail, and the 6 / 8 digit case never
    depended on it (mutation)."""
    pack = _inc121_pack()
    images = _derivation(_inc121_step(pack, "s02e_image_rows"), "images")
    rule = "len(cn) == col['suffix_len'] and regex_match(cn, '^[0-9]+$')"
    assert images["expr"].count(rule) == 1
    images["expr"] = images["expr"].replace(rule, "False")
    code, scores, _ = _run(tmp_path, INC121_GOLDEN, pack, tenant=FPTSHOP,
                           monkeypatch=monkeypatch)
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} == {
        "c121_mrsa_seven_digits_in_order_code_ok",
        "c121_mrsa_seven_digits_in_order_code_mismatch",
        "c121_mrsa_detail_and_pim_no_partner_image"}


def _with_description(case: dict, extra: str) -> dict:
    case = copy.deepcopy(case)
    issue = case["mock"]["records"]["jira-requester-read"][0]["outputs"]["jira_get_issue"]
    issue["description"] += extra
    case["id"] += "_with_ids"
    return case


def test_inc121_an_id_account_or_phone_number_is_not_an_order_code(tmp_path, monkeypatch):
    """F-6: the SO is 22–32 characters, 5-digit shop first; a 12-digit id card number, a bank
    account and a phone number next to it do not make a second code (the run still finds ONE
    code and concludes ICT5). The stage-1 pattern (12+ characters) counts them — red."""
    golden = load_golden(INC121_GOLDEN)
    first = next(c for c in golden.cases if c["id"] == "c121_ict5_table_star")
    # built at run time: no run of 9+ digits in the repository (G9)
    extra = (f"\nCCCD khách: {'0' + '7' * 11} · STK hoàn tiền: {'1' * 4 + '0' * 10} · "
             f"SĐT: {'09' + '8' * 8} (mẫu)")
    path = tmp_path / f"{INC121}_ids.jsonl"  # the name selects the OCR + extractor doubles
    config = INC121_GOLDEN.read_text(encoding="utf-8").splitlines()[0]
    path.write_text(config + "\n" + json.dumps(_with_description(first, extra), ensure_ascii=False)
                    + "\n", encoding="utf-8")
    # strict per case (the ticket read step itself carries the ticket text, so the scorer's
    # PII gate is not this test's subject); every derived row stays free of the numbers
    _code, scores, results = _results(tmp_path / "now", monkeypatch, path)
    assert scores["cases"][0]["strict"], scores["cases"]
    derived = {k: v for k, v in results[0]["run"]["outputs"].items()
               if k not in ("s00a_jira_get_issue", "ib_get_issue")}
    assert not re.search(r"[0-9]{9,}", json.dumps(derived, ensure_ascii=False))
    pack = _inc121_pack()
    _derivation(_inc121_step(pack, "s00b_ticket_facts"), "so_pattern")["expr"] = \
        "'(?<![A-Za-z0-9_-])[0-9]{5}[A-Za-z0-9_-]{7,35}(?![A-Za-z0-9_-])'"
    _code, scores, _ = _results(tmp_path / "old", monkeypatch, path, pack)
    assert not scores["cases"][0]["strict"]


def test_inc121_a_manual_run_sends_at_most_one_conclusion_card():
    """F-17 / R-14 / R-15: the workflow's W1-02 hand-offs are the intake block's fields-only card
    (item ``issue_key``, never a conclusion: no ticket note, not confirmed) and the ONE
    conclusion card (item ``issue_key:conclusion``); W1-04 and the INC-12.2 sibling reroute
    (#2783, item ``issue_key:reroute``) are the only other targets. The golden pins that a run
    sends at most one of the conclusion cards (s06f xor s06g xor s06h)."""
    pack = load_w3_pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC121)
    hand = {s["id"]: s["params"] for s in wf["definition"]["steps"]
            if s["skill_ref"]["skill_id"] == "workflow_handoff"}
    assert set(hand) == {"ib_fields_handoff", "s06f_reply_handoff", "s06g_handoff",
                         "s06h_reroute_handoff"}
    fields = hand["ib_fields_handoff"]
    assert (fields["target_workflow"], fields["item_key"]) == ("wf_ams_w1_02", "${issue_key}")
    assert fields["handoff_inputs"]["fields_only"] is True
    assert fields["handoff_inputs"]["confirmed"] is False and fields["handoff_inputs"]["ticket_note"] == ""
    conclusion = hand["s06g_handoff"]
    assert (conclusion["target_workflow"], conclusion["item_key"]) == (
        "wf_ams_w1_02", "${issue_key}:conclusion")
    assert "fields_only" not in conclusion["handoff_inputs"]
    assert hand["s06f_reply_handoff"]["target_workflow"] == "wf_ams_w1_04"
    reroute = hand["s06h_reroute_handoff"]
    assert (reroute["target_workflow"], reroute["item_key"]) == (
        "wf_ams_inc_12_2", "${issue_key}:reroute")
    assert reroute["handoff_inputs"]["rerouted_from"] == "wf_ams_inc_12_1"


def test_inc121_issue_type_is_derived_not_required():
    """F-18: a manual run on an unreadable ticket (R-12) can start without typing the issue
    type; a readable ticket still fills it (the W1-02 cards need a readable ticket)."""
    wf = next(w for w in load_w3_pack()["workflows"] if w["id"] == INC121)
    field = next(i for i in wf["definition"]["inputs"] if i["name"] == "issue_type")
    assert field["required"] is False
    assert field["x-agentos-derive"]["from_tool"][0]["server"] == "jira-requester-read"
    # G8 pass 2 F-40: both W1-02 cards read the type of the ticket the run read, the typed value
    # as fallback — an unset input never fails the hand-off loud (golden: *_without_issue_type)
    from services.runtime.workflow_resolve import _resolve

    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    for sid, read in (("s06g_handoff", "s00a_jira_get_issue"), ("ib_fields_handoff", "ib_get_issue")):
        ref = steps[sid]["params"]["handoff_inputs"]["issue_type"]
        assert ref == "${" + read + ".issuetype || issue_type}", sid
        assert _resolve(ref, {read: {"issuetype": "Incident"}}, fail_loud=True) == "Incident"
        assert _resolve(ref, {"issue_type": "Support Request"}, fail_loud=True) == "Support Request"
        assert _resolve(ref, {}, fail_loud=True) is None
