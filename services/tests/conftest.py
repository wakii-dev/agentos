"""Shared fixtures for services/tests.

Provides ``auto_approve_governance`` to short-circuit the
``Executor._handle_governance_gate`` step for tests that load
``finance.tax_reconciliation.v2.json`` but do NOT exercise the real
governance/approval flow.

Sets AGENTOS_DB_URL to the per-worker PostgreSQL test database (PG-only
harness — SQLite is no longer a test backend). ``_ensure_test_db_url`` binds
it at import and raises if ``AGENTOPS_TEST_PG_URL`` is not a postgresql:// DSN.
"""
from __future__ import annotations

import base64
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import pytest_asyncio

from services.runtime.session_vault_bindings import SupersedeCode, SupersedeOutcome

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:
    _HAS_CRYPTO = False


# ── Provider-agnostic LLM (D1 conversation-qa-scoring): pin the harness to Anthropic ──
# The CODE default for the light/standard tiers is now the local ollama
# (openai_compat) provider, but the existing test suite mocks the Anthropic client
# (``svc._client``) and asserts Claude-tier model ids + pricing. Pin all tiers to
# ``anthropic`` here (setdefault → an explicit per-test monkeypatch still wins) so
# every existing test is byte-identical to before; the new openai_compat dispatch
# tests set ``LLM_PROVIDER_*=openai_compat`` explicitly.
os.environ.setdefault("LLM_PROVIDER_LIGHT", "anthropic")
os.environ.setdefault("LLM_PROVIDER_STANDARD", "anthropic")
os.environ.setdefault("LLM_PROVIDER_HEAVY", "anthropic")


