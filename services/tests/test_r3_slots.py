"""T-11 / R-9 — deterministic slot filling: code first, never a guess.

Red when reverted:
  * the slot golden (written blind, ``fixtures/intent_golden/slots.jsonl``) keeps
    accuracy on FILLED values ≥ 0.95 and 0 values filled where the turn does not state
    one (R-9);
  * two readings of one slot (two dates, two codes, a precise + a vague time, one value
    two slots could take) ⇒ ambiguous, nothing filled;
  * a ``từ A đến B`` range fills a from/to pair, a single date fills neither;
  * codes are matched as written (``re.fullmatch`` on the slot's pattern, case kept);
  * a caller value wins and is never re-read from the turn; a redaction sentinel is
    never a value; a table/array/boolean input is always asked.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from services.runtime.intent import slots
from services.runtime.intent.slots import SlotSpec, fill_deterministic, spec_from_input

TODAY = date(2026, 10, 25)
GOLDEN = Path(__file__).parent / "fixtures" / "intent_golden" / "slots.jsonl"


def _fill(specs, text, **kw):
    return fill_deterministic(specs, text, today=TODAY, **kw)


def _golden_numbers():
    filled = correct = silent = expected = 0
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        specs = [spec_from_input(s) for s in row["slots"]]
        got = fill_deterministic(specs, row["text"],
                                 today=date.fromisoformat(row["today"])).params
        for name, want in row["expect"].items():
            expected += want is not None
            if name in got:
                filled += 1
                correct += got[name] == want
                silent += want is None
    return filled, correct, silent, expected


def test_the_slot_golden_meets_the_r9_gate():
    filled, correct, silent, expected = _golden_numbers()
    assert filled >= 0.8 * expected, (filled, expected)   # it does fill, not only ask
    assert correct / filled >= 0.95, (correct, filled)
    assert silent == 0


@pytest.mark.parametrize("text,want", [
    ("đối soát hôm nay", "2026-10-25"), ("chạy cho hôm qua nhé", "2026-10-24"),
    ("hom kia giup em", "2026-10-23"), ("ngày mai làm", "2026-10-26"),
    ("Mai đối soát giúp em", "2026-10-26"), ("ngày 25/10/2026", "2026-10-25"),
    ("số liệu 03-09-2026", "2026-09-03"), ("ngày 2026-09-03", "2026-09-03"),
    ("ngày 3 tháng 9 năm 2026", "2026-09-03"), ("báo cáo 20/10", "2026-10-20"),
])
def test_a_single_date_is_computed_by_code(text, want):
    assert _fill([SlotSpec("ngay", type="date")], text).params == {"ngay": want}


@pytest.mark.parametrize("text", [
    "chị Mai gửi báo cáo", "chi mai gui bao cao", "hôm qua và hôm nay", "tuần trước", "thứ hai",
    "từ 20/10 đến 25/10", "hôm qua với tuần trước",
])
def test_a_date_slot_is_never_guessed(text):
    assert _fill([SlotSpec("ngay", type="date")], text).params == {}


PERIOD = SlotSpec("ky", pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")


@pytest.mark.parametrize("text,want", [
    ("xuất tháng này", "2026-10"), ("tháng trước", "2026-09"),
    ("tháng 9/2026", "2026-09"), ("tháng 9 năm 2026", "2026-09"),
    ("T9/2026", "2026-09"), ("kỳ 2026-09", "2026-09"),
])
def test_a_period_is_read_through_the_slot_pattern(text, want):
    assert _fill([PERIOD], text).params == {"ky": want}


@pytest.mark.parametrize("text", ["tháng 9", "tháng 8 và tháng 9/2026", "25/10/2026"])
def test_a_period_without_a_year_or_with_two_readings_is_asked(text):
    assert _fill([PERIOD], text).params == {}


def test_a_range_fills_the_from_to_pair_and_one_date_fills_neither():
    pair = [SlotSpec("tu_ngay", type="date"), SlotSpec("den_ngay", type="date")]
    got = _fill(pair, "từ 01/10/2026 đến 15/10/2026").params
    assert got == {"tu_ngay": "2026-10-01", "den_ngay": "2026-10-15"}
    assert _fill(pair, "ngày 01/10/2026").params == {}
    assert _fill(pair, "từ 15/10/2026 đến 01/10/2026").params == {}


CODE = SlotSpec("ma_don", pattern=r"^DH\d{6}$")


def test_a_code_is_matched_as_written():
    assert _fill([CODE], "kiểm đơn DH123456 giúp em").params == {"ma_don": "DH123456"}
    assert _fill([CODE], "kiểm đơn dh123456").params == {}          # case is not rewritten
    assert _fill([CODE], "đơn DH12").params == {}
    res = _fill([CODE], "đơn DH123456 và DH654321")
    assert res.params == {} and res.ambiguous == ("ma_don",)


def test_one_value_two_slots_could_take_is_ambiguous():
    specs = [SlotSpec("a", pattern=r"^NV\d{5}$"), SlotSpec("b", pattern=r"^NV\d+$")]
    res = _fill(specs, "nhân viên NV01234")
    assert res.params == {} and set(res.ambiguous) == {"a", "b"}


def test_a_value_that_fits_only_one_slot_leaves_the_others():
    """#1825: the ticket key fits the order slot too, but it is the ONLY reading of the
    ticket slot, so the order slot keeps the order code (one value fills one slot)."""
    ticket = SlotSpec("issue_key", pattern=r"^[A-Z][A-Z0-9_]+-[A-Z0-9]+$")
    order = SlotSpec("order_code", pattern=r"^(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9][A-Za-z0-9_-]{5,63}$")
    res = _fill([ticket, order], "kiểm tra đơn 314381061191793593393161, ticket FADS-9202")
    assert res.params == {"issue_key": "FADS-9202", "order_code": "314381061191793593393161"}
    res = _fill([ticket, order], "đơn 314381061191793593393161 và 1856022568, ticket FADS-9202")
    assert res.params == {"issue_key": "FADS-9202"} and res.ambiguous == ("order_code",)


def test_the_inc_08_1_turn_fills_the_ticket_and_the_order_from_the_pack_inputs():
    """#1825 (the INC-08.1 repro): the shipped pack inputs give chat what it needs to
    read the ticket key and the order code; project / issue type are still asked."""
    pack = json.loads((Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs"
                       / "ams-w2-order-payment-investigation.json").read_text(encoding="utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_08_1")
    specs = [s for s in map(spec_from_input, wf["definition"]["inputs"]) if s is not None]
    text = ("Hoàn tất đơn báo đã được ghi nhận thanh toán bằng phương thức đã chọn, kiểm "
            "tra giúp em đơn 314381061191793593393161, ticket FADS-TEST")
    res = _fill(specs, text)
    # v1.7.0 (R-15, AD-51): the codes of the turn fill the list input order_codes; the single
    # order_code (W1-01's hand-off) stays empty instead of being ambiguous
    assert res.params == {"issue_key": "FADS-TEST", "order_codes": ["314381061191793593393161"]}
    assert res.ambiguous == ()


def test_the_access_request_ticket_is_never_read_from_a_bare_key():
    """Spec access-request-chat-self-service OQ-7: in SR-10.1 a ticket key the person types
    is the TARGET of the access, never the request ticket — its issue_key keeps no pattern
    (the authoring overlay clears the one the ticket envelope gives every AMS workflow)."""
    packs = Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs"
    for path in (packs / "ams-w6-access-config-admin.json",
                 packs / "authoring" / "ams-w6-access-config-admin.json"):
        pack = json.loads(path.read_text(encoding="utf-8"))
        wfs = pack["workflows"]
        wf = wfs["wf_ams_sr_10_1"] if isinstance(wfs, dict) else next(
            w for w in wfs if w["id"] == "wf_ams_sr_10_1")
        inputs = wf.get("inputs") or wf["definition"]["inputs"]
        spec = spec_from_input(next(i for i in inputs if i["name"] == "issue_key"))
        assert spec.kind == slots.KIND_TEXT, path.name
        assert _fill([spec], "cho anh quyền vào TADS-65703").params == {}


def test_enum_number_and_quoted_text():
    bank = SlotSpec("bank", type="enum", choices=("MBBank", "VNPay"))
    assert _fill([bank], "đối soát mbbank").params == {"bank": "MBBank"}
    assert _fill([bank], "đối soát MBBank và VNPay").params == {}
    days = SlotSpec("so_ngay", type="integer")
    assert _fill([days], "nghỉ 3 ngày từ 20/10/2026").params == {"so_ngay": 3}
    name = SlotSpec("nguoi_duyet")
    assert _fill([name], 'duyệt bởi "Trưởng phòng A"').params == {"nguoi_duyet": "Trưởng phòng A"}
    assert _fill([name], "duyệt bởi trưởng phòng").params == {}


def test_the_caller_wins_a_sentinel_is_not_a_value_and_tables_are_asked():
    date_slot = SlotSpec("ngay", type="date")
    res = _fill([date_slot], "hôm nay", given={"ngay": "2026-01-01"})
    assert res.params == {"ngay": "2026-01-01"} and res.sources == {"ngay": "caller"}
    assert _fill([SlotSpec("x")], 'gửi "«NAME_1»"').params == {}
    table = spec_from_input({"name": "rows", "type": "table", "required": True})
    assert _fill([table], 'bảng "a"').params == {}


def test_specs_are_read_from_the_pack_input_shape():
    spec = spec_from_input({"name": "period", "type": "string", "required": True,
                            "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$", "label": "Kỳ"})
    assert (spec.kind, spec.required, spec.description) == (slots.KIND_PATTERN, True, "Kỳ")
    assert spec_from_input({"name": "b", "type": "enum", "values": ["x", "y"]}).choices == ("x", "y")
    assert spec_from_input({"name": "c", "required": False}).required is False
    prop = slots.spec_from_property("d", {"type": ["string", "null"], "format": "date"},
                                    required=True)
    assert prop.kind == slots.KIND_DATE


def test_fill_without_the_model_switch_never_calls_a_model(monkeypatch):
    import services.runtime.intent.slot_model as slot_model

    monkeypatch.setattr(slot_model, "model_fill", lambda *a, **k: pytest.fail("model called"))
    res = slots.fill([SlotSpec("x")], "chạy giúp em", tenant_id="fptshop", today=TODAY)
    assert res.params == {}
