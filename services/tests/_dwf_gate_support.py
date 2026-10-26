"""Shared helpers for the credential readiness gate tests (mcp-enabler T-6, factory T-7).

Reuses the ``skill_owner_secret`` seed of ``_mcp_credentials_support`` (real PG, real
DDL, in-memory vault double) and adds the one thing the doors need: an owner credential
bound to some usages.
"""
from __future__ import annotations

import json

from services.runtime.tools import mcp_credentials as mc

from ._mcp_credentials_support import (
    CONSENT,
    DEFINITION,
    HEADER,
    OWNER,
    PAT,
    SERVER,
    TENANT,
    WORKFLOW,
    future,
)

USAGES = ("s_search_a", "s_search_b")


def bind_all(conn, vault, usages=USAGES, *, workflow_id: str = WORKFLOW) -> str:
    """Register the owner's credential and bind it to ``usages``; returns its id."""
    cred = mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER, secret=PAT,
        expires_at=future(), consent_text_version=CONSENT, actor=OWNER)
    for usage in usages:
        mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=workflow_id,
                           usage_id=usage, server_key=SERVER, credential_id=cred["id"],
                           actor=OWNER)
    return cred["id"]


def owner_secret_server(conn, tenant: str = TENANT) -> None:
    """Only the ``skill_owner_secret`` server row (for workflows created elsewhere)."""
    from services.runtime.migrations.mcp_credentials import apply_postgres as apply_cred
    from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

    apply_hub(conn)
    apply_cred(conn)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers) "
            "VALUES (%s, %s, %s, 'Tracker', 'http://tracker.svc.cluster.local:8000', "
            " 'skill_owner_secret', 'L0', 30, %s::jsonb) "
            "ON CONFLICT (tenant_id, server_key) DO NOTHING",
            (f"mcps_{tenant}_tr", tenant, SERVER, json.dumps({HEADER: "secret"})))
    conn.commit()


def status_of(conn, workflow_id: str = WORKFLOW) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM workflows WHERE id = %s", (workflow_id,))
        row = cur.fetchone()
    return row["status"] if isinstance(row, dict) else row[0]


__all__ = ["DEFINITION", "USAGES", "bind_all", "owner_secret_server", "status_of"]
