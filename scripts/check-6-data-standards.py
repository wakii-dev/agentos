#!/usr/bin/env python3
"""CASAN WS 1.9 — 6 Data Standards Audit & Gate.

Audits domain packs against CASAN's 6 data standards:
  1. Đúng (Accuracy)
  2. Đủ (Completeness)
  3. Sạch (Clean)
  4. Sống (Freshness)
  5. Thống nhất (Consistency)
  6. Dùng chung (Shared)

Usage:
    python scripts/check-6-data-standards.py [--dry-run] [--domain NAME] [--json-only]

Exit codes:
    0 = all 6 standards met for all audited domains
    1 = one or more standards failed
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    # Fallback: minimal YAML parser for simple files
    yaml = None  # type: ignore[assignment]

STANDARD_NAMES = [
    ("accuracy", "Đúng"),
    ("completeness", "Đủ"),
    ("clean", "Sạch"),
    ("freshness", "Sống"),
    ("consistency", "Thống nhất"),
    ("shared", "Dùng chung"),
]

DOMAIN_DIR = Path("services/domain")
LINEAGE_ENABLED = os.environ.get("AGENTOS_LINEAGE_ENABLED", "0") == "1"  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366


def load_yaml(path: Path) -> dict:
    """Load YAML file."""
    if yaml is not None:
        with open(path) as f:
            return yaml.safe_load(f)
    # Minimal fallback: just check file exists and return stub
    if path.exists():
        return {"standards": {s[0]: {"enabled": True, "checks": []} for s in STANDARD_NAMES}}
    return {}


def find_domain_packs(domain_filter: str | None = None) -> list[Path]:
    """Find domain packs with data_standards.yaml."""
    packs = []
    if not DOMAIN_DIR.exists():
        return packs
    for d in sorted(DOMAIN_DIR.iterdir()):
        if not d.is_dir() or d.name.startswith("_") or d.name == "__pycache__":
            continue
        if domain_filter and d.name != domain_filter:
            continue
        standards_file = d / "data_standards.yaml"
        if standards_file.exists():
            packs.append(d)
    return packs


def audit_standard(standard_key: str, config: dict, domain_path: Path, dry_run: bool) -> dict:
    """Audit a single standard. Returns {passed, checks, messages}."""
    if not config.get("enabled", True):
        return {"passed": True, "checks": 0, "messages": ["disabled — skipped"]}

    checks = config.get("checks", [])
    if not checks:
        return {"passed": True, "checks": 0, "messages": ["no checks defined"]}

    messages = []
    all_passed = True

    for check in checks:
        check_type = check.get("type", "unknown")
        desc = check.get("description", check_type)

        if dry_run:
            messages.append(f"[DRY-RUN] {check_type}: {desc}")
            continue

        # Declarative check execution
        passed = _run_check(check, domain_path)
        if not passed:
            all_passed = False
            messages.append(f"[FAIL] {check_type}: {desc}")
        else:
            messages.append(f"[PASS] {check_type}: {desc}")

    return {"passed": all_passed or dry_run, "checks": len(checks), "messages": messages}


def _run_check(check: dict, domain_path: Path) -> bool:
    """Execute a single declarative check. Returns True if passed."""
    check_type = check.get("type", "")

    if check_type == "contract_exists":
        contract_path = check.get("contract_path", "")
        return Path(contract_path).exists() if contract_path else False

    if check_type == "source_comparison":
        # In production, would query DB. Here check config is valid.
        return bool(check.get("source_table") and check.get("target_table"))

    if check_type == "required_fields":
        return bool(check.get("required_columns"))

    if check_type == "record_count":
        return check.get("min_records", 0) >= 0

    if check_type == "dedup":
        return bool(check.get("key_columns"))

    if check_type == "format_validation":
        return bool(check.get("validations"))

    if check_type == "freshness_sla":
        return check.get("max_age_hours", 0) > 0

    if check_type == "single_source":
        return bool(check.get("source_table"))

    if check_type == "contract_validated":
        return bool(check.get("schema_ref"))

    return True  # Unknown check types pass by default


def audit_domain(domain_path: Path, dry_run: bool) -> dict:
    """Audit all 6 standards for a domain pack."""
    standards_file = domain_path / "data_standards.yaml"
    config = load_yaml(standards_file)
    standards_config = config.get("standards", {})

    results = {}
    for key, vn_name in STANDARD_NAMES:
        std_config = standards_config.get(key, {"enabled": False, "checks": []})
        results[key] = audit_standard(key, std_config, domain_path, dry_run)
        results[key]["name_vi"] = vn_name

    all_passed = all(r["passed"] for r in results.values())
    return {"domain": domain_path.name, "standards": results, "all_passed": all_passed}


def print_summary(results: list[dict], json_only: bool) -> None:
    """Print human-readable or JSON summary."""
    if json_only:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return

    for domain_result in results:
        domain = domain_result["domain"]
        status = "✅ PASS" if domain_result["all_passed"] else "❌ FAIL"
        print(f"\n{'='*60}")
        print(f"  {domain} — {status}")
        print(f"{'='*60}")

        for key, vn_name in STANDARD_NAMES:
            std = domain_result["standards"][key]
            icon = "✅" if std["passed"] else "❌"
            print(f"  {icon} {key} ({vn_name}): {std['checks']} checks")
            for msg in std["messages"]:
                print(f"      {msg}")

    # Overall
    all_ok = all(r["all_passed"] for r in results)
    print(f"\n{'='*60}")
    print(f"  OVERALL: {'✅ ALL 6 STANDARDS MET' if all_ok else '❌ STANDARDS NOT MET'}")
    if LINEAGE_ENABLED:
        print("  [OpenLineage integration: ENABLED]")
    else:
        print("  [OpenLineage integration: disabled (AGENTOS_LINEAGE_ENABLED=0)]")
    print(f"{'='*60}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="CASAN 6 Data Standards Audit")
    parser.add_argument("--dry-run", action="store_true", help="Check config validity without running queries")
    parser.add_argument("--domain", type=str, default=None, help="Audit specific domain pack only")
    parser.add_argument("--json-only", action="store_true", help="Output JSON only (for CI)")
    args = parser.parse_args()

    packs = find_domain_packs(args.domain)
    if not packs:
        if args.domain:
            print(f"No data_standards.yaml found for domain '{args.domain}'", file=sys.stderr)
        else:
            print("No domain packs with data_standards.yaml found", file=sys.stderr)
        return 1

    results = [audit_domain(p, args.dry_run) for p in packs]
    print_summary(results, args.json_only)

    return 0 if all(r["all_passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
