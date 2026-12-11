"""#2654 — SR-05.1 1.8.1: «Bỏ qua shop» is the first field of the approval card (owner 75981, TADS-68066).

The card is the declared entries in order + the fields ``repeat`` opens for shop 2..N
(``approval_repeat.expand_definition``); ``skip_shops`` was declared last, so it sat between shop 1's fields
and the other shops'. Offline: the shipped pack and the real expansion / ``show_when``.
"""
from __future__ import annotations

from services.runtime.approval_repeat import expand_definition
from services.runtime.approval_show_when import entry_shown
from services.tests.test_ams_2504_sr051_ksnh import _row, _ticket
from services.tests.test_dsms_aegis_w6_guards import _lookup, _workflow


def _card(board: dict) -> list[dict]:
    definition = expand_definition(_workflow("wf_ams_sr_05_1")["definition"], "s02_approval", board)
    card = next(s for s in definition["steps"] if s["id"] == "s02_approval")
    return [e for e in card["editable_inputs"] if isinstance(e, dict) and entry_shown(e, board)]


def test_skip_shops_is_first_and_the_shops_follow_in_order():
    got = _lookup(shop_code=None, description=_ticket(_row("89995"), _row("89996"), _row("58996")))
    names = [e["name"] for e in _card({"s01c_lookup": {"rows_derived": [got]}})]
    assert names[0] == "skip_shops"
    # then shop 1's fields, then every field of shop 2, then shop 3 (nothing of shop 1 after shop 2 starts)
    first_2 = next(i for i, n in enumerate(names) if n.endswith("_2"))
    first_3 = next(i for i, n in enumerate(names) if n.endswith("_3"))
    assert all(not n.endswith(("_2", "_3")) for n in names[1:first_2])
    assert all(n.endswith("_2") for n in names[first_2:first_3]) and all(n.endswith("_3") for n in names[first_3:])


def test_a_one_shop_card_has_no_skip_field():
    """``show_when`` keeps the field off a card whose KSNH table has fewer than 2 rows."""
    got = _lookup(shop_code="89995", description=_ticket(_row("89995")))
    names = [e["name"] for e in _card({"s01c_lookup": {"rows_derived": [got]}})]
    assert "skip_shops" not in names and names[0] == "shop_type"
    assert not any(n.endswith("_2") for n in names)


def test_sr_05_1_is_bumped():
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.11.2"
