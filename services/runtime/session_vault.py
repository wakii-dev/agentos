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
from services.runtime._engine_stub import EngineRemovedClass
SessionVaultProbeMixin = EngineRemovedClass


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


#: Refusal reason when a service (runtime) read of a PERSON's login session is not
#: made on behalf of that person. Bounded string so callers classify without
#: substring-matching a sentence (same contract as ``ApiFetchError.reason``).
RUNNER_NOT_OWNER_REASON = "session_not_owned_by_runner"

#: Key namespaces that hold a MACHINE credential rather than a person's login
#: session. Both are owned by one naming function each — ``api_credentials.
#: api_secret_key`` (``api_cred:{tenant}:{op_ref}:{kind}``, used by ``activities/
#: api_fetch``, ``knowledge/connectors/credentials``, ``tools/mcp_user_token``) and
#: ``social_connector/token_vault.token_key`` (``social_token:{tenant}:{platform}:
#: {page}``) — so this prefix list cannot drift from the writers.
#:
#: Everything else is treated as a PERSON's login session. The default direction is
#: deliberate: a namespace nobody has told this module about gets the STRICTER gate
#: (and therefore fails loud) instead of silently inheriting the machine-credential
#: path (rules.md §0 invariant 4).
_MACHINE_CREDENTIAL_PREFIXES: tuple[str, ...] = ("api_cred:", "social_token:")

#: SQL guard (alias ``b`` = ``session_worker_binding``) of a NEWEST-BINDING session pick: a
#: person's login session only, never a machine credential bound to the same worker (a
#: person's PAT, an owner secret — spec mcp-aegis-jira-confluence review P2). Its ONE
#: placeholder takes :data:`MACHINE_KEY_PREFIXES`.
PERSONAL_SESSION_KEY_SQL = "split_part(b.session_key, ':', 1) || ':' <> ALL(?)"
MACHINE_KEY_PREFIXES: list[str] = list(_MACHINE_CREDENTIAL_PREFIXES)


def is_personal_login_session(key: str) -> bool:
    """True when ``key`` holds a PERSON's captured login session (the BYOT class).

    The BYOT rule ("a run may only use the session of the person it runs for") is
    about a human's portal credential. It must NOT be applied to the op-scoped
    machine secrets that ride the same encrypted table — an API bearer stored once
    by an operator has no "runner" to compare against, and demanding one would make
    every API-fetch step fail closed.

    Classification lives HERE, keyed on the stored row's namespace, so it cannot be
    weakened by what a caller passes: a caller that forgets to say who it acts for
    gets a refusal, not the old behaviour.
    """
    return not str(key or "").startswith(_MACHINE_CREDENTIAL_PREFIXES)


def service_read_denied(
    key: str, *, owner: str | None, on_behalf_of: str | None,
    caller_worker_id: str | None, bound_workers: dict[str, bool],
) -> str | None:
    """Reason a SERVICE (runtime) read of ``key`` is refused, or ``None`` to allow.

    THE one place the service-caller rules live, so the production vault and the
    in-memory test double (``services/tests/_session_vault_double``) cannot drift —
    they differ in STORAGE, never in policy. Before this, the double re-implemented
    the decision by hand, which is how the BYOT gap (a run reading another person's
    session) stayed invisible to the suite while being real in production.

    Two rules, in order:

    1. the worker must be BOUND to the session (``bound_workers`` maps every bound
       worker id → whether that binding was marked ``service_eligible``);
    2. **BYOT O-5** — the binding authorises the WORKER, not the RUN, so a read of a
       PERSON's login session must name the person it acts for AND that person must
       be the owner. The single carve-out is an owner-delegated ``service_eligible``
       binding (``POST /sessions/{id}/service-authorize``) for unattended reuse.

    There is deliberately no "``on_behalf_of`` omitted ⇒ skip the check" path: a
    caller that forgets to say who it acts for is refused, never widened to
    "whatever is bound" (rules.md §0 invariant 4).
    """
    if not caller_worker_id or caller_worker_id not in bound_workers:
        return "session not bound to this worker"
    if is_personal_login_session(key) and not bound_workers[caller_worker_id]:
        if not on_behalf_of or on_behalf_of != owner:
            return RUNNER_NOT_OWNER_REASON
    return None


#: Vault kinds of a vendor token (``vendor_profiles.VAULT_KINDS``, spec mcp-external-gateway
#: R-5) and the ONLY readers: the ``mcp_call`` activity of a ``zone=external`` server
#: (``mcp_external_call.VAULT_CALLER``, access token only) and the platform OAuth service
#: identity (``vendor_oauth_store.SERVICE_ID``: refresh + vendor-side revoke).
_VENDOR_KEY_SUFFIXES = (":vendor_access", ":vendor_refresh")
_VENDOR_SERVICE_ID = "system-vendor-oauth"


