"""Characterization of the PRODUCTION ``SessionVault`` surfaces — real PostgreSQL.

Companion to ``test_session_vault_characterization`` (core crypto + ``get`` gates).
Locks the behavior of the three surfaces the Stage-11 split relocates:

  * session ↔ worker bindings (bind / unbind / list, re-bind refreshes ``bound_at``,
    service-eligible delegation, re-login inheritance)
  * session metadata + status lifecycle (rename, transfer_owner, revoke, mark_expired,
    list_sessions owner scoping, find_session_by_entity, read/write meta)
  * the portal catalog (non-secret config; entities JSONB dual-decode)

Real migrated PostgreSQL clone (``pg_store``); no SQLite, no mocks.
"""
from __future__ import annotations

import pytest

from services.tests._vault_real import real_vault

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) not available")

_TENANT = "fptshop"
_OTHER = "longchau"
_OWNER = "finance.lead"
_BLOB = b'{"cookies": []}'


@pytest.fixture
def vault(pg_store, monkeypatch):
    return real_vault(
        dsn=pg_store.dsn, key=Fernet.generate_key().decode(), monkeypatch=monkeypatch
    )


def _sql(pg_store, sql, params=()):
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        cur = c.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        c.commit()
    return rows


def _seed(vault, key, *, tenant=_TENANT, actor=_OWNER):
    vault.put(key, _BLOB, actor=actor, tenant_id=tenant)


# ── session ↔ worker bindings ────────────────────────────────────────────────
def test_bind_list_unbind_workers(vault):
    _seed(vault, "b1")
    vault.bind_worker("b1", "worker_a", bound_by=_OWNER)
    vault.bind_worker("b1", "worker_b")
    assert sorted(vault.bound_workers("b1")) == ["worker_a", "worker_b"]
    vault.unbind_worker("b1", "worker_a")
    assert vault.bound_workers("b1") == ["worker_b"]


def test_bound_workers_empty_for_unknown_session(vault):
    assert vault.bound_workers("b_absent") == []


def test_rebind_refreshes_bound_at_and_bound_by(vault, pg_store):
    _seed(vault, "b2")
    vault.bind_worker("b2", "worker_a", bound_by="first")
    before = _sql(pg_store, "SELECT bound_at, bound_by FROM session_worker_binding "
                            "WHERE session_key=%s AND worker_id=%s", ("b2", "worker_a"))[0]
    vault.bind_worker("b2", "worker_a", bound_by="second")
    after = _sql(pg_store, "SELECT bound_at, bound_by FROM session_worker_binding "
                           "WHERE session_key=%s AND worker_id=%s", ("b2", "worker_a"))[0]
    assert after["bound_at"] >= before["bound_at"]
    assert after["bound_by"] == "second"
    assert len(_sql(pg_store, "SELECT 1 FROM session_worker_binding WHERE session_key=%s",
                    ("b2",))) == 1


def test_unbind_unknown_pair_is_a_noop(vault):
    _seed(vault, "b3")
    vault.unbind_worker("b3", "never_bound")  # must not raise
    assert vault.bound_workers("b3") == []


# ── service-eligible delegation ─────────────────────────────────────────────
def test_mark_service_eligible_requires_existing_binding(vault):
    _seed(vault, "e1")
    assert vault.mark_service_eligible("e1", "worker_a", by=_OWNER) is False


def test_mark_service_eligible_sets_flag_and_authorized_by(vault, pg_store):
    _seed(vault, "e2")
    vault.bind_worker("e2", "worker_a")
    assert vault.mark_service_eligible("e2", "worker_a", by=_OWNER) is True
    row = _sql(pg_store, "SELECT service_eligible, authorized_by FROM session_worker_binding "
                         "WHERE session_key=%s", ("e2",))[0]
    assert row["service_eligible"] is True and row["authorized_by"] == _OWNER


def test_mark_service_eligible_revoke_keeps_authorized_by(vault, pg_store):
    _seed(vault, "e3")
    vault.bind_worker("e3", "worker_a")
    vault.mark_service_eligible("e3", "worker_a", by=_OWNER)
    assert vault.mark_service_eligible("e3", "worker_a", by="admin", eligible=False) is True
    row = _sql(pg_store, "SELECT service_eligible, authorized_by FROM session_worker_binding "
                         "WHERE session_key=%s", ("e3",))[0]
    assert row["service_eligible"] is False and row["authorized_by"] == "admin"


