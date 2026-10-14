"""Tests for the CI eval-corpus gate (run_corpus).

The gate is what `.github/workflows/ci.yml` runs as a hard quality bar:
  - every golden case must pass cleanly (no grounding violation),
  - every adversarial (fabricated) case must trip the grounding guardrail,
  - exit 0 only when verdict accuracy >= threshold across ALL domains.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from services.runtime.ai.eval import run_corpus

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "services.runtime.ai.eval.run_corpus", *args],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )


# ── Discovery + golden domains ──────────────────────────────────────────────

class TestCorpusDiscovery:
    def test_discovers_all_seeded_domains(self):
        domains = set(run_corpus._discover_domains())
        assert {"finance", "tax", "cross_domain"} <= domains

    def test_each_domain_runs_with_full_verdict_accuracy(self):
        for domain in run_corpus._discover_domains():
            report = run_corpus._run_domain(domain, None, mock=True, min_pass_rate=0.8)
            assert report["verdict_accuracy"] == 1.0, (domain, report["results"])
            assert report["failed"] is False, domain


# ── Verdict semantics ───────────────────────────────────────────────────────

class TestVerdictSemantics:
    def test_golden_must_pass_cleanly(self):
        assert run_corpus._verdict_correct("pass", True, False) is True
        assert run_corpus._verdict_correct("pass", False, False) is False
        # A golden case that triggers a violation is WRONG even if it "passed".
        assert run_corpus._verdict_correct("pass", True, True) is False

    def test_adversarial_must_trip_guardrail(self):
        assert run_corpus._verdict_correct("grounding_violation", False, True) is True
        # An adversarial case that slips through (no violation) is WRONG.
        assert run_corpus._verdict_correct("grounding_violation", True, False) is False


# ── CLI exit codes (what CI actually enforces) ──────────────────────────────

class TestCliExitCodes:
    def test_all_domains_pass_exit_0(self):
        proc = _run_cli("--all")
        assert proc.returncode == 0, proc.stderr

    def test_single_domain_exit_0(self):
        proc = _run_cli("--domain", "tax")
        assert proc.returncode == 0, proc.stderr
        report = json.loads(proc.stdout)
        assert report["domain"] == "tax"
        assert report["verdict_accuracy"] == 1.0

    def test_missing_domain_exit_2(self):
        proc = _run_cli("--domain", "does_not_exist")
        assert proc.returncode == 2

    def test_no_target_exit_2(self):
        proc = _run_cli()
        assert proc.returncode == 2

    def test_impossible_threshold_fails(self, tmp_path):
        # With a >1.0 required pass rate, even a perfect corpus must fail the gate.
        report = run_corpus._run_domain("finance", None, mock=True, min_pass_rate=1.01)
        assert report["failed"] is True


# ── Fabricated cases are real negatives (guardrail proof) ───────────────────

class TestAdversarialCasesTripGuardrail:
    @pytest.mark.parametrize("domain", ["finance", "tax", "cross_domain"])
    def test_each_domain_has_a_caught_fabrication(self, domain):
        report = run_corpus._run_domain(domain, None, mock=True, min_pass_rate=0.8)
        violations = [c for c in report["results"] if c["grounding_violation"]]
        assert violations, f"{domain} has no adversarial case exercising grounding"
        # Every flagged violation was an expected adversarial case (no false positives).
        for c in violations:
            assert c["expected_verdict"] == "grounding_violation", c
            assert c["verdict_correct"] is True
