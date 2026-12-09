"""#2519 (follow-up #2515): the intake block of W3 hands WF-W1-02 ``pl_classify_only`` too.

#2515 made the «gắn Monitor» card write the PL only as a classification when the ticket's use
case concludes by itself (``ams_use_case_routes.concludes``), handed by W1-01 s07e. The block
``ams_ticket_fields`` inlined into W3 INC-12.1 / INC-12.3 handed the ticket's existing PL with no
flag, so a MANUAL INC-12.x run on an Open ticket made W1-02 look up the PL person
(s01_mapping, ams_assignee_by_pl) and assign the ticket to the PL team before any conclusion
(the block hands confirmed False, so «1. Confirm» was never reached from this card). (``ams_ticket_intake`` → W2 INC-15.1 has the same shape but hands pl '' — follow-up
after the in-flight W2 change, not this one.)

One source: the block looks up ITS OWN use case's row of the same W1 table (``ib_own_route``,
the same ``table_lookup`` as W1-01 s07b_route) and hands the same expression as s07e.
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.tests.test_ams_2515_pl_classification import MOVES, _vars, _w1_01_step
from services.tests.test_ams_w1_02_conclusion_approval import _guard, _resolve, _steps

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
BLOCKS = PACKS / "authoring" / "blocks"
W1, W3 = PACKS / "ams-w1-ticket-coordination.json", PACKS / "ams-w3-finance-reconciliation.json"
WF = "wf_ams_inc_12_1"
FLAG = "${ib_own_route.rows_mapped.0.concludes || false}"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _routes() -> list[dict]:
    return next(t for t in _load(W1)["tables"] if t["name"] == "ams_use_case_routes")["rows"]


def _block_steps(name: str, use_case: str) -> dict[str, dict]:
    text = json.dumps(_load(BLOCKS / f"{name}.json")["steps"], ensure_ascii=False)
    return {s["id"]: s for s in json.loads(text.replace("{{use_case}}", use_case))}


def _lookup(step: dict) -> list[dict]:
    """``ib_own_route`` through the loader's binder + the interpreter (no DB), on the W1 table."""
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    entry = next(e for p in PACKS.glob("library-*.json") for e in _load(p)["skills"]
                 if e["skill_id"] == step["skill_ref"]["skill_id"]
                 and e["version"] == step["skill_ref"]["version"])
    assert step["inputs"]["reference"] == "${table.ams_use_case_routes}"
    spec = bind_usage(entry, step["params"])
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame(step["inputs"]["rows"]),
               "reference": pd.DataFrame(_routes())},
        extra={"run_id": "t", "step_id": "t"}))
    return json.loads(result.outputs["rows_mapped"].to_json(orient="records"))


def _handed(steps: dict[str, dict], pl: str = "ICT5") -> dict:
    """The block's W1-02 hand-off resolved on a MANUAL run of an Open ticket without an AMS
    Monitor, ``ib_own_route`` computed by the real lookup."""
    plan = {"monitor": "", "assignee": "", "pl": pl, "epic": "", "monitor_only": False,
            "assignee_from_monitor": False, "assign_only": False}
    vars_ = {"issue_key": "FADS-1", "project_key": "FADS", "issue_type": "Incident",
             "monitor": "", "ib_get_issue": {"issuetype": "Incident", "updated": "t"},
             "ib_fields_plan": {"rows_derived": [plan]},
             "ib_required": {"rows_derived": [{"missing_sentence": ""}]},
             "ib_use_case_check": {"rows_derived": [{"confirmed": False}]},
             "ib_own_route": {"rows_mapped": _lookup(steps["ib_own_route"])}}
    return _resolve(steps["ib_fields_handoff"]["params"]["handoff_inputs"], vars_)


@pytest.mark.parametrize("block", ["ams_ticket_fields"])
@pytest.mark.parametrize("use_case", ["INC-12.1", "INC-15.1", "SR-02.1", "INC-99.9"])
def test_each_block_hands_its_own_route_concludes(block, use_case):
    steps = _block_steps(block, use_case)
    own = steps["ib_own_route"]
    assert own["guard"] == "ib_run.rows_derived.0.manual == 1"          # MANUAL only, like
    assert "ib_own_route" in steps["ib_fields_handoff"]["depends_on"]    # the hand-off itself
    assert own["inputs"]["rows"] == [{"use_case": use_case}]             # the block's param
    want = next((r["concludes"] for r in _routes() if r["use_case"] == use_case), False)
    assert _handed(steps)["pl_classify_only"] is want, (block, use_case)
    assert "ams_use_case_routes" in _load(BLOCKS / f"{block}.json")["external_tables"]


