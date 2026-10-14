#!/usr/bin/env python3
"""ISO 42001 Audit-Ready Bundle Export.

Exports AIMS docs + risk register + SoA + self-assessment output into a ZIP.

Usage:
    python scripts/iso42001-export-bundle.py <output_zip>
    python scripts/iso42001-export-bundle.py /tmp/bundle.zip
"""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

AIMS_DOCS = [
    "docs/governance/ai-policy.md",
    "docs/governance/risk-register.md",
    "docs/governance/statement-of-applicability.md",
    "docs/governance/incident-response.md",
    "docs/governance/responsible-ai-checklist.md",
    "docs/security/owasp-agentic-mapping.md",
    "docs/security/maestro-threat-model.md",
]


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/iso42001-export-bundle.py <output_zip>")
        sys.exit(1)

    output_path = Path(sys.argv[1])
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # Add AIMS documents
        for doc in AIMS_DOCS:
            full = ROOT / doc
            if full.exists():
                zf.write(full, f"aims/{doc}")

        # Add self-assessment output
        try:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/iso42001-self-assess.py"), "--json-only"],
                capture_output=True, text=True, timeout=30,
            )
            zf.writestr("aims/self-assessment.json", result.stdout)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            zf.writestr("aims/self-assessment.json", json.dumps({"error": "assessment failed"}))

        # Add ADRs
        adr_dir = ROOT / "docs/roadmap/decisions"
        if adr_dir.exists():
            for adr in sorted(adr_dir.glob("*.md")):
                zf.write(adr, f"aims/decisions/{adr.name}")

        # Add audit events sample (mock — real would query DB)
        sample_events = [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event_type": "bundle_export",
                "actor": "iso42001-export-bundle.py",
                "detail": "Audit-ready bundle generated",
            }
        ]
        zf.writestr("aims/audit-events-sample.json", json.dumps(sample_events, indent=2))

        # Add manifest
        manifest = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generator": "scripts/iso42001-export-bundle.py",
            "framework": "ISO/IEC 42001:2023",
            "files_included": [str(n) for n in zf.namelist()],
        }
        zf.writestr("aims/MANIFEST.json", json.dumps(manifest, indent=2))

    print(f"Bundle exported: {output_path} ({output_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
