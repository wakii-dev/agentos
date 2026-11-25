"""S1c-fix F-2 — the rule-table definition judges an empty cell by the ONE empty-cell rule.

Root cause: W1-01's checks were free predicates (``col['x'] == ''``) on
``rule_check_summary@1.0.0``; the extraction returns ``null`` for a field it did not
find, so ``None == ''`` silently missed the gap and ``None in 'SR-09.1'`` crashed. A
predicate brings its own comparison; the structured ``conditions[]`` path already asks
``operations/_conditions.is_empty_cell_test``. ``rule_check_summary@1.1.0`` pins
``check_form: "conditions"`` on its detect op: a predicate check is refused at bind
(schema) and at run (engine), so null / ``''`` / a missing value are one empty cell.
"""
from __future__ import annotations

import copy

import pandas as pd
import pytest

from services.runtime.operations.base import OperationError
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.workforce_seed import load_pack
from services.runtime.workforce_seed.skill_library import LibraryError

PREDICATE = {"id": "missing_order_code", "severity": "error", "reason": "thiếu mã đơn",
             "predicate": "expr: col['order_code'] == ''"}


def _entry(version: str) -> dict:
    return next(e for e in load_pack("library-rules")["skills"]
                if e["skill_id"] == "rule_check_summary" and e["version"] == version)


def _w1_checks() -> list[dict]:
    """The W1-01 s03 checks as the S1c bindings carry them (conditions[])."""
    from services.tests.test_s1c_data_support import bound_pilot
    pack = bound_pilot("ams-w1-ticket-coordination", ("wf_ams_w1_01",))
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s03_evaluator")
    assert step["skill_ref"] == {"skill_id": "rule_check_summary", "version": "1.1.0"}
    return step["params"]["checks"]


def test_null_blank_and_missing_are_the_same_empty_cell():
    """Contract case of 1.1.0 (trials/library-rules.json): ``''`` / ``null`` / an absent
    key each fire the missing-field check; a filled value does not."""
    entry = _entry("1.1.0")
    case = case_for(entry)
    assert case is not None
    assert case_trial(entry, case)


def test_the_w1_checks_flag_every_null_field_without_crashing():
    """Since c883edb5 (#2333) W1-01 s03 no longer writes one check per UC field: an upstream
    skill reads the ``ams_required_fields`` table into ``missing_fields`` and s03 only flags
    it, the route and the SR-10.1 access facts. A null, ``''`` or absent cell is the same
    empty cell for every one of them — none crashes, none fires on a null."""
    entry = _entry("1.1.0")
    from services.tests.test_s1c_data_support import EXTRACTED

    rows = [{"use_case": "SR-09.1", "use_case_keyword": "phân quyền", "target_user": None,
             "requested_role": "", "approval_confirmation": None,
             "route_workflow": "wf_ams_sr_09_1",
             "missing_fields": "target_user, requested_role, approval_confirmation"},
            {"use_case": "INC-01.1", "order_code": None, "payment_method": "Ví",
             "route_workflow": "wf_ams_inc_01_1", "missing_fields": "order_code"},
            {"use_case": None, "use_case_keyword": None,  # nothing recognised
             "route_workflow": None, "missing_fields": None},
            {"use_case": "SR-10.1", "route_workflow": "wf_ams_sr_10_1",  # no confirmation
             "missing_fields": ""}]
    # every extracted field is a column (the W1 binding names all of them); a key a row
    # lacks is NaN in the frame — the same empty cell as null and ''
    facts = [dict(r) for r in rows]
    facts[0].update({f: facts[0].get(f) for f in EXTRACTED})
    # the access-confirmation / target-user facts W1-01 binds into s03 (#1774), null on
    # one row and '' on the others
    access = ("confirm_quote", "confirmer", "confirmer_is_reporter", "approval_word",
              "quote_in_confirmer_comment", "target_username", "jira_state",
              "confluence_state", "any_system_ready")
    for i, row in enumerate(facts):
        row.update({f: (None if i == 3 else "") for f in access})
    checks = _w1_checks()
    fired = {"missing_fields": 2, "use_case_unknown": 1, "missing_access_confirmation": 1}
    case = {"params": {"checks": checks}, "inputs": {"facts": facts}, "expect": {
        "verdict": {"total": 4, "valid": 0, "exceptions": 4, "blocked": 4, "by_check": {
            c["id"]: fired.get(c["id"], 0) for c in checks}}}}
    assert set(fired) <= {c["id"] for c in checks}
    assert case_trial(entry, case)


def test_a_predicate_check_is_refused_when_the_usage_binds():
    with pytest.raises(LibraryError, match="operations/0/params"):
        bind_usage(_entry("1.1.0"), {"checks": [PREDICATE]})
    # the pinned 1.0.0 keeps its contract (immutable version)
    assert bind_usage(_entry("1.0.0"), {"checks": [PREDICATE]})


def test_the_engine_refuses_a_predicate_under_the_conditions_form():
    from services.runtime.operations._detect_partition import partition

    df = pd.DataFrame([{"order_code": None}])
    with pytest.raises(OperationError, match="conditions"):
        partition(df, [copy.deepcopy(PREDICATE)], "summary", expr=None,
                  check_form="conditions")
    with pytest.raises(OperationError, match="check_form"):
        partition(df, [], "summary", expr=None, check_form="anything")


def test_the_conditions_path_asks_the_one_empty_cell_rule():
    """Equivalence at the engine: NaN (an absent key in a multi-row frame), None, '' and
    blank text are empty for ``== ''``."""
    from services.runtime.operations._detect_partition import partition

    df = pd.DataFrame([{"k": ""}, {"k": None}, {}, {"k": "  "}, {"k": "DH-1"}])
    check = {"id": "empty_k", "conditions": [{"column": "k", "op": "==", "value": ""}]}
    out = partition(df, [check], "summary", expr=None, check_form="conditions")
    assert out["by_check"] == {"empty_k": 4} and out["valid"] == 1


def test_a_column_no_fact_carries_still_fails_loud():
    """A check naming a field NO fact row has is a typo, not an empty cell (fail loud,
    same as the filter path)."""
    from services.runtime.operations._detect_partition import partition

    check = {"id": "c", "conditions": [{"column": "ordr_code", "op": "==", "value": ""}]}
    with pytest.raises(OperationError, match="ordr_code"):
        partition(pd.DataFrame([{"order_code": None}]), [check], "summary", expr=None,
                  check_form="conditions")
