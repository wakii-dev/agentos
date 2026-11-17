"""#2143 — one ticket, one hand-back card: INC-15.1 / INC-15.2 hand W1-02 with an item_key.

E2E TADS-67095 (2026-11-17): two INC-15.1 runs of the same ticket (one started by hand,
one by W1-01) each handed W1-02 and produced two cards. ``activities/handoff.live_handoff``
dedupes on ``(tenant, target, item_key)`` and "no item_key ⇒ no dedupe"; ``s04e_handoff`` of
INC-15.1 / INC-15.2 set none. The key must NOT equal W1-01's ``${ticket.key}`` (its own
fields/transition hand-offs to the same W1-02 would swallow the conclusion hand-back).
Data only (offline). Red when the ``item_key`` is removed from either step.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
W1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))


def _hand(wf_id: str) -> dict:
    wf = next(w for w in W2["workflows"] if w["id"] == wf_id)
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s04e_handoff")["params"]


@pytest.mark.parametrize("wf_id", ["wf_ams_inc_15_1", "wf_ams_inc_15_2"])
def test_conclusion_hand_back_dedupes_per_ticket(wf_id: str):
    params = _hand(wf_id)
    assert params["target_workflow"] == "wf_ams_w1_02"
    assert params["item_key"] == "${issue_key}:conclusion"


def test_item_key_is_distinct_from_w1_01_handoffs_to_the_same_target():
    w1_keys = {s["params"]["item_key"] for wf in W1["workflows"]
               for s in wf["definition"]["steps"]
               if s.get("type") != "x" and isinstance(s.get("params"), dict)
               and s["params"].get("target_workflow") == "wf_ams_w1_02"
               and "item_key" in s["params"]}
    assert w1_keys and _hand("wf_ams_inc_15_1")["item_key"] not in w1_keys
