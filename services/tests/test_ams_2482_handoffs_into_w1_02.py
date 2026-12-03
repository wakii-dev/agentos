"""#2482 (3) — every hand-off into WF-W1-02 of EVERY finished pack is enumerated and checked.

Gap (#2482 item 3): ``test_ams_2393_uc_unassigned.W1_PACKS`` hard-codes w1–w4, so the W1-02 callers
of SR-04.2 (w5 ``wf_ams_sr_04_2.s07a_handoff_w102``) and SR-05.1 (w6 ``wf_ams_sr_05_1.s08b_handoff``)
were never checked for the #2393 rule (a hand-off that names nobody keeps the ticket status) nor
for handing W1-02 only inputs it declares. ``test_2259_w1_02_handoff_keys`` already scans every
pack file (``rglob``: finished, drafts, authoring, fragments) for item_key / single_card /
business_keys, so those keys are NOT re-asserted here; its ``MIN_FINISHED`` only lists w1–w4.

Offline, no DB. Callers are found generically (any dict whose ``params.target_workflow`` is W1-02)
in the finished packs (``packs/*.json``, not authoring/ drafts/ trials/). Red when: a pack file
starts or stops handing off to W1-02, or one drops below its minimum count; a hand-off sits somewhere a
top-level-step enumeration (as #2393 does) cannot see; a caller outside the #2393 scope hands an
undeclared input or moves the status of a ticket whose conclusion names nobody.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import services.tests.test_ams_2393_uc_unassigned as t2393

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
TARGET = "wf_ams_w1_02"
#: Finished packs with hand-offs into W1-02 on ci 2b62c0a4 (w7 and the non-AMS packs have none).
#: Minimum count per pack: w4 lost one when INC-06.1 moved to W2 (#2025, d6edbdce).
EXPECTED = {"ams-w1-ticket-coordination.json": 2,
            "ams-w2-order-payment-investigation.json": 25,
            "ams-w3-finance-reconciliation.json": 6,
            "ams-w4-channel-integration-check.json": 7,
            "ams-w5-customer-vaccination-data.json": 1,
            "ams-w6-access-config-admin.json": 1}


def _generic(node, wf: str = ""):
    """``(workflow id, step id)`` of every dict anywhere under ``node`` handing to W1-02."""
    if isinstance(node, dict):
        if isinstance(node.get("definition"), dict) and node.get("id"):
            wf = node["id"]
        params = node.get("params")
        if isinstance(params, dict) and params.get("target_workflow") == TARGET:
            yield wf, node.get("id", "")
        for value in node.values():
            yield from _generic(value, wf)
    elif isinstance(node, list):
        for value in node:
            yield from _generic(value, wf)


def _finished() -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    for file in sorted(PACKS.glob("*.json")):
        found = list(_generic(json.loads(file.read_text("utf-8"))))
        if found:
            out[file.name] = found
    return out


def _top_level_callers() -> list[tuple[str, str, str, dict]]:
    """The #2393 enumeration (top-level ``workflow_handoff`` steps) over EVERY finished pack."""
    out = []
    for file in sorted(PACKS.glob("*.json")):
        for wf in json.loads(file.read_text("utf-8")).get("workflows", []):
            for s in wf["definition"].get("steps", []):
                p = s.get("params") or {}
                if (s.get("skill_ref") or {}).get("skill_id") == "workflow_handoff" \
                        and p.get("target_workflow") == TARGET:
                    out.append((file.name, wf["id"], s["id"], p["handoff_inputs"]))
    return out


FINISHED = _finished()
CALLERS = _top_level_callers()
IN_2393 = {(w, s) for w, s, _ in t2393.CALLERS}
OUTSIDE_2393 = [c for c in CALLERS if (c[1], c[2]) not in IN_2393]


def test_the_finished_packs_handing_to_w1_02_are_exactly_these():
    """Not vacuous: the glob reaches w1…w7; a new pack (or one losing its hand-offs) fails here."""
    names = {f.name for f in PACKS.glob("*.json")}
    assert {f"ams-w{i}-" in " ".join(names) for i in range(1, 8)} == {True}
    assert set(FINISHED) == set(EXPECTED), sorted(set(FINISHED) ^ set(EXPECTED))
    short = {p: (len(FINISHED[p]), n) for p, n in EXPECTED.items() if len(FINISHED[p]) < n}
    assert short == {}, short


def test_every_handoff_is_a_top_level_workflow_handoff_step():
    """A step-list enumeration (the shape #2393 uses) sees every hand-off the generic scan finds."""
    generic = sorted((f, w, s) for f, found in FINISHED.items() for w, s in found)
    assert generic == sorted((f, w, s) for f, w, s, _ in CALLERS)


def test_callers_outside_the_2393_scope_are_the_w5_and_w6_ones():
    assert {f for f, _, _, _ in OUTSIDE_2393} >= {"ams-w5-customer-vaccination-data.json",
                                                  "ams-w6-access-config-admin.json"}
    assert {(w, s) for _, w, s, _ in OUTSIDE_2393} >= {("wf_ams_sr_04_2", "s07a_handoff_w102"),
                                                       ("wf_ams_sr_05_1", "s08b_handoff")}


@pytest.mark.parametrize("caller", OUTSIDE_2393, ids=[f"{w}.{s}" for _, w, s, _ in OUTSIDE_2393])
def test_callers_outside_the_2393_scope_follow_its_rules(caller):
    """Same rules as #2393 for the callers its W1_PACKS skips: only declared W1-02 inputs; naming
    nobody keeps the status, naming anyone does not."""
    _, wf, sid, hi = caller
    declared = {i["name"] for i in next(
        w for w in json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
        ["workflows"] if w["id"] == TARGET)["definition"]["inputs"]}
    assert set(hi) <= declared, (wf, sid, set(hi) - declared)
    t2393.test_caller_naming_nobody_keeps_status_and_naming_anyone_does_not((wf, sid, hi))