def test_service_eligible_bindings_tenant_scoped_and_flag_filtered(vault):
    _seed(vault, "e4")
    _seed(vault, "e5", tenant=_OTHER)
    _seed(vault, "e6")
    for k in ("e4", "e5", "e6"):
        vault.bind_worker(k, "worker_a")
    vault.mark_service_eligible("e4", "worker_a", by=_OWNER)
    vault.mark_service_eligible("e5", "worker_a", by=_OWNER)
    assert vault.service_eligible_bindings(tenant_id=_TENANT) == [
        {"session_key": "e4", "worker_id": "worker_a"}
    ]
    assert vault.service_eligible_bindings(tenant_id=_OTHER) == [
        {"session_key": "e5", "worker_id": "worker_a"}
    ]


def test_service_eligible_bindings_excludes_revoked_sessions(vault):
    _seed(vault, "e7")
    vault.bind_worker("e7", "worker_a")
    vault.mark_service_eligible("e7", "worker_a", by=_OWNER)
    vault.revoke("e7")
    assert vault.service_eligible_bindings(tenant_id=_TENANT) == []


def test_service_eligible_bindings_empty_worker_set_short_circuits(vault):
    _seed(vault, "e8")
    vault.bind_worker("e8", "worker_a")
    vault.mark_service_eligible("e8", "worker_a", by=_OWNER)
    assert vault.service_eligible_bindings(tenant_id=_TENANT, worker_ids=set()) == []
    assert vault.service_eligible_bindings(tenant_id=_TENANT, worker_ids={"worker_a"}) == [
        {"session_key": "e8", "worker_id": "worker_a"}
    ]
    assert vault.service_eligible_bindings(tenant_id=_TENANT, worker_ids={"worker_z"}) == []


# ── re-login inheritance ────────────────────────────────────────────────────
def test_inherit_bindings_moves_worker_bindings_and_reports_counts(vault):
    _seed(vault, "old1")
    _seed(vault, "new1")
    vault.bind_worker("old1", "worker_a", bound_by=_OWNER)
    counts = vault.inherit_bindings("old1", "new1", tenant_id=_TENANT)
    assert counts == {"recordings": 0, "workflow_bindings": 0, "worker_bindings": 1}
    assert vault.bound_workers("old1") == []
    assert vault.bound_workers("new1") == ["worker_a"]


def test_inherit_bindings_is_idempotent(vault):
    _seed(vault, "old2")
    _seed(vault, "new2")
    vault.bind_worker("old2", "worker_a")
    vault.inherit_bindings("old2", "new2", tenant_id=_TENANT)
    assert vault.inherit_bindings("old2", "new2", tenant_id=_TENANT) == {
        "recordings": 0, "workflow_bindings": 0, "worker_bindings": 0}
    assert vault.bound_workers("new2") == ["worker_a"]


def test_inherit_bindings_preserves_service_eligibility(vault, pg_store):
    _seed(vault, "old3")
    _seed(vault, "new3")
    vault.bind_worker("old3", "worker_a")
    vault.mark_service_eligible("old3", "worker_a", by=_OWNER)
    vault.inherit_bindings("old3", "new3", tenant_id=_TENANT)
    row = _sql(pg_store, "SELECT service_eligible, authorized_by FROM session_worker_binding "
                         "WHERE session_key=%s", ("new3",))[0]
    assert row["service_eligible"] is True and row["authorized_by"] == _OWNER


def test_inherit_bindings_merges_onto_existing_binding(vault, pg_store):
    _seed(vault, "old4")
    _seed(vault, "new4")
    vault.bind_worker("old4", "worker_a")
    vault.bind_worker("new4", "worker_a")
    counts = vault.inherit_bindings("old4", "new4", tenant_id=_TENANT)
    assert counts["worker_bindings"] == 1
    assert len(_sql(pg_store, "SELECT 1 FROM session_worker_binding WHERE session_key=%s",
                    ("new4",))) == 1


