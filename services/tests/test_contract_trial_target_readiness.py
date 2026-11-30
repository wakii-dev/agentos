"""The contract trial of a skill that uses ``target_readiness`` (#2559).

A trial runs the interpreter with no workflow store, so such a case declares the table it reads
(``workflows`` + the run ``tenant``). The table double only answers the two reads of
``triggers.targets``; ``targets.unrunnable`` stays the one rule (decided inside the op). A skill
that uses the op with a case that declares neither is an authoring error, never a pass.
The entry is built from library-table's table_lookup@1.0.0 + the op, so these tests do not depend
on which library version ships it.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.skills import contract_trial_cases as cases
from services.runtime.skills.contract_trial import ContractTrialError

LIBRARY = Path(cases.CASES_DIR).parent / "library-table.json"
ROWS = [{"id": "wf_ok.t1", "tenant_id": "t1", "status": "published", "canonical": "wf_ok"},
        {"id": "wf_old.t1", "tenant_id": "t1", "status": "archived", "canonical": "wf_old"},
        {"id": "wf_far.t2", "tenant_id": "t2", "status": "published", "canonical": "wf_far"}]


def _entry() -> dict:
    skills = json.loads(LIBRARY.read_text("utf-8"))["skills"]
    entry = copy.deepcopy(next(s for s in skills if (s["skill_id"], s["version"]) == ("table_lookup", "1.0.0")))
    entry["version"] = "9.9.9"
    entry["parameters"].append({"name": "workflow_column", "description": "x", "required": False,
                                "default": "workflow_id"})
    spec = entry["spec"]
    spec.pop("provenance", None)
    spec["inputs"].append({"name": "workflow_column", "type": "string", "source": "const",
                           "required": False, "default": "workflow_id", "description": "x"})
    spec["operations"].append({"id": "readiness", "kind": "target_readiness",
                               "input_ref": ["lookup", "rows"],
                               "params": {"workflow_column": "${workflow_column}"}})
    return entry


def _case(**over) -> dict:
    base = {"skill_id": "table_lookup", "version": "9.9.9",
            "params": {"left_on": ["k"], "right_on": ["code"], "workflow_column": "workflow_id"},
            "tenant": "t1", "workflows": ROWS,
            "inputs": {"rows": [{"k": "a"}, {"k": "b"}, {"k": "c"}, {"k": "d"}],
                       "reference": [{"code": "a", "workflow_id": "wf_ok"},
                                     {"code": "b", "workflow_id": "wf_old"},
                                     {"code": "c", "workflow_id": "wf_far"},
                                     {"code": "d", "workflow_id": "wf_nowhere"}]},
            "expect": {"rows_mapped": [
                {"k": "a", "workflow_id": "wf_ok", "target_cause": ""},
                {"k": "b", "workflow_id": None, "target_cause": "not_published",
                 "target_unready_id": "wf_old"},
                {"k": "c", "workflow_id": None, "target_cause": "not_found"},   # another tenant's row
                {"k": "d", "workflow_id": None, "target_cause": "not_found"}]}}
    return {**base, **over}


def test_a_case_with_workflows_runs_the_op_on_the_declared_table():
    assert cases.case_trial(_entry(), _case())


def test_a_row_of_another_tenant_never_makes_the_run_ready():
    case = _case(tenant="t2")  # now wf_far is in the run's tenant and the others are not
    case["expect"] = {"rows_mapped": [{"k": "a", "target_cause": "not_found"},
                                      {"k": "b", "target_cause": "not_found"},
                                      {"k": "c", "workflow_id": "wf_far", "target_cause": ""},
                                      {"k": "d", "target_cause": "not_found"}]}
    assert cases.case_trial(_entry(), case)


def test_the_rule_is_the_ops_not_the_doubles():
    """Flip a status in the table: the verdict follows (the double decides nothing)."""
    rows = [{**r, "status": "published"} if r["id"] == "wf_old.t1" else r for r in ROWS]
    case = _case(workflows=rows)
    case["expect"] = {"rows_mapped": [{"k": "b", "workflow_id": "wf_old", "target_cause": ""}]}
    # rows_mapped is compared element-wise: only the full list can match
    with pytest.raises(ContractTrialError):
        cases.case_trial(_entry(), case)
    case["expect"]["rows_mapped"] = [
        {"k": "a", "target_cause": ""}, {"k": "b", "workflow_id": "wf_old", "target_cause": ""},
        {"k": "c", "target_cause": "not_found"}, {"k": "d", "target_cause": "not_found"}]
    assert cases.case_trial(_entry(), case)


@pytest.mark.parametrize("missing", ["workflows", "tenant"])
def test_a_case_without_the_table_or_the_tenant_is_an_authoring_error_not_a_pass(missing):
    case = _case()
    del case[missing]
    with pytest.raises(ContractTrialError, match="target_readiness.*`workflows`"):
        cases.case_trial(_entry(), case)


def test_a_skill_without_the_op_needs_none_of_it():
    skills = json.loads(LIBRARY.read_text("utf-8"))["skills"]
    plain = next(s for s in skills if (s["skill_id"], s["version"]) == ("table_lookup", "1.0.0"))
    case = {"skill_id": "table_lookup", "version": "1.0.0",
            "params": {"left_on": ["k"], "right_on": ["code"]},
            "inputs": {"rows": [{"k": "a"}], "reference": [{"code": "a", "v": 1}]},
            "expect": {"rows_mapped": [{"k": "a", "v": 1}]}}
    assert cases.case_trial(plain, case)


def test_an_unknown_case_key_is_still_refused(tmp_path, monkeypatch):
    bad = {"cases": [{"skill_id": "x", "version": "1.0.0", "workflow": []}]}  # typo of `workflows`
    (tmp_path / "p.json").write_text(json.dumps(bad), "utf-8")
    monkeypatch.setattr(cases, "CASES_DIR", tmp_path)
    cases._index.cache_clear()
    try:
        with pytest.raises(ContractTrialError, match="unknown keys.*workflow"):
            cases._index()
    finally:
        monkeypatch.undo()
        cases._index.cache_clear()


def test_both_new_keys_are_known_case_keys():
    assert {"tenant", "workflows"} <= cases._CASE_KEYS


# ── the double is tied to the REAL reads of triggers.targets (no PG) ─────────────────────────────


def _double() -> "cases._WorkflowRows":
    return cases._WorkflowRows(ROWS + [{"id": "wf_odd.t1", "tenant_id": "t2", "status": "published",
                                        "canonical": "wf_odd"}])


def test_find_target_reads_every_row_kind_through_the_double():
    from services.runtime.triggers.targets import find_target

    store = _double()
    got = find_target(store, "wf_ok.t1")
    assert (got.id, got.tenant_id, got.status) == ("wf_ok.t1", "t1", "published")
    assert find_target(store, "wf_old.t1").status == "archived"
    assert find_target(store, "wf_far.t2").tenant_id == "t2"      # any tenant: the gate decides
    assert find_target(store, "wf_missing.t1") is None


def test_tenant_instance_resolves_through_the_double_exactly_as_the_hand_off_does():
    from services.runtime.triggers.targets import tenant_instance

    store = _double()
    assert tenant_instance(store, "wf_ok", "t1") == "wf_ok.t1"           # canonical id → instance
    assert tenant_instance(store, "wf_far", "t1") == "wf_far"            # only the OTHER tenant has it
    assert tenant_instance(store, "wf_odd", "t1") == "wf_odd"            # row id fits, tenant differs
    assert tenant_instance(store, "wf_nothing", "t1") == "wf_nothing"
    assert tenant_instance(store, "wf_ok.t1", "t1") == "wf_ok.t1"        # already an instance


def test_a_read_the_double_does_not_know_fails_loud_not_silent():
    with pytest.raises(AssertionError, match="unexpected read"):
        _double()._fetchone(None, "SELECT 1 FROM workflows WHERE id = %s", ("wf_ok.t1",))
    with pytest.raises(AssertionError, match="unexpected read"):   # right text, wrong shape
        _double()._fetchone(None, cases._WorkflowRows.FIND, ("wf_ok.t1", "t1"))


@pytest.mark.parametrize("drop", ["id", "tenant_id", "status", "canonical"])
def test_a_workflows_row_missing_a_key_is_an_authoring_error_not_a_keyerror(drop):
    case = _case()
    case["workflows"] = [{k: v for k, v in ROWS[0].items() if k != drop}]
    with pytest.raises(ContractTrialError, match=f"row #1 lacks .*{drop}"):
        cases.case_trial(_entry(), case)
