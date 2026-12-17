"""#2579 — wf_ams_inc_12_2 1.3.4 (spec ams-inc-12-2-aegis Nháp 10 §Design.0 + AD-79; INC-12.4 Nháp 12:
services/tests/test_ams_2579_inc124_branch.py).

INC-12.2 reads the PIM «Quản lý tình trạng đơn hàng» list through aegis ``ict-pis-portal-read``
``findTransactionStatusByCode`` (body keyword + skipCount 0 + maxResultCount 10, fixed at aegis).

* AD-79: aegis does not check a parameter's ``pattern`` and the platform's contract trial cannot
  build a sample for the spec's pattern, so the tool's ``input_schema`` declares only
  ``type`` + ``minLength`` 1 + ``maxLength`` 40 and the workflow's entry gate ``s00b`` blocks every
  code that is not exactly ``^(?:[0-9]{5}[A-Za-z0-9]{20,35}|[0-9]{24})(?!\\n)$`` (24–40 chars, no
  ``\\r`` / ``\\n``) BEFORE any call.
* §0.2: keyword matches the END of a code and other fields ⇒ only rows whose transactionCode /
  internalReferenceCode / partnerTransactionCode equals the code (upper + trim) are used.
* §0.4: empty / 0 exact / several exact ⇒ ams_choose; a 404 (route) ⇒ lookup_error (no
  ``x-agentos-absent-on``); an answer the hub accepts but the rule cannot read ⇒ lookup_error.
* R-3.3 (1.0.1): a pending image matches a ticket code on the WHOLE code, or on exactly the 7
  last characters (shortTransactionCode, the PIM / mRSA list) of EXACTLY ONE ticket code with a
  pending label read on the image; s02c still masks every other run of 9+ digits.
* R-9: the W1-02 ``ticket_note`` stays ≤ 3 900 characters through W1-02's REAL ``s02e_transform``
  (cut at 4 000) and always keeps its conclusion line and the reminder.

Every answer goes through the hub's own path (``contract_view`` → ``drop_undeclared`` →
``validate_schema``), as ``mcp_client_hub.call_tool``; the golden runs on the shared fake engine
(``_golden_fake_engine``), which holds a hand-off after a system fault (``assert_no_system_fault``).
Red when reverted: each test below."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.ai.eval.workflow_golden_data import build_view, resolve_view
from services.runtime.specs.expr_engine import evaluate
from services.runtime.tools.mcp_aegis_result import ABSENT_KEY, tool_error_hook
from services.runtime.tools.mcp_arg_validate import drop_undeclared, validate_schema
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_wire import contract_view
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc122_doubles import INC122, code, doubles

ROOT = Path(__file__).resolve().parents[2]
PACK_ID = "ams-w3-finance-reconciliation"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{INC122}.jsonl"
BROKEN = GOLDEN.with_name(f"{INC122}_broken.jsonl")
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-pis-portal-read.json"
SERVER, TOOL = "ict-pis-portal-read", "findTransactionStatusByCode"
SELECT_KEYS = ["transactionCode", "internalReferenceCode", "partnerTransactionCode", "transactionType",
               "transactionStatus", "sku", "skuName", "providerCode", "shopCode", "creationTime",
               "lastModificationTime", "internalReferenceSystem"]
CUT = ("customerPhone", "customerName", "customerAddress", "phoneNumber", "contractNumber",
       "contractCustomerName", "creationByName", "serial", "simType", "activeDate", "updateNote",
       "shopName", "returnTransactionStatus", "totalBillAmount", "totalPaid", "paymentDate",
       "paymentAmount")


def _pack() -> dict:
    return load_pack(PACK_ID)


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == INC122)


def _step(pack: dict, sid: str) -> dict:
    return next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == sid)


def _derive(step: dict, row: dict) -> dict:
    """``column_derive``'s per-row evaluation (one row, derivations in order; ``None`` drops)."""
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _tool() -> dict:
    return next(t for t in json.loads(FIXTURE.read_text("utf-8"))["tools"] if t["name"] == TOOL)


def _hub(answer: dict) -> dict:
    """An aegis answer as the hub delivers it to the workflow (mcp_client_hub.call_tool)."""
    schema = _tool()["output_schema"]
    out = drop_undeclared(contract_view(copy.deepcopy(answer), schema),
                          SimpleNamespace(is_write=False, output_schema=schema,
                                          server_key=SERVER, tool_name=TOOL))
    validate_schema(out, schema, what="Kết quả trả về")
    return out


# ── the contract (AD-79) ────────────────────────────────────────────────────────────────────

