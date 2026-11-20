"""Characterization of the PRODUCTION ``SessionVault`` core — real PostgreSQL.

Locks the behavior the Stage-11 module split must preserve byte-for-byte in effect:

  * the public API surface (every attribute + its exact signature)
  * construction guards (PG-only DSN, mandatory ``AGENTOPS_VAULT_KEY``)
  * the encryption path — Fernet at rest, ciphertext format, cross-instance and
    externally-written-row compatibility
  * the ``get`` authorization gates in order: role/action policy (human only) →
    service tenant scope → tenant match → ownership / worker binding → revoked →
    expired
  * ``probe_material`` — the system read that bypasses the owner gate

Runs against a REAL migrated PostgreSQL clone (``pg_store``); no SQLite, no mocks.
Secret material is only ever compared, never logged.
"""
from __future__ import annotations

import inspect
import logging

import pytest

from services.tests._vault_real import (
    load_real_vault_class,
    load_real_vault_module,
    real_vault,
)

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) not available")

_TENANT = "fptshop"
_OTHER = "longchau"
_OWNER = "finance.lead"
_ROLES = ["finance.operator"]
_SECRET = b'{"cookies": [{"name": "sid", "value": "s3cr3t"}], "origins": []}'

# ── Public API surface (the split must not change ANY of these) ──────────────
_EXPECTED_SIGNATURES = {
    "_conn": "(self)",
    "_dec": "(self, blob: 'bytes') -> 'bytes'",
    "_decode_probe_blob": "(self, enc: 'Any') -> 'tuple[dict | None, bool]'",
    "_enc": "(self, blob: 'bytes') -> 'bytes'",
    "_portal_row": "(row: 'dict') -> 'dict'",
    "_read_meta": "(self, key: 'str', *, tenant_id: 'str | None' = None) -> 'dict | None'",
    # Probe-policy enrichment from the taught recording: the second statement
    # ``probe_context`` runs on its one connection, plus the pure widening it feeds.
    # Both are static — they take the caller's connection/values and hold no vault state.
    "_recording_boundary": (
        "(con: 'Any', key: 'str', tenant_id: 'str | None') -> 'tuple[object, object] | None'"
    ),
    "_with_recording_hint": (
        "(key: 'str', pattern: 'str | None', "
        "recording: 'tuple[object, object] | None') -> 'str | None'"
    ),
    "_write_meta": "(self, key: 'str', meta: 'dict', *, tenant_id: 'str | None' = None) -> 'None'",
    # Public at-rest codec for stores sharing the vault key — live caller:
    # services/runtime/unverified_payload_vault.py (seal / open of held payloads).
    "decrypt_bytes": "(self, blob: 'bytes') -> 'bytes'",
    "encrypt_bytes": "(self, blob: 'bytes') -> 'bytes'",
    "bind_worker": "(self, key: 'str', worker_id: 'str', *, bound_by: 'str | None' = None) -> 'None'",
    "bound_workers": "(self, key: 'str') -> 'list[str]'",
    # TD-0140: the portal catalog is per-tenant, so every accessor takes the tenant
    # REQUIRED (no default — a forgotten argument must fail at the call site rather than
    # silently widen the scope back to shared-across-tenants).
    "delete_portal": "(self, source_system: 'str', *, tenant_id: 'str') -> 'None'",
    "find_session_by_entity": (
        "(self, entity: 'str', *, source_system: 'str | None' = None, "
        "tenant_id: 'str | None' = None) -> 'dict | None'"
    ),
    "get": (
        "(self, key: 'str', *, actor: 'str | None' = None, roles: 'list[str] | None' = None, "
        "task_id: 'str | None' = None, action: 'str' = 'read', tenant_id: 'str | None' = None, "
        "caller_kind: 'str' = 'human', caller_worker_id: 'str | None' = None, "
        "is_admin: 'bool' = False, on_behalf_of: 'str | None' = None) -> 'bytes | None'"
    ),
    "get_portal": "(self, source_system: 'str', *, tenant_id: 'str') -> 'dict | None'",
    # Insert-only add-new path (spec portal-catalog-self-service R-4/R-10): a plain
    # INSERT so a duplicate PK raises PortalConflict instead of overwriting.
    "insert_portal": (
        "(self, source_system: 'str', *, tenant_id: 'str', display_name: 'str', "
        "login_url: 'str', success_pattern: 'str | None' = None, "
        "created_by: 'str | None' = None, entities: 'list[str] | None' = None) -> 'None'"
    ),
    "inherit_bindings": (
        "(self, old_key: 'str', new_key: 'str', *, tenant_id: 'str | None' = None) -> 'dict'"
    ),
    "list_portals": "(self, *, tenant_id: 'str') -> 'list[dict]'",
    "list_sessions": (
        "(self, *, tenant_id: 'str | None' = None, actor: 'str | None' = None, "
        "is_admin: 'bool' = False) -> 'list[dict]'"
    ),
    "mark_expired": (
        "(self, key: 'str', *, tenant_id: 'str | None' = None, "
        "expected_generation: 'int | None' = None) -> 'bool'"
    ),
    "mark_probe_alive": (
        "(self, key: 'str', *, tenant_id: 'str | None' = None, "
        "expected_generation: 'int | None' = None) -> 'None'"
    ),
    "mark_service_eligible": (
        "(self, key: 'str', worker_id: 'str', *, by: 'str', eligible: 'bool' = True) -> 'bool'"
    ),
    "probe_context": (
        "(self, key: 'str', *, tenant_id: 'str | None' = None) -> "
        "'ProbeContext | None'"
    ),
    "probe_material": "(self, key: 'str', *, tenant_id: 'str | None' = None)",
    "put": (
        "(self, key: 'str', value: 'bytes', *, actor: 'str | None' = None, "
        "ttl_seconds: 'int | None' = None, source_system: 'str | None' = None, "
        "tenant_id: 'str | None' = None) -> 'None'"
    ),
    # HR-07b R-4: the runtime write-back — conditional on the credential generation.
    "put_if_generation": (
        "(self, key: 'str', value: 'bytes', *, expected_generation: 'int', "
        "tenant_id: 'str', actor: 'str', worker_id: 'str', "
        "ttl_seconds: 'int | None') -> 'int | None'"
    ),
    "read_meta": "(self, key: 'str', *, tenant_id: 'str | None' = None) -> 'dict | None'",
    "record_auth_gate": (
        "(self, key: 'str', side: 'str', target: 'str | None', *, "
        "tenant_id: 'str | None' = None) -> 'None'"
    ),
    "rename": (
        "(self, key: 'str', name: 'str', *, tenant_id: 'str | None' = None, "
        "name_source: 'str' = 'user') -> 'bool'"
    ),
    "revoke": (
        "(self, key: 'str', actor: 'str | None' = None, tenant_id: 'str | None' = None) -> 'None'"
    ),
    "service_eligible_bindings": (
        "(self, *, tenant_id: 'str', worker_ids: 'set[str] | None' = None) -> 'list[dict]'"
    ),
    "supersede": (
        "(self, old_key: 'str', new_key: 'str', *, tenant_id: 'str', actor: 'str', "
        "is_admin: 'bool' = False) -> 'SupersedeOutcome'"
    ),
    "transfer_owner": (
        "(self, key: 'str', new_owner: 'str', *, tenant_id: 'str | None' = None) -> 'bool'"
    ),
    "unbind_worker": "(self, key: 'str', worker_id: 'str') -> 'None'",
    "upsert_portal": (
        "(self, source_system: 'str', *, tenant_id: 'str', display_name: 'str', "
        "login_url: 'str', success_pattern: 'str | None' = None, "
        "created_by: 'str | None' = None, entities: 'list[str] | None' = None) -> 'None'"
    ),
}


