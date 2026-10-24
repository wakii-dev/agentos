"""S1c-data — ``keyed_reconcile``: the generic comparison W3 needs (handoff W3 G-2), a
library definition over the platform ``reconcile`` skill type, contract-tested through
the same binder + interpreter a workflow uses (``contract_trial_cases``)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _entry():
    from services.runtime.workforce_seed import load_pack

    return load_pack("library-reconcile")["skills"][0]


def _case():
    return json.loads((PACKS / "trials/library-reconcile.json").read_text("utf-8"))["cases"][0]


def test_the_definition_is_a_reconcile_skill_with_no_credential_and_no_use_case_name():
    entry = _entry()
    spec = entry["spec"]
    assert (spec["skill_type"], entry["credential"], entry["delegation_level"]) == \
        ("reconcile", "none", "L0")
    assert [op["kind"] for op in spec["operations"]] == ["reconcile"]
    assert {i["name"] for i in spec["inputs"] if i["source"] == "skill"} == {"left", "right"}


def test_contract_case_passes_and_unlocks_the_gate_signature():
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import gate_signature

    entry = _entry()
    assert case_for(entry) is not None
    assert case_trial(entry, _case()) == gate_signature(entry["spec"])


def test_buckets_cover_match_mismatch_and_both_missing_sides():
    import asyncio

    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(_entry(), {"keys": ["ref"], "compare_fields": ["amount"],
                                 "tolerance": 0})
    left = pd.DataFrame([{"ref": "A", "amount": 1}, {"ref": "B", "amount": 2},
                         {"ref": "C", "amount": 3}])
    right = pd.DataFrame([{"ref": "A", "amount": 1}, {"ref": "B", "amount": 9},
                          {"ref": "D", "amount": 4}])
    out = asyncio.run(Interpreter().run_skill_spec(
        spec, {"left": left, "right": right}, extra={"run_id": "t", "step_id": "t"}))
    got = dict(zip(out.outputs["reconciled"]["ref"], out.outputs["reconciled"]["_match"],
                   strict=True))
    assert got == {"A": "match", "B": "mismatch", "C": "missing_right", "D": "missing_left"}


def test_a_broken_trial_expectation_fails_the_contract():
    from services.runtime.skills.contract_trial_cases import case_trial

    case = _case()
    case["expect"]["reconciled"][1]["_match"] = "match"
    with pytest.raises(Exception, match="reconciled"):
        case_trial(_entry(), case)


def test_the_library_pack_lints_clean():
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    pack = json.loads((PACKS / "library-reconcile.json").read_text("utf-8"))
    assert lint_pack(pack, build_context(library_paths=[], rai_checklist=None)) == []
