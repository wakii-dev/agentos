"""R-3 (spec access-request-chat-self-service, T-1) — a hand-off-only input never reaches chat.

Red when reverted:
  * ``widen_contracts`` flags every input it adds ``handoff_only: true`` (generic: any
    dispatcher, any pack) and leaves the target's own inputs unflagged;
  * the shipped finished packs carry the flag on exactly the widened inputs — SR-10.1
    has 34 of them;
  * ``intent.slots.spec_from_input`` makes no slot for a flagged input, so S4 never asks
    for one nor reads one from a turn; ``handoff_only: false`` is an ordinary input;
  * the loader refuses a flag that is not a bool (``pack_checks.check_input_flags``),
    because chat drops only an input flagged ``true``.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_finish as fin  # noqa: E402

from services.runtime.intent.slots import (  # noqa: E402
    HANDOFF_ONLY_KEY, fill_deterministic, spec_from_input,
)
from services.tests._dwf_finish_support import finished_text  # noqa: E402

PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
WIDENED_NOTE = "quy trình này không dùng"


def _workflow(wid, *inputs, steps=()):
    return {"id": wid, "definition": {"inputs": list(inputs), "steps": list(steps)}}


def _required(name):
    return {"name": name, "type": "string", "label": name, "required": True}


def test_widen_contracts_flags_every_added_input_and_only_those():
    dispatcher = {"id": "s1", "params": {"target_workflow": "${route.rows_mapped.0.wf}",
                                         "allowed_targets": ["wf_a", "wf_b"]}}
    packs = {"p": {"workflows": [_workflow("wf_d", steps=[dispatcher]),
                                 _workflow("wf_a", _required("k"), _required("x")),
                                 _workflow("wf_b", _required("k"), _required("y"))]}}
    fin.widen_contracts(packs)
    a, b = packs["p"]["workflows"][1:]
    assert [(i["name"], i.get(HANDOFF_ONLY_KEY)) for i in a["definition"]["inputs"]] == [
        ("k", None), ("x", None), ("y", True)]
    assert [(i["name"], i.get(HANDOFF_ONLY_KEY)) for i in b["definition"]["inputs"]] == [
        ("k", None), ("y", None), ("x", True)]
    added = b["definition"]["inputs"][-1]
    assert added["required"] is False and added["advanced"] is True  # Portal: unchanged


def _shipped_inputs():
    for path in sorted(PACKS.glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        for wf in pack.get("workflows") or []:
            for item in (wf.get("definition") or {}).get("inputs") or []:
                if isinstance(item, dict):
                    yield path.stem, wf["id"], item


def test_the_shipped_packs_flag_exactly_the_widened_inputs():
    flagged = widened = 0
    for stem, wf_id, item in _shipped_inputs():
        is_widened = item.get(HANDOFF_ONLY_KEY) is True or WIDENED_NOTE in str(item.get("note") or "")
        assert (item.get(HANDOFF_ONLY_KEY) is True) == is_widened, (stem, wf_id, item["name"])
        if is_widened:
            assert item["required"] is False, (stem, wf_id, item["name"])
        flagged += item.get(HANDOFF_ONLY_KEY) is True
        widened += is_widened
    assert flagged == widened > 0


def test_sr_10_1_has_35_handoff_only_inputs_and_no_slot_for_any():
    # 34 historical widened inputs + shop_value (W1-01 hand-off contract, #2167 A-9).
    pack = json.loads(finished_text("ams-w6-access-config-admin"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_10_1")
    inputs = wf["definition"]["inputs"]
    handoff = {i["name"] for i in inputs if i.get(HANDOFF_ONLY_KEY) is True}
    assert len(handoff) == 35
    slots = {s.name for s in (spec_from_input(i) for i in inputs) if s is not None}
    assert slots and not slots & handoff
    assert slots == {i["name"] for i in inputs} - handoff  # the workflow's own all stay


def test_a_handoff_only_input_is_never_a_slot_so_never_read_from_a_turn():
    flagged = {"name": "order_code", "type": "string", "required": False,
               HANDOFF_ONLY_KEY: True}
    assert spec_from_input(flagged) is None
    plain = spec_from_input({**flagged, HANDOFF_ONLY_KEY: False})
    assert plain is not None and plain.name == "order_code"
    specs = [s for s in (spec_from_input(i) for i in (flagged, _required("note"))) if s]
    got = fill_deterministic(specs, 'mã đơn "DH001" ghi chú "gấp"', today=date(2026, 10, 28))
    assert "order_code" not in got.params


@pytest.mark.parametrize("bad", ["true", 1, None, "yes"])
def test_the_loader_refuses_a_flag_that_is_not_a_bool(bad, monkeypatch):
    from services.runtime.workforce_seed import loader

    definition = {"inputs": [{"name": "x", "type": "string", HANDOFF_ONLY_KEY: bad}],
                  "steps": []}
    monkeypatch.setattr(loader, "published_definition", lambda *a, **k: definition)
    with pytest.raises(loader.PackValidationError, match=HANDOFF_ONLY_KEY):
        loader._validate_workflow({"pack_id": "p"}, {"id": "w", "definition": definition},
                                  [], {})


@pytest.mark.parametrize("ok", [True, False])
def test_a_bool_flag_passes_the_input_check(ok):
    from services.runtime.workforce_seed.pack_checks import check_input_flags

    check_input_flags({"inputs": [{"name": "x", HANDOFF_ONLY_KEY: ok}, "y"]})