def vendor_token_caller(key: str, caller_kind: str, caller_worker_id: str | None) -> str:
    """The caller kind the generic gate applies to ``key`` — or :class:`PermissionError`.

    A vendor token is never readable back by a person (not even an admin) or by any other
    service path. ``mcp_external`` is then checked as a ``service`` read (binding + tenant).
    Any other key: an ``mcp_external`` caller is refused (it may read vendor tokens only)."""
    vendor = str(key or "").endswith(_VENDOR_KEY_SUFFIXES)
    if caller_kind == "mcp_external":
        if not (vendor and key.endswith(":vendor_access")):
            raise PermissionError("vendor token: mcp_external reads the access token only")
        return "service"
    if vendor and not (caller_kind == "service" and caller_worker_id == _VENDOR_SERVICE_ID):
        raise PermissionError("vendor token: readable only by the external tool call or the "
                              "platform OAuth service")
    return caller_kind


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
        from psycopg.rows import dict_row

        from services.runtime.db_pool import direct_connect
        return direct_connect(self._dsn, row_factory=dict_row)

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

    def put_if_generation(self, key: str, value: bytes, *, expected_generation: int,
                          tenant_id: str, actor: str, worker_id: str,
                          ttl_seconds: int | None) -> int | None:
        """Overwrite ``key``'s credential ONLY while it is still ``expected_generation``
        (HR-07b R-4: a runtime token refresh written back). Returns the new generation,
        or ``None`` when nothing matched (another write landed first, other tenant,
        revoked, missing, owner changed, worker unbound) — the row is then untouched.

        ONE conditional UPDATE, so the compare and the write are atomic. The owner
        (``actor``) and the worker binding the route's gate approved are re-pinned IN
        that UPDATE, so an ownership transfer or an unbind landing between the gate and
        the write cannot slip through (TOCTOU). Credential columns change exactly as in
        :meth:`put` (``encrypted``, generation + 1, ``last_probe_alive_at`` cleared,
        ``expires_at`` COALESCE'd with the new TTL); ``actor`` / ``source_system`` /
        ``status`` are kept — a refresh is not a new capture, so the session stays
        ``captured`` for the run gate. A revoked row never matches: a refresh must not
        undo the person's revoke."""
        if not tenant_id:
            raise ValueError("put_if_generation requires tenant scope")
        if not actor or not worker_id:
            raise ValueError("put_if_generation requires the owner and the bound worker")
        encrypted = self._enc(value)
        expires_at = (time.time() + ttl_seconds) if ttl_seconds else None
        con = self._conn()
        try:
            row = con.execute(
                "UPDATE sessions SET encrypted=%s, "
                "expires_at=COALESCE(to_timestamp(%s), expires_at), "
                "credential_generation=credential_generation + 1, last_probe_alive_at=NULL "
                "WHERE key=%s AND tenant_id=%s AND credential_generation=%s "
                "AND COALESCE(revoked, FALSE) = FALSE AND actor = %s "
                "AND EXISTS (SELECT 1 FROM session_worker_binding b "
                "WHERE b.session_key = sessions.key AND b.worker_id = %s) "
                "RETURNING credential_generation",
                (encrypted, expires_at, key, tenant_id, expected_generation, actor, worker_id),
            ).fetchone()
            con.commit()
        finally:
            con.close()
        return int(row["credential_generation"]) if row else None

    def get(self, key: str, *, actor: str | None = None, roles: list[str] | None = None,
            task_id: str | None = None, action: str = "read",
            tenant_id: str | None = None,
            caller_kind: str = "human", caller_worker_id: str | None = None,
            is_admin: bool = False, on_behalf_of: str | None = None) -> bytes | None:
        """Read + decrypt a session blob.

        Access control (R-01/R-03 + BYOT O-5):
          - role/action gate via SessionVaultPolicy (coarse)
          - tenant match (defense in depth)
          - OWNERSHIP:
              * human caller  → require actor == session.owner (sessions.actor),
                unless is_admin (platform.admin reads all)
              * service caller (worker runtime) → require caller_worker_id is bound
                to this session (session_worker_binding) **AND**, for a person's
                login session, ``on_behalf_of == sessions.actor``

        ``on_behalf_of`` — WHO the run acts for (the run's initiator, or the
        schedule's creator for a cron firing). It closes the BYOT gap: the
        worker↔session binding is global to a fetch worker, so binding + tenant
        alone let person B's run replay person A's portal session. The binding says
        "this worker may use a session", never "this RUN may use THIS person's
        session"; only the run knows that, so it has to say it.

        It is REQUIRED (not best-effort) for a service read of a personal login
        session: a caller that omits it is refused with
        :data:`RUNNER_NOT_OWNER_REASON`. There is deliberately no "omitted ⇒ skip
        the check" mode — that is exactly the hole being closed, and an optional
        gate is one forgotten argument away from silent-wrong.

        The ONE carve-out is data, not caller trust: a binding the session's own
        owner marked ``service_eligible`` (``POST /sessions/{id}/service-authorize``,
        owner/admin-gated, forensically stamped with ``authorized_by``) is an
        explicit delegation for UNATTENDED reuse, which is how a scheduled/Autopilot
        run legitimately reaches a session with no human present (MR-O / board F-1).
        It defaults FALSE, so the gate is closed until an owner opens it.
        """
        caller_kind = vendor_token_caller(key, caller_kind, caller_worker_id)  # R-5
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
            bound_workers: dict[str, bool] = {}
            if caller_kind == "service":
                brows = con.execute(
                    "SELECT worker_id, COALESCE(service_eligible, FALSE) AS service_eligible "
                    "FROM session_worker_binding WHERE session_key=%s",
                    (key,),
                ).fetchall()
                bound_workers = {
                    b["worker_id"]: bool(b["service_eligible"]) for b in brows
                }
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
            denied = service_read_denied(
                key, owner=owner, on_behalf_of=on_behalf_of,
                caller_worker_id=caller_worker_id, bound_workers=bound_workers)
            if denied:
                raise PermissionError(denied)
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


def runtime_vault() -> SessionVault:
    """The vault a runtime door uses when its caller holds none — the same construction
    as the tool activity (``activities/mcp_call``). A call door that reads a person's PAT
    or an owner secret (``mcp_person_pat``, ``mcp_credentials_call``) needs it; passing
    ``None`` makes the hub refuse ("không có vault", access-request-chat-self-service T-20)."""
    return SessionVault()
