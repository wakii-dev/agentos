"""#2376 — every per-step handoff switch the compile emits reaches ``start_handoff``.

Reproduced on CI 2026-11-20: chat run run_38fa4d94a5794c25 (W1-01 1.54.1, FADS-52384) handed
s07e_fields_handoff (``single_card: true`` + ``business_keys``) and was folded into the
scanner's morning W1-02 card (reuse_reason ``same_version``) instead of replacing it with
the Monitor the asker had just chosen: ``handoff_payload`` dropped both switches, so the
run-time never ran the single-card rule.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.activities.handoff_compile import compile_handoff_step
from services.runtime.triggers.handoff_options import OPTION_KEYS
from services.runtime.triggers.workflows import handoff_payload
from services.tests._pack_step_params import resolved_spec

_PACK = (Path(__file__).resolve().parents[1]
         / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")

_VALUES = {"single_card": True, "business_keys": ["monitor", "pl"],
           "allow_reentry": True, "rerun_on_target_upgrade": True,
           "rerun_limit_per_day": 10,   # #2375
           "on_no_handback": {"targets": ["wf_y"], "target_workflow": "wf_y",   # #2517
                              "handoff_inputs": {}, "reason_input": "why"}}


def _resolved(**extra) -> dict:
    return {"target_workflow": "wf_x", "inputs": {}, "item_key": "K-1", **extra}


@pytest.mark.parametrize("key", OPTION_KEYS)
def test_every_option_the_compile_knows_reaches_the_payload(key):
    assert key in _VALUES, f"add a sample value for the new handoff option {key!r}"
    payload = handoff_payload({"id": "s1", "inputs": {}}, _resolved(**{key: _VALUES[key]}),
                              run_id="run_x")
    assert payload[key] == _VALUES[key]


def test_an_option_the_step_does_not_set_stays_out_of_the_payload():
    payload = handoff_payload({"id": "s1", "inputs": {}}, _resolved(), run_id="run_x")
    assert not set(OPTION_KEYS) & set(payload)


def test_w1_01_fields_hand_carries_single_card_and_business_keys_to_start_handoff():
    wf = next(w for w in json.loads(_PACK.read_text("utf-8"))["workflows"]
              if w["id"] == "wf_ams_w1_01")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s07e_fields_handoff")
    compiled = compile_handoff_step({"id": step["id"], "type": "ai_generated",
                                     "config": {"skill_spec": resolved_spec(step)}})
    resolved = {**_resolved(target_workflow="wf_ams_w1_02", item_key="FADS-1"),
                **{k: compiled["inputs"][k] for k in OPTION_KEYS if k in compiled["inputs"]}}
    payload = handoff_payload(compiled, resolved, run_id="run_x")
    assert payload["single_card"] is True
    assert "monitor" in payload["business_keys"]