class TestSessionVault:
    """In-memory SessionVault for tests. No database required."""

    def __init__(self, *_args, state_dir: Path | None = None, **_kwargs):
        self.dialect = "postgres"
        key = os.environ.get("AGENTOPS_VAULT_KEY", "")
        if key:
            self.key = key.encode()
        elif _HAS_CRYPTO:
            self.key = Fernet.generate_key()
        else:
            self.key = base64.urlsafe_b64encode(b"dev-vault-not-secure!padding_32")
        self._cipher = Fernet(self.key) if _HAS_CRYPTO else None
        self._store: dict[str, dict] = {}
        # Backend-internal successor lineage; deliberately separate from metadata so
        # TestSessionVault.read_meta has the same public shape as production.
        self._supersedes: dict[str, str] = {}
        # session_key -> set[worker_id]  (mirrors session_worker_binding table)
        self._bindings: dict[str, set[str]] = {}
        # (session_key, worker_id) -> {"service_eligible": bool, "authorized_by": str}
        # mirrors the MR-O service-session columns on session_worker_binding.
        self._binding_meta: dict[tuple[str, str], dict] = {}
        # (tenant_id, source_system) -> portal row, mirroring the portal_catalog
        # PRIMARY KEY after TD-0140. Seeded the way the production migration fans out:
        # every tenant that can own a session gets its OWN copy of every seeded portal,
        # so a test that reads one tenant's catalog can never see another's row.
        _seed_portals = [
            ("alepay", "ALEPAY Merchant", "https://portal.alepay.vn/login",
             "dashboard|home|merchant", []),
            ("report_frt", "Report FRT", "https://report.frt.vn",
             "signin-oidc|/home|dashboard", []),
            # Curated tax-reconciliation systems (mirror the production seed) — the
            # CQT portal carries the HNI/HCM/DAG regional entity set.
            ("cqt_portal", "Hoá đơn điện tử (CQT)", "https://hoadondientu.gdt.gov.vn",
             "trang-chu|dashboard", ["HNI", "HCM", "DAG"]),
            ("bi_report", "BI Report", "https://bi.fptshop.com.vn", "dashboard|home", []),
            ("einvoice", "E-Invoice", "https://einvoice-app.frt.vn", "dashboard|home", []),
        ]
        # The dev identities' chains (auth._DEV_USERS) plus the legacy sentinel that
        # SessionVault.put writes when a caller supplies no tenant.
        _seed_tenants = ("fptshop", "long_chau", "__legacy__")
        self._portals: dict[tuple[str, str], dict] = {
            (tenant, ss): {
                "source_system": ss, "tenant_id": tenant, "display_name": name,
                "login_url": url, "success_pattern": pattern, "created_by": "seed",
                "entities": list(ents),
            }
            for tenant in _seed_tenants
            for ss, name, url, pattern, ents in _seed_portals
        }
        # Newest-wins binding order (mirrors session_worker_binding.bound_at, which the
        # production resolvers read ORDER BY bound_at DESC). A monotonic seq stands in
        # for the timestamp; re-binding REFRESHES it (production: ON CONFLICT DO UPDATE
        # bound_at = NOW()), so the most recently assigned session wins. Without this the
        # double silently ignored re-binds — exactly why bug 2.1 escaped the test suite.
        self._bind_seq = 0
        self._binding_at: dict[tuple[str, str], int] = {}
        self._bound_by: dict[tuple[str, str], str | None] = {}

    def _enc(self, blob: bytes) -> bytes:
        if self._cipher is None:
            return base64.urlsafe_b64encode(blob)
        return self._cipher.encrypt(blob)

    def _dec(self, blob: bytes) -> bytes:
        if self._cipher is None:
            return base64.urlsafe_b64decode(blob)
        return self._cipher.decrypt(blob)

    def put(self, key: str, value: bytes, *, actor: str | None = None,
            ttl_seconds: int | None = None, source_system: str | None = None,
            tenant_id: str | None = None) -> None:
        now = time.time()
        self._store[key] = {
            "key": key,
            "encrypted": self._enc(value),
            "actor": actor,
            "source_system": source_system,
            "entity": None,
            "name": None,
            # session-name-continuity R-01: name provenance ('auto'|'user'|'inherited').
            # Fresh rows are auto by default, mirroring the DB column default.
            "name_source": "auto",
            "target_url": None,
            "success_pattern": None,
            # MR394 package 2B: server-resolved provenance of the probe target
            # (catalog|explicit|captured|none). NULL on a legacy row → typed as "none".
            "target_source": None,
            "status": "active",
            "revoked": False,
            "created_at": now,
            "expires_at": (now + ttl_seconds) if ttl_seconds else None,
            "tenant_id": tenant_id or "__legacy__",
        }

    def get(self, key: str, *, actor: str | None = None, roles: list[str] | None = None,
            task_id: str | None = None, action: str = "read",
            tenant_id: str | None = None,
            caller_kind: str = "human", caller_worker_id: str | None = None,
            is_admin: bool = False) -> bytes | None:
        # Mirror production SessionVault.get access control (R-01/R-03) so the
        # in-memory test double exercises the SAME ownership/binding rules.
        # The human role/action gate is SKIPPED for service callers — their
        # authority is the worker↔session binding, not a finance role (production
        # session_vault.py does the same).
        if caller_kind != "service":
            from services.runtime.policy import SessionVaultPolicy
            decision = SessionVaultPolicy().can_access(
                actor=actor, roles=roles, task_id=task_id, action=action, key=key
            )
            if not decision.allowed:
                raise PermissionError(decision.reason)
        row = self._store.get(key)
        if not row:
            return None
        # Stage 3I: a service (runtime) read MUST be tenant-scoped — fetch workers
        # are global, so the worker↔session binding alone is not enough. Mirror
        # production session_vault.py: fail closed when a service caller carries
        # no tenant, then enforce the tenant match.
        if caller_kind == "service" and not tenant_id:
            raise PermissionError("service read requires tenant scope")
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            raise PermissionError("tenant mismatch")
        # Ownership enforcement (the gap fix): role+tenant alone is NOT enough.
        owner = row.get("actor")
        if caller_kind == "service":
            bound = self._bindings.get(key, set())
            if not caller_worker_id or caller_worker_id not in bound:
                raise PermissionError("session not bound to this worker")
        elif not is_admin:
            if not actor or actor != owner:
                raise PermissionError("not session owner")
        if row["revoked"]:
            raise PermissionError("session revoked")
        if row["expires_at"] and time.time() > row["expires_at"]:
            raise PermissionError("session expired")
        return self._dec(row["encrypted"])

    def bind_worker(self, key: str, worker_id: str, *, bound_by: str | None = None) -> None:
        self._bindings.setdefault(key, set()).add(worker_id)
        # Newest-wins: a (re)bind refreshes the order + bound_by (production:
        # ON CONFLICT DO UPDATE bound_at=NOW(), bound_by=EXCLUDED.bound_by).
        self._bind_seq += 1
        self._binding_at[(key, worker_id)] = self._bind_seq
        self._bound_by[(key, worker_id)] = bound_by

    def newest_session_for(self, worker_id: str) -> str | None:
        """The session the newest-wins resolver (ORDER BY bound_at DESC) would pick
        for ``worker_id`` — mirrors session_preflight.browser_recording_bindings."""
        cands = [(seq, k) for (k, a), seq in self._binding_at.items() if a == worker_id]
        return max(cands)[1] if cands else None

    def unbind_worker(self, key: str, worker_id: str) -> None:
        self._bindings.get(key, set()).discard(worker_id)
        self._binding_meta.pop((key, worker_id), None)

    def bound_workers(self, key: str) -> list[str]:
        return sorted(self._bindings.get(key, set()))

    # ── tenant-level SERVICE SESSION (MR-O / board F-1) — mirror production ──
    def mark_service_eligible(self, key: str, worker_id: str, *, by: str,
                              eligible: bool = True) -> bool:
        if worker_id not in self._bindings.get(key, set()):
            return False
        self._binding_meta[(key, worker_id)] = {
            "service_eligible": bool(eligible), "authorized_by": by}
        return True

    def service_eligible_bindings(self, *, tenant_id: str,
                                  worker_ids: set[str] | None = None) -> list[dict]:
        out: list[dict] = []
        for (key, worker_id), meta in self._binding_meta.items():
            if not meta.get("service_eligible"):
                continue
            row = self._store.get(key)
            if not row or row.get("revoked") or row.get("tenant_id") != tenant_id:
                continue
            if worker_ids is not None and worker_id not in worker_ids:
                continue
            out.append({"session_key": key, "worker_id": worker_id})
        return out

    def inherit_bindings(self, old_key: str, new_key: str, *,
                         tenant_id: str | None = None) -> dict:
        """Mirror production inherit_bindings for the in-memory worker-binding surface
        (re-login moves the old session's bindings onto the fresh capture). The double
        does not model skill_recordings / workflow_session_bindings (those live in the
        pg_store DB), so those counts are 0 here — the real SQL sweep is covered by the
        PG test (test_session_relogin_inherit.py)."""
        moved = 0
        workers = list(self._bindings.get(old_key, set()))
        for worker_id in workers:
            self.bind_worker(new_key, worker_id, bound_by=self._bound_by.get((old_key, worker_id)))
            meta = self._binding_meta.pop((old_key, worker_id), None)
            if meta is not None:
                self._binding_meta[(new_key, worker_id)] = meta
            self._binding_at.pop((old_key, worker_id), None)
            self._bound_by.pop((old_key, worker_id), None)
            moved += 1
        self._bindings.pop(old_key, None)
        return {"recordings": 0, "workflow_bindings": 0, "worker_bindings": moved}

    def supersede(self, old_key: str, new_key: str, *, tenant_id: str,
                  actor: str, is_admin: bool = False) -> SupersedeOutcome:
        """Mirror the production supersede outcome contract for route tests."""
        if old_key == new_key:
            return SupersedeOutcome(
                SupersedeCode.RESOURCE_CONFLICT, resource_id=new_key
            )
        locked: dict[str, dict] = {}
        for key in (old_key, new_key):
            row = self._store.get(key)
            if row is not None and row.get("tenant_id") == tenant_id:
                locked[key] = row
        for key in (new_key, old_key):
            if key not in locked:
                return SupersedeOutcome(SupersedeCode.SESSION_NOT_FOUND, resource_id=key)
        caller = (actor or "").strip()
        if not caller:
            return SupersedeOutcome(SupersedeCode.PERMISSION_DENIED, resource_id=new_key)
        for key in (new_key, old_key):
            if not is_admin and locked[key].get("actor") != caller:
                return SupersedeOutcome(SupersedeCode.PERMISSION_DENIED, resource_id=key)

        old_row, new_row = locked[old_key], locked[new_key]
        if new_row.get("revoked") or new_row.get("status") != "captured":
            return SupersedeOutcome(SupersedeCode.SESSION_NOT_READY, resource_id=new_key)
        if ((old_row.get("source_system") or "").strip()
                != (new_row.get("source_system") or "").strip()):
            return SupersedeOutcome(
                SupersedeCode.SOURCE_SYSTEM_MISMATCH, resource_id=new_key
            )
        # A row with lineage is an already-committed winner (exact retry or reuse).
        # Never retire it as a fresh loser.
        if new_key in self._supersedes:
            return SupersedeOutcome(
                SupersedeCode.RESOURCE_CONFLICT, resource_id=old_key
            )
        if old_row.get("revoked") or old_row.get("status") == "revoked":
            self.revoke(new_key, tenant_id=tenant_id)
            return SupersedeOutcome(
                SupersedeCode.RESOURCE_CONFLICT,
                resource_id=old_key,
                loser_retired=True,
            )

        old_name = (old_row.get("name") or "").strip()
        old_source = old_row.get("name_source") or "auto"
        carry_name = old_name if old_name and old_source != "auto" else None
        self._supersedes[new_key] = old_key
        counts = self.inherit_bindings(old_key, new_key, tenant_id=tenant_id)
        name_inherited = False
        if carry_name:
            name_inherited = self.rename(
                new_key, carry_name, tenant_id=tenant_id, name_source="inherited"
            )
        self.revoke(old_key, tenant_id=tenant_id)
        return SupersedeOutcome(
            SupersedeCode.SUCCESS,
            counts=counts,
            name_inherited=name_inherited,
            inherited_name=carry_name if name_inherited else None,
        )

    def rename(self, key: str, name: str, *, tenant_id: str | None = None,
               name_source: str = "user") -> bool:
        """Mirror production rename — update session name + provenance in-memory."""
        name = name.strip()
        if not name:
            raise ValueError("name must not be blank")
        row = self._store.get(key)
        if not row:
            return False
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            return False
        row["name"] = name
        row["name_source"] = name_source
        return True

    def transfer_owner(self, key: str, new_owner: str, *, tenant_id: str | None = None) -> bool:
        # Mirror production transfer_owner (R-10): reassign owner within tenant,
        # keep worker bindings. Returns False if session not found (within tenant).
        row = self._store.get(key)
        if not row:
            return False
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            return False
        row["actor"] = new_owner
        return True

    def revoke(self, key: str, actor: str | None = None, tenant_id: str | None = None) -> None:
        if tenant_id is not None:
            meta = self._read_meta(key, tenant_id=tenant_id)
            if meta is None:
                return
        row = self._store.get(key)
        if row:
            row["revoked"] = True
            row["status"] = "revoked"
            row["encrypted"] = b""

    def list_sessions(self, *, tenant_id: str | None = None,
                      actor: str | None = None, is_admin: bool = False) -> list[dict]:
        results = []
        for row in sorted(self._store.values(), key=lambda r: r.get("created_at") or 0, reverse=True):
            if tenant_id is not None and row["tenant_id"] != tenant_id:
                continue
            # R-01: scope to owner unless admin
            if not is_admin and actor is not None and row.get("actor") != actor:
                continue
            # Match production ``list_sessions``: provenance drives backend
            # supersede decisions but is not part of the public SessionRow shape.
            d = {
                k: v for k, v in row.items()
                if k not in {"encrypted", "name_source"}
            }
            results.append(d)
        return results

    # ── portal catalog (R-04) — non-secret config, mirrors production CRUD ──
    def list_portals(self, *, tenant_id: str) -> list[dict]:
        # Keyed (tenant_id, source_system) like the real PRIMARY KEY after TD-0140,
        # so a test can prove one tenant never sees another's portal.
        rows = [p for p in self._portals.values() if p.get("tenant_id") == tenant_id]
        return [dict(p) for p in sorted(rows, key=lambda p: p["display_name"])]

    def get_portal(self, source_system: str, *, tenant_id: str) -> dict | None:
        row = self._portals.get((tenant_id, source_system.strip().lower()))  # TD-0078 mirror normalize_source_system
        return dict(row) if row else None

    def upsert_portal(self, source_system: str, *, tenant_id: str, display_name: str,
                      login_url: str, success_pattern: str | None = None,
                      created_by: str | None = None,
                      entities: list[str] | None = None) -> None:
        existing = self._portals.get((tenant_id, source_system.strip().lower()), {})  # TD-0078 mirror
        self._portals[(tenant_id, source_system.strip().lower())] = {
            "source_system": source_system.strip().lower(),
            "tenant_id": tenant_id,
            "display_name": display_name,
            "login_url": login_url,
            "success_pattern": success_pattern,
            "created_by": existing.get("created_by", created_by) or created_by,
            # None means "do not change" — preserve the existing entity set (mirrors
            # the production COALESCE), defaulting to [] for a brand-new portal.
            "entities": entities if entities is not None else existing.get("entities", []),
        }

    def insert_portal(self, source_system: str, *, tenant_id: str, display_name: str,
                      login_url: str, success_pattern: str | None = None,
                      created_by: str | None = None,
                      entities: list[str] | None = None) -> None:
        # Insert-only (spec portal-catalog-self-service R-4/R-10): a duplicate PK must
        # fail LOUD (mirrors the production plain INSERT → UniqueViolation → PortalConflict).
        from services.runtime.session_vault_catalog import PortalConflict
        if (tenant_id, source_system.strip().lower()) in self._portals:  # TD-0078 mirror
            raise PortalConflict(source_system.strip().lower())
        self._portals[(tenant_id, source_system.strip().lower())] = {
            "source_system": source_system.strip().lower(),
            "tenant_id": tenant_id,
            "display_name": display_name,
            "login_url": login_url,
            "success_pattern": success_pattern,
            "created_by": created_by,
            "entities": entities if entities is not None else [],
        }

    def delete_portal(self, source_system: str, *, tenant_id: str) -> None:
        self._portals.pop((tenant_id, source_system.strip().lower()), None)  # TD-0078 mirror

    def read_meta(self, key: str, *, tenant_id: str | None = None) -> dict | None:
        """Public accessor mirroring ``SessionVault.read_meta`` (a thin wrapper over
        ``_read_meta``). The double lacked it, so any route using the PUBLIC accessor
        — e.g. ``POST /sessions/{id}/probe`` and the run-start dead-session
        enrichment — raised AttributeError under this double instead of exercising
        the real contract."""
        return self._read_meta(key, tenant_id=tenant_id)

    def _read_meta(self, key: str, *, tenant_id: str | None = None) -> dict | None:
        row = self._store.get(key)
        if not row:
            return None
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            return None
        return dict(row)

    def _write_meta(self, key: str, meta: dict, *, tenant_id: str | None = None) -> None:
        row = self._store.get(key)
        if not row:
            return
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            return
        # source_system included so the double mirrors production's COALESCE — set
        # when present, preserved when absent (the "set only when not None" loop below
        # is exactly COALESCE(%s, source_system) semantics). target_source (MR394
        # package 2B) is COALESCE'd in production too, hence the same treatment.
        for k in ("entity", "name", "target_url", "success_pattern", "status",
                  "source_system", "target_source", "name_source"):
            if meta.get(k) is not None:
                row[k] = meta[k]
        if meta.get("expires_at") is not None:
            row["expires_at"] = meta["expires_at"]

    def mark_expired(self, key: str, *, tenant_id: str | None = None,
                     expected_generation: int | None = None) -> bool:
        """Mirror ``SessionVault.mark_expired``: status→expired, expires_at→now, blob
        KEPT (unlike revoke). Missing / other-tenant / already-revoked / generation
        mismatch → False."""
        row = self._store.get(key)
        if not row or row.get("revoked"):
            return False
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            return False
        if (expected_generation is not None
                and row.get("credential_generation", 0) != expected_generation):
            return False
        row["status"] = "expired"
        row["expires_at"] = time.time()
        return True

    def probe_context(self, key: str, *, tenant_id: str | None = None):
        """Mirror ``SessionVault.probe_context`` (MR394 package 2B) so route/gate tests
        exercise the REAL typed-producer path instead of an AttributeError that used to
        degrade silently."""
        from services.runtime.session_vault_probe import ProbeContext

        row = self._store.get(key)
        if not row:
            return None
        if tenant_id is not None and row["tenant_id"] != tenant_id:
            return None
        storage_state, decoded = self._decode_probe_blob(row.get("encrypted"))
        return ProbeContext(
            session_key=key,
            actor=row.get("actor"),
            revoked=bool(row.get("revoked")),
            status=row.get("status"),
            expires_at=row.get("expires_at"),
            target_url=row.get("target_url"),
            success_pattern=row.get("success_pattern"),
            target_source=row.get("target_source"),
            storage_state=storage_state,
            blob_decoded=decoded,
            credential_generation=row.get("credential_generation", 0),
        )

    def _decode_probe_blob(self, enc):
        from services.runtime.session_state import extract_storage_state
        from services.runtime.session_vault import decode_session_blob

        if not enc:
            return None, False
        try:
            payload = decode_session_blob(self._dec(enc))
        except Exception:
            return None, False
        if not payload:
            return None, False
        return extract_storage_state(payload), True

    def probe_material(self, key: str, *, tenant_id: str | None = None):
        """Legacy ``(storage_state, target_url)`` accessor — same delegation as
        production."""
        ctx = self.probe_context(key, tenant_id=tenant_id)
        if ctx is None or ctx.revoked or not ctx.target_url or not ctx.blob_decoded:
            return None
        return (ctx.storage_state, ctx.target_url)


