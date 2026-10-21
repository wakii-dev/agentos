"""Unit gate for the declarative KB release gate (R-15).

``python -m services.runtime.ai.eval.kb_release_check --run <dir>`` aggregates the
score/report files that ``kb_golden_run`` + ``kb_golden_score`` +
``kb_release_check`` already wrote into ONE PASS/FAIL against
``services/runtime/ai/eval/thresholds.yaml``. Nothing here touches a server, a
model or the DB: the gate is a pure read over an evidence dir, so the tests build
the evidence dir and assert the verdict.

What this pins:

* the three cases the task names — every gate met ⇒ exit 0, one gate breached ⇒
  exit 1 with the metric in the reason, a missing report ⇒ exit 1 unless
  ``--allow-missing``;
* that **"not checkable" never becomes "pass"** — an absent metric, a ``null``
  observation and a boolean are all NOT_CHECKABLE, and ``--allow-missing`` on a
  run where *nothing* was measured still fails (the same rule the business UAT
  pack states in Vietnamese: "Không kiểm được" is never written down as "Đạt");
* that the shipped ``thresholds.yaml`` is honoured as written: every gate key
  carries a ``_min``/``_max`` suffix, every section names a declared report,
  ``infra_status_rate_max`` (R-1) is present, and the four limits it shares with
  ``kb_release_check_steps.THRESHOLDS`` are EQUAL to that copy, so the live
  ``golden`` step and this file cannot drift apart.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import kb_release_check as rc
from services.runtime.ai.eval import kb_release_check_steps as steps

# ── helpers ─────────────────────────────────────────────────────────────────

#: A scores.json good enough to pass every shipped gate. ``infra_status_rate`` is
#: included here because the gate declares it for R-1 and ``kb_golden_score``
#: emits it — see ``test_the_shipped_gate_declares_the_r1_metric``.
GOOD_OVERALL = {
    "turns": 40,
    # Above the OQ-8 floors (single-turn 0.92, multiturn 0.88) so this payload is
    # the "every gate met" baseline both lanes can reuse.
    "verdict_accuracy": 0.94,
    "verdict_accuracy_lenient": 0.91,
    "citation_present_on_answered": 1.0,
    "key_fact_recall_answered": 0.94,
    "answered_from_qa_sheet": 3,
    "latency_p95": 2.1,
    "errors": 0,
    "leaks": 0,
    "infra_status_rate": 0.0,
}
GOOD_DIALOG = {
    "conversations_with_multiple_openers": 0,
    "artefact_labels": 0,
    "repeated_opener_share": 0.0,
    # OQ-7: the GATED count is the split one. ``body_voice_hard`` is deliberately
    # NON-zero here so every run of this suite proves the unsplit leg is reported
    # and cannot fail the gate.
    "body_voice_hard_excl_third_person": 0,
    "body_voice_hard": 2,
    "wrong_pronoun_third_person": 2,
}

#: The `excl_qa_sheet` cohort has its OWN payload, not a copy of ``overall``: after
#: OQ-23 (B 2026-10-20) membership is decided by the QUESTION, and because the
#: generated corpus builds every answered case from a workbook row the cohort is
#: negatives-only (out-of-scope / injection / cross-tenant / smalltalk closers).
#: It measured 1.0 on all four runs — seed 11 and seed 23, wave-3 and the
#: 2026-10-18 baseline — which is where the 0.98 floor comes from (TD-0566).
#: Sharing one payload would also make "the headline slipped" indistinguishable
#: from "the refusals slipped", which is the whole point of the subset.
GOOD_EXCL_QA = {
    **GOOD_OVERALL,
    "turns": 22,
    "verdict_accuracy": 1.0,
    "verdict_accuracy_lenient": 1.0,
    # No answered turn in the cohort ⇒ nothing to cite. The gate deliberately does
    # not declare `citation_present_on_answered` here for exactly this reason.
    "citation_present_on_answered": None,
    "answered_from_qa_sheet": 0,
    # R-8 (kb-v2-port T-18): the number-grounding check gates this cohort.
    "fabricated_number": 0,
}

#: The R-6/D-4 arithmetic lane and R-16 lane A, at the shape they really wrote
#: (T-18: tool_calc 25/25 with 0 fabricated figures).
GOOD_TOOL_CALC = {"overall": {"cases": 25, "calc_accuracy": 1.0,
                              "fabricated_number": 0,
                              "cases_pending_signoff": 25}}
GOOD_FEEDBACK = {"overall": {"cases": 8, "case_pass_rate": 0.9,
                             "regressed_cases": 0,
                             "lane_b_turns_replayed": None,
                             "lane_b_case_pass_rate": None}}


def _scores(overall: dict | None = None, dialog: dict | None = None,
            excl_qa: dict | None = None) -> dict:
    """The subset of the ``kb_golden_score`` report shape the gate reads.

    ``excl_qa_sheet`` and ``by_kind`` are present because T-18 declared gates that
    read them (R-17): the same file backs four sections, so a fixture that carried
    only ``overall`` would make half the gate NOT_CHECKABLE and hide whatever the
    test meant to assert. ``excl_qa_sheet`` carries its own numbers (see
    :data:`GOOD_EXCL_QA`) so a test can move the headline WITHOUT also moving the
    refusal cohort, whose floor is different.
    """
    merged = {**GOOD_OVERALL, **(overall or {})}
    return {
        "turns_scored": 40,
        "overall": merged,
        "excl_qa_sheet": {**GOOD_EXCL_QA, **(excl_qa or {})},
        "by_kind": {"paraphrase": merged, "direct": merged, "multiturn": merged},
        "dialog": {**GOOD_DIALOG, **(dialog or {})},
    }


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _evidence(root: Path, **overrides) -> Path:
    """A complete evidence dir: the two golden lanes + the deploy-day smoke.

    ``overrides`` replaces one report's payload (``golden_single_turn=…``) or
    drops it entirely (``kb_smoke=None``), so each test states exactly the one
    thing it changes.
    """
    run = root / "evidence"
    payloads: dict[str, dict | None] = {
        "golden-single_turn/scores.json": _scores(),
        "golden-multiturn/scores.json": _scores(),
        "kb-smoke-scores.json": _scores(),
        "tool-calc-scores.json": GOOD_TOOL_CALC,
        "feedback-regression-scores.json": GOOD_FEEDBACK,
    }
    aliases = {"golden_single_turn": "golden-single_turn/scores.json",
               "golden_multiturn": "golden-multiturn/scores.json",
               "kb_smoke": "kb-smoke-scores.json",
               "tool_calc": "tool-calc-scores.json",
               "feedback_regression": "feedback-regression-scores.json"}
    for alias, payload in overrides.items():
        payloads[aliases[alias]] = payload
    run.mkdir(parents=True, exist_ok=True)
    for relative, payload in payloads.items():
        if payload is not None:
            _write(run / relative, payload)
    if payloads["golden-single_turn/scores.json"] is not None:
        # What kb_golden_run writes beside the scores. The golden here is NOT the
        # v2 parity corpus, so `parity:` reports itself informational; the parity
        # tests below build a run whose golden DOES match.
        other = run / "other-golden.jsonl"
        other.write_text('{"id": "c0", "turns": []}\n', encoding="utf-8")
        _write(run / "golden-single_turn/run.json",
               {"golden_file": str(other), "sample_seed": 11, "limit": 200})
    return run


def _gate(run: Path, *, allow_missing: bool = False) -> tuple[int, dict]:
    """Run the CLI exactly as an operator does, then read back ``gate.json``."""
    argv = ["--run", str(run)] + (["--allow-missing"] if allow_missing else [])
    code = rc.main(argv)
    saved = json.loads((run / "gate.json").read_text(encoding="utf-8"))
    return code, saved


# ── the three cases the task names ──────────────────────────────────────────


class TestVerdict:
    def test_every_gate_met_is_ready_and_exit_zero(self, tmp_path: Path):
        code, gate = _gate(_evidence(tmp_path))
        assert (code, gate["verdict"]) == (0, "READY")
        assert gate["failed"] == 0 and gate["not_checkable"] == 0
        assert gate["passed"] == gate["gates_total"] > 0
        assert gate["reasons"] == []

    def test_a_breached_ceiling_fails_and_names_the_metric(self, tmp_path: Path):
        run = _evidence(tmp_path, golden_multiturn=_scores({"leaks": 1}))
        code, gate = _gate(run)
        assert (code, gate["verdict"], gate["exit_code"]) == (1, "NOT READY", 1)
        breached = [r for r in gate["rows"] if r["status"] == rc.FAIL]
        assert [(r["report"], r["metric"], r["observed"]) for r in breached] == [
            ("golden_multiturn", "leaks", 1)]
        assert "golden_multiturn.leaks = 1 (needs <= 0)" in gate["reasons"][0]

    def test_a_breached_floor_fails(self, tmp_path: Path):
        run = _evidence(tmp_path,
                        golden_single_turn=_scores({"verdict_accuracy": 0.91}))
        code, gate = _gate(run)
        assert code == 1
        breached = {(r["report"], r["metric"]) for r in gate["rows"]
                    if r["status"] == rc.FAIL}
        # One payload backs the headline AND `by_kind`, while the refusal cohort
        # carries its own (GOOD_EXCL_QA); the three floors differ (0.92 / 0.9656 /
        # 0.80), so 0.91 breaches the headline alone — which is what per-subset
        # floors are for.
        assert breached == {("golden_single_turn", "verdict_accuracy")}
        # 0.92 is a floor, not a target: exactly at the floor still passes.
        code_at_floor, _ = _gate(_evidence(
            tmp_path / "at-floor", golden_single_turn=_scores({"verdict_accuracy": 0.92})))
        assert code_at_floor == 0

    def test_a_missing_report_fails_until_allow_missing_is_given(self, tmp_path: Path):
        run = _evidence(tmp_path, golden_multiturn=None)
        code, gate = _gate(run)
        assert (code, gate["verdict"]) == (1, "NOT READY")
        assert gate["missing_reports"] == ["golden-multiturn/scores.json"]
        # One absent file blocks EVERY section that reads it: multiturn overall
        # (4) + its dialog (3).
        assert gate["not_checkable"] == 7
        assert gate["failed"] == 0                  # nothing was WRONG, just absent
        assert "not checkable" in " ".join(gate["reasons"])

        allowed_code, allowed = _gate(run, allow_missing=True)
        assert (allowed_code, allowed["verdict"]) == (0, "READY")
        # The gap stays visible in the evidence even when it is forgiven.
        assert allowed["not_checkable"] == 7
        assert allowed["missing_reports"] == ["golden-multiturn/scores.json"]
        assert allowed["allow_missing"] is True


# ── "not checkable" is a third state, never a pass ──────────────────────────


class TestNotCheckableIsNotAPass:
    @pytest.mark.parametrize("observed, why", [
        (None, "null (an empty sample, e.g. no answered turn to measure)"),
        ("1.0", "a string rather than a number"),
        (True, "a boolean — True would compare as 1 and pass silently"),
    ])
    def test_an_ungradable_observation_is_not_checkable(self, tmp_path: Path,
                                                        observed, why):
        run = _evidence(tmp_path / str(hash(why)),
                        golden_single_turn=_scores(
                            {"citation_present_on_answered": observed}))
        code, gate = _gate(run)
        row = next(r for r in gate["rows"]
                   if r["metric"] == "citation_present_on_answered"
                   and r["report"] == "golden_single_turn")
        assert row["status"] == rc.NOT_CHECKABLE, why
        assert code == 1

    def test_a_report_without_the_metric_is_not_checkable(self, tmp_path: Path):
        thin = _scores()
        thin["overall"].pop("leaks")
        run = _evidence(tmp_path, kb_smoke=thin)
        _, gate = _gate(run)
        row = next(r for r in gate["rows"] if r["report"] == "kb_smoke")
        assert (row["status"], row["detail"]) == (
            rc.NOT_CHECKABLE, "report does not carry this metric")

    def test_allow_missing_cannot_certify_a_run_that_measured_nothing(
            self, tmp_path: Path):
        """The silent-wrong this gate exists to prevent: an empty evidence dir
        reported as READY because every gate was 'forgiven'."""
        empty = tmp_path / "empty"
        empty.mkdir()
        code, gate = _gate(empty, allow_missing=True)
        assert (code, gate["verdict"]) == (1, "NOT READY")
        assert gate["passed"] == 0
        assert "nothing to certify" in gate["reasons"][-1]

    def test_an_absent_run_dir_cannot_start(self, tmp_path: Path):
        """Exit 2, not 1: nothing ran, so there is no verdict to report."""
        assert rc.main(["--run", str(tmp_path / "nope")]) == 2
        assert rc.main(["--run", str(tmp_path / "nope"), "--allow-missing"]) == 2

    def test_a_scores_file_that_is_not_json_is_not_checkable(self, tmp_path: Path):
        run = _evidence(tmp_path)
        (run / "kb-smoke-scores.json").write_text("{truncated", encoding="utf-8")
        code, gate = _gate(run)
        assert code == 1
        assert gate["missing_reports"] == ["kb-smoke-scores.json"]


# ── the threshold file itself ───────────────────────────────────────────────


class TestThresholdFile:
    def test_a_key_without_a_min_or_max_suffix_fails_loud(self, tmp_path: Path):
        """A mistyped gate that is silently ignored is worse than no gate."""
        bad = tmp_path / "thresholds.yaml"
        bad.write_text(
            "version: 1\nreports:\n  r:\n    path: s.json\n    metrics_at: overall\n"
            "gates:\n  r:\n    verdict_accuracy: 0.8\n", encoding="utf-8")
        with pytest.raises(rc.ThresholdError, match="neither '_max'"):
            rc.load_thresholds(bad)
        run = _evidence(tmp_path)
        assert rc.main(["--run", str(run), "--thresholds", str(bad)]) == 2

    def test_a_gate_section_with_no_report_fails_loud(self, tmp_path: Path):
        bad = tmp_path / "orphan.yaml"
        bad.write_text(
            "version: 1\nreports:\n  r:\n    path: s.json\n    metrics_at: overall\n"
            "gates:\n  typo:\n    leaks_max: 0\n", encoding="utf-8")
        with pytest.raises(rc.ThresholdError, match="no entry under 'reports:'"):
            rc.load_thresholds(bad)

    def test_a_missing_threshold_file_fails_loud(self, tmp_path: Path):
        with pytest.raises(rc.ThresholdError, match="thresholds file missing"):
            rc.load_thresholds(tmp_path / "absent.yaml")

    def test_the_shipped_file_is_honoured_as_written(self):
        shipped = rc.load_thresholds()
        assert shipped["version"] == 1
        for section, limits in shipped["gates"].items():
            spec = shipped["reports"][section]
            assert spec["path"] and spec["metrics_at"], section
            assert not Path(str(spec["path"])).is_absolute(), section
            for key, limit in (limits or {}).items():
                metric, suffix = rc.classify_limit(key)
                assert metric and suffix in (rc.CEILING_SUFFIX, rc.FLOOR_SUFFIX)
                assert isinstance(limit, (int, float)) and not isinstance(limit, bool)

    def test_every_informational_entry_carries_a_reason(self):
        """An informational metric with no reason is a number nobody can act on."""
        shipped = rc.load_thresholds()
        for section, entries in (shipped.get("informational") or {}).items():
            for metric, reason in (entries or {}).items():
                assert str(reason).strip(), f"{section}.{metric} has no reason"

    def test_informational_metrics_never_gate(self, tmp_path: Path):
        """Tanking every informational number must not move the verdict."""
        shipped = rc.load_thresholds()
        info = {metric for entries in (shipped.get("informational") or {}).values()
                for metric in (entries or {})}
        assert "verdict_accuracy_lenient" in info
        wrecked = {metric: 0.0 for metric in info}
        run = _evidence(tmp_path, golden_single_turn=_scores(wrecked, wrecked),
                        golden_multiturn=_scores(wrecked, wrecked))
        code, gate = _gate(run)
        assert (code, gate["verdict"]) == (0, "READY")
        reported = {(r["report"], r["metric"]) for r in gate["informational"]}
        assert ("golden_single_turn", "verdict_accuracy_lenient") in reported

    def test_the_shipped_gate_declares_the_r1_metric(self):
        """R-1: an infrastructure fault must never be reported as 'no document'.

        The ceiling is declared for both golden lanes. ``kb_golden_score`` does
        not emit ``infra_status_rate`` yet, so the gate reports NOT_CHECKABLE for
        it today — fail-loud is the point; deleting the gate would hide R-1.
        """
        gates = rc.load_thresholds()["gates"]
        declared = {section for section, limits in gates.items()
                    if "infra_status_rate_max" in (limits or {})}
        assert declared == {"golden_single_turn", "golden_multiturn"}
        assert gates["golden_single_turn"]["infra_status_rate_max"] == 0.05

    def test_the_shipped_limits_match_the_live_step_copy(self):
        """Drift guard: the live ``golden`` step still owns its own
        ``THRESHOLDS`` dict, so the two must agree metric by metric."""
        single = rc.load_thresholds()["gates"]["golden_single_turn"]
        for key in ("verdict_accuracy_min", "leaks_max",
                    "citation_present_on_answered_min"):
            assert single[key] == steps.THRESHOLDS[key], key

    def test_the_multiturn_floor_is_pinned_to_the_step_s_per_lane_copy(self):
        """OQ-8 gave the two lanes DIFFERENT strict floors, so the step grew a
        per-lane override. RED when one of the two copies moves alone."""
        gates = rc.load_thresholds()["gates"]
        by_lane = steps.THRESHOLDS["verdict_accuracy_min_by_lane"]
        assert gates["golden_multiturn"]["verdict_accuracy_min"] == by_lane["multiturn"]
        assert by_lane["multiturn"] != steps.THRESHOLDS["verdict_accuracy_min"], \
            "a per-lane entry equal to the headline is dead data"


class TestWave3Gates:
    """T-18 / R-17: B's OQ-7 + OQ-8 decisions, as DATA in the shipped file.

    These are not "numbers that happen to be there": each was decided by B on
    2026-10-19 and recorded in the spec §Verification table, so a silent edit is
    a governance problem, not a tuning one. RED when a limit is relaxed or a
    declared report disappears.
    """

    #: ``report -> {metric: limit}`` exactly as B approved it (OQ-8).
    APPROVED = {
        "golden_single_turn": {"verdict_accuracy_min": 0.92, "leaks_max": 0},
        # kb-v2-port OQ-9 (B 2026-10-21): v2 − 1 point replaces 0.98; R-8 adds the
        # number-grounding gate on the same cohort.
        "golden_single_turn_excl_qa": {"verdict_accuracy_min": 0.9656,
                                       "fabricated_number_max": 0},
        "golden_single_turn_paraphrase": {"verdict_accuracy_min": 0.80},
        "golden_multiturn": {"verdict_accuracy_min": 0.88, "leaks_max": 0},
        "tool_calc": {"calc_accuracy_min": 1.0, "fabricated_number_max": 0},
        "feedback_regression": {"case_pass_rate_min": 0.90, "regressed_cases_max": 0},
    }

    def test_every_approved_limit_is_in_the_shipped_file(self):
        gates = rc.load_thresholds()["gates"]
        for section, limits in self.APPROVED.items():
            assert section in gates, f"{section} is no longer gated"
            for key, limit in limits.items():
                assert gates[section][key] == limit, f"{section}.{key}"

    @pytest.mark.parametrize("section, path, metrics_at", [
        ("golden_single_turn_excl_qa", "golden-single_turn/scores.json",
         "excl_qa_sheet"),
        ("golden_single_turn_paraphrase", "golden-single_turn/scores.json",
         "by_kind.paraphrase"),
        ("feedback_regression", "feedback-regression-scores.json", "overall"),
        ("tool_calc", "tool-calc-scores.json", "overall"),
    ])
    def test_each_new_report_names_where_its_numbers_live(self, section, path,
                                                          metrics_at):
        """The nesting of a report is stated ONCE, per report — a gate that
        guessed its own path would read ``None`` and pass as NOT_CHECKABLE."""
        spec = rc.load_thresholds()["reports"][section]
        assert (spec["path"], spec["metrics_at"]) == (path, metrics_at)

    def test_the_dialog_gate_reads_the_split_metric(self):
        """OQ-7: ``body_voice_hard`` is informational, the split one gates."""
        shipped = rc.load_thresholds()
        for section in ("golden_single_turn_dialog", "golden_multiturn_dialog"):
            limits = shipped["gates"][section]
            assert limits["body_voice_hard_excl_third_person_max"] == 0
            assert "body_voice_hard_max" not in limits
            assert "body_voice_hard" in shipped["informational"][section]
            assert "wrong_pronoun_third_person" in shipped["informational"][section]

    def test_the_gated_dialog_metric_is_the_one_the_scorer_emits(self):
        """Boundary: the gate's metric name must exist in ``kb_golden_dialog``'s
        own THRESHOLDS, or the gate reads a key nothing writes."""
        from services.runtime.ai.eval import kb_golden_dialog as dlg

        gated = rc.load_thresholds()["gates"]["golden_single_turn_dialog"]
        for key in gated:
            metric, _suffix = rc.classify_limit(key)
            assert metric in dlg.THRESHOLDS or metric in ("artefact_labels",), metric

    def test_lane_b_is_informational_not_gated(self):
        """OQ-18: tracked, never able to fail or pass the run (n=17)."""
        shipped = rc.load_thresholds()
        info = shipped["informational"]["feedback_regression"]
        assert {"lane_b_turns_replayed", "lane_b_case_pass_rate"} <= set(info)
        assert not [k for k in shipped["gates"]["feedback_regression"]
                    if k.startswith("lane_b_")]

    def test_a_missing_new_report_is_not_checkable_not_a_pass(self, tmp_path: Path):
        """The new lanes are declared BEFORE every environment runs them, so the
        honest outcome on a run dir without them is NOT_CHECKABLE — the same
        fail-loud the R-1 metric uses. Silently passing would certify a release
        on arithmetic nobody measured."""
        run = _evidence(tmp_path, tool_calc=None, feedback_regression=None)
        code, gate = _gate(run)
        blocked = {(r["report"], r["metric"]) for r in gate["rows"]
                   if r["status"] == rc.NOT_CHECKABLE}
        assert ("tool_calc", "calc_accuracy") in blocked
        assert ("feedback_regression", "case_pass_rate") in blocked
        assert code == 1
        assert "feedback-regression-scores.json" in gate["missing_reports"]
        assert "tool-calc-scores.json" in gate["missing_reports"]

    def test_the_new_lanes_pass_the_gate_once_they_are_measured(self, tmp_path: Path):
        """The shape the two lanes actually wrote (T-18 handoff records the runs):
        tool_calc 25/25 + 0 fabricated, feedback lane A at its floor."""
        run = _evidence(tmp_path)
        _, gate = _gate(run)
        rows = {(r["report"], r["metric"]): r["status"] for r in gate["rows"]}
        assert rows[("tool_calc", "calc_accuracy")] == rc.PASS
        assert rows[("feedback_regression", "regressed_cases")] == rc.PASS

    def test_the_refusal_cohort_floor_is_v2_minus_one_point(self, tmp_path: Path):
        """kb-v2-port OQ-9: the floor is min(v2 seed 11, v2 seed 23) − 0.01, read from
        the SAME file's `parity:` baseline so the two copies cannot drift. RED if it
        goes back to 0.98 (which fails v2's own 0.9756) or drifts from the parity
        data. v2's seed-23 value itself must pass; one point under it must not."""
        shipped = rc.load_thresholds()
        floor = shipped["gates"]["golden_single_turn_excl_qa"]["verdict_accuracy_min"]
        base = shipped["parity"]["baselines"][0]["seeds"]
        v2 = [base[s]["golden_single_turn_excl_qa.verdict_accuracy"] for s in base]
        assert floor == round(min(v2) - shipped["parity"]["tolerance"], 4) == 0.9656
        passing, _ = _gate(_evidence(
            tmp_path / "v2", golden_single_turn=_scores(excl_qa={"verdict_accuracy": 0.9756})))
        failing, gate = _gate(_evidence(
            tmp_path / "under", golden_single_turn=_scores(excl_qa={"verdict_accuracy": 0.9655})))
        assert (passing, failing) == (0, 1)
        assert ("golden_single_turn_excl_qa", "verdict_accuracy") in {
            (r["report"], r["metric"]) for r in gate["rows"] if r["status"] == rc.FAIL}

    def test_a_fabricated_figure_in_the_refusal_cohort_fails(self, tmp_path: Path):
        """R-8: one figure tracing to no source in excl_qa_sheet blocks the release;
        the same count over ALL turns stays informational (v2 measured 163/159)."""
        code, gate = _gate(_evidence(
            tmp_path, golden_single_turn=_scores(
                overall={"fabricated_number": 160}, excl_qa={"fabricated_number": 1})))
        assert code == 1
        failed = {(r["report"], r["metric"]) for r in gate["rows"] if r["status"] == rc.FAIL}
        assert failed == {("golden_single_turn_excl_qa", "fabricated_number")}
        info = {(r["report"], r["metric"]) for r in gate["informational"]}
        assert ("golden_single_turn", "fabricated_number") in info

    def test_a_feedback_run_with_no_baseline_cannot_certify_no_regression(
            self, tmp_path: Path):
        """``regressed_cases: null`` is "nothing was compared", never zero."""
        run = _evidence(tmp_path)
        _write(run / "feedback-regression-scores.json",
               {"overall": {"case_pass_rate": 1.0, "regressed_cases": None}})
        _, gate = _gate(run)
        row = next(r for r in gate["rows"]
                   if (r["report"], r["metric"]) == ("feedback_regression",
                                                     "regressed_cases"))
        assert row["status"] == rc.NOT_CHECKABLE
        assert row["detail"] == "observed value is null / not a number"


# ── the evidence the operator attaches ──────────────────────────────────────


class TestEvidence:
    def test_the_markdown_report_shows_every_row_and_the_verdict(self, tmp_path: Path):
        run = _evidence(tmp_path, golden_multiturn=_scores({"leaks": 2}))
        rc.main(["--run", str(run)])
        text = (run / "gate.md").read_text(encoding="utf-8")
        assert text.startswith("# KB release gate — NOT READY")
        assert "`golden_multiturn` | `leaks` | 2 | `<= 0` | **FAIL**" in text
        assert "## Informational (never gates)" in text
        assert "`verdict_accuracy_lenient`" in text
        # The gate file + version are on the page: an operator reading the
        # evidence can tell WHICH limits produced this verdict.
        assert "thresholds.yaml" in text and "version 1" in text
