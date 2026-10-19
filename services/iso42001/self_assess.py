#!/usr/bin/env python3
"""ISO 42001 Self-Assessment Tool — Phase 2 maturity scoring.

Usage:
    python services/iso42001/self_assess.py           # Phase 1 (default)
    python services/iso42001/self_assess.py --phase=2 # Phase 2 maturity
"""

from __future__ import annotations

import argparse
import sys

from services.iso42001.operations import collect_all_evidence

# Phase 2 additional checks beyond clause evidence
_PHASE2_CHECKS = {
    "multi_tenant_runtime": "services/api/middleware/rate_limiter.py",
    "hr_domain_pack": "services/domain/hr_payroll/__init__.py",
    "knowledge_layer": "services/runtime/knowledge/retrieve.py",
    "worker_memory": "services/runtime/memory/store.py",
    "multi_worker_patterns": "services/runtime/workers/patterns/planner_executor_critic.py",
    "mcp_tool_protocol": "services/runtime/tools/registry.py",
    "customer_materials": "docs/sales/customer-materials/00-README.md",
    "internal_audit_programme": "docs/governance/audit-drills/2026-Q2-plan.md",
    "improvement_loop": "docs/governance/iso42001-improvement-loop.md",
    "management_review": "docs/governance/iso42001-management-review.md",
    "service_catalog_5_skus": "docs/marketing/services/s3-loss-detection.md",
}


def _check_path(path: str) -> bool:
    import pathlib

    return pathlib.Path(path).exists()


def run_assessment(phase: int = 1) -> dict:
    """Run self-assessment and return score."""
    evidence = collect_all_evidence()
    conforming = sum(1 for e in evidence if e["status"] == "conforming")
    total = len(evidence)

    if phase >= 2:
        for name, path in _PHASE2_CHECKS.items():
            total += 1
            if _check_path(path):
                conforming += 1

    score = (conforming / total * 100) if total > 0 else 0
    return {
        "phase": phase,
        "conforming": conforming,
        "total": total,
        "score_pct": round(score, 1),
        "verdict": "PASS" if score >= 90 else "NEEDS_IMPROVEMENT",
        "clause_evidence": evidence,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ISO 42001 Self-Assessment")
    parser.add_argument("--phase", type=int, default=1, help="Assessment phase (1 or 2)")
    args = parser.parse_args()

    result = run_assessment(phase=args.phase)
    print(f"ISO 42001 Self-Assessment — Phase {result['phase']}")
    print(f"Score: {result['score_pct']}% ({result['conforming']}/{result['total']} conforming)")
    print(f"Verdict: {result['verdict']}")
    print()
    for e in result["clause_evidence"]:
        status_icon = "✅" if e["status"] == "conforming" else "❌"
        print(f"  {status_icon} {e['clause_id']}: {e['status']}")

    if args.phase >= 2:
        print("\n  Phase 2 additional checks:")
        for name, path in _PHASE2_CHECKS.items():
            exists = _check_path(path)
            icon = "✅" if exists else "❌"
            print(f"    {icon} {name}")

    sys.exit(0 if result["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
