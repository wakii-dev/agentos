#!/usr/bin/env python3
"""ISO 42001 Self-Assessment — scores AIMS readiness against 15 Annex A clauses.

Usage:
    python scripts/iso42001-self-assess.py              # human-readable output
    python scripts/iso42001-self-assess.py --json-only  # JSON output for CI
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Each clause: (id, title, check_function)
# Score: 1.0 = fully implemented, 0.5 = partial, 0.0 = missing


def _file_exists(rel: str) -> bool:
    return (ROOT / rel).exists()


def _file_has_content(rel: str, min_lines: int = 10) -> bool:
    p = ROOT / rel
    if not p.exists():
        return False
    return len(p.read_text().splitlines()) >= min_lines


CLAUSES: list[tuple[str, str, float]] = []


def _assess() -> list[tuple[str, str, float]]:
    clauses = []

    # A.2 AI Policy
    score = 1.0 if _file_has_content("docs/governance/ai-policy.md", 50) else 0.0
    clauses.append(("A.2", "AI Policy", score))

    # A.3 Internal Organization
    score = 1.0 if _file_has_content("docs/governance/ai-policy.md", 50) else 0.0
    clauses.append(("A.3", "Internal Organization", score))

    # A.4 Resources for AI
    score = 1.0 if _file_exists("services/runtime/ai/llm_service.py") else 0.0
    clauses.append(("A.4", "Resources for AI", score))

    # A.5 Assessing AI Risk
    score = 1.0 if _file_has_content("docs/governance/risk-register.md", 20) else 0.0
    clauses.append(("A.5", "Assessing AI Risk", score))

    # A.6 Human Oversight
    has_delegation = _file_exists("services/runtime/agent_types/__init__.py")
    has_rai = _file_exists("services/runtime/ai/responsible_ai_check.py")
    score = 1.0 if (has_delegation and has_rai) else (0.5 if has_delegation else 0.0)
    clauses.append(("A.6", "Human Oversight", score))

    # A.7 AI System Lifecycle
    has_ci = _file_exists(".gitlab-ci.yml")
    has_eval = _file_exists("services/runtime/ai/eval/__init__.py")
    score = 0.5 if (has_ci and has_eval) else 0.0  # partial — no formal CAB
    clauses.append(("A.7", "AI System Lifecycle", score))

    # A.8 Data for AI Systems
    has_redactor = _file_exists("services/runtime/ai/redactor.py")
    has_data_std = _file_exists("scripts/check-6-data-standards.py")
    score = 1.0 if (has_redactor and has_data_std) else (0.5 if has_redactor else 0.0)
    clauses.append(("A.8", "Data for AI Systems", score))

    # A.9 AI System Performance
    score = 1.0 if _file_exists("services/runtime/ai/eval/harness.py") else 0.0
    clauses.append(("A.9", "AI System Performance", score))

    # A.10 AI System Security
    has_owasp = _file_has_content("docs/security/owasp-agentic-mapping.md", 50)
    has_maestro = _file_has_content("docs/security/maestro-threat-model.md", 50)
    has_tests = _file_exists("services/tests/security/test_prompt_injection.py")
    score = 1.0 if (has_owasp and has_maestro and has_tests) else (
        0.5 if (has_owasp and has_maestro) else 0.0
    )
    clauses.append(("A.10", "AI System Security", score))

    # A.11 Third-party AI
    score = 1.0 if _file_exists("services/runtime/ai/llm_service.py") else 0.0
    clauses.append(("A.11", "Third-party AI", score))

    # A.12 AI Transparency
    score = 1.0 if _file_exists("services/runtime/ai/audit.py") else 0.0
    clauses.append(("A.12", "AI Transparency", score))

    # A.13 AI System Documentation
    has_arch = _file_exists("docs/architecture/agentops-casan-roadmap-to-level-5.html")
    has_adrs = len(list((ROOT / "docs/roadmap/decisions").glob("*.md"))) >= 5
    score = 0.5 if (has_arch and has_adrs) else 0.0  # partial — no formal system desc
    clauses.append(("A.13", "AI System Documentation", score))

    # A.14 Monitoring & Measurement
    has_grafana = _file_exists("infra/grafana/dashboards/casan-outcomes.json")
    has_casan = _file_exists("scripts/casan-assess.py")
    score = 1.0 if (has_grafana and has_casan) else 0.0
    clauses.append(("A.14", "Monitoring & Measurement", score))

    # A.15 Continual Improvement
    score = 1.0 if _file_exists("scripts/casan-assess.py") else 0.0
    clauses.append(("A.15", "Continual Improvement", score))

    return clauses


def main() -> None:
    json_only = "--json-only" in sys.argv
    clauses = _assess()
    total = sum(s for _, _, s in clauses)
    max_score = len(clauses)
    pct = (total / max_score) * 100

    if json_only:
        result = {
            "score_pct": round(pct, 1),
            "total": round(total, 1),
            "max": max_score,
            "clauses": [{"id": c, "title": t, "score": s} for c, t, s in clauses],
        }
        print(json.dumps(result, indent=2))
    else:
        print("=" * 60)
        print("ISO 42001 Self-Assessment — AgentOps AIMS")
        print("=" * 60)
        for clause_id, title, score in clauses:
            status = "✅" if score == 1.0 else ("⚠️" if score == 0.5 else "❌")
            print(f"  {status} {clause_id} {title}: {score:.1f}/1.0")
        print("-" * 60)
        print(f"  TOTAL: {total:.1f}/{max_score} ({pct:.1f}%)")
        print("=" * 60)

    sys.exit(0 if pct >= 75 else 1)


if __name__ == "__main__":
    main()
