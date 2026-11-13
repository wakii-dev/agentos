"""Shared real-PostgreSQL fixtures for the session-remediation suites (pkg 2B, op 4).

ONE place that boots the real API against a migrated PostgreSQL clone with the REAL
``SessionVault`` bound (not the conftest in-memory double), and ONE set of seeders for the
four canonical owner shapes. Both remediation suites import from here so the wiring cannot
drift between them:

* ``test_session_remediation_revoke_pg.py`` — the pre-revoke snapshot transaction
* ``test_session_remediation_routes_pg.py`` — ``GET`` / ``apply`` and the error matrix

The real vault matters: the revoke transaction locks the ``sessions`` row and writes the
descriptor on the SAME connection, so the session has to actually live in this database.
"""
from __future__ import annotations

import importlib
import os
from unittest.mock import patch

import pytest

from services.tests._vault_real import load_real_vault_class

try:
    from cryptography.fernet import Fernet
    HAS_CRYPTO = True
except ImportError:  # pragma: no cover - cryptography is a hard dependency here
    HAS_CRYPTO = False

TENANT = "fptshop"
#: The only seeded ``platform.admin`` identity lives in this chain (see ``auth.SEED_USERS``),
#: so an ADMIN-authority case must seed its session in this tenant — a cross-tenant admin
#: correctly gets the tenant-scoped 404.
ADMIN_TENANT = "long_chau"
FOREIGN_TENANT = "longchau_other"
OWNER = "finance.lead"
ADMIN = "admin.platform"
OTHER_USER = "finance.approver"
PORTAL = "cqt_portal"
OTHER_PORTAL = "bi_report"
BLOB = b'{"cookies": [{"name": "SSO", "value": "x"}]}'


def auth(client, username: str) -> dict:
    token = client.post(
        "/auth/login", json={"username": username, "password": "demo"}
    ).json().get("access_token", "")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api(pg_store):
    """Real API + real PostgreSQL + REAL SessionVault; yields ``(client, vault)``."""
    if not HAS_CRYPTO:  # pragma: no cover
        pytest.skip("cryptography (Fernet) not available")
    key = Fernet.generate_key().decode()
    env = {
        "AGENTOS_DB_URL": pg_store.dsn,
        "AGENTOS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": key,
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault

        real_cls = load_real_vault_class()
        vault_mod.SessionVault = real_cls
        import services.api.app as app_mod
        import services.api.routes_sessions as rs

        importlib.reload(app_mod)
        app_mod._store = pg_store
        rs._vault_instance = None
        from fastapi.testclient import TestClient

        client = TestClient(app_mod.app, raise_server_exceptions=False)
        try:
            yield client, rs._get_vault()
        finally:
            rs._vault_instance = None
            vault_mod.SessionVault = TestSessionVault
            importlib.reload(app_mod)


def sql(pg_store, statement, params=()):
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        cur = c.execute(statement, params)
        rows = cur.fetchall() if cur.description else []
        c.commit()
    return rows


# ── seeders ──────────────────────────────────────────────────────────────────

def seed_session(vault, key: str, *, actor: str = OWNER, source_system: str | None = PORTAL,
                 tenant_id: str = TENANT, status: str = "captured") -> str:
    """A captured session row owned by ``actor`` (the real vault, real ciphertext)."""
    vault.put(key, BLOB, actor=actor, source_system=source_system, tenant_id=tenant_id)
    meta = vault.read_meta(key, tenant_id=tenant_id) or {}
    meta["status"] = status
    vault._write_meta(key, meta, tenant_id=tenant_id)
    return key


def seed_worker(pg_store, worker_id: str) -> str:
    sql(
        pg_store,
        "INSERT INTO workers (worker_id, display_name, tenant_id) VALUES (%s, %s, 'frt') ON CONFLICT (worker_id) DO NOTHING",
        (worker_id, worker_id),
    )
    return worker_id


def seed_recording(pg_store, recording_id: str, *, worker_id: str, session_key: str,
                   tenant_id: str = TENANT, version: int = 1) -> str:
    seed_worker(pg_store, worker_id)
    # v3: skill_recordings.skill_id → skills(id); seed the FK parent.
    sql(
        pg_store,
        "INSERT INTO skills (id, tenant_id, skill_type, name) "
        "VALUES (%s, %s, 'fetch', %s) ON CONFLICT (id) DO NOTHING",
        (worker_id, tenant_id, worker_id),
    )
    sql(
        pg_store,
        "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, recorded_steps, "
        "recorded_by, status, session_ref) VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s) "
        "ON CONFLICT (id) DO UPDATE SET session_ref = EXCLUDED.session_ref",
        (recording_id, worker_id, tenant_id, version, "[]", OWNER, "active", session_key),
    )
    return recording_id


def seed_workflow_binding(pg_store, *, session_key: str, worker_id: str, scope: str,
                          workflow_id: str | None = None, team_session_id: str | None = None,
                          recording_id: str | None = None, tenant_id: str = TENANT) -> None:
    sql(
        pg_store,
        "INSERT INTO workflow_session_bindings (tenant_id, workflow_id, team_session_id, "
        "worker_id, recording_id, session_key, scope, bound_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, workflow_id, team_session_id, worker_id, recording_id, session_key,
         scope, OWNER),
    )


