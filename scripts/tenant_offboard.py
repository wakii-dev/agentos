#!/usr/bin/env python3
"""Tenant offboarding script — GDPR-compliant (data export + erase).

Exports all tenant data (portability) then erases (right to erasure).
See docs/runbook/tenant-lifecycle.md for full procedure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def export_tenant_data(tenant_id: str, export_path: str, db_url: str) -> dict:
    """Export all tenant data for GDPR portability. Returns manifest."""
    out = Path(export_path)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"tenant_id": tenant_id, "exported_at": datetime.now(timezone.utc).isoformat(), "files": []}

    if not db_url.startswith(("postgresql://", "postgres://")):
        manifest["error"] = "No PostgreSQL URL — cannot export"
        return manifest

    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(db_url, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            # Export tenant config
            cur.execute("SELECT * FROM tenant_config WHERE tenant_id = %s", (tenant_id,))
            config = cur.fetchall()
            _write_export(out / "tenant_config.json", config, manifest)

            # Export cost ledger
            cur.execute("SELECT * FROM tenant_cost_ledger WHERE tenant_id = %s", (tenant_id,))
            costs = cur.fetchall()
            _write_export(out / "tenant_cost_ledger.json", costs, manifest)

            # Export runs (by workspace matching tenant)
            cur.execute("SELECT * FROM runs WHERE workspace = %s", (tenant_id,))
            runs = cur.fetchall()
            _write_export(out / "runs.json", runs, manifest)

            # Export audit events (anonymized — remove actor PII)
            cur.execute(
                "SELECT id, event_type, payload_json, created_at FROM audit_events "
                "WHERE payload_json::text LIKE %s",
                (f'%{tenant_id}%',),
            )
            audits = cur.fetchall()
            _write_export(out / "audit_events_anonymized.json", audits, manifest)

    # Write manifest
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str))
    return manifest


def _write_export(path: Path, data: list, manifest: dict) -> None:
    """Write data to JSON file and record in manifest with checksum."""
    content = json.dumps(data, indent=2, default=str)
    path.write_text(content)
    checksum = hashlib.sha256(content.encode()).hexdigest()
    manifest["files"].append({"path": path.name, "records": len(data), "sha256": checksum})


def erase_tenant_data(tenant_id: str, db_url: str, dry_run: bool = False) -> list[str]:
    """Erase all tenant data. Returns list of actions taken."""
    actions = []

    if not db_url.startswith(("postgresql://", "postgres://")):
        return ["[SKIP] No PostgreSQL URL"]

    import psycopg

    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            tables = [
                ("tenant_config", "tenant_id"),
                ("tenant_cost_ledger", "tenant_id"),
            ]
            for table, col in tables:
                if dry_run:
                    cur.execute(f"SELECT COUNT(*) FROM {table} WHERE {col} = %s", (tenant_id,))  # noqa: S608
                    count = cur.fetchone()[0]
                    actions.append(f"[DRY RUN] Would delete {count} rows from {table}")
                else:
                    cur.execute(f"DELETE FROM {table} WHERE {col} = %s", (tenant_id,))  # noqa: S608
                    actions.append(f"Deleted from {table} where {col}={tenant_id}")

            # Runs by workspace
            if dry_run:
                cur.execute("SELECT COUNT(*) FROM runs WHERE workspace = %s", (tenant_id,))
                count = cur.fetchone()[0]
                actions.append(f"[DRY RUN] Would delete {count} runs + cascaded steps/approvals/artifacts")
            else:
                cur.execute("SELECT run_id FROM runs WHERE workspace = %s", (tenant_id,))
                run_ids = [r[0] for r in cur.fetchall()]
                for rid in run_ids:
                    cur.execute("DELETE FROM run_steps WHERE run_id = %s", (rid,))
                    cur.execute("DELETE FROM approvals WHERE run_id = %s", (rid,))
                    cur.execute("DELETE FROM artifacts WHERE run_id = %s", (rid,))
                cur.execute("DELETE FROM runs WHERE workspace = %s", (tenant_id,))
                actions.append(f"Deleted {len(run_ids)} runs + cascaded data")

            # Audit: log offboarding event (retained anonymized)
            if not dry_run:
                now = datetime.now(timezone.utc).isoformat()
                cur.execute(
                    "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
                    "tenant_id) VALUES (%s, %s, %s, %s, %s, %s)",
                    (None, "system", "tenant.offboarded",
                     json.dumps({"tenant_id": tenant_id}), now, tenant_id),
                )

        if not dry_run:
            conn.commit()

    actions.append(f"KMS key: schedule deletion for alias/agentos-{tenant_id}")
    actions.append(f"MinIO: delete bucket agentos-{tenant_id}-artifacts")
    actions.append(f"Vector store: delete namespace {tenant_id}")

    return actions


def main():
    parser = argparse.ArgumentParser(description="Offboard tenant (GDPR export + erase)")
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--export-path", required=True, help="Directory for data export")
    parser.add_argument("--confirm-erase", action="store_true", help="Required to proceed with deletion")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db_url = os.environ.get("AGENTOS_DB_URL", "")  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366

    print(f"=== Exporting tenant data: {args.tenant_id} ===")
    manifest = export_tenant_data(args.tenant_id, args.export_path, db_url)
    print(json.dumps(manifest, indent=2, default=str))

    if args.confirm_erase or args.dry_run:
        print(f"\n=== {'[DRY RUN] ' if args.dry_run else ''}Erasing tenant data ===")
        actions = erase_tenant_data(args.tenant_id, db_url, dry_run=args.dry_run)
        for a in actions:
            print(f"  {a}")
    else:
        print("\n[SKIP] Pass --confirm-erase to proceed with data deletion")


if __name__ == "__main__":
    main()