def test_class_attribute_set_is_exactly_the_documented_surface():
    cls = load_real_vault_class()
    actual = {n for n in dir(cls) if not n.startswith("__")}
    assert actual == set(_EXPECTED_SIGNATURES)


@pytest.mark.parametrize("name", sorted(_EXPECTED_SIGNATURES))
def test_signature_unchanged(name):
    cls = load_real_vault_class()
    assert str(inspect.signature(getattr(cls, name))) == _EXPECTED_SIGNATURES[name]


def test_module_level_symbols_still_exported():
    mod = load_real_vault_module()
    assert str(inspect.signature(mod.decode_session_blob)) == "(blob) -> 'dict'"
    assert str(inspect.signature(mod._is_pg)) == "(url: 'str') -> 'bool'"
    assert str(inspect.signature(mod._load_key_for_pg)) == "() -> 'bytes'"
    assert mod._is_pg("postgresql://u@h/d") and mod._is_pg("postgres://u@h/d")
    assert not mod._is_pg("sqlite:///x.db")
    assert mod.decode_session_blob(b'{"a": 1}') == {"a": 1}
    assert mod.decode_session_blob(b"not-json") == {}
    assert mod.decode_session_blob(None) == {}


def test_portal_row_is_a_staticmethod():
    cls = load_real_vault_class()
    assert isinstance(inspect.getattr_static(cls, "_portal_row"), staticmethod)


