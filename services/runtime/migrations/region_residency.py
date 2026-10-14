"""Region residency migration: add region_code to tenant_config.

WS 4.1 — Multi-region deployment: tenant-region binding.
"""
from __future__ import annotations

POSTGRES_REGION_RESIDENCY = [
    """
    ALTER TABLE tenant_config
    ADD COLUMN IF NOT EXISTS region_code TEXT NOT NULL DEFAULT 'vn'
    """,
    "CREATE INDEX IF NOT EXISTS idx_tenant_config_region ON tenant_config(region_code)",
    """
    COMMENT ON COLUMN tenant_config.region_code IS
    'ISO-style region code (vn, jp, eu, us). Determines data residency and routing.'
    """,
]

VALID_REGIONS = ("vn", "jp", "eu", "us")


def apply_postgres(conn) -> None:
    """Apply region residency column to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_REGION_RESIDENCY:
            cur.execute(ddl)
    conn.commit()


def validate_region(region_code: str) -> bool:
    """Check if region_code is valid."""
    return region_code in VALID_REGIONS
