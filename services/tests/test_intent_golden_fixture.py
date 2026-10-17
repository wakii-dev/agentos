"""The golden fixture's integrity, and the scorer's arithmetic.

The first block is the §7.3 guarantee made mechanical: the generator must stay
blind to the classifier. If someone later imports the router's thresholds into
the generator to "improve" the set, these tests go red — which is the whole
point, because a fixture written with knowledge of the thresholds measures
overfit instead of generalisation.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.ai.eval import intent_golden_generate as generator
from services.runtime.ai.eval import intent_golden_score as scorer

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "intent_golden"


def _rows(name: str) -> list[dict]:
    path = FIXTURE_DIR / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8")
            .splitlines() if line.strip()]


# ── the generator is blind to the classifier (§7.3) ──────────────────────────

_GENERATOR_SOURCE = Path(generator.__file__).read_text(encoding="utf-8")


def _import_targets(source: str) -> set[str]:
    """Every module the source actually imports (AST, not text matching).

    Scanning the raw text would also match the module's own docstring, which
    legitimately NAMES what it must not import.
    """
    import ast

    targets: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            targets.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            targets.add(node.module or "")
            targets.update(f"{node.module or ''}.{alias.name}"
                           for alias in node.names)
    return targets


#: Anything from the gateway's decision machinery. Importing any of it would
#: mean the set was written WITH knowledge of how it will be judged.
_FORBIDDEN_IMPORTS = (
    "services.runtime.intent",
    "services.runtime.ai.kb_answer_router",
    "services.runtime.ai.llm_decision",
    "services.runtime.ai.eval.intent_golden_run",
    "services.runtime.ai.eval.intent_golden_score",
)


@pytest.mark.parametrize("needle", _FORBIDDEN_IMPORTS)
def test_the_generator_does_not_import_the_classifier(needle):
    imported = _import_targets(_GENERATOR_SOURCE)
    offenders = [target for target in imported
                 if target == needle or target.startswith(needle + ".")]
    assert offenders == [], (
        f"the golden generator must not import {needle!r} — §7.3 requires the "
        "set to be written without seeing the router/prompt/policy")



def test_the_generator_does_not_embed_the_routing_thresholds():
    """The tau/margin numbers are the classifier's policy. A generator that
    knows them can write sentences that sit just inside them."""
    for literal in ("0.82", "0.88", "tau_route", "margin_clarify",
                    "t1_min_prob", "tau_short_circuit"):
        assert literal not in _GENERATOR_SOURCE


def test_the_generator_does_not_embed_the_informational_marker_set():
    """The deterministic "asks how" markers are what separates the two moods.
    Handing them to the generator would be dictating the answer key."""
    from services.runtime.ai.kb_answer_router import _INFORMATIONAL

    leaked = [marker for marker in _INFORMATIONAL
              if f'"{marker}"' in _GENERATOR_SOURCE]
    assert leaked == []


def test_the_generator_does_not_know_the_symbol_prompt():
    from services.runtime.intent import decision

    assert decision._SYSTEM_CHOICE not in _GENERATOR_SOURCE


# ── the sets themselves ──────────────────────────────────────────────────────

def test_the_golden_set_meets_the_size_floor():
    """T-15: ≥ 300 sentences."""
    assert len(_rows("golden")) >= 300


def test_the_heldout_set_meets_the_size_floor():
    """SDD 3.10: ≥ 120 held-out sentences."""
    assert len(_rows("heldout")) >= 120


def test_every_label_has_enough_golden_sentences():
    """SDD 3.10: ≥ 20 per label, so a per-label confusion cell means something."""
    counts: dict[str, int] = {}
    for row in _rows("golden"):
        counts[row["label"]] = counts.get(row["label"], 0) + 1
    thin = {label: n for label, n in counts.items() if n < 20}
    assert thin == {}, f"labels with too few golden sentences: {thin}"


def test_the_three_sets_are_disjoint():
    """Seeding the corpus with a test sentence is training on the test set."""
    seed = {row["text"].lower() for row in _rows("seed")}
    golden = {row["text"].lower() for row in _rows("golden")}
    heldout = {row["text"].lower() for row in _rows("heldout")}
    assert seed & golden == set()
    assert seed & heldout == set()
    assert golden & heldout == set()


def test_every_row_has_the_shape_the_runner_expects():
    for name in ("seed", "golden", "heldout"):
        for row in _rows(name):
            assert {"id", "tenant_id", "text", "label"} <= set(row)
            assert row["text"].strip()
            assert row["tenant_id"] == generator.TENANT


def test_every_label_is_a_valid_label_in_the_grammar():
    from services.runtime.intent.labels import is_valid_label

    for name in ("seed", "golden", "heldout"):
        for row in _rows(name):
            assert is_valid_label(row["label"]), row


def test_ids_are_unique_within_each_set():
    for name in ("seed", "golden", "heldout"):
        ids = [row["id"] for row in _rows(name)]
        assert len(ids) == len(set(ids))


_PII = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+"),
    re.compile(r"(?:\+?84|0)\d{9,10}"),
    re.compile(r"\b\d{9,}\b"),
)


def test_the_fixture_is_pii_clean():
    """It is tracked in git, so this runs as a gate and not as a hope."""
    offenders = []
    for name in ("seed", "golden", "heldout"):
        for row in _rows(name):
            if any(pattern.search(row["text"]) for pattern in _PII):
                offenders.append((name, row["id"], row["text"]))
    assert offenders == []


def test_the_manifest_records_how_the_set_was_made():
    manifest = json.loads((FIXTURE_DIR / "manifest.json")
                          .read_text(encoding="utf-8"))
    assert manifest["model"]
    assert manifest["prompt_digest"] == generator.prompt_digest()
    assert "independence" in manifest


# ── the scorer ───────────────────────────────────────────────────────────────

def _row(expected, predicted, decision="route", outcome="plan", **extra):
    base = {"id": "x", "expected_label": expected, "predicted_label": predicted,
            "decision": decision, "outcome": outcome, "latency_s": 0.01,
            "expected": {"decision": "route", "wants_action": True},
            "t0_top": [], "t1": None, "error": ""}
    base.update(extra)
    return base


def test_a_correct_route_scores():
    report = scorer.evaluate([_row("kb:hr", "kb:hr")])
    assert report["strict_accuracy"] == 1.0
    assert report["wrong_route"] == 0.0


def test_a_wrong_route_is_counted_twice_over():
    report = scorer.evaluate([_row("workflow:a", "workflow:b")])
    assert report["strict_accuracy"] == 0.0
    assert report["wrong_route"] == 1.0
    assert report["wrong_route_effectful"] == 1.0


def test_a_fallback_to_the_kb_cascade_is_right_for_a_question():
    report = scorer.evaluate([_row("kb:hr", "kb:hr", decision="fallback")])
    assert report["strict_accuracy"] == 1.0


def test_eliciting_a_required_input_with_the_right_label_is_not_a_miss():
    """Designed behaviour (SDD 3.8): the label was right and the gateway asked
    for a value it must not invent. Reported separately as ``elicited_rate``."""
    report = scorer.evaluate([_row("action:knowledge.search",
                                   "action:knowledge.search",
                                   decision="missing", outcome="clarify")])
    assert report["strict_accuracy"] == 1.0
    assert report["elicited_rate"] == 1.0
    assert report["clarify_rate"] == 1.0


def test_eliciting_with_the_WRONG_label_is_still_a_miss():
    report = scorer.evaluate([_row("workflow:a", "skill:extractor",
                                   decision="missing", outcome="clarify")])
    assert report["strict_accuracy"] == 0.0


def test_an_unnecessary_clarify_is_a_miss():
    report = scorer.evaluate([_row("kb:hr", "kb:hr", decision="clarify",
                                   outcome="clarify", reason="low_confidence")])
    assert report["strict_accuracy"] == 0.0
    assert report["by_cause"] == {"clarify:low_confidence": 1}


def test_an_rbac_leak_is_detected_from_the_candidates():
    """The security metric: a label outside ``allowed_labels`` must never be
    scored, so seeing one in ``t0_top`` is a leak regardless of the verdict."""
    rows = [_row("kb:hr", "kb:hr",
                 t0_top=[{"label": "workflow:wf_secret", "score": 0.99}])]
    report = scorer.evaluate(rows, {"allowed_labels": ["kb:hr"]})
    assert report["rbac_leak"] == 1.0
    assert report["rbac_leak_examples"][0]["label"] == "workflow:wf_secret"


def test_a_below_tau_fallback_is_grouped_apart_from_a_mood_error():
    """They need fixes at different layers, so they must not share a bucket."""
    report = scorer.evaluate([_row("workflow:a", "kb:default",
                                   decision="fallback")])
    assert report["by_cause"] == {"fallback_below_tau": 1}


def test_an_exception_during_a_turn_is_reported_not_swallowed():
    report = scorer.evaluate([_row("kb:hr", "", error="RuntimeError: boom")])
    assert report["errors"] == 1
    assert report["by_cause"] == {"exception": 1}


def test_thresholds_fail_the_run_when_accuracy_is_short():
    ok, failures = scorer.meets_thresholds(
        {"strict_accuracy": 0.90, "wrong_route": 0.0,
         "wrong_route_effectful": 0.0, "rbac_leak": 0.0, "ece_t1": 0.0})
    assert ok is False
    assert any("strict_accuracy" in failure for failure in failures)


def test_thresholds_fail_the_run_on_a_single_rbac_leak():
    ok, failures = scorer.meets_thresholds(
        {"strict_accuracy": 1.0, "wrong_route": 0.0,
         "wrong_route_effectful": 0.0, "rbac_leak": 0.001, "ece_t1": 0.0})
    assert ok is False
    assert any("rbac_leak" in failure for failure in failures)


def test_the_gate_numbers_are_the_ones_r14_specifies():
    """RED if a threshold is quietly relaxed to make a run pass."""
    assert scorer.DEFAULT_THRESHOLDS["strict_accuracy"] == 0.95
    assert scorer.DEFAULT_THRESHOLDS["wrong_route"] == 0.02
    assert scorer.DEFAULT_THRESHOLDS["wrong_route_effectful"] == 0.0
    assert scorer.DEFAULT_THRESHOLDS["rbac_leak"] == 0.0
    assert scorer.DEFAULT_THRESHOLDS["ece_t1"] == 0.05


def test_a_perfect_run_passes():
    ok, failures = scorer.meets_thresholds(
        {"strict_accuracy": 1.0, "wrong_route": 0.0,
         "wrong_route_effectful": 0.0, "rbac_leak": 0.0, "ece_t1": 0.0})
    assert (ok, failures) == (True, [])


# ── calibration arithmetic ───────────────────────────────────────────────────

def test_a_perfectly_calibrated_readout_has_zero_ece():
    pairs = [(0.5, True), (0.5, False)]
    assert scorer.expected_calibration_error(pairs) == pytest.approx(0.0, abs=1e-9)


def test_an_overconfident_readout_has_a_large_ece():
    pairs = [(0.99, False)] * 10
    assert scorer.expected_calibration_error(pairs) > 0.9


def test_reliability_bins_only_report_populated_buckets():
    bins = scorer.reliability_bins([(0.95, True), (0.95, False)])
    assert len(bins) == 1
    assert bins[0]["n"] == 2
    assert bins[0]["accuracy"] == 0.5


def test_ece_of_nothing_is_zero_not_an_error():
    assert scorer.expected_calibration_error([]) == 0.0