def test_the_tool_contract_is_the_merged_aegis_one_and_declares_no_pattern():
    tool = _tool()
    keyword = tool["input_schema"]["properties"]["keyword"]
    assert tool["input_schema"]["required"] == ["keyword"]
    assert tool["input_schema"]["additionalProperties"] is False
    assert (keyword["type"], keyword["minLength"], keyword["maxLength"]) == ("string", 1, 40)
    assert "pattern" not in keyword                         # AD-79: s00b gates the code
    out = tool["output_schema"]
    assert out["required"] == ["totalCount", "items"] and out["additionalProperties"] is False
    assert list(out["properties"]["items"]["items"]["properties"]) == SELECT_KEYS
    assert ABSENT_KEY not in out                            # §0.4 row 7: a 404 is an error


def test_the_hub_drops_every_cut_field_and_keeps_the_twelve():
    row = {k: "x" for k in SELECT_KEYS} | {"transactionType": 5, "transactionStatus": 2}
    raw = {"totalCount": 1, "items": [row | {k: "PII" for k in CUT}], "extra": 1}
    got = _hub(raw)
    assert list(got) == ["totalCount", "items"] and list(got["items"][0]) == SELECT_KEYS
    assert "PII" not in json.dumps(got)


def test_a_404_is_a_lookup_error_never_an_absent_answer():
    hook = tool_error_hook(qualified=f"{SERVER}.{TOOL}", output_schema=_tool()["output_schema"],
                           is_write=False)
    err = {"isError": True, "content": [{"type": "text", "text": "call failed, status: 404, "
                                         "response: {\"message\":\"no Route matched\"}"}]}
    got = hook(err)
    assert got is None or isinstance(got, McpCallError)     # never {"found": False}


# ── s00b: the exact gate (AD-79) ─────────────────────────────────────────────────────────────

def _gate(typed=None, text: str = "") -> dict:
    step = _step(_pack(), "s00b_ticket_facts")
    row = {"summary": "", "description": text, "attachments": [], "error": "", "typed_code": typed,
           "handoff_parent": "", "monitor_email": "m@mock.example", "monitor_reassign": None,
           "shop_code": None, "comments": None, "excluded_indexes": None}
    return _derive(step, row)


GOOD = code("1220001")                                      # 27 characters
BAD_TYPED = [GOOD + "\n", GOOD + "\r\n", "\n" + GOOD, GOOD + "&internalReferenceCodes=X",
             GOOD[:10] + " " + GOOD[10:], GOOD + ",", GOOD[:5] + "-" + GOOD[5:], GOOD + "%26",
             GOOD + "#", GOOD + "=", "11201" + "A" * 19, "11201" + "A" * 36, "1" * 23, "1" * 4 + "A" * 21,
             [GOOD], {"code": GOOD}, 12345678901234567890123, True, "",
             "8f14e45f-ceea-467a-9575-ab0b1c2d3e4f"]


@pytest.mark.parametrize("raw", BAD_TYPED, ids=range(len(BAD_TYPED)))
def test_the_gate_refuses_every_code_that_is_not_exactly_one(raw):
    got = _gate(typed=raw)
    assert got["codes"] == [] and got["lookup_items"] == [] and got["ready"] == 0, raw


@pytest.mark.parametrize("raw", [GOOD, "11201" + "a" * 20, "11201" + "B" * 35, "1" * 24])
def test_the_gate_takes_a_well_formed_code_at_both_bounds(raw):
    got = _gate(typed=raw)
    assert got["codes"] == [raw] and len(got["lookup_items"]) == 1


def test_the_ticket_text_gate_drops_runs_glued_to_separators():
    text = (f"Mã GD {GOOD}\nmã ghép {GOOD}&x=1 · {GOOD[:12]} {GOOD[12:]} · -{code('1220002')} · "
            f"{code('1220003')}\r\n")
    got = _gate(text=text)
    assert got["codes"] == [GOOD, code("1220003")]


def test_the_typed_code_wins_and_codes_are_deduplicated_and_capped():
    text = " ".join(code(f"12200{n:02d}") for n in (1, 2, 1, 3, 4, 5, 6, 7))
    got = _gate(text=text)
    assert got["codes"] == [code(f"12200{n:02d}") for n in (1, 2, 3, 4, 5)]
    assert got["total_codes"] == 7 and got["unqueried"] == [code("1220006"), code("1220007")]
    assert _gate(typed=code("1220009"), text=text)["codes"] == [code("1220009")]