# ── Construction guards ─────────────────────────────────────────────────────
def test_init_rejects_non_postgres_dsn(monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", "sqlite:///tmp/x.db")
    monkeypatch.setenv("AGENTOPS_VAULT_KEY", Fernet.generate_key().decode())
    with pytest.raises(RuntimeError, match="AGENTOS_DB_URL must be set"):
        load_real_vault_class()()


def test_init_requires_vault_key(monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", "postgresql://u:p@localhost:5432/db")
    monkeypatch.delenv("AGENTOPS_VAULT_KEY", raising=False)
    with pytest.raises(SystemExit, match="AGENTOPS_VAULT_KEY must be set"):
        load_real_vault_class()()


def test_init_sets_dialect_key_and_cipher(monkeypatch):
    key = Fernet.generate_key().decode()
    v = real_vault(dsn="postgresql://u:p@localhost:5432/db", key=key, monkeypatch=monkeypatch)
    assert v.dialect == "postgres"
    assert v.key == key.encode()
    assert v._cipher is not None


# ── Fixtures on real PG ─────────────────────────────────────────────────────
@pytest.fixture
def key():
    return Fernet.generate_key().decode()


@pytest.fixture
def vault(pg_store, key, monkeypatch):
    return real_vault(dsn=pg_store.dsn, key=key, monkeypatch=monkeypatch)


def test_metadata_write_failures_do_not_log_exception_messages(
    vault, monkeypatch, caplog,
):
    caplog.set_level(logging.WARNING, logger="agentos.runtime.session_vault_metadata")
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )

    class FailingConnection:
        def execute(self, *_args, **_kwargs):
            raise RuntimeError(f"database write failed at {sensitive_url}")

        def commit(self):
            raise AssertionError("commit must not run after execute fails")

        def close(self):
            return None

    monkeypatch.setattr(vault, "_conn", FailingConnection)
    vault.record_auth_gate(
        "sess_log", "auth", sensitive_url, tenant_id=_TENANT,
    )
    vault.mark_probe_alive(
        "sess_log", tenant_id=_TENANT, expected_generation=7,
    )

    for secret in ("userinfo-secret", "query-secret", "fragment-secret"):
        assert secret not in caplog.text
    assert "record_auth_gate failed for sess_log (exception_type=RuntimeError)" in caplog.text
    assert "mark_probe_alive failed for sess_log (exception_type=RuntimeError)" in caplog.text


def _row(pg_store, key_name, cols="*"):
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        return c.execute(f"SELECT {cols} FROM sessions WHERE key=%s", (key_name,)).fetchone()


def _read(vault, k, **kw):
    kw.setdefault("actor", _OWNER)
    kw.setdefault("roles", _ROLES)
    kw.setdefault("task_id", "t1")
    kw.setdefault("tenant_id", _TENANT)
    return vault.get(k, **kw)


# ── Encryption path ─────────────────────────────────────────────────────────
def test_put_get_round_trip(vault):
    vault.put("s_rt", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    assert _read(vault, "s_rt") == _SECRET


def test_stored_blob_is_fernet_ciphertext_not_plaintext(vault, pg_store, key):
    vault.put("s_enc", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    stored = bytes(_row(pg_store, "s_enc", "encrypted")["encrypted"])
    assert b"s3cr3t" not in stored
    assert stored.startswith(b"gAAAAA")  # Fernet v0x80 token, base64url
    assert Fernet(key.encode()).decrypt(stored) == _SECRET


def test_second_instance_with_same_key_decrypts(pg_store, key, monkeypatch, vault):
    vault.put("s_shared", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    other = real_vault(dsn=pg_store.dsn, key=key, monkeypatch=monkeypatch)
    assert _read(other, "s_shared") == _SECRET


def test_row_written_by_external_fernet_decrypts(vault, pg_store, key):
    """Stored-format compatibility: a row encrypted OUTSIDE the vault (same key,
    same Fernet scheme) reads back — proves the at-rest format is unchanged."""
    import psycopg
    blob = Fernet(key.encode()).encrypt(_SECRET)
    with psycopg.connect(pg_store.dsn) as c:
        c.execute(
            "INSERT INTO sessions (key, encrypted, actor, tenant_id) VALUES (%s,%s,%s,%s)",
            ("s_ext", blob, _OWNER, _TENANT),
        )
        c.commit()
    assert _read(vault, "s_ext") == _SECRET


def test_wrong_key_cannot_decrypt(pg_store, key, monkeypatch, vault):
    from cryptography.fernet import InvalidToken
    vault.put("s_wrong", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    stranger = real_vault(
        dsn=pg_store.dsn, key=Fernet.generate_key().decode(), monkeypatch=monkeypatch
    )
    with pytest.raises(InvalidToken):
        _read(stranger, "s_wrong")


def test_enc_dec_round_trip_is_non_deterministic_but_reversible(vault):
    a, b = vault._enc(_SECRET), vault._enc(_SECRET)
    assert a != b  # Fernet embeds IV + timestamp
    assert vault._dec(a) == vault._dec(b) == _SECRET


# ── put() persistence semantics ─────────────────────────────────────────────
def test_put_defaults_tenant_to_legacy(vault, pg_store):
    vault.put("s_legacy", _SECRET, actor=_OWNER)
    assert _row(pg_store, "s_legacy", "tenant_id")["tenant_id"] == "__legacy__"


def test_put_sets_expires_at_from_ttl(vault, pg_store):
    vault.put("s_ttl", _SECRET, actor=_OWNER, ttl_seconds=3600, tenant_id=_TENANT)
    row = _row(pg_store, "s_ttl", "extract(epoch from expires_at) AS e")
    assert row["e"] is not None


def test_put_upsert_keeps_existing_expiry_when_no_ttl(vault, pg_store):
    vault.put("s_up", _SECRET, actor=_OWNER, ttl_seconds=3600, tenant_id=_TENANT)
    first = _row(pg_store, "s_up", "extract(epoch from expires_at) AS e")["e"]
    vault.put("s_up", b"second", actor=_OWNER, tenant_id=_TENANT)
    again = _row(pg_store, "s_up", "extract(epoch from expires_at) AS e")["e"]
    assert again == first
    assert _read(vault, "s_up") == b"second"


def test_put_upsert_reactivates_a_revoked_session(vault, pg_store):
    vault.put("s_re", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    vault.revoke("s_re")
    vault.put("s_re", _SECRET, actor=_OWNER, source_system="report_frt", tenant_id=_TENANT)
    row = _row(pg_store, "s_re", "revoked, status, source_system")
    assert (row["revoked"], row["status"], row["source_system"]) == (
        False, "active", "report_frt")
    assert _read(vault, "s_re") == _SECRET


# ── get() authorization gates ───────────────────────────────────────────────
def test_get_missing_key_returns_none(vault):
    assert _read(vault, "s_nope") is None


def test_get_human_policy_gate_requires_task_id(vault):
    vault.put("s_pol", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="task_id is required"):
        vault.get("s_pol", actor=_OWNER, roles=_ROLES, task_id=None, tenant_id=_TENANT)


def test_get_human_policy_gate_requires_actor(vault):
    vault.put("s_pol2", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="actor is required"):
        vault.get("s_pol2", actor=None, roles=_ROLES, task_id="t1", tenant_id=_TENANT)


def test_get_human_policy_gate_rejects_unknown_action(vault):
    vault.put("s_pol3", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="unknown action"):
        vault.get("s_pol3", actor=_OWNER, roles=_ROLES, task_id="t1",
                  action="delete_everything", tenant_id=_TENANT)


def test_get_tenant_mismatch_denied(vault):
    vault.put("s_ten", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="tenant mismatch"):
        _read(vault, "s_ten", tenant_id=_OTHER)


def test_get_non_owner_denied(vault):
    vault.put("s_own", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="not session owner"):
        _read(vault, "s_own", actor="finance.other", roles=_ROLES)


def test_get_admin_reads_other_owners_session(vault):
    vault.put("s_adm", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    assert _read(vault, "s_adm", actor="platform.admin",
                 roles=["platform.admin"], is_admin=True) == _SECRET


def test_get_service_requires_tenant_scope(vault):
    vault.put("s_svc", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    vault.bind_worker("s_svc", "fetch_worker")
    with pytest.raises(PermissionError, match="service read requires tenant scope"):
        vault.get("s_svc", caller_kind="service", caller_worker_id="fetch_worker",
                  tenant_id=None, on_behalf_of=_OWNER)


def test_get_service_requires_binding(vault):
    vault.put("s_svc2", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with pytest.raises(PermissionError, match="session not bound to this worker"):
        vault.get("s_svc2", caller_kind="service", caller_worker_id="other_worker",
                  tenant_id=_TENANT, on_behalf_of=_OWNER)


def test_get_service_bound_worker_allowed_without_roles(vault):
    """A bound service read needs no human role — but it DOES need to name the person
    it runs for (BYOT O-5), and that person must own the session."""
    vault.put("s_svc3", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    vault.bind_worker("s_svc3", "fetch_worker")
    assert vault.get("s_svc3", caller_kind="service", caller_worker_id="fetch_worker",
                     tenant_id=_TENANT, on_behalf_of=_OWNER) == _SECRET


def test_get_service_tenant_mismatch_denied(vault):
    vault.put("s_svc4", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    vault.bind_worker("s_svc4", "fetch_worker")
    with pytest.raises(PermissionError, match="tenant mismatch"):
        vault.get("s_svc4", caller_kind="service", caller_worker_id="fetch_worker",
                  tenant_id=_OTHER, on_behalf_of=_OWNER)


def test_get_revoked_denied(vault):
    vault.put("s_rev", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    vault.revoke("s_rev")
    with pytest.raises(PermissionError, match="session revoked"):
        _read(vault, "s_rev")


def test_get_expired_denied(vault, pg_store):
    import psycopg
    vault.put("s_exp", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with psycopg.connect(pg_store.dsn) as c:
        c.execute("UPDATE sessions SET expires_at=NOW() - interval '1 hour' WHERE key=%s",
                  ("s_exp",))
        c.commit()
    with pytest.raises(PermissionError, match="session expired"):
        _read(vault, "s_exp")


def test_get_ownership_checked_before_revoked(vault):
    """Gate ORDER matters: a non-owner learns 'not owner', never the revoke state."""
    vault.put("s_ord", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    vault.revoke("s_ord")
    with pytest.raises(PermissionError, match="not session owner"):
        _read(vault, "s_ord", actor="finance.other", roles=_ROLES)


# ── probe_material (system read, no owner gate) ─────────────────────────────
def _seed_probe(vault, pg_store, k, *, target="https://portal.example/home"):
    import psycopg
    vault.put(k, _SECRET, actor=_OWNER, tenant_id=_TENANT)
    with psycopg.connect(pg_store.dsn) as c:
        c.execute("UPDATE sessions SET target_url=%s WHERE key=%s", (target, k))
        c.commit()


def test_probe_material_returns_storage_state_and_url(vault, pg_store):
    _seed_probe(vault, pg_store, "p_ok")
    state, url = vault.probe_material("p_ok", tenant_id=_TENANT)
    assert url == "https://portal.example/home"
    assert state == {"cookies": [{"name": "sid", "value": "s3cr3t"}], "origins": []}


def test_probe_material_ignores_owner_and_roles(vault, pg_store):
    """No actor/roles argument exists — the reconciler reads without a human gate."""
    _seed_probe(vault, pg_store, "p_noowner")
    assert vault.probe_material("p_noowner", tenant_id=_TENANT) is not None


def test_probe_material_none_when_missing(vault):
    assert vault.probe_material("p_absent", tenant_id=_TENANT) is None


def test_probe_material_none_on_tenant_mismatch(vault, pg_store):
    _seed_probe(vault, pg_store, "p_ten")
    assert vault.probe_material("p_ten", tenant_id=_OTHER) is None


def test_probe_material_none_when_revoked(vault, pg_store):
    _seed_probe(vault, pg_store, "p_rev")
    vault.revoke("p_rev")
    assert vault.probe_material("p_rev", tenant_id=_TENANT) is None


def test_probe_material_none_without_target_url(vault):
    vault.put("p_nourl", _SECRET, actor=_OWNER, tenant_id=_TENANT)
    assert vault.probe_material("p_nourl", tenant_id=_TENANT) is None


def test_probe_material_none_on_corrupt_blob(vault, pg_store):
    import psycopg
    _seed_probe(vault, pg_store, "p_bad")
    with psycopg.connect(pg_store.dsn) as c:
        c.execute("UPDATE sessions SET encrypted=%s WHERE key=%s", (b"not-a-token", "p_bad"))
        c.commit()
    assert vault.probe_material("p_bad", tenant_id=_TENANT) is None


def test_probe_material_none_when_blob_is_not_json(vault, pg_store):
    """MR394 package 2B: a blob that decrypts but does not decode to a storage state is
    UNPROBEABLE, not "an empty cookie jar".

    Before the typed contract this returned ``({"cookies": [], "origins": []}, url)``, so
    the probe opened the portal with NO session material and the portal — correctly —
    showed its login page, which the caller then recorded as "this session is dead". A
    corrupt/unset blob is a storage problem, not evidence about the session, so it is now
    reported as nothing to probe and the typed producer yields
    ``unknown/UNPROBEABLE``.
    """
    _seed_probe(vault, pg_store, "p_plain")
    vault.put("p_plain", b"garbage", actor=_OWNER, tenant_id=_TENANT)
    assert vault.probe_material("p_plain", tenant_id=_TENANT) is None
    ctx = vault.probe_context("p_plain", tenant_id=_TENANT)
    assert ctx is not None and ctx.blob_decoded is False and ctx.storage_state is None


def test_probe_context_repr_never_renders_decrypted_storage_state() -> None:
    """Defence in depth: the decrypted blob must stay out of any auto-generated repr.

    No current path renders a ``ProbeContext``, but a dataclass repr would put live
    session cookies into the first log line, exception message or traceback frame that
    ever includes one. Assert the leak stays impossible rather than merely unlikely.
    """
    from services.runtime.session_vault_probe import ProbeContext

    ctx = ProbeContext(
        session_key="sess_repr",
        actor="finance.lead",
        revoked=False,
        status="active",
        expires_at=None,
        target_url="https://example.test/app",
        success_pattern="dashboard",
        target_source="catalog",
        storage_state={"cookies": [{"name": "SSO", "value": "SENTINEL_COOKIE_VALUE"}]},
        blob_decoded=True,
    )

    rendered = repr(ctx)
    assert "SENTINEL_COOKIE_VALUE" not in rendered
    assert "storage_state" not in rendered
    # …while the consumer can still read it in process.
    assert ctx.storage_state["cookies"][0]["value"] == "SENTINEL_COOKIE_VALUE"
