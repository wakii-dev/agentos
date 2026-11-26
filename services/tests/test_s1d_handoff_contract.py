"""Factory S1d — every hand-off passes its target's input contract (lint ``handoff``).

The dispatcher W1-01 → W3/W6/W7 and every hand-back W3/W6/W7 → W1-02/W1-04 must pass the
target's REQUIRED inputs and only inputs the target DECLARES (``triggers.targets.
check_declared_inputs`` refuses anything else at run time). Lint reads the targets of
every worker pack on disk; this file proves the shipped packs are clean and that each
violation is a finding.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
PILOTS = ("ams-w1-ticket-coordination", "ams-w3-finance-reconciliation",
          "ams-w6-access-config-admin", "ams-w7-data-export")


#: the dispatcher's authored targets (the pilots) — the rest is derived from the packs
PILOT_TARGETS = ("wf_ams_inc_01_1", "wf_ams_inc_05_1", "wf_ams_inc_16_1", "wf_ams_inc_16_2",
                 "wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1", "wf_ams_sr_09_1")


def _pack(stem: str) -> dict:
    return json.loads((PACKS / f"{stem}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def handoff_findings():
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    ctx = build_context()
    return lambda doc: [f for f in lint_pack(doc, ctx) if f.check == "handoff"]


#: W1-01 has several hand-off steps since e89a5d5c (#2062: s07e/s07f hand back to W1-02);
#: the dispatcher to the route workflows is ``s07c_action``
DISPATCH_STEP = "s07c_action"


def _step(pack: dict, wf_id: str, skill: str = "workflow_handoff",
          step_id: str | None = None) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == wf_id)
    return next(s for s in wf["definition"]["steps"]
                if (s.get("skill_ref") or {}).get("skill_id") == skill
                and (step_id is None or s["id"] == step_id))


@pytest.mark.parametrize("stem", PILOTS)
def test_every_shipped_hand_off_passes_its_targets_contract(handoff_findings, stem):
    assert handoff_findings(_pack(stem)) == []


def test_the_dispatcher_covers_every_targets_required_inputs():
    """The same check, computed directly: union of the targets' required inputs ⊆ what
    W1-01 passes ⊆ what each target declares."""
    by_id = {w["id"]: w for s in sorted(p.stem for p in PACKS.glob("ams-w*.json"))
             for w in _pack(s)["workflows"]}
    params = _step(_pack(PILOTS[0]), "wf_ams_w1_01", step_id=DISPATCH_STEP)["params"]
    passed = set(params["handoff_inputs"])
    # the 8 pilots (authored) + every published route workflow (S3i-gen derive_dispatch)
    assert set(params["allowed_targets"][:8]) == set(PILOT_TARGETS)
    assert len(params["allowed_targets"]) > 8
    for target in params["allowed_targets"]:
        inputs = by_id[target]["definition"]["inputs"]
        required = {i["name"] for i in inputs if i.get("required")}
        assert required <= passed <= {i["name"] for i in inputs}, target


def test_a_missing_required_input_is_a_finding(handoff_findings):
    pack = copy.deepcopy(_pack(PILOTS[0]))
    del _step(pack, "wf_ams_w1_01", step_id=DISPATCH_STEP)["params"]["handoff_inputs"]["username"]
    found = handoff_findings(pack)
    # every target that requires it says so (S3i-gen: the dispatcher reaches more targets)
    assert "hand-off to 'wf_ams_sr_09_1' does not pass its required input(s) ['username']" in [
        f.message for f in found]
    assert all("['username']" in f.message for f in found)


def test_an_undeclared_input_is_a_finding(handoff_findings):
    pack = copy.deepcopy(_pack("ams-w6-access-config-admin"))
    _step(pack, "wf_ams_sr_09_1")["params"]["handoff_inputs"]["note"] = "x"
    found = handoff_findings(pack)
    assert len(found) == 1 and "passes input(s) ['note'] it does not declare" in found[0].message


def test_a_hand_back_without_the_target_s_required_input_is_a_finding(handoff_findings):
    """W1-02 ``pl`` is optional since 97b56d82 (#1845: W1-01 hands back without a PL), so a
    hand-back without it is clean; a required one (``project_key``) missing is the finding."""
    pack = copy.deepcopy(_pack("ams-w3-finance-reconciliation"))
    del _step(pack, "wf_ams_inc_01_1")["params"]["handoff_inputs"]["pl"]
    assert handoff_findings(pack) == []
    del _step(pack, "wf_ams_inc_01_1")["params"]["handoff_inputs"]["project_key"]
    found = handoff_findings(pack)
    assert len(found) == 1 and "'wf_ams_w1_02'" in found[0].message and "['project_key']" in \
        found[0].message