@pytest.mark.parametrize("block", ["ams_ticket_fields"])
def test_the_block_reads_the_same_fact_as_w1_01(block):
    s07e = _w1_01_step("s07e_fields_handoff")["params"]["handoff_inputs"]["pl_classify_only"]
    w1_route = _w1_01_step("s07b_route")
    #: the block's own route keeps table_lookup@1.0.0 (#2559: the chat intake still hands off to a
    #: target that is not runnable in the tenant, refused loudly at the hand-off — a later slice);
    #: it reads the SAME join: same skill, same keys
    lookup = {"skill_ref": {"skill_id": "table_lookup", "version": "1.0.0"},
              "params": {k: w1_route["params"][k] for k in ("left_on", "right_on")}}
    assert w1_route["skill_ref"] == {"skill_id": "table_lookup", "version": "1.1.0"}
    steps = _block_steps(block, "X")
    assert s07e.replace("s07b_route", "ib_own_route") == FLAG
    assert steps["ib_fields_handoff"]["params"]["handoff_inputs"]["pl_classify_only"] == FLAG
    assert {k: steps["ib_own_route"][k] for k in lookup} == lookup
    body = json.dumps(_load(BLOCKS / f"{block}.json")["steps"], ensure_ascii=False)
    assert not re.search(r"(INC|SR)-\d|wf_ams_(inc|sr)_\d", body)      # no per-UC literal


def _w3_wf() -> dict:
    return next(w for w in _load(W3)["workflows"] if w["id"] == WF)


def test_w3_inc121_ships_the_block_as_the_finisher_inlines_it():
    from services.tests._dwf_finish_support import _finished

    gen = next(w for w in json.loads(_finished()["ams-w3-finance-reconciliation"])["workflows"]
               if w["id"] == WF)
    ib = [s for s in gen["definition"]["steps"] if s["id"].startswith("ib_")]
    shipped = [s for s in _w3_wf()["definition"]["steps"] if s["id"].startswith("ib_")]
    assert [s["id"] for s in shipped] == ["ib_run", "ib_get_issue", "ib_fields_plan",
                                          "ib_own_route", "ib_fields_handoff"]
    assert shipped == ib
    assert _w3_wf()["version"] == gen["version"] == "2.5.0"  # 2.5.0 #2903; 2.4.0 #2903; 2.3.0: spec ams-inc-12-1-ncc-log; 2.2.1: #2783 reroute stop reviewed; 2.2.0: #2783; 2.1.8: #2782; 2.1.7: #2302 AD-70


@pytest.mark.parametrize("pl", ["ICT5", "PL1.2"])
def test_a_manual_inc121_card_writes_the_pl_without_the_pl_person(pl):
    """INC-12.1 / INC-12.3 (one workflow) concludes by itself (ICT5 → WF-W1-02): the early
    «gắn Monitor» card keeps the ticket's PL as a classification only — W1-02 runs on the
    block's REAL payload (confirmed False, so «1. Confirm» was already off before #2519); what
    the flag turns off is s01_mapping, the PL-person lookup (ams_assignee_by_pl)."""
    steps = {s["id"]: s for s in _w3_wf()["definition"]["steps"]}
    handed = _handed(steps, pl)
    assert (handed["pl_classify_only"], handed["pl"], handed["confirmed"]) == (True, pl, False)
    vars_ = _vars(**handed)
    mapping = _steps()["s01_mapping"]["guard"]
    assert _guard(mapping, {**vars_, "assignee_team": ""}) is False      # red without the fix
    assert [_guard(_steps()[s]["guard"], vars_) for s in MOVES] == [False] * 3
    without = _vars(**{**handed, "pl_classify_only": False})              # the payload on ci
    assert _guard(mapping, {**without, "assignee_team": ""}) is True