# Monkey-patch SessionVault at import time so tests don't need PostgreSQL
import services.runtime.session_vault as _sv_mod
_sv_mod.SessionVault = TestSessionVault  # type: ignore[misc]


# ── Stage 3 conftest default DB — PG-only ────────────────────────────────────
# The DEFAULT test DB is a per-worker PostgreSQL database cloned from a migrate-once
# template, so the ENTIRE suite runs on real Postgres. (Historical: this was once an
# opt-in AGENTOS_TEST_PG_FLIP flag layered over a per-worker SQLite file; that flag is
# now retired and PG is unconditional — see the note below. Design notes:
# docs/_handoff/stage-2-done.md.)
import re as _re_flip

_PG_FLIP_URL = os.environ.get("AGENTOPS_TEST_PG_URL", "")
# PG-ONLY harness (Stage 3): PostgreSQL is the ONLY test backend — no SQLite, ever.
# AGENTOPS_TEST_PG_URL (a postgresql:// DSN — the kind cluster PG) is REQUIRED. The
# legacy AGENTOS_TEST_PG_FLIP opt-in flag is retired (PG is now unconditional).
_PG_FLIP_ON = _PG_FLIP_URL.startswith(("postgresql://", "postgres://"))
_PG_FLIP_TEMPLATE = "agentos_flip_tmpl"
_flip_ready_workers: set[str] = set()


