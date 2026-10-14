#!/usr/bin/env python3
"""Convert ISO 42001 audit findings to ticket format.

Usage:
    python scripts/iso42001-finding-to-ticket.py                    # dry-run (default)
    python scripts/iso42001-finding-to-ticket.py --execute          # create tickets
    python scripts/iso42001-finding-to-ticket.py --file report.md   # parse specific report

Dry-run mode prints ticket payloads without creating them.
Integration with Jira/Linear/GitHub Issues is configurable via env vars.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_SEVERITY_MAP = {
    "major nc": {"priority": "P1", "sla_days": 30},
    "minor nc": {"priority": "P2", "sla_days": 60},
    "observation": {"priority": "P3", "sla_days": 90},
}

_FINDING_PATTERN = re.compile(
    r"### Finding (F-\d+).*?\n"
    r".*?Clause:\*\*\s*(.+?)\n"
    r".*?Classification:\*\*\s*(.+?)\n"
    r".*?Condition:\*\*\s*(.+?)\n"
    r".*?Owner:\*\*\s*(.+?)\n"
    r".*?Due:\*\*\s*(.+?)\n"
    r".*?Status:\*\*\s*(.+?)(?:\n|$)",
    re.DOTALL,
)


def parse_findings(content: str) -> list[dict]:
    """Extract findings from audit report markdown."""
    findings = []
    # Simple section-based parsing
    sections = content.split("### Finding ")
    for section in sections[1:]:
        finding: dict = {"id": "", "clause": "", "classification": "", "condition": "", "owner": "", "due": "", "status": ""}
        lines = section.strip().split("\n")
        if lines:
            finding["id"] = lines[0].split("(")[0].strip().split()[0] if lines[0] else ""
        for line in lines:
            if "**Clause:**" in line:
                finding["clause"] = line.split("**Clause:**")[1].strip()
            elif "**Classification:**" in line:
                finding["classification"] = line.split("**Classification:**")[1].strip()
            elif "**Condition:**" in line:
                finding["condition"] = line.split("**Condition:**")[1].strip()
            elif "**Owner:**" in line:
                finding["owner"] = line.split("**Owner:**")[1].strip()
            elif "**Due:**" in line:
                finding["due"] = line.split("**Due:**")[1].strip()
            elif "**Status:**" in line:
                finding["status"] = line.split("**Status:**")[1].strip()
        findings.append(finding)
    return findings


def finding_to_ticket(finding: dict) -> dict:
    """Convert a finding dict to a ticket payload."""
    classification = finding.get("classification", "").lower()
    severity_info = _SEVERITY_MAP.get(classification, {"priority": "P3", "sla_days": 90})
    return {
        "title": f"[ISO42001] {finding.get('clause', 'Unknown')} — {finding.get('condition', '')[:80]}",
        "priority": severity_info["priority"],
        "labels": ["iso42001", "audit-finding"],
        "assignee": finding.get("owner", "Unassigned"),
        "due_date": finding.get("due", ""),
        "description": (
            f"**Finding:** {finding.get('id', '')}\n"
            f"**Clause:** {finding.get('clause', '')}\n"
            f"**Classification:** {finding.get('classification', '')}\n"
            f"**Condition:** {finding.get('condition', '')}\n"
            f"**SLA:** {severity_info['sla_days']} days"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ISO 42001 Finding → Ticket")
    parser.add_argument("--execute", action="store_true", help="Actually create tickets (default: dry-run)")
    parser.add_argument("--file", type=str, default="docs/governance/audit-drills/audit-drill-2026-05.md")
    args = parser.parse_args()

    report_path = Path(args.file)
    if not report_path.exists():
        print(f"ERROR: Report not found: {report_path}")
        sys.exit(1)

    content = report_path.read_text(encoding="utf-8")
    findings = parse_findings(content)

    if not findings:
        print("No findings parsed from report.")
        sys.exit(0)

    print(f"{'[DRY-RUN] ' if not args.execute else ''}Parsed {len(findings)} findings:\n")
    for f in findings:
        ticket = finding_to_ticket(f)
        print(json.dumps(ticket, indent=2, ensure_ascii=False))
        print()

    if args.execute:
        print("NOTE: Ticket system integration not configured.")
        print("Set TICKET_SYSTEM_URL and TICKET_API_TOKEN env vars to enable.")
    else:
        print("[DRY-RUN] No tickets created. Use --execute to create.")


if __name__ == "__main__":
    main()