# ── metadata: rename / transfer_owner ───────────────────────────────────────
def test_rename_updates_and_is_tenant_scoped(vault):
    _seed(vault, "m1")
    assert vault.rename("m1", "  Portal A  ", tenant_id=_TENANT) is True
    assert vault.read_meta("m1", tenant_id=_TENANT)["name"] == "Portal A"
    assert vault.rename("m1", "X", tenant_id=_OTHER) is False
    assert vault.rename("absent", "X", tenant_id=_TENANT) is False


def test_rename_rejects_blank_name(vault):
    _seed(vault, "m2")
    with pytest.raises(ValueError, match="name must not be blank"):
        vault.rename("m2", "   ")


def test_transfer_owner_reassigns_actor_and_keeps_bindings(vault):
    _seed(vault, "m3")
    vault.bind_worker("m3", "worker_a")
    assert vault.transfer_owner("m3", "new.owner", tenant_id=_TENANT) is True
    assert vault.read_meta("m3", tenant_id=_TENANT)["actor"] == "new.owner"
    assert vault.bound_workers("m3") == ["worker_a"]
    assert vault.transfer_owner("m3", "x", tenant_id=_OTHER) is False
    assert vault.transfer_owner("absent", "x") is False


# ── status lifecycle: revoke / mark_expired ─────────────────────────────────
def test_revoke_wipes_blob_and_sets_status(vault, pg_store):
    _seed(vault, "r1")
    vault.revoke("r1")
    row = _sql(pg_store, "SELECT revoked, status, encrypted FROM sessions WHERE key=%s",
               ("r1",))[0]
    assert row["revoked"] is True and row["status"] == "revoked"
    assert bytes(row["encrypted"]) == b""


def test_revoke_is_a_silent_noop_on_tenant_mismatch(vault, pg_store):
    _seed(vault, "r2")
    vault.revoke("r2", tenant_id=_OTHER)
    row = _sql(pg_store, "SELECT revoked, encrypted FROM sessions WHERE key=%s", ("r2",))[0]
    assert row["revoked"] is False and bytes(row["encrypted"]) != b""


def test_revoke_missing_key_is_a_noop(vault):
    vault.revoke("r_absent", tenant_id=_TENANT)  # must not raise


def test_mark_expired_keeps_blob(vault, pg_store):
    _seed(vault, "x1")
    assert vault.mark_expired("x1", tenant_id=_TENANT) is True
    row = _sql(pg_store, "SELECT status, encrypted, "
                         "extract(epoch from expires_at) AS e FROM sessions WHERE key=%s",
               ("x1",))[0]
    assert row["status"] == "expired" and row["e"] is not None
    assert bytes(row["encrypted"]) != b""


def test_mark_expired_false_for_other_tenant_revoked_or_missing(vault):
    _seed(vault, "x2")
    assert vault.mark_expired("x2", tenant_id=_OTHER) is False
    vault.revoke("x2")
    assert vault.mark_expired("x2", tenant_id=_TENANT) is False
    assert vault.mark_expired("x_absent", tenant_id=_TENANT) is False


# ── list_sessions ───────────────────────────────────────────────────────────
def test_list_sessions_scopes_to_owner_unless_admin(vault):
    _seed(vault, "l1", actor="owner.a")
    _seed(vault, "l2", actor="owner.b")
    _seed(vault, "l3", actor="owner.a", tenant=_OTHER)
    mine = vault.list_sessions(tenant_id=_TENANT, actor="owner.a")
    assert [r["key"] for r in mine] == ["l1"]
    everyone = vault.list_sessions(tenant_id=_TENANT, actor="owner.a", is_admin=True)
    assert sorted(r["key"] for r in everyone) == ["l1", "l2"]
    cross = vault.list_sessions(actor="owner.a")
    assert sorted(r["key"] for r in cross) == ["l1", "l3"]