def _flip_swap(dsn: str, db: str) -> str:
    return _re_flip.sub(r"/[^/?]+(\?|$)", "/" + db + r"\1", dsn)


def _flip_worker_db(worker: str) -> str:
    return "agentos_flip_" + worker.replace("-", "_").lower()


def _flip_ensure_template() -> None:
    """Create + migrate the session template DB ONCE (advisory-locked, race-safe)."""
    import psycopg

    admin = _flip_swap(_PG_FLIP_URL, "postgres")
    need = False
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute("SELECT pg_advisory_lock(811311)")
        try:
            if c.execute("SELECT 1 FROM pg_database WHERE datname=%s",
                         (_PG_FLIP_TEMPLATE,)).fetchone() is None:
                c.execute(f'CREATE DATABASE "{_PG_FLIP_TEMPLATE}"')
                need = True
        finally:
            c.execute("SELECT pg_advisory_unlock(811311)")
    if need:
        from services.runtime import (
            migrations, migrations_phase3, migrations_phase4b, migrations_phase4c,
        )
        with psycopg.connect(_flip_swap(_PG_FLIP_URL, _PG_FLIP_TEMPLATE)) as conn:
            migrations.apply(conn)
            migrations_phase4b.apply_up(conn)
            migrations_phase3.apply_phase3(conn)
            migrations_phase4c.apply_up(conn)
            migrations.apply(conn)


def _flip_worker_url(worker: str) -> str:
    """Ensure the per-worker PG DB exists (cloned from the migrated template). Cached."""
    db = _flip_worker_db(worker)
    if worker not in _flip_ready_workers:
        import psycopg

        _flip_ensure_template()
        admin = _flip_swap(_PG_FLIP_URL, "postgres")
        with psycopg.connect(admin, autocommit=True) as c:
            if c.execute("SELECT 1 FROM pg_database WHERE datname=%s",
                         (db,)).fetchone() is None:
                try:
                    c.execute(f'CREATE DATABASE "{db}" TEMPLATE "{_PG_FLIP_TEMPLATE}"')
                except Exception:  # noqa: BLE001 — race: another worker created it
                    pass
        _flip_ready_workers.add(worker)
    return _flip_swap(_PG_FLIP_URL, db)


def _ensure_test_db_url() -> None:
    """Bind AGENTOS_DB_URL to the per-worker PostgreSQL test database (PG-only).

    Each xdist worker gets its OWN PG database cloned from a migrate-once template;
    per-test isolation is the autouse clone fixture below. There is no SQLite path —
    a missing / non-postgresql DSN raises (the harness fails closed).
    """
    if _PG_FLIP_ON:
        # PG-ONLY: the DEFAULT test DB is a per-worker PostgreSQL database, cloned from
        # a migrate-once template. xdist gives each worker its OWN DB (authoritative
        # per-worker rebind is finalised in pytest_configure); per-test isolation is the
        # autouse clone fixture below. NO SQLite is ever created.
        worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
        os.environ["AGENTOS_DB_URL"] = _flip_worker_url(worker)
    else:
        raise RuntimeError(
            "PG-only test harness: AGENTOPS_TEST_PG_URL must be a postgresql:// DSN "
            "(e.g. the kind cluster PG via port-forward). SQLite is no longer supported "
            "— see docs/_handoff/test-harness-pg-only-execution.md."
        )
    # Disable the psycopg connection POOL for the whole test session. The test
    # harness uses throwaway/ephemeral Postgres (or per-worker SQLite) and gets no
    # benefit from pooling — but a single-session run (`-n0`) that builds many
    # workflows in one process can hold more concurrent connections than the prod
    # pool bound (`db_pool_max_size=20`) against one ephemeral PG, starving the pool
    # → tests HANG on PoolTimeout. Disabling the pool makes every test connection a
    # direct `psycopg.connect()` (the pre-pool behaviour), so starvation can never
    # happen regardless of `-n0` vs `-n auto`. This is purely test-harness — the
    # production `db_pool_max_size=20` bound (the deliberate PG-stability cap) is
    # untouched. Pool-specific tests (test_db_pool.py) `monkeypatch.setenv` their
    # own value per-case, which overrides this session default and is restored after.
    # `setdefault` so an explicit external override (e.g. a deliberate pool soak
    # test invoked with the env var set) still wins.
    os.environ.setdefault("AGENTOS_DB_POOL_ENABLED", "false")
    # Disable M1 synthetic-only gate for tests (unless explicitly testing it)
    os.environ.setdefault("AGENTOS_AI_SYNTHETIC_ONLY", "false")
    # Wave B1: CI has no sentence-transformers, so the knowledge-layer embedding
    # provider defaults to the deterministic mock here. Production leaves this
    # unset → 'local' (real multilingual model). A test that needs a specific
    # dim/backend can monkeypatch these env vars.
    os.environ.setdefault("AGENTOS_EMBEDDING_BACKEND", "mock")
    os.environ.setdefault("AGENTOS_EMBEDDING_DIM", "768")


