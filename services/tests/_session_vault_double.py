"""``TestSessionVault`` — the in-memory session-vault double used across the suite.

Extracted from ``conftest.py`` (code-health §6.2: conftest sat at 1283 LOC against a
1270 legacy ceiling, and the ratchet only allows that debt to hold or SHRINK). The
move takes ~480 lines out of conftest instead of raising the ceiling, so the BYOT
O-5 additions below land without growing legacy debt.

The class is re-exported from ``conftest`` (``from ._session_vault_double import
TestSessionVault``), so the 18 test modules that do
``from services.tests.conftest import TestSessionVault`` are unchanged — and
conftest still performs the import-time monkey-patch of
``services.runtime.session_vault.SessionVault``.

WHY a double at all: the STORAGE is in-memory (no Postgres, no Fernet key needed per
test). The POLICY is not duplicated — access control defers to the production
predicates (``services.runtime.session_vault``), so a rule that changes in production
changes here too instead of drifting (that drift is exactly what BYOT O-5 had to fix).
"""
from __future__ import annotations

import base64
import os
import time
from pathlib import Path

from services.runtime.session_vault_bindings import SupersedeCode, SupersedeOutcome

# Optional dependency: with ``cryptography`` present the double encrypts like
# production (same blob shape); without it the blob is stored as-is. Moved here with
# the class — conftest no longer references either name.
try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:
    _HAS_CRYPTO = False

__all__ = ["TestSessionVault"]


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
            is_admin: bool = False, on_behalf_of: str | None = None) -> bytes | None:
        from services.runtime.session_vault import vendor_token_caller
        caller_kind = vendor_token_caller(key, caller_kind, caller_worker_id)  # prod rule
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
            # Policy is PRODUCTION's (one owner of the rule — binding + BYOT O-5
            # runner ownership, incl. the owner-delegated service_eligible carve-out);
            # only the storage below is in-memory. A rule that changes there changes
            # here, instead of this double drifting into passing on a real gap.
            from services.runtime.session_vault import service_read_denied
            denied = service_read_denied(
                key, owner=owner, on_behalf_of=on_behalf_of,
                caller_worker_id=caller_worker_id,
                bound_workers={
                    w: bool((self._binding_meta.get((key, w)) or {}).get("service_eligible"))
                    for w in self._bindings.get(key, set())
                })
            if denied:
                raise PermissionError(denied)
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
