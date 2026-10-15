"""Session Vault — encrypts sensitive browser session state at rest.

Storage: PostgreSQL only. No SQLite fallback.
Encryption: Fernet (AES128) with key from AGENTOPS_VAULT_KEY env var.
All pods share the same DB → sessions created by API are readable by worker.

The class is assembled from mixins so no single source file owns more than one concern
(bindings · portal catalog · metadata/lifecycle · liveness probe). The mixin imports
below are ABSOLUTE ON PURPOSE: test suites load this module from source under a private
name (``importlib.util.spec_from_file_location``) to get the un-monkeypatched class, and
a top-level RELATIVE import would fail in that context.
"""
from __future__ import annotations

import base64
import time
from pathlib import Path

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:
    _HAS_CRYPTO = False

from services.runtime.session_vault_bindings import SessionVaultBindingsMixin
from services.runtime.session_vault_catalog import SessionVaultCatalogMixin
from services.runtime.session_vault_metadata import SessionVaultMetadataMixin
from services.runtime.session_vault_probe import SessionVaultProbeMixin


def _load_key_for_pg() -> bytes:
    """In PG mode (production), AGENTOPS_VAULT_KEY MUST be set for multi-pod consistency."""
    from services.api.config import get_vault_key
    env = get_vault_key()
    if not env:
        raise SystemExit(
            "AGENTOPS_VAULT_KEY must be set in production (PostgreSQL mode). "
            "All pods must share the same encryption key. "
            "Generate with: python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
        )
    return env.encode()


def _is_pg(url: str) -> bool:
    return url.startswith(("postgresql://", "postgres://"))


def decode_session_blob(blob) -> dict:
    """Parse a vault session blob (bytes or str JSON) into its storage-state dict.

    The single decoder for the recording/portal-fetch paths that previously each
    re-implemented ``json.loads(blob.decode(...))``. Returns ``{}`` on empty/garbage
    rather than raising, so a corrupt blob degrades to "no cookies", never a 500.
    """
    if not blob:
        return {}
    import json
    try:
        parsed = json.loads(blob.decode("utf-8") if isinstance(blob, bytes) else blob)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


