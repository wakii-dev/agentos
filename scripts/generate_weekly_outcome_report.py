#!/usr/bin/env python3
"""CASAN WS 1.6 — Generate weekly outcome report (Confluence-ready markdown).

Usage:
    python scripts/generate_weekly_outcome_report.py [--db-url URL] [--weeks N]

Outputs markdown to stdout. Does not push to Confluence.
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta, timezone


def get_db_url() -> str:
    return os.environ.get("AGENTOS_DB_URL", "")  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366


def generate_report(db_url: str, weeks: int = 1) -> str:
    """Generate markdown report from business_outcomes table."""
    now = datetime.now(timezone.utc)
    period_end = now
    period_start = now - timedelta(weeks=weeks)

    lines = [
        "# AgentOS Weekly Outcome Report",
        "",
        f"**Period:** {period_start.strftime('%Y-%m-%d')} → {period_end.strftime('%Y-%m-%d')}",
        f"**Generated:** {now.isoformat()}",
        "",
    ]

    try:
        import psycopg
        with psycopg.connect(db_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT domain_pack, metric_name, "
                    "AVG(metric_value) as avg_val, unit "
                    "FROM business_outcomes "
                    "WHERE period_start >= %s AND period_end <= %s "
                    "GROUP BY domain_pack, metric_name, unit "
                    "ORDER BY domain_pack, metric_name",
                    (period_start, period_end),
                )
                rows = cur.fetchall()

        if not rows:
            lines.append("_No outcome data recorded for this period._")
        else:
            current_domain = ""
            for domain_pack, metric_name, avg_val, unit in rows:
                if domain_pack != current_domain:
                    current_domain = domain_pack
                    lines.append(f"## {domain_pack}")
                    lines.append("")
                    lines.append("| Metric | Value | Unit |")
                    lines.append("|--------|-------|------|")
                lines.append(f"| {metric_name} | {avg_val:.2f} | {unit} |")
            lines.append("")
    except ImportError:
        lines.append("_psycopg not available — showing template only._")
        lines.append("")
        lines.append("## tax_reconciliation")
        lines.append("")
        lines.append("| Metric | Value | Unit |")
        lines.append("|--------|-------|------|")
        lines.append("| reconciled_records | — | records/day |")
        lines.append("| accuracy_pct | — | % |")
        lines.append("| time_to_close_delta | — | hours |")
        lines.append("")
    except Exception as e:
        lines.append(f"_Error querying DB: {e}_")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate weekly outcome report")
    parser.add_argument("--db-url", default="", help="PostgreSQL connection URL")
    parser.add_argument("--weeks", type=int, default=1, help="Number of weeks to cover")
    args = parser.parse_args()

    db_url = args.db_url or get_db_url()
    report = generate_report(db_url, args.weeks)
    print(report)


if __name__ == "__main__":
    main()
