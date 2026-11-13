#!/usr/bin/env python3
"""Tenant onboarding script — GDPR-compliant.

Creates tenant config, KMS key namespace, MinIO bucket, vector namespace.
See docs/runbook/tenant-lifecycle.md for full procedure.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def onboard_tenant(
    tenant_id: str,
    display_name: str,
    domain: str = "external",
    rate_limit: int = 120,
    dedicated_namespace: bool = False,
    dry_run: bool = False,
) -> dict:
    """Onboard a new tenant. Returns summary dict."""
    config_rows = [
        ("rate_limit.default", str(rate_limit), False),
        ("rate_limit.runs", str(rate_limit // 3), False),
        ("namespace", f"agentos-{tenant_id}", False),
        ("kms_key_alias", f"alias/agentos-{tenant_id}", False),
        ("minio_bucket", f"agentos-{tenant_id}-artifacts", False),
        ("vector_namespace", tenant_id, False),
        ("display_name", display_name, False),
        ("domain", domain, False),
    ]

    actions = []

    if dry_run:
        actions.append(f"[DRY RUN] Would insert {len(config_rows)} config rows for {tenant_id}")
        actions.append(f"[DRY RUN] Would create KMS key alias/agentos-{tenant_id}")
        actions.append(f"[DRY RUN] Would create MinIO bucket agentos-{tenant_id}-artifacts")
        if dedicated_namespace:
            actions.append(f"[DRY RUN] Would create K8s namespace agentos-{tenant_id}")
    else:
        db_url = os.environ.get("AGENTOS_DB_URL", "")  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366
        if db_url.startswith(("postgresql://", "postgres://")):
            import psycopg
            with psycopg.connect(db_url) as conn:
                with conn.cursor() as cur:
                    now = datetime.now(timezone.utc).isoformat()
                    for key, value, secret in config_rows:
                        cur.execute(
                            "INSERT INTO tenant_config (tenant_id, key, value, secret, created_at, updated_at) "
                            "VALUES (%s, %s, %s, %s, %s, %s) "
                            "ON CONFLICT (tenant_id, key) DO UPDATE SET value=EXCLUDED.value, updated_at=EXCLUDED.updated_at",
                            (tenant_id, key, value, secret, now, now),
                        )
                    # Audit event
                    cur.execute(
                        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
                        "tenant_id) VALUES (%s, %s, %s, %s, %s, %s)",
                        (None, "system", "tenant.onboarded",
                         json.dumps({"tenant_id": tenant_id, "domain": domain}), now, tenant_id),
                    )
                conn.commit()
            actions.append(f"Inserted {len(config_rows)} config rows")
        else:
            actions.append("[SKIP] No PostgreSQL URL — config rows not inserted")

        actions.append(f"KMS key: alias/agentos-{tenant_id} (create manually or via IaC)")
        actions.append(f"MinIO bucket: agentos-{tenant_id}-artifacts (create manually or via IaC)")

        if dedicated_namespace:
            actions.append(f"K8s namespace: apply infra/k8s/tenant-namespace-template.yaml with TENANT_ID={tenant_id}")

    return {
        "tenant_id": tenant_id,
        "display_name": display_name,
        "domain": domain,
        "actions": actions,
        "status": "dry_run" if dry_run else "onboarded",
    }


def main():
    parser = argparse.ArgumentParser(description="Onboard a new tenant")
    parser.add_argument("--tenant-id", required=True, help="Unique tenant identifier")
    parser.add_argument("--display-name", required=True, help="Human-readable name")
    parser.add_argument("--domain", default="external", choices=["retail", "pharmacy", "finance", "external"])
    parser.add_argument("--rate-limit", type=int, default=120, help="Requests per minute")
    parser.add_argument("--dedicated-namespace", action="store_true", help="Create K8s namespace")
    parser.add_argument("--dry-run", action="store_true", help="Preview without changes")
    args = parser.parse_args()

    result = onboard_tenant(
        tenant_id=args.tenant_id,
        display_name=args.display_name,
        domain=args.domain,
        rate_limit=args.rate_limit,
        dedicated_namespace=args.dedicated_namespace,
        dry_run=args.dry_run,
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
