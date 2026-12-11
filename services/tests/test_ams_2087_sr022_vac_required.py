"""#2087 SR-02.2 VAC (VADS): the ticket gate. The order code and the «Mô tả» are read by DATA rows ``ams_required_fields[SR-02.2-VAC]``
that are the SR-02.1-VAC rows with only ``use_case`` changed (ONE order-code grammar, no second source); the KM codes the requester
named are read by the W2 step ``s00b_ticket_facts`` from the ticket text (optional: never a required row, so a ticket that only asks
«does the order have a promotion» is never asked for a promotion code).

Red when reverted: a row of SR-02.2-VAC that drifts from the SR-02.1-VAC one; dropping the rows (the vectors then yield nothing);
a KM grammar that accepts month 13 / reads lower case into the tool path / lets a malformed code through.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._vac_tickets import VECTORS, wiki
from services.tests.test_ams_2086_sr021_vac_required import _table, _wrong, run_gate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
VAC21, VAC22 = "SR-02.1-VAC", "SR-02.2-VAC"
A = "58032873381795656441390"
KM = "KM-1126-0029"


def _rows(use_case, rows=None):
    return [r for r in (_table("ams_required_fields")["rows"] if rows is None else rows) if r["use_case"] == use_case]


#: the labelled-SO grammar of SR-02.2 VAC (#2087): one code on a SO / «mã đơn» line, a second code on the same line makes it ambiguous
LABELLED22 = '(?<![a-z\\d])(?:so(?: */ *chung tu)?|(?:ma|so) don(?: hang)?)(?: (?:dung|moi|cua em|a))?[ \\t\\xa0:*#|=-]+(?P<line_value>58\\d{21})(?![\\da-z])(?![\\s\\\\,;/|*]+58\\d{21})'


def _expected_rows22(rows):
    """#2558 / #3069: SR-02.1 VAC reads every code (one capped row + the description row, #3069); SR-02.2 VAC keeps ONE code: the labelled
    row, the SR-02.1 code grammar as a fallback (cap and question removed), plus EXACTLY ONE added row right after it: the same grammar
    anchored at the start of the text, i.e. the FIRST code. Whole-row equality: label, source, ask, tier, order."""
    code, description = _rows(VAC21, rows)
    fallback = dict(code, use_case=VAC22, max_values="", ask_over="", tier="fallback")
    labelled = dict(fallback, pattern=LABELLED22, tier="")
    first = dict(fallback, pattern="(?s)\\A.*?" + fallback["pattern"])
    return [labelled, fallback, first, dict(description, use_case=VAC22)]


def _same_modulo_use_case(rows):
    return _rows(VAC22, rows) == _expected_rows22(rows)


def test_the_rows_of_sr022_are_the_rows_of_sr021_with_one_code_and_one_added_row():
    assert len(_rows(VAC22)) == len(_rows(VAC21)) + 2 == 4 and _same_modulo_use_case(None)


def test_a_drifting_row_is_caught_so_the_two_sets_cannot_fork_into_a_second_source():
    rows = json.loads(json.dumps(_table("ams_required_fields")["rows"]))
    next(r for r in rows if r["use_case"] == VAC22 and r["field"] == "order_code" and not r["tier"])["pattern"] += "|x"
    assert not _same_modulo_use_case(rows)
    rows = json.loads(json.dumps(_table("ams_required_fields")["rows"]))
    next(r for r in rows if r["use_case"] == VAC22 and r["pattern"].startswith("(?s)"))["pattern"] += "x"
    assert not _same_modulo_use_case(rows)
    rows = json.loads(json.dumps(_table("ams_required_fields")["rows"]))
    next(r for r in rows if r["use_case"] == VAC22 and r["field"] == "description")["ask"] = "khác"
    assert not _same_modulo_use_case(rows)


def test_every_real_shaped_vaccine_ticket_yields_its_code_and_its_description_bit_under_the_new_use_case():
    from services.tests.test_ams_2558_sr022_vac_multi_order import _wrong22

    assert _wrong22(_table("ams_required_fields")["rows"]) == set()  # the 5 two-code vectors read the FIRST code (#2558); the other 30 are unchanged


def test_a_use_case_without_rows_reads_nothing_so_the_rows_are_what_the_vectors_pin():
    got = run_gate([t_ for _n, t_, _c, _d in VECTORS], use_case="SR-02.9-NOROWS")
    assert {c for c, _p, _v in got} == {""} and all(p == [] for _c, p, _v in got)
    from services.tests.test_ams_2558_sr022_vac_multi_order import _wrong22

    assert _wrong22(_table("ams_required_fields")["rows"]) == set()


def test_the_ask_texts_read_after_the_ticket_greeting_and_name_no_promotion_word():
    for r in _rows(VAC22):
        assert r["ask"].startswith(("ghi ",)) and not any(w in r["ask"].lower() for w in ("khuyến mãi", "km", "ctkm", "voucher"))


# ------------------------------------------------------------------------------------------------ the KM codes of the ticket (W2 s00b)
def _facts(summary, description, comments=None):
    from services.tests.test_ams_2087_sr022_vac_pack import facts_of

    return facts_of(summary, description, comments)


CASES = [
    ("one_code_in_the_description", "Check thao tác chọn KM trên đơn", wiki(A, f"Đơn này user có chọn {KM} không ạ"), [KM], []),
    ("one_code_in_the_title", f"[58220] Kiểm tra đơn hàng user có chọn khuyến mãi {KM} hay không", wiki(A), [KM], []),
    ("lower_case_is_upper_cased_before_it_reaches_the_tool_path", "Check KM", wiki(A, "có áp km-1126-0029 không"), [KM], []),
    ("two_codes_in_ticket_order", "Check KM", wiki(A, "KM-0926-0064 và KM-1126-0029 và KM-0926-0064"), ["KM-0926-0064", KM], []),
    ("no_code_only_the_name", "Check KM", wiki(A, "Đơn có chọn KM Khách hàng mới không ạ"), [], []),
    ("month_13_is_malformed_shown_never_read", "Check KM", wiki(A, "KM-1326-0001"), [], ["KM-1326-0001"]),
    ("month_00_is_malformed", "Check KM", wiki(A, "KM-0026-0001"), [], ["KM-0026-0001"]),
    ("five_digit_serial_is_malformed", "Check KM", wiki(A, "KM-1126-00290"), [], ["KM-1126-00290"]),
    ("good_and_malformed_together", "Check KM", wiki(A, f"{KM} và KM-1326-0001"), [KM], ["KM-1326-0001"]),
    ("a_code_then_an_order_code_is_not_malformed", "Check KM", wiki(A, f"{KM} 58002613731795850222234"), [KM], []),
    ("a_slash_after_the_code_never_enters_the_path", "Check KM", wiki(A, f"{KM}/x"), [KM], []),
    ("a_letter_stuck_before_it_is_not_a_code", "Check KM", wiki(A, f"MKM-1126-0029 {KM}-1"), [], ["MKM-1126-0029", "KM-1126-0029-1"]),
    ("the_code_in_a_requester_comment", "Check KM", wiki(A), [KM], []),
]


@pytest.mark.parametrize(("cid", "summary", "description", "asked", "malformed"), CASES, ids=[c[0] for c in CASES])
def test_the_km_codes_the_requester_named_are_extracted_by_the_ticket_facts(cid, summary, description, asked, malformed):
    comments = [{"body": f"Mã KM: {KM}", "author": "sangpt19", "created": "2026-11-28T10:00:00Z"}] if cid == "the_code_in_a_requester_comment" else None
    got = _facts(summary, description, comments)
    assert (got["promo_asked"], got["promo_malformed"]) == (asked, malformed)


def test_a_comment_with_a_code_is_read_whoever_wrote_it_unless_the_bot_ledger_flags_it():
    """#3087: the author name no longer decides (the bot posts under the Monitor's name); only the ledger index (test_ams_3087) drops a bot comment."""
    got = _facts("Check KM", wiki(A), [{"body": f"AMS xem {KM}", "author": "ams.bot", "created": "2026-11-28T10:00:00Z"}])
    assert got["promo_asked"] == [KM]