_ensure_test_db_url()


def _rebind_store_to_worker_db(config) -> None:
    """Point THIS xdist worker at its OWN SQLite file and rebuild the already-built
    API app store to match.

    Why this is needed: ``conftest`` runs ``_ensure_test_db_url`` at import on the
    CONTROLLER, which sets ``AGENTOS_DB_URL`` to the ``-master`` file. xdist forks
    workers that INHERIT that env var, so every worker's ``_ensure_test_db_url``
    sees it already set and skips the per-worker branch → all workers (and the
    controller) share one file → cross-process row stomping (the real isolation
    defect). ``pytest_configure`` runs IN each worker with the authoritative worker
    id on ``config.workerinput``; here we override the inherited URL with the
    worker-specific file and rebind ``services.api.app._store`` (already created at
    import) to a fresh Store on that file. ``-n0`` has no ``workerinput`` → no-op,
    leaving the ``-master`` file as before."""
    workerinput = getattr(config, "workerinput", None)
    if not workerinput:
        return  # controller / -n0 — nothing to rebind
    if _PG_FLIP_ON:
        # FLAG-GATED flip: bind THIS worker to its OWN per-worker PG DB and rebind the
        # app store singleton (built on the inherited master DB at import time).
        worker = workerinput.get("workerid") or os.environ.get("PYTEST_XDIST_WORKER", "master")
        pg_url = _flip_worker_url(worker)
        os.environ["AGENTOS_DB_URL"] = pg_url
        try:
            import services.api.app as _app_mod
            from services.runtime.store import Store

            _app_mod._store = Store(pg_url)
        except Exception:  # noqa: BLE001 — best-effort rebind; never break startup
            pass
        return
    # PG-only: _PG_FLIP_ON is always true here (a non-postgresql DSN raises in
    # _ensure_test_db_url before we get this far), so there is no SQLite fallback.


def pytest_configure(config):
    """pytest_configure runs after collection; ensure env still set + (under xdist)
    rebind this worker to its own DB file."""
    _ensure_test_db_url()
    _rebind_store_to_worker_db(config)


def pytest_collection_modifyitems(config, items):
    """Re-assert AGENTOS_DB_URL AFTER all test modules have been imported."""
    _ensure_test_db_url()


@pytest.fixture(autouse=True)
def _restore_db_url_env():
    """Re-assert AGENTOS_DB_URL before every test."""
    _ensure_test_db_url()
    yield


@pytest.fixture(autouse=True)
def _clear_sot_cache():
    """Drop the unified sot_cache L1 (in-proc) state before every test so the
    module-level cache (keyed by namespace:key) can't leak a value resolved by one
    test into another — each test starts with a cold cache, reading the store it
    seeded. (L2 Redis is not configured in unit tests, so there is nothing shared
    there; sot_cache-specific tests stand up their own fake Redis explicitly.)"""
    from services.runtime import sot_cache

    sot_cache.clear_all()
    yield
    sot_cache.clear_all()


# ── SoT store-singleton + registry reset ─────────────────────────────────────
#
# The config→SoT migration introduced module-level in-memory store SINGLETONS
# (a ``_store`` global resolved lazily via ``select_backend`` — falls back to an
# in-memory backend when no Postgres is configured, as in unit tests). Each such
# singleton holds rows for the whole worker process, so within one xdist worker
# (``--dist loadgroup`` packs related tests onto the same worker) a row seeded by
# one test would otherwise leak into the next — making outcomes order-dependent.
#
# ``reset_store()`` drops the ``_store`` singleton (re-resolved fresh on next use,
# i.e. a clean in-memory backend) AND busts the derived sot_cache namespaces. We
# enumerate every module exposing ``reset_store`` (grep "def reset_store") so a
# newly-added store is covered the moment its module path is listed here.
#
# Robustness: a store that is mid-refactor / absent must NEVER break the fixture
# — every import and call is guarded so a missing module or a raising reset is
# skipped rather than failing the test it wraps. Resets are cheap in-memory ops
# (drop a dict / set a global to None), so this does not slow the suite.
_SOT_STORE_MODULES = (
    "services.api.marketplace_store",
    "services.api.teams_chat_store",
    "services.api.teams_session_store",
    "services.runtime.skill_types.skill_type_store",
    "services.runtime.skill_types.proposals",
    "services.runtime.departments_store",
    "services.runtime.domain_pack_review_store",
    "services.runtime.domain_redaction_store",
    "services.runtime.domain_registry_store",
    "services.runtime.nist_store",
    "services.runtime.rbac_permissions_store",
    "services.runtime.tenant_domains_store",
    "services.runtime.tenant_registry",
    "services.runtime.tools.tool_catalog_store",
)


def _reset_sot_stores() -> None:
    """Reset every SoT store singleton. Best-effort + isolated per module so one
    bad/absent module cannot abort the reset of the others."""
    import importlib

    for mod_path in _SOT_STORE_MODULES:
        try:
            mod = importlib.import_module(mod_path)
        except Exception:  # noqa: BLE001 — a module absent / mid-refactor must not break isolation
            continue
        reset = getattr(mod, "reset_store", None)
        if not callable(reset):
            continue
        try:
            reset()
        except Exception:  # noqa: BLE001 — a single store's reset failing must not abort the rest
            continue


def _reset_worker_registry() -> None:
    """Reset the in-process worker registry to its clean CANONICAL state.

    ``WorkerRegistry`` has no ``reset()`` of its own — it is seeded at import from
    ``_BOOTSTRAP`` and then mutated in place (route admin handlers call
    ``load_from_db()`` which REPLACES ``_workers`` with whatever the test DB holds,
    and several tests ``register()`` extra workers). Left unreset, a test that wrote
    workers leaves the registry holding foreign workers for the next test.

    The clean state is the FULL canonical roster (``register_all_rosters`` — the 27
    bootstrap + finance + enterprise + pure-LLM personas the app boot itself loads),
    NOT the
    7-worker ``_BOOTSTRAP`` subset: route/run tests (and import-time registrations
    like ``test_run_start_binding``'s ``register_finance_workers``) depend on the
    finance fetch personas (``automation_cqt_browser`` …) being present. We rebuild
    from the canonical roster so the registry is both LEAK-FREE and COMPLETE, and
    detach the store so the next test re-attaches its own. ``register_all_rosters``
    is idempotent (upsert by worker_id) and in-memory only — cheap, no DB writes."""
    try:
        from services.runtime.workers import registry as _reg
        from services.runtime.workers.worker_seed import register_all_rosters
    except Exception:  # noqa: BLE001 — registry absent must not break isolation
        return
    worker_registry = getattr(_reg, "worker_registry", None)
    if worker_registry is None:
        return
    try:
        worker_registry._workers = {}
        worker_registry._store = None
        register_all_rosters(worker_registry)
    except Exception:  # noqa: BLE001 — best-effort; fall back to bootstrap subset
        try:
            worker_registry._workers = {}
            worker_registry._store = None
            for spec in getattr(_reg, "_BOOTSTRAP", None) or ():
                worker_registry.register(spec)
        except Exception:  # noqa: BLE001
            pass


