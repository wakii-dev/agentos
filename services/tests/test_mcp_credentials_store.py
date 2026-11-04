"""Owner credentials + per-usage bindings — schema, writers, readiness (mcp-enabler T-4).

Red when reverted, per guarantee:
  * migration twice → ``test_migration_applies_twice``
  * consent / owner-only / no read-back → the ``register_*`` tests
  * binding is per usage → ``test_binding_is_per_usage_not_per_skill``
  * R-11 admin binds own credential only → ``test_admin_*``
  * owner change invalidates (trigger) → ``test_owner_change_revokes_bindings``
  * revoke cascades → ``test_revoke_credential_revokes_its_bindings``
  * expiry → ``test_expired_credential_is_not_ready`` / ``test_expiry_job_*``
"""
from __future__ import annotations

from types import SimpleNamespace

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_credentials_resolve import missing_credentials

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    NEW_OWNER,
    OWNER,
    PAT,
    PAT_2,
    SERVER,
    TENANT,
    WORKER,
    WORKFLOW,
    apply_credentials,
    cred_db,
    future,
    seed,
    vault,
)


def _register(conn, vault, **kw):
    args = dict(tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER, secret=PAT,
                expires_at=future(), consent_text_version=CONSENT, actor=OWNER)
    args.update(kw)
    return mc.register_credential(conn, vault, **args)


def _missing(conn) -> dict[str, str]:
    rows = missing_credentials(conn, tenant_id=TENANT, workflow_id=WORKFLOW,
                               definition=_definition(conn))
    return {r["usage_id"]: r["reason"] for r in rows}


def _definition(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT definition_json FROM workflows WHERE id = %s", (WORKFLOW,))
        return cur.fetchone()["definition_json"]


# ── schema ───────────────────────────────────────────────────────────────────

def test_migration_applies_twice(cred_db):
    apply_credentials(cred_db)
    apply_credentials(cred_db)
    with cred_db.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = "
                    "'tool_invocations' AND column_name IN ('credential_id','skill_id')")
        assert len(cur.fetchall()) == 2
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = "
                    "'mcp_servers' AND column_name = 'credential_headers'")
        assert cur.fetchone() is not None