LOOKALIKES = ["KM-1126–0029", "KM-1126-0029-01", "xKM-1126-0029", "KM-1126-0029abc", "KM1126-0029", "KM 1126 0029", "KM_1126_0029", "KM-11260029", "KM-1126-0029-"]


@pytest.mark.parametrize("text", LOOKALIKES)
def test_a_string_that_looks_like_a_promotion_code_but_is_not_in_the_form_is_shown_and_never_read(text):
    from services.tests.test_ams_2087_sr022_vac_pack import _engine_run

    issue = {"attachments": [], "comments": [], "description": wiki("58002613731795850222234", f"Đơn có {text} không"), "issuetype": "Support Request", "key": "VADS-97002",
             "labels": [], "links": [], "reporter": "sangpt19", "reporter_name": "sangpt19", "status": "Open", "summary": "Check KM", "monitor": "monitor.mau",
             "monitor_email": "monitor.mau@mock.example", "monitor_name": "Monitor Mẫu"}
    run = _engine_run(issue, "58002613731795850222234")
    rec = lambda s: (lambda t: t["records"] if isinstance(t, dict) else t)(run["outputs"][s]["rows_derived"])[0]  # noqa: E731
    assert rec("s00b_ticket_facts")["promo_asked"] == [] and [m.lower() for m in rec("s00b_ticket_facts")["promo_malformed"]] == [text.lower()]
    check = rec("s02c_check")
    assert rec("s01c_promo_plan")["promo_lookup"] == [] and (run["outputs"].get("s02a_get_vaccine_promotion") or {}).get("count", 0) == 0  # nothing reaches the tool
    assert "chuỗi giống mã khuyến mãi nhưng không đúng dạng" in check["malformed_note"] and text.upper() in check["malformed_note"]
    assert "phiếu chưa nêu mã" not in check["summary_text"]  # the ticket DID name something