def test_the_gate_pattern_is_the_spec_pattern():
    step = _step(_pack(), "s00b_ticket_facts")
    pattern = evaluate(next(d["expr"] for d in step["params"]["derivations"]
                            if d["as"] == "code_pattern"), {"col": {}})
    assert pattern == "^(?:[0-9]{5}[A-Za-z0-9]{20,35}|[0-9]{24})(?!\\n)$"
    assert re.search(pattern, GOOD) and not re.search(pattern, GOOD + "\n")


def test_without_the_newline_guard_a_trailing_newline_would_pass():
    """Mutation: a plain ``$`` lets ``re.search`` accept a code with a trailing ``\\n``."""
    pack = copy.deepcopy(_pack())
    step = _step(pack, "s00b_ticket_facts")
    for d in step["params"]["derivations"]:
        if d["as"] == "code_pattern":
            d["expr"] = "'^(?:[0-9]{5}[A-Za-z0-9]{20,35}|[0-9]{24})$'"
        if d["as"] == "typed_ok":
            d["expr"] = d["expr"].replace("not regex_match(c, '[\\r\\n]') and ", "")
    row = {"summary": "", "description": "", "attachments": [], "error": "", "typed_code": GOOD + "\n",
           "handoff_parent": "", "monitor_email": "m@mock.example", "monitor_reassign": None,
           "shop_code": None, "comments": None, "excluded_indexes": None}
    assert _derive(step, row)["codes"] == [GOOD + "\n"]


# ── s04b: exact rows through the hub (§0.2 / §0.4) ───────────────────────────────────────────

def _pim(answers: list[dict | None], codes: list[str], failed: tuple[int, ...] = (),
         branch: str = "INC-12.2") -> list[dict]:
    pack = _pack()
    tables = {t["name"]: t["rows"] for t in pack["tables"]}
    step = _step(pack, "s04b_pis_facts")
    row = {"items": [None if a is None else _hub(a) for a in answers],
           "report": [{"status": "failed" if k in failed else "succeeded"} for k in range(len(codes))],
           "codes": codes, "online_shop": "30298", "branches": [branch] * len(codes),
           "statuses": tables["ams_w3_pis_status"], "types": tables["ams_w3_pis_type"]}
    return _derive(step, row)["code_results"]


def _item(tx: str, status=2, typ=5, **kw) -> dict:
    return {"transactionCode": tx, "internalReferenceCode": "PM-MOCK", "partnerTransactionCode": "NCC",
            "transactionType": typ, "transactionStatus": status, "sku": "S", "skuName": "Thu hộ",
            "providerCode": "P", "shopCode": "11201", "creationTime": "18/11/2026 09:00:00",
            "lastModificationTime": "18/11/2026 10:10:30", "internalReferenceSystem": "RSA", **kw}


@pytest.mark.parametrize("answer, state, result", [
    ({"totalCount": 1, "items": [_item(GOOD)]}, "ok", "ict5"),
    ({"totalCount": 1, "items": [_item(" " + GOOD.lower() + " ")]}, "ok", "ict5"),
    ({"totalCount": 1, "items": [_item("Y" + GOOD)]}, "not_found_pim", "ams_choose"),
    ({"totalCount": 0, "items": []}, "not_found_pim", "ams_choose"),
    ({"totalCount": 25, "items": [_item("Z" + GOOD)]}, "not_found_pim", "ams_choose"),
    ({"totalCount": 2, "items": [_item(GOOD), _item(GOOD, status=3)]}, "multi_exact", "ams_choose"),
    ({"totalCount": 1, "items": [_item("X", internalReferenceCode=GOOD)]}, "ok", "ict5"),
    ({"totalCount": 1, "items": [_item("X", partnerTransactionCode=GOOD)]}, "ok", "ict5"),
    ({"totalCount": 1, "items": [_item(GOOD, status="2")]}, "lookup_error", "lookup_error"),
    ({"totalCount": 1, "items": [_item(GOOD, status=None)]}, "lookup_error", "lookup_error"),
    ({"totalCount": 1, "items": [_item(GOOD, typ="5")]}, "lookup_error", "lookup_error"),
    ({"totalCount": None, "items": [_item(GOOD)]}, "lookup_error", "lookup_error"),
    ({"totalCount": 1, "items": None}, "lookup_error", "lookup_error"),
    ({"totalCount": 1, "items": [_item(GOOD, status=3)]}, "ok", "not_matched"),
    ({"totalCount": 1, "items": [_item(GOOD, status=9)]}, "ok", "not_matched"),
    ({"totalCount": 1, "items": [_item(GOOD, status=1)]}, "ok", "ams_choose"),
    ({"totalCount": 1, "items": [_item(GOOD, status=42)]}, "ok", "ams_choose"),
    ({"totalCount": 1, "items": [_item(GOOD, typ=3)]}, "ok", "ams_choose"),
])
def test_each_code_reads_only_its_exact_rows(answer, state, result):
    got = _pim([answer], [GOOD])[0]
    assert (got["pim_state"], got["result"]) == (state, result), got


