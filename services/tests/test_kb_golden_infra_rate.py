"""R-1 × R-15 — ``infra_status_rate`` in the golden scorer's aggregates (T-10, J3).

Slice 1-G shipped the declarative release gate with ``infra_status_rate_max: 0.05``
for both golden lanes, but nothing produced the metric: the gate therefore reported
``NOT_CHECKABLE`` and the R-1 number — "how many turns did OUR harness lose?" — was
not gated at all (``kb-harness-hardening-stage-1-G-done.md`` §7.1). This closes that
loop at the SCORER, which is the only place that sees the per-turn verdicts.

What is pinned here:

* the rate counts EXACTLY the ``infra_error`` verdict — an ``abstained`` refusal
  ("no document says so") and a ``verify_failed`` answer are quality outcomes, not
  outages, and folding them in would hide the very distinction R-1 created;
* a clean run reports ``0.0``, not ``None``: a number the gate can compare is the
  whole point — ``None`` would read as "not checkable" again;
* BOTH headline sections carry it (``overall`` and ``excl_qa_sheet``), like every
  other aggregate, so the answer-key exclusion cannot lose the metric;
* the vocabulary comes from the migration that owns it, not a literal in the eval;
* and, across the module boundary, the shipped gate now MEASURES the metric
  (``PASS``/``FAIL``) instead of refusing to grade it.

No model, no network, no DB: the scorer is a pure function of the run's rows.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval import kb_release_check as rc
from services.runtime.migrations.kb_harness_hardening import INFRA_ERROR

# ── helpers ─────────────────────────────────────────────────────────────────


def _row(verdict: str, **kw) -> dict:
    """One scored turn, reduced to the keys :func:`scorer.aggregate` reads."""
    base = {
        "verdict": verdict, "expected_verdict": "answered",
        "verdict_match": verdict == "answered", "verdict_ok": verdict == "answered",
        "answered": verdict == "answered",
        "key_facts_total": 0, "key_facts_recall": None, "citation_present": False,
        "citation_missing_on_answer": False, "similarity": None,
        "language_vi": True, "tone_score": None, "tone_score_raw": None,
        "leak": False, "error": None, "latency_s": 1.0,
        "answered_from_qa_sheet": False,
    }
    base.update(kw)
    return base


def _golden(turns: int, *, qa_sourced: tuple[int, ...] | None = None) -> list[dict]:
    """``turns`` single-turn cases.

    A case in ``qa_sourced`` carries a Q&A-workbook ``reference_answer``, which
    since OQ-23 (B 2026-10-20) is what puts a turn OUTSIDE ``excl_qa_sheet`` —
    membership is a property of the question, not of what the reply cited. Default:
    every case is workbook-sourced, as the generated corpus is.
    """
    sourced = range(turns) if qa_sourced is None else qa_sourced
    return [
        {"id": f"c{i}", "kind": "direct", "tenant": "long_chau", "category": "Nghỉ phép",
         "turns": [{"user": f"q{i}", "expect": {"verdict": "answered",
                                                "reference_answer":
                                                    "12 ngày phép" if i in sourced
                                                    else "",
                                                "key_facts": [], "must_not": [],
                                                "accept": []}}]}
        for i in range(turns)
    ]


def _observed(verdict: str, *, qa_sheet: bool = False) -> dict:
    title = "Câu hỏi chatbox" if qa_sheet else "Quy định nghỉ phép"
    return {"done": {"verdict": verdict, "reply": "Trả lời", "tier": "T2",
                     "citations": [{"title": title}]},
            "error": None, "rewrite": None, "tool_calls": [], "stream_text": "",
            "latency_s": 1.0}


class _NoSimilarity(scorer.Similarity):
    def __init__(self):  # noqa: D107 - test double, skips model loading
        self.available = False
        self.reason = "test: disabled"
        self._provider = None


class _NoTone(scorer.Tone):
    def __init__(self):  # noqa: D107 - test double
        self.available = False
        self._mod = None


# ── the metric itself ────────────────────────────────────────────────────────


class TestTheRateCountsOutages:
    def test_a_clean_run_reports_zero_rather_than_no_value(self):
        """``0.0`` is a gradeable observation; ``None`` is "not checkable" again."""
        agg = scorer.aggregate([_row("answered"), _row("answered")])
        assert agg["infra_status_rate"] == 0.0

    def test_the_rate_is_the_share_of_infra_error_turns(self):
        agg = scorer.aggregate([
            _row(INFRA_ERROR), _row("answered"), _row("answered"), _row("answered")])
        assert agg["infra_status_rate"] == 0.25
        # The outage did NOT get counted as an answer.
        assert agg["answered_share"] == 0.75

    def test_a_refusal_or_a_failed_verification_is_not_an_outage(self):
        """R-1's whole point: ``abstained`` says "no document says so" and
        ``verify_failed`` says "we could not prove it" — neither is OUR downtime."""
        agg = scorer.aggregate([
            _row("abstained"), _row("verify_failed"), _row("needs_clarify"),
            _row("needs_scope"), _row("error")])
        assert agg["infra_status_rate"] == 0.0

    def test_every_turn_lost_reads_as_a_total_outage(self):
        assert scorer.aggregate([_row(INFRA_ERROR)])["infra_status_rate"] == 1.0

    def test_the_verdict_label_is_the_migrations_vocabulary(self):
        """Not a literal in the eval: the value the answer path writes into
        ``kb_message.verdict`` is owned by the migration that widened the CHECK."""
        assert INFRA_ERROR == "infra_error"
        assert scorer.aggregate([_row("infra_error")])["infra_status_rate"] == 1.0

    def test_an_empty_run_is_still_the_empty_report(self):
        """Unchanged contract: no rows ⇒ no metrics at all (the gate then reads
        NOT_CHECKABLE, which is correct — nothing ran)."""
        assert scorer.aggregate([]) == {"turns": 0}


class TestBothHeadlineSections:
    def test_overall_and_excl_qa_sheet_both_carry_the_rate(self):
        """An outage is independent of the answer-key cohort, so excluding
        workbook-sourced turns must not lose the metric.

        Since OQ-23 the cohort is decided by the QUESTION: ``c1`` is the only case
        built from a workbook row, so it is the one dropped — regardless of what
        any of the three replies cited.
        """
        golden = _golden(3, qa_sourced=(1,))
        results = [
            {"id": "c0", "turns": [{"index": 0, "user": "q0",
                                    **_observed(INFRA_ERROR)}]},
            {"id": "c1", "turns": [{"index": 0, "user": "q1",
                                    **_observed("answered", qa_sheet=True)}]},
            {"id": "c2", "turns": [{"index": 0, "user": "q2",
                                    **_observed("answered")}]},
        ]
        out = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                               tone=_NoTone())
        assert out["turns_scored"] == 3
        assert out["overall"]["infra_status_rate"] == round(1 / 3, 4)
        # Dropping the workbook-sourced turn leaves 1 outage out of 2 turns.
        assert out["excl_qa_sheet"]["turns"] == 2
        assert out["excl_qa_sheet"]["infra_status_rate"] == 0.5
        # The per-kind/per-tenant breakdowns come from the same aggregate.
        assert out["by_kind"]["direct"]["infra_status_rate"] == round(1 / 3, 4)


# ── the boundary: the shipped release gate can now grade it ──────────────────


class TestTheReleaseGateMeasuresIt:
    """Both sides of the contract read at once (§8.5): the scorer writes
    ``overall.infra_status_rate`` and ``thresholds.yaml`` limits
    ``infra_status_rate_max`` at the SAME ``metrics_at`` path."""

    @staticmethod
    def _run_dir(tmp_path: Path, rows: list[dict]) -> Path:
        report = scorer.score_run(
            _golden(len(rows)),
            [{"id": f"c{i}", "turns": [{"index": 0, "user": f"q{i}", **observed}]}
             for i, observed in enumerate(rows)],
            similarity=_NoSimilarity(), tone=_NoTone())
        lane = tmp_path / "golden-single_turn"
        lane.mkdir(parents=True)
        (lane / "scores.json").write_text(
            json.dumps(report, ensure_ascii=False), encoding="utf-8")
        return tmp_path

    def _row_for(self, run_dir: Path) -> dict:
        gate = rc.evaluate_gate(run_dir, rc.load_thresholds())
        return next(r for r in gate["rows"]
                    if r["report"] == "golden_single_turn"
                    and r["metric"] == "infra_status_rate")

    def test_the_metric_the_gate_names_is_the_one_the_scorer_emits(self):
        gates = rc.load_thresholds()["gates"]["golden_single_turn"]
        assert "infra_status_rate_max" in gates
        metric, _kind = rc.classify_limit("infra_status_rate_max")
        assert metric in scorer.aggregate([_row("answered")])

    def test_a_clean_run_is_graded_pass_not_not_checkable(self, tmp_path):
        row = self._row_for(self._run_dir(tmp_path, [_observed("answered")] * 20))
        assert row["observed"] == 0.0
        assert row["status"] == rc.PASS, row

    def test_an_outage_heavy_run_fails_the_gate_by_this_metric(self, tmp_path):
        rows = [_observed(INFRA_ERROR)] * 5 + [_observed("answered")] * 15
        run_dir = self._run_dir(tmp_path, rows)
        row = self._row_for(run_dir)
        assert row["observed"] == 0.25  # 5 of 20, limit 0.05
        assert row["status"] == rc.FAIL
        verdict = rc.gate_verdict(
            rc.evaluate_gate(run_dir, rc.load_thresholds()), allow_missing=True)
        assert verdict["verdict"] == "NOT READY"
        assert verdict["exit_code"] == 1
        assert any("infra_status_rate" in reason for reason in verdict["reasons"])