def test_the_old_narrow_detection_drops_the_lookalikes_silently_so_the_widened_one_is_what_the_test_pins():
    from services.tests.test_ams_2087_sr022_vac_pack import facts_of

    pack = json.loads(W2.read_text("utf-8"))
    step = next(s for w in pack["workflows"] if w["id"] == "wf_ams_sr_02_2_vac" for s in w["definition"]["steps"] if s["id"] == "s00b_ticket_facts")
    d = next(x for x in step["params"]["derivations"] if x["as"] == "km_any")
    d["expr"] = "[upper_text(m) for m in regex_findall(col['km_text'], '(?<![a-z0-9-])km-[0-9]{3,6}-[0-9]{3,6}(?![a-z0-9-])')]"
    silent = [t for t in LOOKALIKES if facts_of("Check KM", wiki(A, t), pack=pack)["promo_malformed"] == []]
    assert len(silent) >= 7, silent


def test_the_km_grammar_mutants_are_red():
    from services.tests.test_ams_2087_sr022_vac_pack import facts_of

    def mutate(old, new):
        pack = json.loads(W2.read_text("utf-8"))
        wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_02_2_vac")
        step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_ticket_facts")
        for d in step["params"]["derivations"]:
            d["expr"] = d["expr"].replace(old, new)
        return pack

    assert facts_of("Check KM", wiki(A, "KM-1326-0001"), pack=mutate("(?:0[1-9]|1[0-2])[0-9]{2}-[0-9]{4}(?![a-z0-9–—-])')]", "[0-9]{4}-[0-9]{4}(?![a-z0-9–—-])')]"))["promo_asked"] == ["KM-1326-0001"]
    assert facts_of("Check KM", wiki(A, "km-1126-0029"), pack=mutate("[upper_text(m) for m in regex_findall(col['km_text'], '(?<![a-z0-9–—-])km-(?:0", "[m for m in regex_findall(col['km_text'], '(?<![a-z0-9–—-])km-(?:0"))["promo_asked"] == ["km-1126-0029"]