def _reset_tool_registry() -> None:
    """Reset the ToolRegistry singleton (class-level ``_instance``) so a tool
    registered by one test does not linger for the next."""
    try:
        from services.runtime.tools.registry import ToolRegistry
    except Exception:  # noqa: BLE001 — tool registry absent must not break isolation
        return
    reset = getattr(ToolRegistry, "reset", None)
    if callable(reset):
        try:
            reset()
        except Exception:  # noqa: BLE001
            pass


@pytest.fixture(autouse=True)
def _reset_sot_singletons():
    """Reset ALL SoT store singletons + the worker/tool registries around every
    test so no in-memory rows / cached registry data leak across tests sharing a
    worker process (the actual fix for the ``--dist loadgroup`` order-dependence).

    Ordered AFTER ``_clear_sot_cache`` (which only drops the sot_cache L1): both
    are needed — the cache and the backing store each hold state. ``reset_store``
    also re-busts its own cache namespaces, so doing the store reset here (cache
    already cleared by the outer fixture) leaves everything cold."""
    _reset_sot_stores()
    _reset_worker_registry()
    _reset_tool_registry()
    yield
    _reset_sot_stores()
    _reset_worker_registry()
    _reset_tool_registry()


@pytest.fixture(autouse=True)
def _restore_operations_registry():
    """Snapshot + restore the GLOBAL operations registry
    (``services.runtime.operations.base.REGISTRY``) around every test.

    The interpreter resolves op ``kind`` against this single process-wide dict
    (``@register(kind)`` mutates it in place). A test that registers a custom op
    at module/test scope — e.g. ``test_interpreter_iteration.py``'s
    ``@register('entity_gate')`` — leaks that key into every subsequent test on
    the same xdist worker. Worse: if a leaked op SHADOWS or interferes with a
    canonical op's resolution, a gold-standard parity test (which asserts the
    interpreter ran ``merge``/``transform`` over real DataFrames) can flake
    green-while-broken or red-spuriously. Snapshotting the dict's keys here and
    deleting any keys a test added (restoring overwritten ones) makes the
    registry leak-free regardless of how a test mutates it — without each test
    needing its own teardown. This is in-memory only (a shallow dict copy), so it
    adds no measurable cost to the suite."""
    try:
        from services.runtime.operations import base as _ops_base
    except Exception:  # noqa: BLE001 — operations module absent must not break isolation
        yield
        return
    snapshot = dict(_ops_base.REGISTRY)
    try:
        yield
    finally:
        # Drop keys a test added; restore originals a test may have overwritten.
        for k in list(_ops_base.REGISTRY.keys()):
            if k not in snapshot:
                del _ops_base.REGISTRY[k]
        _ops_base.REGISTRY.update(snapshot)


@pytest.fixture(autouse=True)
def _guard_default_allow(monkeypatch):
    """Default the platform content guard to ALLOW across the whole suite.

    The guard tier (``gemma4:e4b``) is a REAL model endpoint the test harness does
    not run. Now that KB chat (``kb_answer``) and the team-building assistant
    (``chat_worker``) call ``guard.check_input`` / ``check_output`` on every real
    (non-mock) turn, an un-doubled guard would hit a missing endpoint and fail
    CLOSED — blocking every conversational test. This autouse fixture doubles the
    guard's LLM seam with a canned ``allow`` verdict and turns the Redis
    verdict-cache off, so a turn behaves exactly as it did before the guard
    existed, UNLESS a test overrides the seam.

    Guard-specific tests (``test_guard_engine``, ``test_kb_guard_wiring``,
    ``test_guard_surfaces``) re-patch ``engine._llm_service`` in their own body —
    applied AFTER this fixture on the SHARED ``monkeypatch``, so their patch wins
    and is reverted first, restoring this default. The bake-off runner tests
    double at their own ``make_endpoint_judge`` seam, untouched by this. Best-effort:
    a guard-package import failure makes this a no-op."""
    try:
        from types import SimpleNamespace

        from services.runtime.ai.guard import engine as _guard_engine
    except Exception:  # noqa: BLE001 — guard package absent must never break isolation
        yield
        return

    class _AllowGuardLLM:
        def complete(self, **_kwargs):
            return SimpleNamespace(
                text='{"label":"allow","category":"none"}',
                model="test-guard", provider="openai_compat")

    monkeypatch.setattr(_guard_engine, "_llm_service", lambda: _AllowGuardLLM(), raising=False)
    monkeypatch.setattr(_guard_engine, "_redis", lambda: None, raising=False)
    yield


# ── Code-canonical skill_type baseline (captured ONCE, BEFORE any app-boot overlay) ──
#
# ``services.runtime.skill_types._SKILL_TYPES`` is populated at *module import* by the
# ``register_skill_type(...)`` calls (the CODE source of truth: e.g. fetch →
# ``default_tools=["http_fetch"]``, delegation_level=L0). At APP boot,
# ``skill_type_store.seed_and_load_registry()`` OVERLAYS DB-backed metadata
# (``default_tools`` / ``delegation_level`` / labels) onto that same dict so an admin
# edit is live without a redeploy — and the admin-edit ROUTE re-runs that overlay too.
#
# THE BUG this guards (pollution_hunter): under xdist a test (``test_sot_closeout_a1``'s
# ``PUT /admin/skill-types/fetch`` → ``default_tools=["http_fetch","db_query"]``) can leak
# its edit into the PER-WORKER DB. The app-boot overlay then re-poisons the process-global
# ``_SKILL_TYPES["fetch"]["default_tools"]`` with ``db_query`` for the WHOLE worker. The
# previous per-test SNAPSHOT (taken at setup) captured that ALREADY-POLLUTED state — app is
# imported at COLLECTION, before the first test runs — so it "restored" to the polluted
# value forever. ``validate_skill_spec`` → ``resolve_allowed_tools("fetch")`` then saw
# ``db_query`` (an L1 tool on an L0 skill_type) and rejected EVERY fetch/upload worker
# ("[tool_delegation] … tool 'db_query' requires L1 but skill_type 'fetch' is only L0"),
# cascading into the golden / intake / spec_generator / api_fetch failures.
#
# FIX: snapshot the CODE-CANONICAL baseline HERE (conftest import runs BEFORE any test
# module imports ``services.api.app``, so the overlay has NOT yet mutated the dict) and
# RESET to it around every test — at SETUP too, so a test BODY is immune to a per-worker
# DB / overlay that already polluted the live dict. Deep-copied so the ``default_tools``
# LIST itself is restored (a shallow ``dict(v)`` shared the list — an in-place mutation
# survived the old reset). Production is untouched (test-only conftest).
try:  # noqa: SIM105 — best-effort capture; absence must never break collection
    import copy as _copy_skill_types
    import services.runtime.skill_types as _skill_types_mod

    _SKILL_TYPES_CODE_BASELINE: "dict | None" = {
        k: _copy_skill_types.deepcopy(v) for k, v in _skill_types_mod._SKILL_TYPES.items()
    }