def test_a_failed_call_is_a_lookup_error_and_a_bool_never_counts_as_a_status():
    assert _pim([None], [GOOD], failed=(0,))[0]["result"] == "lookup_error"
    with pytest.raises(McpCallError):                       # the hub refuses a bool status
        _hub({"totalCount": 1, "items": [_item(GOOD, status=True)]})
    # behind the hub too (fail-closed): the rule reads no bool as an integer
    pack = _pack()
    tables = {t["name"]: t["rows"] for t in pack["tables"]}
    row = {"items": [{"totalCount": 1, "items": [_item(GOOD, status=True)]}],
           "report": [{"status": "succeeded"}], "codes": [GOOD], "online_shop": "30298", "branches": ["INC-12.2"],
           "statuses": tables["ams_w3_pis_status"], "types": tables["ams_w3_pis_type"]}
    assert _derive(_step(pack, "s04b_pis_facts"), row)["code_results"][0]["result"] == "lookup_error"


def test_the_pim_time_is_shown_as_pim_time_never_utc():
    got = _pim([{"totalCount": 1, "items": [_item(GOOD)]}], [GOOD])[0]
    assert got["updated"] == "18/11/2026 10:10 (giờ theo PIM)" and "UTC" not in got["updated"]
    odd = _pim([{"totalCount": 1, "items": [_item(GOOD, lastModificationTime="2026-11-18T03:10Z")]}],
               [GOOD])[0]
    assert odd["updated"].endswith("(chưa rõ định dạng)")


# ── the golden + mutations ───────────────────────────────────────────────────────────────────

def _run(tmp_path, monkeypatch, golden: Path = GOLDEN, pack: dict | None = None):
    out = tmp_path / "out"
    out.mkdir()
    return run_golden(golden, out, compile_workflows(pack or _pack(), "fptshop"), tenant="fptshop",
                      **doubles(monkeypatch))


def test_the_golden_passes_every_r8_gate(tmp_path, monkeypatch):
    code_, scores, _ = _run(tmp_path, monkeypatch)
    assert code_ == 0, [c for c in scores["cases"] if not c["strict"]]
    m = scores["metrics"]
    assert (m["decision_strict"], m["evidence_rate"], m["unapproved_writes"], m["pii_hits"]) == (
        1.0, 1.0, 0, 0)


