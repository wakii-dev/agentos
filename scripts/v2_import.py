#!/usr/bin/env python3
"""Big-bang v2 → v3: read every v2 workflow, write one v3 pack per kept use case, and a
report of what was skipped/rejected and why (spec v3-v2-parity P-3/P-4).

    python scripts/v2_import.py --source "$AGENTOS_ETL_SOURCE_DB_URL" --out ~/.agentos/v2-packs
    python scripts/v2_import.py ... --apply      # also install the packs (seed_worker_pack)

Packs are derived from real company data, so they are written OUTSIDE the repo.
Each skill spec is checked with the v3 validator before a pack is written (fail-loud).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from services.runtime.activities import REGISTRY  # noqa: E402
from services.runtime.workforce_seed import v2_import as v2  # noqa: E402


def _dsn() -> str:
    from services.api.config import get_db_url

    return get_db_url()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", required=True, help="DSN of the v2 database (read-only)")
    ap.add_argument("--out", required=True, help="directory for packs + report (outside the repo)")
    ap.add_argument("--apply", action="store_true", help="install the packs into AGENTOS_DB_URL")
    args = ap.parse_args()

    out = Path(args.out).expanduser()
    (out / "packs").mkdir(parents=True, exist_ok=True)
    mapping = v2.load_mapping()
    with psycopg.connect(args.source, row_factory=dict_row) as conn:
        rows = conn.execute("SELECT id, name, description, domain, status, tenant_id, updated_at, "
                            "definition_json FROM workflows ORDER BY tenant_id, name").fetchall()
    # ONE decision shared with the v2→v3 ETL (TD-1206): convert + validate + skip rules.
    outcomes = v2.classify_workflows(rows, mapping=mapping, activities=set(REGISTRY))
    for o in outcomes:
        if o.status == "pack":
            (out / "packs" / f"{o.pack['pack_id']}.json").write_text(
                json.dumps(o.pack, ensure_ascii=False, indent=2), encoding="utf-8")

    installed = 0
    if args.apply:
        from services.runtime.store import Store
        from services.runtime.workforce_seed.loader import seed_worker_pack

        from services.runtime.workforce_seed.loader import definition_hash

        store = Store()
        with psycopg.connect(_dsn()) as v3:
            for o in outcomes:
                if o.status != "pack":
                    continue
                wf = o.pack["workflow"]
                # Published versions are immutable: if this id is already published with
                # another definition (e.g. a v3 builtin template), publish the next patch.
                prior = v3.execute("SELECT version, definition_hash FROM workflow_versions WHERE workflow_id=%s",
                                  (wf["id"],)).fetchall()
                if prior and definition_hash(wf["definition"]) not in {r[1] for r in prior}:
                    wf["version"] = o.pack["pack_version"] = v2.next_patch(r[0] for r in prior)
                seed_worker_pack(store, o.pack, tenant_id=o.pack["tenant_id"])
                installed += 1

    report = [{"workflow_id": o.workflow_id, "name": o.name, "status": o.status, "reason": o.reason,
               "worker_id": o.worker_id, "problems": o.problems} for o in outcomes]
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    counts = {s: sum(1 for o in outcomes if o.status == s) for s in ("pack", "skipped", "rejected")}
    workers = sorted({o.worker_id for o in outcomes if o.status == "pack"})
    print(f"v2 workflows={len(rows)} → {counts} · workers={len(workers)} {workers} · installed={installed}")
    for o in outcomes:
        if o.status == "rejected":
            print(f"  REJECTED {o.workflow_id} {o.name!r}: {o.reason}; {o.problems[:3]}")
    return 0 if counts["rejected"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
