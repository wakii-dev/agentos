"""#2076 — a code named by the words before it fills its slot; a stated ambiguous one is asked.

Red when reverted:
  * «… cho đơn 3128… ticket TEST-3» (the AMS log-trace pack inputs: order and payment
    codes share ONE loose pattern) fills ``order_code`` — before, the code was a reading
    of both slots, so both were ambiguous and the run went without it (silent);
  * «… giao dịch TXN-123 …» fills ``payment_trans_code`` the same way;
  * a bare code with no cue stays ambiguous AND is asked: ``SlotFill.ask`` names the two
    optional slots, ``compile_plan`` counts them missing and the chat form shows them —
    plain words a loose pattern accepts (``log center``) are never asked;
  * a value named for two slots (labels with the same head), or a second code-like
    reading (``đơn A và B``), stays ambiguous; a code the caller gave one input is not a
    reading of another.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from services.runtime.intent import slot_cues
from services.runtime.intent.plan import TargetSchema, compile_plan
from services.runtime.intent.slots import SlotSpec, fill_deterministic, spec_from_input

TODAY = date(2026, 11, 14)
CODE = "312811048811794648221253"
PACK = (Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs"
        / "ams-log-trace.json")


def _definition() -> dict:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    return next(w for w in pack["workflows"]
                if w["id"].startswith("wf_ams_log_trace"))["definition"]


def _specs() -> list[SlotSpec]:
    return [s for s in map(spec_from_input, _definition()["inputs"]) if s is not None]


def _fill(text: str, **kw):
    return fill_deterministic(_specs(), text, today=TODAY, **kw)


def test_the_issue_turn_fills_the_order_code_from_the_word_before_it():
    res = _fill(f"truy vết thao tác log center cho đơn {CODE} ticket TEST-3")
    assert res.params == {"ticket_key": "TEST-3", "order_code": CODE}
    assert "payment_trans_code" not in res.params
    assert res.ask == ()  # the payment slot only reads plain words: nothing to ask


def test_a_transaction_cue_fills_the_payment_code():
    res = _fill("Truy vết log center cho giao dịch TXN-123 ticket TEST-3")
    assert res.params == {"ticket_key": "TEST-3", "payment_trans_code": "TXN-123"}
    res = _fill(f"đơn hàng số {CODE} và mã giao dịch: PAY-77 ticket FADS-1")
    assert (res.params["order_code"], res.params["payment_trans_code"]) == (CODE, "PAY-77")


def test_a_bare_code_stays_ambiguous_and_both_slots_are_asked():
    from services.runtime.ai.chat_card_form import missing_form

    res = _fill(f"truy vết log center cho {CODE} ticket TEST-3")
    assert res.params == {"ticket_key": "TEST-3"}
    assert {"order_code", "payment_trans_code"} <= set(res.ambiguous)
    assert res.ask == ("order_code", "payment_trans_code")  # never log_chain (plain words)
    specs = _specs()
    schema = TargetSchema(tuple(s.name for s in specs if s.required),
                          tuple(s.name for s in specs if not s.required), "workflow",
                          "Truy vết", tuple(specs))
    plan = compile_plan(label="workflow:wf_ams_log_trace.fptshop", turn_id="t1",
                        label_source="pinned", confidence=1.0, schema=schema,
                        inputs=res.params, ask=res.ask)
    assert plan.missing == ("as_of", "order_code", "payment_trans_code")
    card = missing_form(_definition(), plan, title="Truy vết", text="", today=TODAY)
    asked = {f["name"]: f["required"] for f in card["fields"]}
    assert asked == {"as_of": True, "order_code": False, "payment_trans_code": False}


def test_a_given_code_is_no_reading_of_another_slot():
    res = _fill(f"{CODE} ticket TEST-3", given={"order_code": CODE})
    assert "payment_trans_code" not in res.params and res.ask == ()


def test_two_codes_or_two_slots_named_alike_stay_ambiguous():
    res = _fill(f"cho đơn {CODE} và 1856022568 ticket TEST-3")
    assert "order_code" not in res.params and "order_code" in res.ask
    loose = r"^[A-Za-z0-9_-]{4,40}$"
    twins = [SlotSpec("a", required=False, pattern=loose, description="Mã đơn hàng"),
             SlotSpec("b", required=False, pattern=loose, description="Mã đơn vị")]
    res = fill_deterministic(twins, f"đơn {CODE}", today=TODAY)
    assert res.params == {} and res.ask == ("a", "b")


def test_the_cue_is_the_head_of_the_label():
    assert slot_cues.cue_of("Mã đơn hàng") == ("don", "hang")
    assert slot_cues.cue_of("Chuỗi log (để trống = chuỗi của đơn vị)") == ("chuoi", "log")
    assert slot_cues.cue_of("", "payment_trans_code") == ("payment", "trans", "code")
    assert slot_cues.cue_of("Mã") == ()