def test_token_strategy_check_accepts_skill_owner_secret_only_as_listed(cred_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        with cred_db.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET token_strategy = 'owner_pat'")
    cred_db.rollback()


def test_credential_row_without_consent_is_unrepresentable(cred_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        with cred_db.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, "
                " vault_ref, expires_at, consent_at, consent_text_version, created_by) "
                "VALUES ('c1', %s, %s, %s, 'k', NOW() + interval '1 day', NOW(), ' ', %s)",
                (TENANT, OWNER, SERVER, OWNER))
    cred_db.rollback()


# ── register / rotate / revoke ───────────────────────────────────────────────

def test_register_requires_consent(cred_db, vault):
    with pytest.raises(mc.CredentialRefused, match="consent_required"):
        _register(cred_db, vault, consent_text_version="")


def test_register_is_owner_or_admin_only(cred_db, vault):
    with pytest.raises(mc.CredentialRefused, match="forbidden"):
        _register(cred_db, vault, actor="someone.else")
    assert _register(cred_db, vault, actor="tenant.admin", is_admin=True)["owner_sub"] == OWNER


@pytest.mark.parametrize("kw,code", [
    ({"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}, "invalid_expiry"),
    ({"expires_at": future(mc.MAX_CREDENTIAL_DAYS + 5)}, "invalid_expiry"),
    ({"expires_at": datetime.now() + timedelta(days=1)}, "invalid_expiry"),
    ({"secret": "a\r\nX-Evil: 1"}, "invalid_secret"),
    ({"server_key": "unknown"}, "server_not_owner_secret"),
])
def test_register_refuses(cred_db, vault, kw, code):
    with pytest.raises(mc.CredentialRefused, match=code):
        _register(cred_db, vault, **kw)


def test_register_never_returns_or_stores_the_value_in_the_table(cred_db, vault):
    meta = _register(cred_db, vault)
    assert PAT not in repr(meta) and "vault_ref" not in meta
    with cred_db.cursor() as cur:
        cur.execute("SELECT row_to_json(c)::text AS j FROM mcp_credentials c")
        assert PAT not in cur.fetchone()["j"]
        cur.execute("SELECT payload_json::text AS j FROM audit_events "
                    "WHERE event_type = 'mcp.credential.registered'")
        audit = cur.fetchone()["j"]
    assert PAT not in audit and meta["id"] in audit
    assert all(PAT not in repr(r) for r in mc.list_credentials(cred_db, tenant_id=TENANT))


def test_rotate_keeps_id_and_replaces_value(cred_db, vault):
    cred = _register(cred_db, vault)
    mc.rotate_credential(cred_db, vault, tenant_id=TENANT, credential_id=cred["id"],
                         secret=PAT_2, expires_at=future(60), actor=OWNER)
    key = f"api_cred:{TENANT}:{mc.vault_op_ref(cred['id'])}:token"
    vault.bind_worker(key, WORKER)
    got = vault.get(key, tenant_id=TENANT, caller_kind="service", caller_worker_id=WORKER)
    assert got == PAT_2.encode()


def test_an_admin_revokes_but_never_rotates_another_persons_value(cred_db, vault):
    """Review P2 (R-11 c): a PAT acts as its owner, so only the owner supplies its value."""
    cred = _register(cred_db, vault)
    with pytest.raises(mc.CredentialRefused, match="forbidden"):
        mc.rotate_credential(cred_db, vault, tenant_id=TENANT, credential_id=cred["id"],
                             secret=PAT_2, expires_at=future(60), actor="tenant.admin",
                             is_admin=True)
    cred_db.rollback()
    key = f"api_cred:{TENANT}:{mc.vault_op_ref(cred['id'])}:token"
    vault.bind_worker(key, WORKER)
    got = vault.get(key, tenant_id=TENANT, caller_kind="service", caller_worker_id=WORKER)
    assert got != PAT_2.encode()
    assert mc.revoke_credential(cred_db, vault, tenant_id=TENANT, credential_id=cred["id"],
                                actor="tenant.admin", is_admin=True) is not None


# ── bindings ─────────────────────────────────────────────────────────────────

def _bind(conn, vault, cred_id, usage="s_search_a", **kw):
    args = dict(tenant_id=TENANT, workflow_id=WORKFLOW, usage_id=usage, server_key=SERVER,
                credential_id=cred_id, actor=OWNER)
    args.update(kw)
    return mc.bind_credential(conn, vault, **args)


def test_binding_is_per_usage_not_per_skill(cred_db, vault):
    """Same shared skill used twice: binding usage A leaves usage B missing."""
    cred = _register(cred_db, vault)
    assert _missing(cred_db) == {"s_search_a": "missing", "s_search_b": "missing"}
    _bind(cred_db, vault, cred["id"], usage="s_search_a")
    assert _missing(cred_db) == {"s_search_b": "missing"}


def test_missing_message_names_skill_and_system(cred_db):
    rows = missing_credentials(cred_db, tenant_id=TENANT, workflow_id=WORKFLOW,
                               definition=_definition(cred_db))
    assert rows[0]["message"] == ("Kỹ năng 'tracker-search' của quy trình 'Tra cứu' chưa "
                                  "có kết nối Tracker — chủ sở hữu cần đăng ký.")


def test_bulk_bind_covers_every_usage_of_the_server(cred_db, vault):
    cred = _register(cred_db, vault)
    bound = mc.bind_credential_for_server(cred_db, vault, tenant_id=TENANT,
                                          worker_id=WORKER, server_key=SERVER,
                                          credential_id=cred["id"], actor=OWNER)
    assert {b["usage_id"] for b in bound} == {"s_search_a", "s_search_b"}
    assert _missing(cred_db) == {}


def test_only_the_owner_binds_and_only_their_own_credential(cred_db, vault):
    cred = _register(cred_db, vault)
    with pytest.raises(mc.CredentialRefused, match="forbidden"):
        _bind(cred_db, vault, cred["id"], actor="someone.else")
    foreign = _register(cred_db, vault, owner_sub="other.owner", actor="admin",
                        is_admin=True)
    with pytest.raises(mc.CredentialRefused, match="not_owner_credential"):
        _bind(cred_db, vault, foreign["id"])


ADMIN = "platform.admin"


def _admin_bind(conn, vault, **kw):
    """R-11 (approver-executor-split): the admin registers + binds THEIR OWN credential."""
    cred = _register(conn, vault, owner_sub=ADMIN, actor=ADMIN, is_admin=True)
    _bind(conn, vault, cred["id"], actor=ADMIN, is_admin=True, **kw)
    return cred


def test_admin_binds_own_credential_to_another_owners_workflow(cred_db, vault):
    from services.runtime.tools.mcp_credentials_resolve import resolve_owner_credential

    cred = _admin_bind(cred_db, vault)
    assert _missing(cred_db) == {"s_search_b": "missing"}  # binding stays valid
    bound = resolve_owner_credential(cred_db, tenant_id=TENANT, server_key=SERVER,
                                     usage_id="s_search_a", workflow_id=WORKFLOW)
    assert (bound.credential_id, bound.owner_sub) == (cred["id"], ADMIN)  # acting_as
    with cred_db.cursor() as cur:
        cur.execute("SELECT actor, payload_json FROM audit_events "
                    "WHERE event_type = 'mcp.credential.bound'")
        row = cur.fetchone()
    assert row["actor"] == ADMIN
    assert row["payload_json"]["bound_by"] == ADMIN
    assert row["payload_json"]["credential_owner"] == ADMIN


def test_approval_card_names_the_bound_credentials_owner(cred_db, vault):
    """R-5 × R-11: the card names whose credential WILL act — the admin's when the admin
    bound their own, the workflow owner when the usage is not bound yet."""
    from services.runtime.tools.approval_preview import _bound_executor

    def named(usage_id: str):
        return _bound_executor(cred_db, tenant_id=TENANT, workflow_id=WORKFLOW,
                               candidate={"step_id": usage_id, "server": SERVER})

    _admin_bind(cred_db, vault)
    assert named("s_search_a") == ADMIN
    assert named("s_search_b") is None   # unbound ⇒ the card falls back to the owner


def test_admin_never_binds_a_third_persons_credential(cred_db, vault):
    third = _register(cred_db, vault, owner_sub="third.person", actor=ADMIN, is_admin=True)
    with pytest.raises(mc.CredentialRefused, match="not_owner_credential"):
        _bind(cred_db, vault, third["id"], actor=ADMIN, is_admin=True)


def test_admins_credential_bound_by_someone_else_is_not_ready(cred_db, vault):
    """Run-time check mirrors the bind rule: the admin's credential is valid only on a
    binding the admin made (``bound_by``) — a row naming another binder is refused."""
    _admin_bind(cred_db, vault)
    with cred_db.cursor() as cur:
        cur.execute("UPDATE skill_credential_bindings SET bound_by = %s", (OWNER,))
    cred_db.commit()
    assert _missing(cred_db)["s_search_a"] == "owner_changed"


def test_admin_bound_credential_still_revokes_and_follows_owner_change(cred_db, vault):
    cred = _admin_bind(cred_db, vault)
    assert mc.revoke_credential(cred_db, vault, tenant_id=TENANT,
                                credential_id=cred["id"], actor=ADMIN) == 1
    assert _missing(cred_db)["s_search_a"] == "binding_revoked"
    _admin_bind(cred_db, vault)
    with cred_db.cursor() as cur:
        cur.execute("UPDATE workers SET owner_sub = %s WHERE worker_id = %s",
                    (NEW_OWNER, WORKER))
    cred_db.commit()
    assert _missing(cred_db)["s_search_a"] == "binding_revoked"


def test_admin_binding_keeps_the_consent_rule(cred_db, vault):
    cred = _register(cred_db, vault, owner_sub=ADMIN, actor=ADMIN, is_admin=True,
                     consent_text_version=mc.PERSONAL_PAT_CONSENT_VERSION)
    with pytest.raises(mc.CredentialRefused, match="consent_scope"):
        _bind(cred_db, vault, cred["id"], actor=ADMIN, is_admin=True)


def test_admin_is_offered_their_own_credential_as_a_bind_candidate(cred_db, vault):
    """The Portal offers exactly what the bind rule accepts: the owner's, plus the
    admin viewer's own (R-11) — never a third person's."""
    from services.api import _mcp_credentials_view as view

    own = _register(cred_db, vault)
    admin = _register(cred_db, vault, owner_sub=ADMIN, actor=ADMIN, is_admin=True)
    _register(cred_db, vault, owner_sub="third.person", actor=ADMIN, is_admin=True)
    wf = {"tenant_id": TENANT, "owner": OWNER}
    offered = {c["id"] for c in view.bind_candidates(cred_db, wf, {SERVER: {}})}
    assert offered == {own["id"]}
    as_admin = SimpleNamespace(username=ADMIN, is_admin=True)
    offered = {c["id"] for c in view.bind_candidates(cred_db, wf, {SERVER: {}},
                                                     viewer=as_admin)}
    assert offered == {own["id"], admin["id"]}
    not_admin = SimpleNamespace(username=ADMIN, is_admin=False)
    offered = {c["id"] for c in view.bind_candidates(cred_db, wf, {SERVER: {}},
                                                     viewer=not_admin)}
    assert offered == {own["id"]}


def test_binding_an_unknown_usage_is_refused(cred_db, vault):
    cred = _register(cred_db, vault)
    with pytest.raises(mc.CredentialRefused, match="unknown_usage"):
        _bind(cred_db, vault, cred["id"], usage="s_note")


def test_owner_change_revokes_bindings(cred_db, vault):
    cred = _register(cred_db, vault)
    _bind(cred_db, vault, cred["id"])
    with cred_db.cursor() as cur:
        cur.execute("UPDATE workers SET owner_sub = %s WHERE worker_id = %s",
                    (NEW_OWNER, WORKER))
        cur.execute("SELECT status, revoke_reason FROM skill_credential_bindings")
        row = cur.fetchone()
    cred_db.commit()
    assert (row["status"], row["revoke_reason"]) == ("revoked", "owner_changed")
    assert _missing(cred_db)["s_search_a"] == "binding_revoked"


def test_revoke_credential_revokes_its_bindings(cred_db, vault):
    cred = _register(cred_db, vault)
    _bind(cred_db, vault, cred["id"])
    assert mc.revoke_credential(cred_db, vault, tenant_id=TENANT,
                                credential_id=cred["id"], actor=OWNER) == 1
    assert _missing(cred_db)["s_search_a"] == "binding_revoked"


def test_expired_credential_is_not_ready(cred_db, vault):
    cred = _register(cred_db, vault)
    _bind(cred_db, vault, cred["id"])
    with cred_db.cursor() as cur:
        cur.execute("UPDATE mcp_credentials SET expires_at = NOW() - interval '1 second'")
    cred_db.commit()
    assert _missing(cred_db)["s_search_a"] == "expired"


def test_expiry_job_marks_expired_and_reminds_once(cred_db, vault):
    soon = _register(cred_db, vault, expires_at=future(3))
    lapsed = _register(cred_db, vault)
    with cred_db.cursor() as cur:
        cur.execute("UPDATE mcp_credentials SET expires_at = NOW() - interval '1 second' "
                    "WHERE id = %s", (lapsed["id"],))
    cred_db.commit()
    assert [r["id"] for r in mc.mark_expired_credentials(cred_db)] == [lapsed["id"]]
    assert [r["id"] for r in mc.credentials_due_for_reminder(cred_db)] == [soon["id"]]
    assert mc.credentials_due_for_reminder(cred_db) == []


def test_missing_credentials_by_workflow_version(cred_db):
    with cred_db.cursor() as cur:
        cur.execute("INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
                    "definition_json) SELECT 'wfv_c', id, tenant_id, '1.0.0', definition_json "
                    "FROM workflows WHERE id = %s", (WORKFLOW,))
    cred_db.commit()
    assert {r["usage_id"] for r in missing_credentials(cred_db,
                                                       workflow_version_id="wfv_c")} == {
        "s_search_a", "s_search_b"}


def test_servers_on_other_strategies_need_no_binding(pg_conn):
    seed(pg_conn, strategy="user")
    assert missing_credentials(pg_conn, tenant_id=TENANT, workflow_id=WORKFLOW,
                               definition=_definition(pg_conn)) == []


@pytest.mark.parametrize("module", ["services.runtime.tools.mcp_credentials_ddl",
                                    "services.runtime.tools.mcp_credentials_call",
                                    "services.runtime.migrations.mcp_credentials"])
def test_module_imports_cold_without_a_cycle(module):
    """Each entry point imports first in a fresh interpreter (a DDL→migrations import
    at module load once cycled back through ``migrations/__init__``)."""
    import os
    import subprocess
    import sys

    proc = subprocess.run([sys.executable, "-c", f"import {module}"], capture_output=True,
                          text=True, env={**os.environ}, timeout=120)
    assert proc.returncode == 0, proc.stderr[-800:]
