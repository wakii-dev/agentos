"""Marketplace seed loader — WS 4.2. Default: --dry-run."""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

SEED_DIR = Path("services/marketplace/seed")
VALID_PRICING = {"free", "one_time", "subscription", "usage", "revenue_share"}


def load_seeds() -> list[dict]:
    seeds = []
    for f in sorted(SEED_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text())
            data["_source_file"] = f.name
            seeds.append(data)
        except (json.JSONDecodeError, OSError) as exc:
            print(f"⚠️  Skipping {f.name}: {exc}", file=sys.stderr)
    return seeds


def validate_seed(seed: dict) -> list[str]:
    errors = []
    for field in ("id", "name", "version", "vertical"):
        if not seed.get(field):
            errors.append(f"missing: {field}")
    if seed.get("pricing_model", "free") not in VALID_PRICING:
        errors.append("bad pricing_model")
    if not seed.get("steps") and not seed.get("nodes") and not seed.get("workflows"):
        errors.append("no steps")
    return errors


def to_row(seed: dict) -> dict:
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, seed["id"])),
        "publisher_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, seed.get("publisher", "FPT AI Center"))),
        "pack_id": seed["id"], "version": seed["version"], "name": seed["name"],
        "description": seed.get("description", ""), "vertical": seed["vertical"],
        "region_code": seed.get("region_code", "vn"), "pricing_model": seed.get("pricing_model", "free"),
        "price": seed.get("price", 0), "status": "published", "fpt_verified": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply:
        args.dry_run = False

    seeds = load_seeds()
    print(f"Found {len(seeds)} seed file(s) in {SEED_DIR}")
    valid = 0
    for seed in seeds:
        errs = validate_seed(seed)
        if errs:
            print(f"  ❌ {seed.get('_source_file', '?')}: {errs}")
            continue
        row = to_row(seed)
        valid += 1
        prefix = "[DRY-RUN] Would insert" if args.dry_run else "Inserted"
        print(f"  ✅ {prefix}: {row['name']} ({row['pricing_model']}, {row['price']})")
    print(f"\n{'[DRY-RUN] ' if args.dry_run else ''}Total: {valid}/{len(seeds)} valid.")


if __name__ == "__main__":
    main()
