#!/usr/bin/env python3
"""Weekly chaos engineering runner.

Executes fault-injection scenarios in --dry-run mode by default.
Scheduled via .gitlab-ci.yml weekly pipeline.

Usage:
    python scripts/chaos/weekly-runner.py [--live]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.runtime.self_healing.chaos import ChaosRunner


def main() -> None:
    parser = argparse.ArgumentParser(description="Weekly chaos experiment runner")
    parser.add_argument("--live", action="store_true", help="Actually inject faults (default: dry-run)")
    args = parser.parse_args()

    dry_run = not args.live
    runner = ChaosRunner()
    results = runner.run(dry_run=dry_run)

    print(json.dumps(runner.summary(), indent=2))
    for r in results:
        status = "DRY-RUN" if r.dry_run else ("INJECTED" if r.injected else "SKIPPED")
        print(f"  [{status}] {r.scenario.fault_type.value}: {r.scenario.description}")

    if not dry_run and any(not r.recovery_detected for r in results if r.injected):
        print("\n⚠️  Some scenarios did not detect recovery — review self-healing coverage.")
        sys.exit(1)


if __name__ == "__main__":
    main()