def test_list_sessions_returns_float_epochs_and_expected_columns(vault):
    """Exact projection. Two keys were ADDED on 2026-07-27 (TD-0129): ``policy_ready`` and
    ``policy_reason``, derived — never stored — so the Sessions tile stops reporting
    ``active`` for a session whose runs the gate refuses. The join that resolves them must
    not leak the matching policy itself, which is asserted below.
    """
    vault.put("l4", _BLOB, actor=_OWNER, ttl_seconds=60, tenant_id=_TENANT)
    row = vault.list_sessions(tenant_id=_TENANT, actor=_OWNER)[0]
    assert set(row) == {"key", "actor", "source_system", "entity", "name", "target_url",
                        "status", "created_at", "expires_at", "revoked",
                        "policy_ready", "policy_reason", "policy_state"}
    assert isinstance(row["created_at"], float) and isinstance(row["expires_at"], float)
    assert "encrypted" not in row
    # The derived flag is a boolean verdict; the pattern that produced it stays server-side.
    assert isinstance(row["policy_ready"], bool)
    assert "success_pattern" not in row and "_resolved_pattern" not in row


def test_list_sessions_newest_first(vault):
    import time as _t
    _seed(vault, "l5")
    _t.sleep(0.01)
    _seed(vault, "l6")
    assert [r["key"] for r in vault.list_sessions(tenant_id=_TENANT, actor=_OWNER)][0] == "l6"


# ── find_session_by_entity ──────────────────────────────────────────────────
def test_find_session_by_entity_filters_and_shape(vault):
    _seed(vault, "f1")
    vault._write_meta("f1", {"entity": "HCM", "status": "active"}, tenant_id=_TENANT)
    vault.put("f1", _BLOB, actor=_OWNER, source_system="report_frt", tenant_id=_TENANT)
    hit = vault.find_session_by_entity("HCM", source_system="report_frt", tenant_id=_TENANT)
    assert hit["key"] == "f1" and hit["entity"] == "HCM"
    assert set(hit) == {"key", "actor", "source_system", "entity", "tenant_id", "expires_at"}
    assert vault.find_session_by_entity("HCM", source_system="alepay",
                                        tenant_id=_TENANT) is None
    assert vault.find_session_by_entity("HCM", tenant_id=_OTHER) is None
    assert vault.find_session_by_entity("HNI", tenant_id=_TENANT) is None


def test_find_session_by_entity_skips_revoked_and_expired(vault, pg_store):
    _seed(vault, "f2")
    vault._write_meta("f2", {"entity": "DAG"}, tenant_id=_TENANT)
    vault.revoke("f2")
    assert vault.find_session_by_entity("DAG", tenant_id=_TENANT) is None
    _seed(vault, "f3")
    vault._write_meta("f3", {"entity": "DAG"}, tenant_id=_TENANT)
    _sql(pg_store, "UPDATE sessions SET expires_at=NOW() - interval '1 hour' WHERE key=%s",
         ("f3",))
    assert vault.find_session_by_entity("DAG", tenant_id=_TENANT) is None


# ── read_meta / _read_meta / _write_meta ────────────────────────────────────
def test_read_meta_matches_private_reader_and_columns(vault):
    _seed(vault, "meta1")
    pub = vault.read_meta("meta1", tenant_id=_TENANT)
    assert pub == vault._read_meta("meta1", tenant_id=_TENANT)
    assert set(pub) == {"key", "actor", "source_system", "entity", "name", "name_source",
                        "target_url", "success_pattern", "target_source", "status", "tenant_id",
                        "created_at", "expires_at", "revoked"}
    assert "encrypted" not in pub


def test_read_meta_none_for_missing_or_other_tenant(vault):
    _seed(vault, "meta2")
    assert vault.read_meta("meta_absent", tenant_id=_TENANT) is None
    assert vault.read_meta("meta2", tenant_id=_OTHER) is None
    assert vault.read_meta("meta2") is not None


def test_write_meta_sets_fields_and_coalesces_source_system(vault):
    vault.put("meta3", _BLOB, actor=_OWNER, source_system="report_frt", tenant_id=_TENANT)
    vault._write_meta("meta3", {
        "entity": "HCM", "name": "Report FRT", "target_url": "https://report.frt.vn",
        "success_pattern": "dashboard", "status": "active",
    }, tenant_id=_TENANT)
    meta = vault.read_meta("meta3", tenant_id=_TENANT)
    assert meta["entity"] == "HCM" and meta["name"] == "Report FRT"
    assert meta["target_url"] == "https://report.frt.vn"
    assert meta["success_pattern"] == "dashboard" and meta["status"] == "active"
    assert meta["source_system"] == "report_frt"  # COALESCE kept it


