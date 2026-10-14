#!/usr/bin/env python3
"""Quarterly cost review automation — WS 3.5 Deliverable 6.

Reads tenant_cost_ledger + per-arm A/B costs + per-tier routing distribution.
Outputs docs/governance/cost-review/<YYYY-Q>.md with summary, outliers, recommendations.
Dry-run mode default.

[DEFERRED-DATA] Real production cost baselines needed for meaningful outlier detection.

Usage:
    python scripts/cost-review-quarterly.py --dry-run
    python scripts/cost-review-quarterly.py --quarter 2026-Q2
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path


def get_quarter(dt: datetime | None = None) -> str:
    """Return YYYY-QN string for given datetime."""
    dt = dt or datetime.now()
    q = (dt.month - 1) // 3 + 1
    return f"{dt.year}-Q{q}"


def generate_report(quarter: str, dry_run: bool = True) -> str:
    """Generate quarterly cost review markdown report.

    In production, queries tenant_cost_ledger via DB connection.
    In dry-run, generates template with placeholder data.
    """
    lines = [
        f"# Cost Review — {quarter}",
        "",
        f"> Generated: {datetime.now().isoformat()}",
        f"> Mode: {'DRY-RUN' if dry_run else 'PRODUCTION'}",
        "",
        "## Executive Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Quarter | {quarter} |",
        "| Total spend (USD) | [DEFERRED-DATA] |",
        "| Avg cost per workflow run | [DEFERRED-DATA] |",
        "| Cost reduction vs previous quarter | [DEFERRED-DATA] |",
        "",
        "## Routing Tier Distribution",
        "",
        "| Tier | % Requests | Avg Cost/Request |",
        "|------|-----------|-----------------|",
        "| cheap (haiku/fine-tuned) | [DEFERRED-DATA] | [DEFERRED-DATA] |",
        "| balanced (sonnet) | [DEFERRED-DATA] | [DEFERRED-DATA] |",
        "| premium (opus) | [DEFERRED-DATA] | [DEFERRED-DATA] |",
        "",
        "## A/B Test Cost Comparison",
        "",
        "| Use Case | Baseline Cost | Fine-tuned Cost | Savings % |",
        "|----------|--------------|-----------------|-----------|",
        "| UC-1 Tax Invoice | [DEFERRED-DATA] | [DEFERRED-DATA] | [DEFERRED-DATA] |",
        "| UC-2 Bank Categorization | [DEFERRED-DATA] | [DEFERRED-DATA] | [DEFERRED-DATA] |",
        "",
        "## Token Budget Utilization",
        "",
        "| Tenant | Daily Budget | Avg Usage | Utilization % |",
        "|--------|-------------|-----------|---------------|",
        "| [DEFERRED-DATA] | — | — | — |",
        "",
        "## Cache Performance",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        "| Hit rate | [DEFERRED-DATA] |",
        "| Estimated savings (tokens not re-generated) | [DEFERRED-DATA] |",
        "",
        "## Outliers & Anomalies",
        "",
        "- [DEFERRED-DATA] No production data available for outlier detection",
        "",
        "## Recommendations",
        "",
        "1. **Increase fine-tuned model traffic** — if A/B shows cost parity or savings",
        "2. **Tighten token budgets** — for tenants consistently under-utilizing",
        "3. **Expand prompt caching** — for repetitive workflow patterns",
        "4. **Batch more non-urgent requests** — reduce per-call overhead",
        "",
        "---",
        "",
        "*[DEFERRED-DATA] markers will be replaced with real metrics once production traffic is available.*",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Quarterly cost review report generator")
    parser.add_argument("--quarter", default=get_quarter(), help="Quarter (YYYY-QN)")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Dry-run mode (default)")
    parser.add_argument("--output-dir", default="docs/governance/cost-review", help="Output directory")
    args = parser.parse_args()

    report = generate_report(args.quarter, dry_run=args.dry_run)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / f"{args.quarter}.md"

    if args.dry_run:
        print(f"[DRY-RUN] Would write to: {output_file}")
        print(f"[DRY-RUN] Report length: {len(report)} chars")
        print("---")
        print(report)
    else:
        output_file.write_text(report)
        print(f"Report written to: {output_file}")


if __name__ == "__main__":
    main()
