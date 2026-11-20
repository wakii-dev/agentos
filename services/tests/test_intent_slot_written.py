"""#2099 — a chat value is read only from what the person wrote.

Red when reverted (``services/runtime/intent/slot_values.py``):
  * «kiểm tra khuyến mãi đơn 3128… ticket TEST-3, CTKM có áp đúng điều kiện không» (the
    SR-23.2 pack inputs) fills ``order_code`` and leaves ``expected_promotion_code``
    empty — before, «mãi» (folded ``mai``) was read as tomorrow, a second reading of the
    loose order-code pattern, so the order slot was ambiguous and the form came back empty;
  * a time word matches only as written (its own accents, or none): «khuyến mãi»,
    «thương mại», «mãi mãi» are no date; «mai», «Mai đối soát», «ngay mai» still are;
  * a code is a whole word: «có» after «CTKM» is no promotion code ``c`` (before, the ASCII
    cut of an accented word gave ``c`` and the cue rule filled it, silently wrong), and a
    ``-`` never cuts one short («CTKM KM-Tết» is no code ``KM``);
  * a decomposed (NFD) turn reads like the composed one.
"""
from __future__ import annotations

import json
import unicodedata
from datetime import date
from pathlib import Path

import pytest

from services.runtime.intent.plan import TargetSchema, compile_plan
from services.runtime.intent.slot_values import extract
from services.runtime.intent.slots import SlotSpec, fill_deterministic, spec_from_input

TODAY = date(2026, 11, 15)
CODE = "312811048811794648221253"
PACK = (Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs"
        / "ams-w2-order-payment-investigation.json")
WF = "wf_ams_sr_23_2"


def _specs() -> list[SlotSpec]:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    inputs = next(w for w in pack["workflows"] if w["id"].startswith(WF))["definition"]["inputs"]
    return [s for s in map(spec_from_input, inputs) if s is not None]


def _fill(text: str):
    return fill_deterministic(_specs(), text, today=TODAY)


ISSUE_TURN = (f"kiểm tra khuyến mãi đơn {CODE} ticket TEST-3, "
              "CTKM có áp đúng điều kiện không")


@pytest.mark.parametrize("text", [
    ISSUE_TURN,
    f"kiểm tra khuyến mãi mã đơn {CODE} ticket TEST-3, CTKM có áp đúng điều kiện không",
    f"kiểm tra khuyến mãi {CODE} ticket TEST-3, CTKM có áp đúng điều kiện không",
])
def test_the_sr_23_2_turn_fills_the_order_and_no_promotion_code(text):
    res = _fill(text)
    assert res.params == {"issue_key": "TEST-3", "order_code": CODE}
    assert res.ask == ()


def test_a_stated_promotion_code_fills_its_own_slot():
    res = _fill(f"kiểm tra khuyến mãi đơn {CODE} ticket TEST-3, CTKM KM-123 có áp đúng "
                "điều kiện không")
    assert res.params == {"issue_key": "TEST-3", "order_code": CODE,
                          "expected_promotion_code": "KM-123"}
    assert res.ask == ()


def test_the_issue_turn_leaves_no_order_code_missing_on_the_form():
    specs = _specs()
    res = _fill(ISSUE_TURN)
    schema = TargetSchema(tuple(s.name for s in specs if s.required),
                          tuple(s.name for s in specs if not s.required), "workflow",
                          "SR-23.2", tuple(specs))
    plan = compile_plan(label=f"workflow:{WF}.fptshop", turn_id="t1", label_source="pinned",
                        confidence=1.0, schema=schema, inputs=res.params, ask=res.ask)
    assert plan.params["order_code"] == CODE
    assert not {"order_code", "expected_promotion_code"} & set(plan.missing)


@pytest.mark.parametrize("text", [
    "kiểm tra khuyến mãi giúp em", "phí thương mại", "nhớ mãi mãi", "mái nhà", "mài dao",
    "ngày mài",
])
def test_a_word_that_only_folds_to_a_time_word_is_no_date(text):
    assert extract(text, today=TODAY).dates == ()
    assert fill_deterministic([SlotSpec("ngay", type="date")], text, today=TODAY).params == {}


@pytest.mark.parametrize("text", [
    "mai gửi giúp em", "Mai đối soát giúp em", "ngày mai làm", "ngay mai lam", "NGÀY MAI",
])
def test_a_time_word_as_written_or_unaccented_is_still_a_date(text):
    assert [f.value for f in extract(text, today=TODAY).dates] == ["2026-11-16"]


def test_a_code_is_a_whole_word_never_the_ascii_part_of_an_accented_one():
    tokens = [f.value for f in extract("CTKM có áp đúng điều kiện, kiểm tra (FADS-12) TEST-3.",
                                       today=TODAY).tokens]
    assert tokens == ["CTKM", "tra", "FADS-12", "TEST-3"]


@pytest.mark.parametrize("text", ["mã KM-Tết", "TEST-3đ", "ĐH-3128110488", "KM-hè"])
def test_a_hyphen_never_cuts_an_accented_word_into_a_code(text):
    assert extract(text, today=TODAY).tokens == ()


def test_a_decomposed_turn_reads_like_a_composed_one():
    for text in ("ngày mai làm", "hôm nay", ISSUE_TURN):
        nfd = unicodedata.normalize("NFD", text)
        a, b = extract(nfd, today=TODAY), extract(text, today=TODAY)
        assert ([f.value for f in a.dates], [f.value for f in a.tokens]) == \
            ([f.value for f in b.dates], [f.value for f in b.tokens])
    assert _fill(unicodedata.normalize("NFD", ISSUE_TURN)).params == {
        "issue_key": "TEST-3", "order_code": CODE}