def test_write_meta_preserves_expiry_when_absent_and_is_tenant_scoped(vault):
    vault.put("meta4", _BLOB, actor=_OWNER, ttl_seconds=600, tenant_id=_TENANT)
    before = vault.read_meta("meta4", tenant_id=_TENANT)["expires_at"]
    vault._write_meta("meta4", {"name": "n"}, tenant_id=_TENANT)
    assert vault.read_meta("meta4", tenant_id=_TENANT)["expires_at"] == before
    vault._write_meta("meta4", {"name": "wrong-tenant"}, tenant_id=_OTHER)
    assert vault.read_meta("meta4", tenant_id=_TENANT)["name"] == "n"


# ── portal catalog ──────────────────────────────────────────────────────────
def test_upsert_portal_insert_defaults_entities_to_empty(vault):
    vault.upsert_portal("p_new", tenant_id=_TENANT, display_name="P New", login_url="https://p.new/login",
                        created_by=_OWNER)
    got = vault.get_portal("p_new", tenant_id=_TENANT)
    assert got["display_name"] == "P New" and got["login_url"] == "https://p.new/login"
    assert got["entities"] == [] and got["created_by"] == _OWNER
    assert got["success_pattern"] is None


def test_upsert_portal_none_entities_preserves_curated_list(vault):
    vault.upsert_portal("p_ent", tenant_id=_TENANT, display_name="P", login_url="https://p/login",
                        entities=["HCM", "HNI"])
    assert vault.get_portal("p_ent", tenant_id=_TENANT)["entities"] == ["HCM", "HNI"]
    vault.upsert_portal("p_ent", tenant_id=_TENANT, display_name="P2", login_url="https://p2/login")
    got = vault.get_portal("p_ent", tenant_id=_TENANT)
    assert got["entities"] == ["HCM", "HNI"] and got["display_name"] == "P2"


def test_upsert_portal_replaces_entities_when_given(vault):
    vault.upsert_portal("p_rep", tenant_id=_TENANT, display_name="P", login_url="https://p/login",
                        entities=["HCM"])
    vault.upsert_portal("p_rep", tenant_id=_TENANT, display_name="P", login_url="https://p/login",
                        entities=["DAG"])
    assert vault.get_portal("p_rep", tenant_id=_TENANT)["entities"] == ["DAG"]
    vault.upsert_portal("p_rep", tenant_id=_TENANT, display_name="P", login_url="https://p/login", entities=[])
    assert vault.get_portal("p_rep", tenant_id=_TENANT)["entities"] == []


def test_list_portals_ordered_by_display_name_with_expected_columns(vault):
    vault.upsert_portal("p_z", tenant_id=_TENANT, display_name="Zeta", login_url="https://z/login")
    vault.upsert_portal("p_a", tenant_id=_TENANT, display_name="Alpha", login_url="https://a/login")
    rows = vault.list_portals(tenant_id=_TENANT)
    names = [r["display_name"] for r in rows]
    assert names == sorted(names)
    assert set(rows[0]) == {"source_system", "display_name", "login_url",
                            "success_pattern", "created_by", "entities"}
    assert {"p_a", "p_z"} <= {r["source_system"] for r in rows}


def test_get_portal_none_and_delete_portal(vault):
    assert vault.get_portal("p_absent", tenant_id=_TENANT) is None
    vault.upsert_portal("p_del", tenant_id=_TENANT, display_name="D", login_url="https://d/login")
    vault.delete_portal("p_del", tenant_id=_TENANT)
    assert vault.get_portal("p_del", tenant_id=_TENANT) is None
    vault.delete_portal("p_del", tenant_id=_TENANT)  # idempotent, must not raise


def test_portal_row_normalizes_entities_dual_shape(vault):
    row = vault._portal_row
    assert row({"entities": ["a", 1]})["entities"] == ["a", "1"]
    assert row({"entities": '["a", "b"]'})["entities"] == ["a", "b"]
    assert row({"entities": "not-json"})["entities"] == []
    assert row({"entities": None})["entities"] == []
    assert row({})["entities"] == []
    assert row({"entities": {"a": 1}})["entities"] == []