def test_the_broken_golden_is_red(tmp_path, monkeypatch):
    code_, scores, _ = _run(tmp_path, monkeypatch, BROKEN)
    assert code_ == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_every_concluded_run_hands_off_exactly_once(tmp_path, monkeypatch):
    code_, _, _ = _run(tmp_path, monkeypatch)
    assert code_ == 0
    for line in (tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines():
        res = json.loads(line)
        steps = {s["step_id"]: s["status"] for s in res["run"]["steps"]}
        sent = [s for s in ("s04e_reroute_handoff", "s06f_reply_handoff", "s06g_handoff")
                if steps.get(s) == "succeeded"]
        if res["run"]["status"] == "degraded":
            # #2783: a rerouted run ends degraded+reviewed having sent ONLY its
            # sibling hand — every other degrade sends nothing at all.
            assert sent in ([], ["s04e_reroute_handoff"]), res["id"]
        else:
            assert len(sent) == 1, (res["id"], sent)


def test_loosening_the_exact_filter_turns_the_golden_red(tmp_path, monkeypatch):
    """Mutation: «ends with» instead of «equals» ⇒ the tail-only / pushed-off cases stop going to AMS."""
    pack = copy.deepcopy(_pack())
    step = _step(pack, "s04b_pis_facts")
    d = next(x for x in step["params"]["derivations"] if x["as"] == "matched")
    d["expr"] = d["expr"].replace(
        "if upper_text(text_replace(cell_text(c), ' ', '')) in [upper_text(text_replace(cell_text(map_value(f, r, '')), ' ', '')) for f in ['transactionCode', 'internalReferenceCode', 'partnerTransactionCode']]",
        "if regex_match(upper_text(cell_text(map_value('transactionCode', r, ''))), upper_text(c) + '$')")
    assert d["expr"].count("regex_match(upper_text(") == 1
    code_, _, _ = _run(tmp_path, monkeypatch, pack=pack)
    assert code_ == 1


def test_putting_not_matched_before_ams_choose_turns_the_golden_red(tmp_path, monkeypatch):
    pack = copy.deepcopy(_pack())
    d = next(x for x in _step(pack, "s04c_facts")["params"]["derivations"] if x["as"] == "state")
    head, rest = d["expr"].split(" else 'ams_choose' if ", 1)
    choose, tail = rest.split(" else 'not_matched' if col['all_terminal'] == 1", 1)
    d["expr"] = (head + " else 'not_matched' if 'not_matched' in col['res_set'] else 'ams_choose' if "
                 + choose + tail)
    code_, _, _ = _run(tmp_path, monkeypatch, pack=pack)
    assert code_ == 1


# ── R-3.3 (1.0.1): a pending image may show only the 7 last characters of the code ────────────
# Each case runs s02a → s02b (OCR double) → s02c (masking) → s02d (extractor double + Phase-C) →
# s02e → s04c on the shared fake engine; the golden cases are c122_*short_code*.

SHORT_CASES = {"c122_ict5_short_code_pim_list": "ict5", "c122_ict5_short_code_glued_time": "ict5", "c122_ict5_ocr_label_tail": "ict5", "c122_ict5_ocr_digits_code": "ict5", "c122_ict5_short_code_waiver": "ict5",
               "c122_ict5_short_code_8_pim_list": "ict5",
               "c122_need_info_short_code_other_tail": "need_info",
               "c122_need_info_short_code_8_other_tail": "need_info",
               "c122_need_info_short_code_mid_digits": "need_info",
               "c122_need_info_short_code_no_label": "need_info",
               "c122_need_info_short_code_two_codes": "need_info"}

def _short_golden(tmp_path) -> Path:
    lines = GOLDEN.read_text("utf-8").splitlines()
    keep = [lines[0]] + [ln for ln in lines[1:] if json.loads(ln)["id"] in SHORT_CASES]
    assert len(keep) == 1 + len(SHORT_CASES)
    out = tmp_path / "short.jsonl"
    out.write_text("\n".join(keep) + "\n", encoding="utf-8")
    return out

def _short_states(tmp_path, monkeypatch, pack: dict | None = None) -> dict[str, str]:
    _run(tmp_path, monkeypatch, _short_golden(tmp_path), pack)
    got = {}
    for line in (tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines():
        res = json.loads(line)
        view = build_view(res)
        assert resolve_view(view, "steps.s04c_facts.status") == (True, "succeeded"), res["id"]
        found, state = resolve_view(view, "outputs.s04c_facts.rows_derived.0.state")
        assert found, res["id"]
        got[res["id"]] = state
    return got

def test_a_pim_list_image_with_the_short_code_concludes_ict5(tmp_path, monkeypatch):
    assert _short_states(tmp_path, monkeypatch) == SHORT_CASES

OSK_OFF = ("if ck0 == '' and fold_text(lv) in col['pending_labels'] else []]", "if False else []]")

def _mutate_images(old: str, new: str, *more: str) -> dict:
    pack = copy.deepcopy(_pack())
    d = next(x for x in _step(pack, "s02e_image_rows")["params"]["derivations"] if x["as"] == "images")
    assert d["expr"].count(old) == 1, old
    d["expr"] = d["expr"].replace(old, new)
    for o, n in zip(more[::2], more[1::2]):          # more mutations: the OCR-digits fallback (#2950)
        assert d["expr"].count(o) == 1, o
        d["expr"] = d["expr"].replace(o, n)
    return pack

@pytest.mark.parametrize("old, new, flipped", [
    # 1.0.0: only the whole code ⇒ the PIM list image never counts
    ("else sk[0] if len(sk) == 1 and fold_text(lv) in col['pending_labels'] "
     "else cit[0] if len(cit) == 1 else ''] for osk", "else ''] for osk",
     "c122_ict5_short_code_pim_list"),
    # a tail shared by two ticket codes would count
    ("sk[0] if len(sk) == 1 and", "sk[0] if len(sk) >= 1 and",
     "c122_need_info_short_code_two_codes"),
    # without the pending label any 7-or-8-character tail would count
    ("sk[0] if len(sk) == 1 and fold_text(lv) in col['pending_labels'] else cit[0]",
     "sk[0] if len(sk) == 1 else cit[0]",
     "c122_need_info_short_code_no_label"),
    # any 7 characters of the code instead of its tail
    ("k[-7:] == cn", "cn in k", "c122_need_info_short_code_mid_digits"),
])
def test_each_short_code_guard_is_load_bearing(tmp_path, monkeypatch, old, new, flipped):
    got = _short_states(tmp_path, monkeypatch, _mutate_images(old, new, *OSK_OFF))
    assert got[flipped] != SHORT_CASES[flipped], got

def test_the_short_code_mutation_turns_the_full_golden_red(tmp_path, monkeypatch):
    pack = _mutate_images("else sk[0] if len(sk) == 1 and fold_text(lv) in col['pending_labels'] "
                          "else cit[0] if len(cit) == 1 else ''] for osk", "else ''] for osk", *OSK_OFF)
    code_, _, _ = _run(tmp_path, monkeypatch, pack=pack)
    assert code_ == 1

def test_s02c_still_masks_the_cut_search_box_and_keeps_the_short_code():
    """The real PIM list (anonymised digits): a 32-digit code, the search box cut to 23 digits and
    the list's 7 last digits. Only the whole ticket code survives a 9+ digit run."""
    full = "11201" + "0" * 20 + "1234567"
    text = (f"Quản lý tình trạng đơn hàng\nTìm kiếm: {full[:23]}\n"
            f"Thu hộ | Mẫu | Đang xử lý | 7654321 | | {full[-7:]} | 18/11/2026\nMã đủ: {full}")
    step = _step(_pack(), "s02c_image_text")
    row = {"images": [{"filename": "pim.png", "mime": "image/png", "size": 1}],
           "ocr": [{"document": {"text": text}}], "codes": [full],
           "fetch": [{"status": "succeeded"}], "ocr_report": [{"status": "succeeded"}]}
    out = _derive(step, row)["read_items"][0]["text"]
    assert full[:23] not in out.replace(full, "") and "***" in out
    assert full[-7:] in out and "Đang xử lý" in out and full in out

def _s02e(txn: str, label: str, text: str, codes: list[str]) -> dict:
    step = _step(_pack(), "s02e_image_rows")
    ex = {"extraction": {"data": {"image_kind": "pending_status", "txn_code": txn,
                                  "ui_status_label": label, "is_partner": None,
                                  "partner_result": None}}}
    row = {"read": [{"file": "a.png", "text": text}], "ex": [ex], "not_read": [],
           "ocr_unread": [], "fetch_failed": [], "codes": codes}
    return _derive(step, row)["images"][0]

@pytest.mark.parametrize("label, ok", [("Đang xử lý", True), ("Chưa hoàn tất", True),
                                       ("Đã tạo", True), ("Pending", True), ("Hoàn tất", False),
                                       ("Thất bại", False), ("", False)])
def test_the_short_code_needs_a_pending_label_on_the_image(label, ok):
    full = code("1220001")
    got = _s02e(full[-7:], label, f"Danh sách | {label} | {full[-7:]}", [full])
    assert got["code_ok"] is ok and got["code"] == (full if ok else ""), got
    whole = _s02e(full, label, f"Mã {full} | {label}", [full])        # the whole code: any label
    assert whole["code_ok"] is True and whole["code_match"] == "full"

def test_the_short_code_is_case_and_space_tolerant_but_exact_in_length():
    full = code("1220001")
    assert _s02e(" " + full[-7:].lower() + " ", "Đang xử lý", f"Đang xử lý {full[-7:]}", [full])["code_ok"]
    # #2782 (1.3.5): the PIM web screen shows 8 characters — the real 8-char tail counts
    got = _s02e(full[-8:], "Đang xử lý", f"Đang xử lý {full[-8:]}", [full])
    assert got["code_ok"] and got["code_match"] == "short8"
    # but only the tail, not any 8 characters, and not other lengths
    assert not _s02e("XBCDEFGH", "Đang xử lý", "Đang xử lý XBCDEFGH", [full])["code_ok"]
    assert not _s02e(full[-9:], "Đang xử lý", f"Đang xử lý {full[-9:]}", [full])["code_ok"]
    assert not _s02e(full[-6:], "Đang xử lý", f"Đang xử lý {full[-6:]}", [full])["code_ok"]

# ── R-9: ticket_note ≤ 3 900 through W1-02's real s02e_transform ────────────────────────────

def _note(rows: list[dict], why: list[str], unqueried: list[str], cid: str = "ams_choose",
          quote: str = "") -> dict:
    step = _step(_pack(), "s06e_ticket_text")
    row = {"check_id": cid, "rows": rows, "choose": why, "asks": [], "updated_text": "18/11/2026 10:10 (giờ theo PIM)",
           "total_codes": len(rows) + len(unqueried), "unqueried": unqueried, "waiver_quote": quote,
           "missing_text": "", "typed_note": "", "reporter_name": "nv.mau02",
           "missing": [], "is124": 0, "ticket_branch": "INC-12.2", "paid_quote": ""}
    return _derive(step, row)


def _extreme_rows(n: int = 5) -> list[dict]:
    return [{"code": code(f"12200{k:02d}"), "branch": "INC-12.2", "type": "Thu hộ (5)",
             "service": ("Thu hộ hóa đơn |*[~x]{color}! " * 12)[:220], "status": "Đang xử lý (2)",
             "provider": "P", "updated": "18/11/2026 10:10 (giờ theo PIM)", "result": "Cần chọn hướng xử lý"}
            for k in range(1, n + 1)]


def test_the_note_stays_under_3900_and_keeps_conclusion_table_and_reminder():
    why = ["lý do rất dài " * 30] * 14
    unq = [code(f"12299{k:02d}") for k in range(1, 15)]
    got = _note(_extreme_rows(), why, unq, quote="NCC không check được " + "x" * 120)
    note = got["ticket_note"]
    assert 0 < len(note) <= 3900
    lines = note.split("\n")
    assert lines[0].startswith("*Kết quả:* Quy trình chưa tự kết luận được giao dịch thu hộ")   # 1.3.4 format
    head = lines.index("||Mã giao dịch||Dịch vụ||Trạng thái trên PIM||Cập nhật gần nhất (giờ PIM)||Kết quả||")
    assert sum(1 for ln in lines if ln.startswith("|1120")) == 5           # every code, never cut
    assert any("lý do khác" in ln for ln in lines)                          # no silent cut
    assert any("(… còn 4 mã khác)" in ln for ln in lines)
    assert lines[-1].startswith("*Kết luận:* Cần chọn hướng xử lý vì: ")
    assert "Nhờ anh/chị kiểm tra lại trạng thái mới nhất trên hệ thống trước khi xử lý." in lines[-1]
    for ln in lines[head + 1:]:
        assert "||" not in ln and "[~" not in ln and "{" not in ln and "!" not in ln


def test_the_note_passes_w1_02_without_being_cut():
    from services.tests._ams_need_info_w102 import w102

    note = _note(_extreme_rows(), ["lý do rất dài " * 30] * 14,
                 [code(f"12299{k:02d}") for k in range(1, 15)])["ticket_note"]
    got = w102({"issue_key": "FADS-92219", "project_key": "FADS", "issue_type": "Incident",
                "ticket_note": note, "skip_narrative": True, "pl_classify_only": False,
                "monitor": "monitor.mau01"}, ticket_monitor="39668")
    block = got["s02e"]["ticket_note_block"]
    assert "đã cắt" not in block and block.strip() == note.strip()


def test_ticket_note_is_empty_outside_the_w1_02_conclusions():
    for cid in ("need_code", "need_info", "not_matched", "lookup_error"):
        assert _note(_extreme_rows(1), [], [], cid=cid)["ticket_note"] == ""


# ── W1: route, fields, dispatcher ────────────────────────────────────────────────────────────

def test_w1_routes_inc122_and_inc124_to_the_same_workflow():
    w1 = load_pack("ams-w1-ticket-coordination")
    tables = {t["name"]: t for t in w1["tables"]}
    routes = {r["use_case"]: r for r in tables["ams_use_case_routes"]["rows"]}
    assert routes["INC-12.2"] == {"use_case": "INC-12.2", "needs_confirmation": 0,
                                  "workflow_id": INC122, "concludes": True}
    # Nháp 12 R-18 / AD-83: INC-12.4 routes to the same workflow, its row equal to INC-12.2's
    assert routes["INC-12.4"] == {**routes["INC-12.2"], "use_case": "INC-12.4"}
    fields = {r["use_case"]: r for r in tables["ams_use_case_fields"]["rows"]}
    assert fields["INC-12.2"]["monitor_only"] is True
    assert fields["INC-12.4"] == {**fields["INC-12.2"], "use_case": "INC-12.4"}
    assert (tables["ams_use_case_routes"]["version"], tables["ams_use_case_fields"]["version"]) == (
        "1.25.1", "1.61.0")  # #2977 resync: fields 1.53.0 (#2746/#2798/#2841); #2641: + SR-17.1 row
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.168.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    act = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    assert INC122 in act["allowed_targets"]
    declared = {i["name"] for i in _wf()["definition"]["inputs"]}
    assert set(act["handoff_inputs"]) <= declared, sorted(set(act["handoff_inputs"]) - declared)


def test_every_pim_read_acts_as_the_tickets_monitor_and_reads_only():
    wf = _wf()
    assert wf["version"] == "1.9.1" and wf["status"] == "published"  # 1.9.1 #3335 (cắt bình luận); 1.9.0 #3335; 1.8.1 #3246; 1.8.0 #3059; 1.7.3 #2950 (pending label cut / junk code, read from the OCR text); 1.7.1 #2945 (txn_code with a glued time); 1.7.0 #2932 (reply to requester after ICT5); 1.6.0 #2929 (one pending image); 1.5.0 #2903; 1.4.1 #2783: reroute stop reviewed — no W1-02 fallback card
    assert wf["definition"]["mcp_server_strategies"] == {
        "ict-pis-portal-read": "item_actor_sso", "jira-files": "skill_owner_secret",
        "jira-requester-read": "skill_owner_secret"}
    read = _step(_pack(), "s04a_find_transaction_status_by_code")
    assert read["for_each"]["actor_from"] == "${txn.monitor_email}"
    assert read["for_each"]["max_items"] == 5 and read["params"] == {"keyword": "${txn.code}"}
    server = next(s for s in _pack()["mcp_servers"] if s["server_key"] == SERVER)
    assert server["allow_tools"] == [TOOL] and server["delegation_level"] == "L0"
    g = _step(_pack(), "s06g_handoff")["params"]
    assert g["single_card"] is True and g["item_key"] == "${issue_key}:conclusion"
    assert g["handoff_inputs"]["skip_narrative"] is True
    assert _step(_pack(), "s06f_reply_handoff")["params"]["handoff_inputs"]["reply_only"] is True


# ── library definition + mock (T-4) ─────────────────────────────────────────────────────────

PORTAL_DEF = "mcp_ict_pis_portal_read_find_transaction_status_by_code"


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _def() -> dict:
    return next(e for e in load_pack("library-ict-sales")["skills"] if e["skill_id"] == PORTAL_DEF)


def test_the_library_definition_is_one_read_of_the_portal_tool():
    e = _def()
    assert (e["version"], e["status"], e["mcp_server"], e["tools"], e["credential"],
            e["delegation_level"]) == ("1.0.0", "published", SERVER, [TOOL], "required", "L0")
    (op,) = e["spec"]["operations"]
    assert (op["kind"], op["params"]["tool"], op["params"]["arguments"]) == (
        "fetch", TOOL, {"keyword": "${keyword}"})
    assert [o["name"] for o in e["spec"]["outputs"]] == ["totalCount", "items"]
    assert load_pack("library-ict-sales")["pack_version"] == "1.16.0"  # 1.10.0 #2307; 1.11.0 INC-09.1 (#2176); 1.12.0 #3064; 1.13.0 #3151 warranty orderCode


def test_the_definition_passes_the_contract_trial(mock):
    from services.runtime.skills.contract_trial import trial

    assert trial(mock, _def())


def test_the_spec_pattern_in_input_schema_would_break_the_library_pack(mock, monkeypatch):
    """AD-79: why the pattern lives in s00b — the trial cannot build a sample for it."""
    from services.runtime.skills.contract_trial import ContractTrialError, trial

    real = mock.load_fixture

    def with_pattern(server_key: str) -> dict:
        data = copy.deepcopy(real(server_key))
        if server_key == SERVER:
            kw = data["tools"][0]["input_schema"]["properties"]["keyword"]
            kw.update(pattern="^(?:[0-9]{5}[A-Za-z0-9]{20,35}|[0-9]{24})(?!\\n)$", minLength=24)
        return data

    monkeypatch.setattr(mock, "load_fixture", with_pattern)
    with pytest.raises(ContractTrialError):
        trial(mock, _def())


def test_the_mock_answers_every_golden_case_and_carries_no_long_digit_run(mock):
    schema = _tool()["output_schema"]
    for tail in [f"12200{n:02d}" for n in range(1, 20)]:
        got = mock.resolve_output(SERVER, TOOL, {"keyword": code(tail)})
        if "$tool_error" in got:
            assert tail in ("1220014", "1220015"), tail
            continue
        validate_schema(got, schema, what="mock")
    assert re.findall(r"(?<![0-9])[0-9]{9,}(?![0-9])", FIXTURE.read_text("utf-8")) == []