except Exception:  # noqa: BLE001 — module absent / import-order edge: fall back to per-test snapshot
    _SKILL_TYPES_CODE_BASELINE = None


@pytest.fixture(autouse=True)
def _restore_skill_types_registry():
    """Reset the in-code skill_type dict (``services.runtime.skill_types._SKILL_TYPES``)
    to the CODE-CANONICAL baseline around every test (setup AND teardown).

    ``list_skill_types()`` / ``get_default_tools()`` / ``get_delegation_level()`` read this
    module-level dict directly. ``register_skill_type`` (proposal-approval / locale-backfill)
    and — critically — the DB-metadata OVERLAY (``skill_type_store.seed_and_load_registry``,
    run at app boot and after an admin edit) mutate it IN PLACE. Resetting to the baseline
    captured at conftest import (BEFORE the overlay can run) makes the catalog leak-free AND
    immune to a polluted per-worker DB that the overlay would otherwise re-apply: the dict
    is restored at SETUP so the test BODY starts clean, and at TEARDOWN so nothing leaks out.
    Deep copy so the ``default_tools`` list is restored too. Falls back to the legacy per-test
    snapshot if the baseline could not be captured."""
    try:
        from services.runtime import skill_types as _at
    except Exception:  # noqa: BLE001 — module absent must not break isolation
        yield
        return
    import copy as _copy

    if _SKILL_TYPES_CODE_BASELINE is not None:
        def _reset_to_baseline() -> None:
            _at._SKILL_TYPES.clear()
            _at._SKILL_TYPES.update(
                {k: _copy.deepcopy(v) for k, v in _SKILL_TYPES_CODE_BASELINE.items()}
            )

        _reset_to_baseline()  # SETUP: immune to a per-worker DB / overlay already polluting it
        try:
            yield
        finally:
            _reset_to_baseline()
        return

    # Fallback (baseline unavailable): legacy deep per-test snapshot/restore.
    snapshot = {k: _copy.deepcopy(v) for k, v in _at._SKILL_TYPES.items()}
    try:
        yield
    finally:
        _at._SKILL_TYPES.clear()
        _at._SKILL_TYPES.update(snapshot)


@pytest.fixture
def auto_approve_governance(monkeypatch):
    """Make ``Executor._handle_governance_gate`` return succeeded immediately."""
    from services.runtime import executor as _ex

    async def _passthrough(self, step, ctx):
        return {"status": "succeeded", "effect": "allow"}

    monkeypatch.setattr(_ex.Executor, "_handle_governance_gate", _passthrough)
    yield


@pytest_asyncio.fixture
async def temporal_env():
    """A real ``WorkflowEnvironment`` for end-to-end Temporal workflow tests
    (MR-L / P3-1).

    Tiered acquisition so the cancel proof is RUNNABLE (not silently skipped by
    the offline time-skipping server):

      1. ``AGENTOS_TEMPORAL_HOST`` set → connect to that live Temporal service via
         ``WorkflowEnvironment.from_client`` on the configured namespace. This is
         the CI path (``temporal-cancel-e2e`` stands up a Temporal service) — a
         cancelled run that ends ``failed`` instead of ``cancelled`` turns the
         pipeline RED.
      2. Else try ``WorkflowEnvironment.start_local`` (downloads + runs a local
         dev server) — the local developer fast lane.
      3. Else ``pytest.skip`` — no Temporal available (offline), so the proof is
         skipped HONESTLY rather than pretending to pass.

    Yields the ``WorkflowEnvironment``; the caller builds its own ``Worker``."""
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover — SDK guaranteed present in CI
        pytest.skip(f"temporalio testing unavailable: {exc}")

    host = os.environ.get("AGENTOS_TEMPORAL_HOST")
    env = None
    if host:
        from temporalio.client import Client

        from services.api.config import get_temporal_namespace
        try:
            client = await Client.connect(host, namespace=get_temporal_namespace())
            env = await WorkflowEnvironment.from_client(client)
        except Exception as exc:
            pytest.skip(f"AGENTOS_TEMPORAL_HOST set but connect failed: {exc}")
    else:
        try:
            env = await WorkflowEnvironment.start_local()
        except Exception as exc:
            pytest.skip(f"no live Temporal and start_local unavailable: {exc}")
    try:
        yield env
    finally:
        await env.shutdown()


# ─────────────────────────────────────────────────────────────────────────────
# PG-only harness keystone — Stage 1 of docs/_handoff/test-harness-pg-only-execution.md
#
# ``pg_store`` yields a REAL ``PgStore`` on an isolated PostgreSQL database cloned
# from a session template that was migrated ONCE via the production migrate sequence.
# This is the fidelity lane: tests that opt into ``pg_store`` exercise the exact PG
# behaviour (``%s`` placeholders, JSONB ``->>``/``::jsonb``, CHECK constraints,
# generated columns, ``ON CONFLICT``, advisory locks, multi-col ``RETURNING``,
# ``gen_random_uuid``) — the exact PG surface the harness runs on (PG-only; there is
# no SQLite backend left to diverge from).
#
# ``AGENTOPS_TEST_PG_URL`` (a ``postgresql://`` DSN, e.g. the kind cluster PG via
# port-forward) is REQUIRED by the harness; these fixtures clone isolated PG databases
# on top of it.
#
# AUTONOMOUS DECISION (logged in docs/design/test-harness-pg-only.html §Autonomous
# Decisions): the fixture uses a hand-rolled "session template DB + per-test
# ``CREATE DATABASE … TEMPLATE`` clone" (psycopg only) rather than wiring
# pytest-postgresql's ``postgresql_noproc`` into this heavyweight conftest (import-
# time SessionVault monkeypatch + autouse SoT resets + xdist worker rebind). Same
# template-clone speed, full lifecycle control, no fixture-ordering conflicts.
# ``pytest-postgresql`` stays in requirements as the documented CI/template path.
# ─────────────────────────────────────────────────────────────────────────────
import re as _re_pg
import uuid as _uuid_pg

_AGENTOPS_TEST_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL", "")


def _pg_swap_db(dsn: str, db: str) -> str:
    """Point ``dsn`` at database ``db`` on the same server (preserve creds/params)."""
    return _re_pg.sub(r"/[^/?]+(\?|$)", "/" + db + r"\1", dsn)


def _pg_migrate(dsn: str) -> None:
    """Run the full, fresh-DB-capable migrate sequence (mirrors migrate.main)."""
    import psycopg

    from services.runtime import (
        migrations,
        migrations_phase3,
        migrations_phase4b,
        migrations_phase4c,
    )

    with psycopg.connect(dsn) as conn:
        migrations.apply(conn)
        migrations_phase4b.apply_up(conn)
        migrations_phase3.apply_phase3(conn)
        migrations_phase4c.apply_up(conn)
        migrations.apply(conn)  # 2nd idempotent pass — tenant augmentation lands


