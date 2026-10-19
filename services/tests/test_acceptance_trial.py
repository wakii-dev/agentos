"""Acceptance evaluation + contract trial runner (skill-fidelity spec, R-07).

Proves the verify loop is honest: the trial runs the real interpreter and
asserts acceptance criteria — a clean output passes, a dirty output FAILS the
matching criterion (no false green), an unrunnable spec errors, and a fetch with
no data is "simulated" not green.
"""

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.specs.acceptance import evaluate_acceptance
from services.runtime.specs.trial import contract_trial_runner

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


def _spec() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _clean_output() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "txn_id": pd.array(["T1", "T2", "T3"], dtype="string"),
            "amount": [100.50, 200.0, 30.0],
            "txn_date": pd.to_datetime(["2026-02-01", "2026-02-02", "2026-02-03"]),
            "status": pd.array(["OK", "OK", "OK"], dtype="string"),
        }
    )


def _cqt_files() -> list[pd.DataFrame]:
    files = [
        pd.DataFrame(
            {
                "txn_id": [f"T{i*10+1}", f"T{i*10+2}"],
                "amount": ["100.50", "200.00"],
                "status": ["OK", "OK"],
                "Ngày": ["01/02/2026", "02/02/2026"],
            }
        )
        for i in range(6)
    ]
    files[0] = pd.concat(
        [files[0], pd.DataFrame({
            "txn_id": ["T1", None, "T98"],
            "amount": ["999.99", "5.00", "7.00"],
            "status": ["OK", "OK", "CANCELLED"],
            "Ngày": ["01/02/2026", "03/02/2026", "05/02/2026"],
        })],
        ignore_index=True,
    )
    return files


# --------------------------------------------------------------------------- #
# Acceptance evaluation (unit — hand-built outputs against the An Khoa criteria)
# --------------------------------------------------------------------------- #
class TestAcceptanceEvaluation:
    def test_clean_output_passes_all(self):
        report = evaluate_acceptance(_spec(), {"cqt_clean": _clean_output()})
        assert report.passed, report.summary
        by_id = {r.id: r.passed for r in report.results}
        assert by_id == {"AC-1": True, "AC-3": True, "AC-4": True}

    def test_null_in_key_fails_no_nulls(self):
        bad = _clean_output()
        bad.loc[1, "txn_id"] = None  # violate AC-3 nulls(txn_id)==0
        report = evaluate_acceptance(_spec(), {"cqt_clean": bad})
        assert not report.passed
        ac3 = next(r for r in report.results if r.id == "AC-3")
        assert ac3.passed is False

    def test_duplicate_key_fails_invariant(self):
        bad = pd.concat([_clean_output(), _clean_output().iloc[[0]]], ignore_index=True)
        report = evaluate_acceptance(_spec(), {"cqt_clean": bad})  # T1 twice
        ac4 = next(r for r in report.results if r.id == "AC-4")
        assert ac4.passed is False  # max_count(txn_id) == 2
        assert not report.passed

    def test_wrong_dtype_fails_schema(self):
        bad = _clean_output()
        bad["amount"] = bad["amount"].astype("string")  # should be numeric
        report = evaluate_acceptance(_spec(), {"cqt_clean": bad})
        ac1 = next(r for r in report.results if r.id == "AC-1")
        assert ac1.passed is False
        assert "amount" in ac1.detail

    def test_missing_column_fails_schema(self):
        bad = _clean_output().drop(columns=["txn_date"])
        report = evaluate_acceptance(_spec(), {"cqt_clean": bad})
        ac1 = next(r for r in report.results if r.id == "AC-1")
        assert ac1.passed is False


