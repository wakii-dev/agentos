"""Spec approval-card-prefill: a card field shows the run's ONE suggestion as its value (R-1, R-2,
R-6), approving with it untouched is flagged ``prefilled`` in the audit event, every change carries
the card label (R-8, OQ-4), and ``pack_lint`` refuses a wrong declaration (R-7).
No database: the store, the definition and the blackboard are faked like ``test_approval_repeat``."""
from __future__ import annotations

import asyncio

import pytest

from services.api import _approval_options as api
from services.runtime import approval_amendments as amend
from services.runtime.approval_prefill import prefill_problems, prefill_value, verified_prefilled
from services.tests.test_approval_repeat import APPR, _patch, _Store

BOARD = {"s": {"one": ["57002"], "two": ["a", "b"], "none": [], "shops": [{"code": "A1"}, {"code": "A2"}],
               "per": [["d1"], ["d2"]]}}


def _definition(*entries) -> dict:
    names = [e["name"] for e in entries]
    return {"inputs": [{"name": n, "type": "string", "required": False, "label": n.upper()} for n in names]
            + [{"name": "shop_edits", "type": "object", "required": False}],
            "steps": [{"id": "reader", "type": "activity", "params": {"x": "${one?}"}},
                      {"id": "approve", "type": "approval", "depends_on": ["reader"],
                       "editable_inputs": list(entries)}]}


def _fields(monkeypatch, *entries, current=None):
    _patch(monkeypatch, _definition(*entries), BOARD, current)
    return {f["name"]: f for f in api.editable_fields(_Store(), APPR)}


ONE = {"name": "one", "suggested": "${s.one}", "prefill": True}


def test_one_suggestion_is_shown_as_the_value(monkeypatch):
    f = _fields(monkeypatch, ONE)["one"]
    assert (f["value"], f.get("prefilled"), f["suggested"]) == ("57002", True, ["57002"])


@pytest.mark.parametrize("entry,current", [
    ({"name": "one", "suggested": "${s.one}"}, None),                      # R-6: not declared
    ({"name": "one", "suggested": "${s.two}", "prefill": True}, None),     # two suggestions
    ({"name": "one", "suggested": "${s.none}", "prefill": True}, None),    # no suggestion
    ({"name": "one", "suggested": "${s.one}", "prefill": True, "multiple": True}, None),
    (ONE, {"one": "L1234"}),                                               # a value the run has
])
def test_nothing_else_is_prefilled(monkeypatch, entry, current):
    f = _fields(monkeypatch, entry, current=current)["one"]
    assert "prefilled" not in f and f["value"] in (None, "", "L1234")


def test_a_repeated_field_is_prefilled_with_its_own_shop_suggestion(monkeypatch):
    entry = {"name": "d", "suggested": "${s.per.{i}}", "prefill": True,
             "repeat": {"over": "${s.shops}", "key": "code", "start": 1, "max": 5, "into": "shop_edits"}}
    by = _fields(monkeypatch, entry)
    assert (by["d"]["value"], by["d_2"]["value"]) == ("d1", "d2")
    assert by["d_2"]["prefilled"] is True and "A2" in by["d_2"]["label"]


def test_prefill_value_rules():
    assert prefill_value({"prefill": True}, "", ["x"]) == "x"
    assert prefill_value({"prefill": True}, "  ", ["x"]) == "x"
    assert prefill_value({"prefill": True}, "y", ["x"]) is None
    assert prefill_value({"prefill": "true"}, None, ["x"]) is None
    assert prefill_value({"prefill": True}, None, None) is None


def _take(monkeypatch, amendments, prefilled, *entries):
    _patch(monkeypatch, _definition(*entries), BOARD)
    recorded: list = []
    monkeypatch.setattr(amend, "record", lambda store, **kw: recorded.append(kw))

    async def no_choices(*a, **kw):
        return {"items": [{"value": "x"}], "reason": None}

    monkeypatch.setattr(api, "choices", no_choices)
    asyncio.run(api.take_amendments(_Store(), APPR, amendments, actor="u", token=None,
                                    prefilled=prefilled))
    return recorded[0]["changes"], recorded[0]["flags"]


def test_an_untouched_prefilled_field_is_flagged_and_every_change_has_its_label(monkeypatch):
    other = {"name": "other", "suggested": "${s.two}"}
    changes, flags = _take(monkeypatch, {"one": "57002", "other": "a"}, ["one"], ONE, other)
    assert set(changes) == {"one", "other"}
    assert flags["one"] == {"label": "ONE", "prefilled": True}
    assert flags["other"]["label"] == "OTHER" and "prefilled" not in flags["other"]


@pytest.mark.parametrize("sent,claimed", [("57000", ["one"]), ("57002", []), ("57002", ["nope"])])
def test_a_claim_the_server_cannot_confirm_is_an_ordinary_edit(monkeypatch, sent, claimed):
    _changes, flags = _take(monkeypatch, {"one": sent}, claimed, ONE)
    assert "prefilled" not in flags["one"] and flags["one"]["label"] == "ONE"


def test_verified_prefilled_compares_with_the_card():
    card = [{"name": "a", "value": "1", "prefilled": True}, {"name": "b", "value": "2"}]
    assert verified_prefilled(card, ["a", "b", "c"], {"a": " 1 ", "b": "2", "c": "3"}) == {"a"}


def test_lint_refuses_a_wrong_prefill():
    bad = _definition({"name": "m", "suggested": "${s.one}", "prefill": True, "multiple": True},
                      {"name": "n", "prefill": True},
                      {"name": "f", "suggested_from": {"server": "x"}, "prefill": True},
                      {"name": "s", "suggested": "${s.one}", "prefill": "yes"}, ONE)
    problems = prefill_problems(bad)
    assert len(problems) == 4 and all(p.startswith("approve.") for p in problems)
    assert prefill_problems(_definition(ONE)) == []