class SessionVault(
    SessionVaultBindingsMixin,
    SessionVaultCatalogMixin,
    SessionVaultMetadataMixin,
    SessionVaultProbeMixin,
):
    """Session vault backed by PostgreSQL. Requires AGENTOS_DB_URL to be set."""

    def __init__(self, *_args, state_dir: Path | None = None, **_kwargs):
        self._cipher = None
        from services.api.config import get_db_url
        self._dsn = get_db_url()
        if not self._dsn or not _is_pg(self._dsn):
            raise RuntimeError(
                "AGENTOS_DB_URL must be set to a PostgreSQL connection string. "
                "SQLite is not supported. "
                "Example: postgresql://user:pass@host:5432/dbname"
            )
        self.dialect = "postgres"
        self.key = _load_key_for_pg()
        self._cipher = Fernet(self.key) if _HAS_CRYPTO else None

    def _conn(self):
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def _enc(self, blob: bytes) -> bytes:
        if self._cipher is None:
            return base64.urlsafe_b64encode(blob)
        return self._cipher.encrypt(blob)

    def _dec(self, blob: bytes) -> bytes:
        if self._cipher is None:
            return base64.urlsafe_b64decode(blob)
        return self._cipher.decrypt(blob)

    def encrypt_bytes(self, blob: bytes) -> bytes:
        """Public generic at-rest codec boundary for stores sharing the vault key."""
        if not isinstance(blob, bytes):
            raise TypeError("vault plaintext must be bytes")
        return self._enc(blob)

    def decrypt_bytes(self, blob: bytes) -> bytes:
        """Decrypt bytes produced by :meth:`encrypt_bytes`."""
        if isinstance(blob, memoryview):
            blob = bytes(blob)
        if not isinstance(blob, bytes):
            raise TypeError("vault ciphertext must be bytes")
        return self._dec(blob)

    def put(self, key: str, value: bytes, *, actor: str | None = None,
            ttl_seconds: int | None = None, source_system: str | None = None,
            tenant_id: str | None = None) -> None:
        encrypted = self._enc(value)
        now = time.time()
        expires_at = (now + ttl_seconds) if ttl_seconds else None
        tid = tenant_id or "__legacy__"
        con = self._conn()
        try:
            con.execute(
                "INSERT INTO sessions (key, encrypted, actor, source_system, "
                "created_at, expires_at, tenant_id) "
                "VALUES (%s, %s, %s, %s, to_timestamp(%s), to_timestamp(%s), %s) "
                "ON CONFLICT (key) DO UPDATE SET "
                "encrypted=EXCLUDED.encrypted, actor=EXCLUDED.actor, "
                "source_system=EXCLUDED.source_system, status='active', revoked=FALSE, "
                # Capture flow: start() inserts with expires_at=NULL, then
                # capture() updates with the JWT-derived TTL. Without this,
                # expires_at stayed NULL → liveness check never marked the
                # session expired even after the portal token died.
                "expires_at=COALESCE(EXCLUDED.expires_at, sessions.expires_at), "
                # R-11 race guard: every credential write bumps the generation so an
                # in-flight probe of the OLD credential cannot stamp probe-alive proof
                # onto this fresh one (mark_probe_alive is generation-conditional).
                # Clear credential-bound proof in this SAME upsert transaction; the later
                # _write_meta clear remains idempotent defence in depth. Auth-gate evidence
                # is target-bound rather than credential-bound and is deliberately kept.
                "credential_generation=COALESCE(sessions.credential_generation, 0) + 1, "
                "last_probe_alive_at=NULL",
                (key, encrypted, actor, source_system, now, expires_at, tid),
            )
            con.commit()
        finally:
            con.close()

    def get(self, key: str, *, actor: str | None = None, roles: list[str] | None = None,
            task_id: str | None = None, action: str = "read",
            tenant_id: str | None = None,
            caller_kind: str = "human", caller_worker_id: str | None = None,
            is_admin: bool = False) -> bytes | None:
        """Read + decrypt a session blob.

        Access control (R-01/R-03):
          - role/action gate via SessionVaultPolicy (coarse)
          - tenant match (defense in depth)
          - OWNERSHIP:
              * human caller  → require actor == session.owner (sessions.actor),
                unless is_admin (platform.admin reads all)
              * service caller (worker runtime) → require caller_worker_id is bound
                to this session (session_worker_binding)
        """
        # Role/action gate applies to HUMAN callers. The worker runtime (service
        # principal) holds no finance role; its authority is the worker↔session
        # binding enforced below, so the human role policy is skipped for it.
        if caller_kind != "service":
            from .policy import SessionVaultPolicy
            decision = SessionVaultPolicy().can_access(
                actor=actor, roles=roles, task_id=task_id, action=action, key=key
            )
            if not decision.allowed:
                raise PermissionError(decision.reason)

        con = self._conn()
        try:
            row = con.execute(
                "SELECT encrypted, revoked, tenant_id, actor, "
                "extract(epoch from expires_at) as expires_at "
                "FROM sessions WHERE key=%s", (key,),
            ).fetchone()
            bound_workers: set[str] = set()
            if caller_kind == "service":
                brows = con.execute(
                    "SELECT worker_id FROM session_worker_binding WHERE session_key=%s",
                    (key,),
                ).fetchall()
                bound_workers = {b["worker_id"] for b in brows}
        finally:
            con.close()
        if not row:
            return None
        # Stage 3I: a service (runtime) read MUST be tenant-scoped. The worker↔session
        # binding alone is not enough because fetch workers are global (shared across
        # chains), so one worker is bound to sessions of multiple tenants — without a
        # tenant gate a tenant-A runtime token could read a tenant-B session it knows
        # the key of. The caller's tenant comes from the per-chain service token's
        # `chain` claim; fail closed if absent.
        if caller_kind == "service" and not tenant_id:
            raise PermissionError("service read requires tenant scope")
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            raise PermissionError("tenant mismatch")

        # Ownership enforcement (the gap fix): role+tenant alone is NOT enough.
        owner = row.get("actor")
        if caller_kind == "service":
            if not caller_worker_id or caller_worker_id not in bound_workers:
                raise PermissionError("session not bound to this worker")
        elif not is_admin:
            if not actor or actor != owner:
                raise PermissionError("not session owner")

        if row["revoked"]:
            raise PermissionError("session revoked")
        if row["expires_at"] and time.time() > row["expires_at"]:
            raise PermissionError("session expired")
        encrypted = row["encrypted"]
        if isinstance(encrypted, memoryview):
            encrypted = bytes(encrypted)
        return self._dec(encrypted)