def seed_all_four_owners(pg_store, vault, session_key: str, *, tenant_id: str = TENANT,
                         suffix: str = "") -> dict:
    """One of EVERY canonical owner shape, pointing at ``session_key``.

    Returns the identifiers so a test can assert the exact resulting target set.
    """
    ids = {
        "recording_id": f"rec_op4_a{suffix}",
        "recording_worker": f"an_rec{suffix}",
        "draft_team_session": f"ts_op4{suffix}",
        "draft_worker": f"an_draft{suffix}",
        "published_workflow": f"wf_op4{suffix}",
        "published_worker": f"an_pub{suffix}",
        "direct_worker": f"an_direct{suffix}",
    }
    seed_recording(pg_store, ids["recording_id"], worker_id=ids["recording_worker"],
                   session_key=session_key, tenant_id=tenant_id)
    seed_worker(pg_store, ids["draft_worker"])
    seed_workflow_binding(pg_store, session_key=session_key, worker_id=ids["draft_worker"],
                          scope="draft", team_session_id=ids["draft_team_session"],
                          tenant_id=tenant_id)
    seed_worker(pg_store, ids["published_worker"])
    seed_workflow_binding(pg_store, session_key=session_key, worker_id=ids["published_worker"],
                          scope="published", workflow_id=ids["published_workflow"],
                          recording_id=ids["recording_id"], tenant_id=tenant_id)
    seed_worker(pg_store, ids["direct_worker"])
    vault.bind_worker(session_key, ids["direct_worker"], bound_by=OWNER)
    vault.mark_service_eligible(session_key, ids["direct_worker"], by=ADMIN, eligible=True)
    return ids


def expected_targets(ids: dict) -> list[dict]:
    """The order-normalized wire form of :func:`seed_all_four_owners`' target set."""
    from services.runtime.session_remediation import normalize_targets, target_payload

    return target_payload(normalize_targets([
        {"owner_kind": "worker", "worker_id": ids["direct_worker"], "service_eligible": True,
         "authorized_by": ADMIN, "bound_by": OWNER},
        {"owner_kind": "recording", "recording_id": ids["recording_id"]},
        {"owner_kind": "workflow", "workflow_scope": "draft",
         "team_session_id": ids["draft_team_session"], "worker_id": ids["draft_worker"],
         "recording_id": None},
        {"owner_kind": "workflow", "workflow_scope": "published",
         "workflow_id": ids["published_workflow"], "worker_id": ids["published_worker"],
         "recording_id": ids["recording_id"]},
    ]))


def descriptor_row(pg_store, remediation_id: str) -> dict:
    rows = sql(
        pg_store,
        "SELECT remediation_id::text AS remediation_id, tenant_id, owner_subject, action, "
        "state, source_session_key, source_system, binding_targets, return_to, "
        "target_set_hash, created_at, expires_at, applied_at, destination_session_key "
        "FROM session_remediations WHERE remediation_id = %s",
        (remediation_id,),
    )
    return dict(rows[0]) if rows else {}