def _pg_terminate_and_drop(admin_dsn: str, dbname: str) -> None:
    import psycopg

    # Best-effort terminate: a non-superuser test role may lack privilege to
    # pg_terminate_backend other sessions (InsufficientPrivilege) — the per-test
    # connections are closed by fixture teardown anyway, so swallow and still DROP.
    try:
        with psycopg.connect(admin_dsn, autocommit=True) as c:
            c.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (dbname,),
            )
    except Exception:  # noqa: BLE001 — terminate is a safety net; DROP is the real teardown
        pass
    # Best-effort drop: a leaked throwaway test DB must NEVER fail the suite.
    try:
        with psycopg.connect(admin_dsn, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
    except Exception:  # noqa: BLE001 — best-effort teardown
        pass


@pytest.fixture(scope="session")
def _pg_template():
    """Session template DB, migrated ONCE; per-test DBs clone it.

    Yields ``(admin_dsn, template_name)``. Defensively skips if ``AGENTOPS_TEST_PG_URL``
    is unset — though the PG-only harness already raises at import without it."""
    if not _AGENTOPS_TEST_PG_URL.startswith(("postgresql://", "postgres://")):
        pytest.skip("AGENTOPS_TEST_PG_URL (postgresql:// DSN) not set — PG fidelity lane only")
    import psycopg

    admin = _pg_swap_db(_AGENTOPS_TEST_PG_URL, "postgres")
    template = f"agentos_tmpl_{os.getpid()}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{template}"')
        c.execute(f'CREATE DATABASE "{template}"')
    _pg_migrate(_pg_swap_db(_AGENTOPS_TEST_PG_URL, template))
    try:
        yield admin, template
    finally:
        _pg_terminate_and_drop(admin, template)


@pytest.fixture
def pg_store(_pg_template):
    """A real ``PgStore`` on an isolated DB cloned from the migrated template.

    Dropped after the test. Use this for any test that needs a freshly-cloned,
    fully-isolated PG database (JSONB, generated columns, advisory locks, multi-col
    RETURNING, …) rather than the shared per-worker default DB."""
    import psycopg

    from services.runtime.store import Store

    admin, template = _pg_template
    name = f"agentos_t_{_uuid_pg.uuid4().hex[:12]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
    store = Store(_pg_swap_db(_AGENTOPS_TEST_PG_URL, name))
    try:
        yield store
    finally:
        close = getattr(store, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001 — best-effort; never fail teardown
                pass
        _pg_terminate_and_drop(admin, name)


@pytest.fixture
def pg_conn(pg_store):
    """A long-lived REAL psycopg connection (``row_factory=dict_row``) on the
    ``pg_store`` cloned DB — the Stage-2 replacement for the ``PgLikeConn`` sqlite
    double in tests that build a component directly ON a connection
    (``TypedMemoryStore(conn, …)`` / ``MemoryStore(conn, …)`` /
    ``KnowledgeIngestor(conn, …)`` / ``PgVectorBackend(conn)``).

    Matches ``PgStore._conn`` (db_pool.py) which uses ``dict_row``, so the
    components' ``with conn.cursor() as cur`` + ``row["col"]`` reads work unchanged.
    The SAME connection is shared by the component AND the test's direct
    setup/inspection SQL (mirrors the old single-sqlite-conn double), giving
    read-your-writes within the test. The full production schema is already
    migrated into the cloned DB, so no manual ``CREATE TABLE`` is needed.

    Dropped after the test (LIFO before ``pg_store`` drops the DB)."""
    import psycopg
    from psycopg.rows import dict_row

    conn = psycopg.connect(pg_store.dsn, row_factory=dict_row)
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 — best-effort; never fail teardown
            pass


@pytest.fixture(autouse=True)
def _pg_flip_per_test_isolation(request, _restore_db_url_env):
    """Q6: on the flip lane, give EACH test its OWN clone of the migrated+seeded
    template as the default DB, so rows written by a prior test in the SAME xdist
    worker cannot contaminate this test's count/list assertions (the per-worker shared
    flip DB was the root of the AssertionError isolation cluster).

    No-op off the flip lane (``AGENTOS_TEST_PG_FLIP`` unset). Skipped when the test
    already takes the per-test ``pg_store``/``_pg_template`` clone (avoids a redundant
    second clone). Restores ``AGENTOS_DB_URL`` + ``app._store`` and drops the clone
    after the test.

    DEPENDS ON ``_restore_db_url_env`` (explicit fixture arg) so this fixture's SETUP
    runs AFTER it. ``_restore_db_url_env`` calls ``_ensure_test_db_url()`` which pins
    ``AGENTOS_DB_URL`` to the per-WORKER default DB (``agentos_flip_<worker>``);
    without the ordering dependency that re-assert ran AFTER this fixture and CLOBBERED
    the per-test clone URL, so every test silently hit the shared (accumulating-
    pollution) per-worker DB and the clone built here was created+dropped UNUSED —
    defeating per-test isolation entirely. Taking it as a dependency guarantees the
    clone URL is the FINAL value the test body sees."""
    if (not _PG_FLIP_ON
            or "pg_store" in request.fixturenames
            or "_pg_template" in request.fixturenames):
        yield
        return
    import psycopg

    from services.runtime.store import Store

    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    _flip_ensure_template()
    admin = _flip_swap(_PG_FLIP_URL, "postgres")
    name = f"agentos_flip_{worker}_{_uuid_pg.uuid4().hex[:10]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}" TEMPLATE "{_PG_FLIP_TEMPLATE}"')
    url = _flip_swap(_PG_FLIP_URL, name)
    prev_url = os.environ.get("AGENTOS_DB_URL")
    os.environ["AGENTOS_DB_URL"] = url
    prev_store = None
    prev_executor = None
    _executor_rebound = False
    try:
        import services.api.app as _app_mod
        prev_store = getattr(_app_mod, "_store", None)
        _app_mod._store = Store(url)
        # routes_runs.start_run creates runs via app._executor (NOT app._store),
        # while get_run reads via app._store. Rebind the executor onto THIS test's
        # clone too so run-create + the subsequent run reads land in the SAME
        # isolated DB. Without this the run is written to the stale per-worker DB
        # while the seed / GET use the clone → runs_workflow_id_fkey violation
        # (surfaced by uat scenario_1 test_create_run_and_poll).
        prev_executor = getattr(_app_mod, "_executor", None)
        try:
            from services.runtime.executor import Executor
            _app_mod._executor = Executor(_app_mod._store, _app_mod.WORKSPACE_DIR)
            _executor_rebound = True
        except Exception:  # noqa: BLE001 — executor rebind best-effort
            pass
    except Exception:  # noqa: BLE001 — best-effort rebind; never break test startup
        pass
    try:
        yield
    finally:
        if prev_url is not None:
            os.environ["AGENTOS_DB_URL"] = prev_url
        try:
            import services.api.app as _app_mod
            _app_mod._store = prev_store
            if _executor_rebound:
                _app_mod._executor = prev_executor
        except Exception:  # noqa: BLE001
            pass
        _pg_terminate_and_drop(admin, name)
