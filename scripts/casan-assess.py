#!/usr/bin/env python3
"""CASAN Self-Assessment Tool.

Scores the codebase against 8 CASAN axes by checking presence of artifacts.
Used as phase exit gate.

Usage:
    python scripts/casan-assess.py [--target=4.0] [--floor=3.5] [--json-only]

Exit codes:
    0 = avg >= target AND every axis >= floor
    1 = below threshold
"""
from __future__ import annotations

import argparse
import glob as globmod
import json
import os
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

RUBRIC_PATH = Path(__file__).parent / "casan_assess_rubric.yaml"


def load_rubric() -> dict:
    """Load rubric YAML."""
    if yaml is not None:
        with open(RUBRIC_PATH) as f:
            return yaml.safe_load(f)
    # Fallback: parse manually (simple structure)
    raise SystemExit("pyyaml required: pip install pyyaml")


def check_indicator(indicator: dict) -> bool:
    """Check if a single indicator is satisfied."""
    if "path" in indicator and "glob" not in indicator:
        path = Path(indicator["path"])
        ind_type = indicator.get("type", "file_exists")

        if ind_type == "directory_exists":
            if not path.is_dir():
                return False
        elif ind_type == "directory_has_children":
            if not path.is_dir():
                return False
            children = [c for c in path.iterdir() if c.is_dir() and not c.name.startswith("_") and c.name != "__pycache__"]
            return len(children) >= indicator.get("min_children", 1)
        else:
            if not path.exists():
                return False

        # Optional grep check
        if "grep" in indicator:
            try:
                content = path.read_text(encoding="utf-8")
                pattern = indicator["grep"]
                occurrences = content.count(pattern)
                min_occ = indicator.get("min_occurrences", 1)
                return occurrences >= min_occ
            except (OSError, UnicodeDecodeError):
                return False

        return True

    if "glob" in indicator:
        matches = globmod.glob(indicator["glob"], recursive=True)
        min_matches = indicator.get("min_matches", 1)
        return len(matches) >= min_matches

    if "env" in indicator:
        # Check if env var is referenced in codebase (not necessarily set)
        env_name = indicator["env"]
        # Simple check: grep in a few key files
        for search_path in ["services/", "scripts/", "infra/"]:
            for root, _, files in os.walk(search_path):
                for f in files:
                    if f.endswith((".py", ".yaml", ".yml", ".sh")):
                        try:
                            content = Path(root, f).read_text(encoding="utf-8")
                            if env_name in content:
                                return True
                        except (OSError, UnicodeDecodeError):
                            continue
        return False

    return False


def score_axis(axis_config: dict) -> tuple[float, list[dict]]:
    """Score a single axis. Returns (score 0-5, details)."""
    indicators = axis_config.get("indicators", [])
    if not indicators:
        return 0.0, []

    details = []
    passed = 0
    for ind in indicators:
        ok = check_indicator(ind)
        details.append({
            "description": ind.get("description", ""),
            "passed": ok,
        })
        if ok:
            passed += 1

    # Scale to 0-5
    score = (passed / len(indicators)) * 5.0
    return round(score, 1), details


def assess(rubric: dict) -> dict:
    """Run full assessment. Returns {axes: {...}, average: float}."""
    axes_config = rubric.get("axes", {})
    results = {}
    scores = []

    for key, config in axes_config.items():
        score, details = score_axis(config)
        results[key] = {
            "name": config.get("name", key),
            "score": score,
            "max": 5.0,
            "details": details,
        }
        scores.append(score)

    avg = round(sum(scores) / len(scores), 2) if scores else 0.0
    return {"axes": results, "average": avg}


def print_report(assessment: dict, json_only: bool) -> None:
    """Print assessment report."""
    if json_only:
        print(json.dumps(assessment, indent=2, ensure_ascii=False))
        return

    print("\n" + "=" * 60)
    print("  CASAN Self-Assessment Report")
    print("=" * 60)

    for key, axis in assessment["axes"].items():
        score = axis["score"]
        bar = "█" * int(score) + "░" * (5 - int(score))
        color = "\033[92m" if score >= 4.0 else "\033[93m" if score >= 3.0 else "\033[91m"
        reset = "\033[0m"
        print(f"  {color}{bar}{reset} {score}/5.0  {axis['name']}")
        for d in axis["details"]:
            icon = "✓" if d["passed"] else "✗"
            print(f"        {icon} {d['description']}")

    avg = assessment["average"]
    color = "\033[92m" if avg >= 4.0 else "\033[93m" if avg >= 3.0 else "\033[91m"
    reset = "\033[0m"
    print(f"\n  {color}Average: {avg}/5.0{reset}")
    print("=" * 60 + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="CASAN Self-Assessment")
    parser.add_argument("--target", type=float, default=4.0, help="Target average score")
    parser.add_argument("--floor", type=float, default=3.5, help="Minimum per-axis score")
    parser.add_argument("--json-only", action="store_true", help="JSON output only")
    args = parser.parse_args()

    rubric = load_rubric()
    assessment = assess(rubric)
    print_report(assessment, args.json_only)

    avg = assessment["average"]
    min_score = min(a["score"] for a in assessment["axes"].values()) if assessment["axes"] else 0

    if avg >= args.target and min_score >= args.floor:
        if not args.json_only:
            print(f"  ✅ PASS: avg={avg} >= {args.target}, min={min_score} >= {args.floor}")
        return 0
    else:
        if not args.json_only:
            print(f"  ❌ FAIL: avg={avg} (target {args.target}), min={min_score} (floor {args.floor})")
        return 1


if __name__ == "__main__":
    sys.exit(main())
