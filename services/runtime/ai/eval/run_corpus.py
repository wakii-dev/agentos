"""CI-runnable eval corpus runner.

Usage:
    python -m services.runtime.ai.eval.run_corpus --domain finance --feature r5_summary [--mock]
    python -m services.runtime.ai.eval.run_corpus --domain finance [--mock]
    python -m services.runtime.ai.eval.run_corpus --all                       # every domain
    python -m services.runtime.ai.eval.run_corpus --domain tax --no-mock      # real LLM

In --mock mode (default): replays the canned `mock_response` from each corpus
case — fully deterministic, suitable for the CI gate.

In --no-mock mode: calls the production narrative generator (`generate_narrative`)
with each case's fact-pack, so the same golden grounding/word-count/recommendation
checks run against live model output. Requires LLM credentials.

The grounded-narrative validator is auto-registered for every distinct feature
found in the corpus, so adding a new golden set needs no code change here.

Exit codes:
    0 — all gated domains passed (grounding_violation_rate == 0 AND pass_rate >= threshold)
    1 — a gated domain failed the quality bar
    2 — usage error (corpus dir/file missing, no cases)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .extraction_validators import extraction_grounding_validator
from .finance_validators import finance_narrative_validator as grounded_narrative_validator
from .harness import EvalCase, EvalHarness

CORPUS_DIR = Path(__file__).resolve().parents[3] / "tests" / "eval_corpus"

# Quality bar for the CI gate (overridable via --min-pass-rate).
DEFAULT_MIN_PASS_RATE = 0.8

# Sibling subdirs under eval_corpus/ that are NOT grounding-corpus domains.
# Their JSON has a different schema and is owned by a different gate (e.g.
# ``retrieval/`` holds recall@k golden sets consumed by run_retrieval_eval).
_NON_GROUNDING_SUBDIRS = {"retrieval"}


def _discover_domains() -> list[str]:
    """All domains that have at least one golden corpus file."""
    if not CORPUS_DIR.exists():
        return []
    return sorted(
        d.name for d in CORPUS_DIR.iterdir()
        if d.is_dir() and d.name not in _NON_GROUNDING_SUBDIRS and any(d.glob("*.json"))
    )


def _load_corpus(domain: str, feature: str | None) -> list[dict]:
    """Load corpus JSON files for domain, optionally filtered by feature."""
    domain_dir = CORPUS_DIR / domain
    if not domain_dir.exists():
        print(f"ERROR: corpus dir not found: {domain_dir}", file=sys.stderr)
        sys.exit(2)

    cases: list[dict] = []
    for f in sorted(domain_dir.glob("*.json")):
        if feature and feature not in f.stem:
            continue
        with open(f, encoding="utf-8") as fh:
            cases.extend(json.load(fh))
    return cases


def _build_harness(raw_cases: list[dict], domain: str) -> tuple[EvalHarness, dict[str, str]]:
    """Construct a harness with one validator auto-registered per feature."""
    harness = EvalHarness(domain=domain)

    # Extraction has a distinct structured-output verifier. Narrative features
    # retain their existing validator unchanged.
    for feat in sorted({raw["feature"] for raw in raw_cases}):
        validator = (
            extraction_grounding_validator
            if feat == "extract_fields"
            else grounded_narrative_validator
        )
        harness.add_validator(feat, validator)

    mock_responses: dict[str, Any] = {}
    for raw in raw_cases:
        case = EvalCase(
            case_id=raw["case_id"],
            domain=raw["domain"],
            feature=raw["feature"],
            input_payload=raw["input_payload"],
            expected=raw["expected"],
            fact_pack=raw.get("fact_pack"),
            description=raw.get("description", ""),
        )
        harness.add_case(case)
        if "mock_response" in raw:
            mock_responses[raw["case_id"]] = raw["mock_response"]

    return harness, mock_responses


def _real_llm_caller(case: EvalCase) -> str:
    """Generate a narrative from the case fact-pack via the production path."""
    if case.feature == "extract_fields":
        raise RuntimeError(
            "extract_fields corpus is deterministic replay only; use Kind E2E for the live op"
        )
    from ..narratives import generate_narrative

    result = generate_narrative(
        fact_pack=case.fact_pack or {},
        feature=case.feature,
        run_id=case.input_payload.get("run_id", f"eval_{case.case_id}"),
        step_id=case.case_id,
        tenant_id="synthetic",
        domain=case.domain,
    )
    return result.text


def _verdict_correct(expected_verdict: str, passed: bool, grounding_violation: bool) -> bool:
    """Does the actual outcome match the case's declared expected verdict?

    Golden cases (``expected_verdict == "pass"``) must pass cleanly with no
    grounding violation. Adversarial cases (``"grounding_violation"``) are
    negative tests — they are *correct* precisely when the grounding check
    catches the fabricated claim. So a corpus deliberately seeded with
    fabrications still scores 100% when the guardrail works as intended.
    """
    if expected_verdict == "grounding_violation":
        return grounding_violation is True
    # default: "pass"
    return passed is True and grounding_violation is False


def _run_domain(domain: str, feature: str | None, mock: bool, min_pass_rate: float) -> dict:
    """Run one domain's corpus. Returns the report dict (with a `failed` flag)."""
    raw_cases = _load_corpus(domain, feature)
    if not raw_cases:
        print(f"ERROR: no cases found for domain={domain} feature={feature}", file=sys.stderr)
        sys.exit(2)

    expected_verdicts = {r["case_id"]: r.get("expected_verdict", "pass") for r in raw_cases}
    harness, mock_responses = _build_harness(raw_cases, domain)

    if mock:
        missing = [r["case_id"] for r in raw_cases if "mock_response" not in r]
        if missing:
            print(f"ERROR: --mock requires mock_response on every case; missing: {missing}", file=sys.stderr)
            sys.exit(2)
        caller = lambda c: mock_responses.get(c.case_id, "")  # noqa: E731
    else:
        caller = _real_llm_caller

    results = harness.run(caller)
    summary = harness.summary(results)

    # Gate on verdict accuracy: each case is "correct" when its actual outcome
    # matches its declared expected verdict (golden→pass, adversarial→violation).
    correct = 0
    case_reports = []
    for r in results:
        ev = expected_verdicts.get(r.case_id, "pass")
        ok = _verdict_correct(ev, r.passed, r.grounding_violation)
        correct += 1 if ok else 0
        case_reports.append({
            "case_id": r.case_id, "expected_verdict": ev, "verdict_correct": ok,
            "passed": r.passed, "grounding_violation": r.grounding_violation,
            "score": r.score, "errors": r.errors,
        })

    total = summary["total"]
    accuracy = correct / total if total > 0 else 0.0
    failed = accuracy < min_pass_rate

    return {
        "domain": domain,
        "feature": feature,
        "summary": summary,
        "verdict_accuracy": round(accuracy, 4),
        "correct": correct,
        "failed": failed,
        "results": case_reports,
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Run eval corpus")
    parser.add_argument("--domain", default=None, help="single domain to run")
    parser.add_argument("--feature", default=None)
    parser.add_argument("--all", action="store_true", help="run every discovered domain")
    parser.add_argument("--mock", action="store_true", default=True)
    parser.add_argument("--no-mock", dest="mock", action="store_false")
    parser.add_argument("--min-pass-rate", type=float, default=DEFAULT_MIN_PASS_RATE)
    args = parser.parse_args()

    if args.all:
        domains = _discover_domains()
        if not domains:
            print(f"ERROR: no corpus domains found under {CORPUS_DIR}", file=sys.stderr)
            sys.exit(2)
    elif args.domain:
        domains = [args.domain]
    else:
        print("ERROR: pass --domain <name> or --all", file=sys.stderr)
        sys.exit(2)

    any_failed = False
    reports = []
    for domain in domains:
        report = _run_domain(domain, args.feature, args.mock, args.min_pass_rate)
        reports.append(report)
        any_failed = any_failed or report["failed"]
        s = report["summary"]
        status = "FAIL" if report["failed"] else "PASS"
        print(f"[{status}] domain={domain} total={s['total']} correct={report['correct']} "
              f"verdict_accuracy={report['verdict_accuracy']} "
              f"grounding_violation_rate={s['grounding_violation_rate']}",
              file=sys.stderr)

    print(json.dumps(reports if args.all else reports[0], indent=2, ensure_ascii=False))

    if any_failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