# --------------------------------------------------------------------------- #
# No-false-green hardening — adversarial cases that previously slipped through.
# --------------------------------------------------------------------------- #
class TestNoFalseGreenHardening:
    def test_table_qualifier_binds_correct_table_not_last(self):
        """`raw.txn_id` must read the RAW table even when a later CLEAN table
        also has `txn_id` — qualifier must not be erased to a bare name that
        last-table-wins binding then resolves to the wrong (clean) table."""
        spec = {
            "outputs": [
                {"name": "raw", "type": "table"},
                {"name": "clean", "type": "table"},
            ],
            "acceptance_criteria": [
                {"id": "AC-q", "kind": "invariant",
                 "expect": "expr: max_count(raw.txn_id) == 1"},
            ],
        }
        raw = pd.DataFrame({"txn_id": ["T1", "T1", "T2"]})   # duplicate -> 2
        clean = pd.DataFrame({"txn_id": ["T1", "T2"]})        # unique -> 1
        report = evaluate_acceptance(spec, {"raw": raw, "clean": clean})
        acq = next(r for r in report.results if r.id == "AC-q")
        assert acq.passed is False, "raw.txn_id has a dup; must NOT pass via clean"
        assert not report.passed

    def test_string_literal_not_corrupted_by_rewrite(self):
        """A literal that contains `<output>.` must survive the qualifier
        rewrite unchanged — a blind regex would mangle the predicate's meaning
        into a false green."""
        spec = {
            "outputs": [{"name": "cqt_clean", "type": "table"}],
            "acceptance_criteria": [
                {"id": "AC-lit", "kind": "invariant",
                 "expect": "expr: all(tag == 'cqt_clean.batch1' for tag in src)"},
            ],
        }
        # src holds 'batch1' (NOT the full literal) -> predicate must be False.
        df = pd.DataFrame({"src": ["batch1", "batch1", "batch1"]})
        report = evaluate_acceptance(spec, {"cqt_clean": df})
        ac = next(r for r in report.results if r.id == "AC-lit")
        assert ac.passed is False
        assert not report.passed

    def test_machine_kind_without_expr_is_violation_not_advisory(self):
        """A no_nulls/invariant/row_count/value_range criterion with free-text
        (no expr:) is unverifiable -> must FAIL, never be downgraded to a
        non-blocking advisory."""
        spec = {
            "outputs": [{"name": "t", "type": "table"}],
            "acceptance_criteria": [
                {"id": "AC-dodge", "kind": "no_nulls",
                 "expect": "txn_id must have no nulls"},
            ],
        }
        df = pd.DataFrame({"txn_id": [None, None, 1]})
        report = evaluate_acceptance(spec, {"t": df})
        ac = next(r for r in report.results if r.id == "AC-dodge")
        assert ac.passed is False
        assert not report.passed

    def test_free_text_custom_stays_advisory(self):
        """A genuinely non-machine-checkable `custom` criterion is still advisory
        (passed=None) and does not block — the hardening targets only the kinds
        that CLAIM machine-checkability."""
        spec = {
            "outputs": [{"name": "t", "type": "table"}],
            "acceptance_criteria": [
                {"id": "AC-adv", "kind": "custom",
                 "expect": "a human should eyeball the totals"},
            ],
        }
        report = evaluate_acceptance(spec, {"t": pd.DataFrame({"x": [1]})})
        ac = next(r for r in report.results if r.id == "AC-adv")
        assert ac.passed is None
        assert report.passed  # advisory does not block

    def test_runtime_error_predicate_is_violation_not_true(self):
        """A predicate that errors at runtime (unknown column) is a violation,
        never silently True."""
        spec = {
            "outputs": [{"name": "t", "type": "table"}],
            "acceptance_criteria": [
                {"id": "AC-err", "kind": "invariant",
                 "expect": "expr: nulls(nonexistent_col) == 0"},
            ],
        }
        report = evaluate_acceptance(spec, {"t": pd.DataFrame({"a": [1, 2]})})
        ac = next(r for r in report.results if r.id == "AC-err")
        assert ac.passed is False
        assert "error" in ac.detail.lower()

    def test_excel_concat_cannot_silently_pass_acceptance(self):
        spec = {
            "outputs": [{"name": "t", "type": "table"}],
            "acceptance_criteria": [
                {"id": "AC-concat", "kind": "invariant", "expect": "expr: a & b"},
            ],
        }
        report = evaluate_acceptance(
            spec, {"t": pd.DataFrame({"a": ["A"], "b": ["B"]})}
        )
        ac = next(r for r in report.results if r.id == "AC-concat")
        assert ac.passed is False
        assert "predicate error" in ac.detail.lower()


# --------------------------------------------------------------------------- #
# Contract trial runner (end-to-end through the interpreter)
# --------------------------------------------------------------------------- #
class TestContractTrial:
    def test_an_khoa_executes_and_passes(self):
        res = asyncio.run(contract_trial_runner(_spec(), {"cqt_files": _cqt_files()}))
        assert res["status"] == "pass", res["output_summary"]
        assert res["mode"] == "executed"
        assert all(c["passed"] in (True, None) for c in res["acceptance"])
        assert {c["id"] for c in res["acceptance"]} == {"AC-1", "AC-3", "AC-4"}

    def test_invalid_spec_is_error_not_pass(self):
        spec = _spec()
        spec["operations"][0]["kind"] = "frobnicate"
        res = asyncio.run(contract_trial_runner(spec, {"cqt_files": _cqt_files()}))
        assert res["status"] == "error"

    def test_fetch_only_spec_is_simulated_not_green(self):
        spec = {
            "skill_id": "f", "name": "f", "skill_type": "fetch",
            "inputs": [], "outputs": [{"name": "data", "type": "table"}],
            "operations": [{"id": "op_f", "kind": "fetch",
                            "params": {"source": "recording", "recording_id": "r"}}],
            "version": 1,
        }
        res = asyncio.run(contract_trial_runner(spec, {}))
        assert res["status"] == "simulated"
        assert res["status"] != "pass"

    def test_code_gen_spec_is_error(self):
        spec = _spec()
        spec["code_gen"] = {"escape_hatch": True, "custom_python": "x=1"}
        res = asyncio.run(contract_trial_runner(spec, {"cqt_files": _cqt_files()}))
        assert res["status"] == "error"


# --------------------------------------------------------------------------- #
# run_trial integration — a spec'd skill gets a REAL contract trial.
# --------------------------------------------------------------------------- #
class TestRunTrialIntegration:
    def test_specd_skill_runs_real_contract(self):
        from services.runtime.ai.trial_runner import run_trial

        team = {"skills": [{"id": "an_khoa", "name": "An Khoa", "skill_spec": _spec()}]}
        graph = {"nodes": [{"id": "an_khoa"}], "edges": []}
        fixtures = {"an_khoa": {"inputs": {"cqt_files": _cqt_files()}}}
        out = run_trial(team, graph, fixtures, mock=True)
        assert out["ok"]
        r = out["data"]["results"][0]
        assert r["mode"] == "executed"
        assert r["status"] == "pass"
        assert "acceptance" in r and len(r["acceptance"]) == 3
        assert out["data"]["overall_status"] == "pass"

    def test_unspecd_skill_uses_legacy_mock(self):
        from services.runtime.ai.trial_runner import run_trial

        team = {"skills": [{"id": "a1", "name": "A", "config_draft": {}}]}
        graph = {"nodes": [{"id": "a1"}], "edges": []}
        out = run_trial(team, graph, {}, mock=True)
        r = out["data"]["results"][0]
        assert r["mode"] == "simulated"  # legacy path, no spec
