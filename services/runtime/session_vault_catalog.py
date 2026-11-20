"""Portal catalog for :class:`~services.runtime.session_vault.SessionVault` (R-04).

``portal_catalog`` is NON-SECRET configuration (display name, login URL, success
pattern, entity list) — nothing here is encrypted and nothing here touches a session
blob. Owns list/get/upsert/delete plus the ``entities`` JSONB normalisation.

Split out of ``session_vault.py`` (file-size guardrail); the code is unchanged and
still reached only through ``SessionVault``. Uses ``self._conn()`` from the owner.
"""
from __future__ import annotations

from urllib.parse import urlparse


def canonical_portal_host(login_url: str) -> str:
    """Canonical host used for BOTH dedup and slug derivation. Lowercased, leading
    dots stripped, and the ``www.`` prefix ONLY removed (every other subdomain is a
    distinct portal — ``hcm.x.vn`` ≠ ``x.vn``). Empty when the URL has no host.

    The ONE rule for "which portal is this URL": ``POST /portal-catalog`` (spec
    portal-catalog-self-service R-4/R-8) and the pack installer (hr-07b R-21) share it."""
    try:
        host = (urlparse(login_url.strip()).hostname or "").lower().strip(".")
    except (ValueError, AttributeError):
        host = ""
    if host.startswith("www."):
        host = host[4:]
    return host


def normalize_source_system(value: object) -> str:
    """Canonical catalog key for a portal ``source_system``: strip + lowercase (TD-0078).

    ``POST /portal-catalog`` stores the slug lowercased, so EVERY catalog write/lookup AND
    every session lane that resolves a portal MUST apply the SAME normalization — otherwise
    a mixed-case slug (``"CQT_Portal"``) silently misses the case-sensitive
    ``WHERE source_system=%s`` lookup, the session resolves NO portal, and it degrades to
    the ``unknown``/``UNPROBEABLE`` outcome. Applied at the vault boundary (below) so no
    caller can forget it; also applied at ``/sessions/start`` + the identity resolver so the
    session's OWN stored ``source_system`` is canonical too. Non-str / ``None`` → ``""`` (the
    caller then rejects an empty ``source_system`` with its own fail-loud validation)."""
    if not isinstance(value, str):
        return ""
    return value.strip().lower()


class PortalConflict(Exception):
    """Raised by :meth:`insert_portal` when the ``source_system`` PK already exists.

    Insert-only guarantee (spec portal-catalog-self-service R-4/R-10): add-new must
    NEVER overwrite an existing portal. The DB PK is the authoritative fail-loud guard
    (closes the check-then-insert race); the route translates this into a canonical
    ``409 PORTAL_HOST_CONFLICT``. ``source_system`` carries the colliding slug.
    """

    def __init__(self, source_system: str) -> None:
        self.source_system = source_system
        super().__init__(source_system)


class SessionVaultCatalogMixin:
    """Portal-catalog half of :class:`SessionVault` (mixin — never instantiated)."""

    # ── portal catalog (R-04) — non-secret config, no encryption ─────────
    #
    # TENANT SCOPE (TD-0140): the catalog is per-tenant — one copy of every portal per
    # tenant, so a portal's ``login_url`` (the probe target) and ``success_pattern`` (the
    # ALIVE oracle) can never be set by one tenant for another's sessions. ``tenant_id``
    # is therefore REQUIRED on every read; there is deliberately no "all tenants" default,
    # because a forgotten argument must fail at the call site rather than silently widen
    # the scope back to what this migration removed.
    def list_portals(self, *, tenant_id: str) -> list[dict]:
        con = self._conn()
        try:
            rows = con.execute(
                "SELECT source_system, display_name, login_url, success_pattern, "
                "created_by, entities FROM portal_catalog WHERE tenant_id=%s "
                "ORDER BY display_name",
                (tenant_id,),
            ).fetchall()
        finally:
            con.close()
        return [self._portal_row(dict(r)) for r in rows]

    def get_portal(self, source_system: str, *, tenant_id: str) -> dict | None:
        source_system = normalize_source_system(source_system)  # TD-0078: case-fold the lookup key
        con = self._conn()
        try:
            row = con.execute(
                "SELECT source_system, display_name, login_url, success_pattern, "
                "created_by, entities FROM portal_catalog "
                "WHERE source_system=%s AND tenant_id=%s",
                (source_system, tenant_id),
            ).fetchone()
        finally:
            con.close()
        return self._portal_row(dict(row)) if row else None

    @staticmethod
    def _portal_row(row: dict) -> dict:
        """Normalize a portal_catalog row: ``entities`` is a JSONB array. psycopg3
        normally decodes JSONB to a native Python list, but — mirroring the defensive
        dual-handling in ``store._row`` — a connection without the default jsonb
        loader can hand it back as a JSON *string*; parse that too so the entity set
        is never silently wiped. Defaults to ``[]`` for legacy rows that predate the
        column. Coerces every element to ``str``."""
        ents = row.get("entities")
        if isinstance(ents, str):
            import json
            try:
                ents = json.loads(ents)
            except (json.JSONDecodeError, TypeError):
                ents = None
        row["entities"] = [str(e) for e in ents] if isinstance(ents, list) else []
        return row

    def upsert_portal(self, source_system: str, *, tenant_id: str, display_name: str,
                      login_url: str, success_pattern: str | None = None,
                      created_by: str | None = None,
                      entities: list[str] | None = None) -> None:
        import json
        source_system = normalize_source_system(source_system)  # TD-0078: canonical PK
        # entities is OPTIONAL: None means "do not change" — on INSERT it defaults to
        # '[]', on conflict the existing entity set is preserved (so a plain portal
        # upsert never clobbers a curated entity list). Bound as a ::jsonb-cast text.
        ents_json = json.dumps(entities) if entities is not None else None
        con = self._conn()
        try:
            # ON CONFLICT names the FULL primary key (tenant_id, source_system): after
            # TD-0140 there is no unique constraint on source_system alone, and naming
            # only it would fail with "no unique or exclusion constraint matching the ON
            # CONFLICT specification". Scoping the conflict this way is also what keeps
            # the upsert from reaching across tenants.
            con.execute(
                "INSERT INTO portal_catalog (source_system, tenant_id, display_name, "
                "login_url, success_pattern, created_by, entities, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s::jsonb, '[]'::jsonb), NOW()) "
                "ON CONFLICT (tenant_id, source_system) DO UPDATE SET "
                "display_name=EXCLUDED.display_name, login_url=EXCLUDED.login_url, "
                "success_pattern=EXCLUDED.success_pattern, "
                "entities=COALESCE(%s::jsonb, portal_catalog.entities), updated_at=NOW()",
                (source_system, tenant_id, display_name, login_url, success_pattern,
                 created_by, ents_json, ents_json),
            )
            con.commit()
        finally:
            con.close()

    def insert_portal(self, source_system: str, *, tenant_id: str, display_name: str,
                      login_url: str, success_pattern: str | None = None,
                      created_by: str | None = None,
                      entities: list[str] | None = None) -> None:
        """INSERT a NEW portal — plain INSERT (no ON CONFLICT), so a duplicate PK
        (``source_system``) fails LOUD as :class:`PortalConflict` instead of silently
        overwriting an existing row. This is the insert-only add-new path (R-4/R-10);
        the upsert path (:meth:`upsert_portal`) stays for seed/idempotent bootstrap.
        The PK also closes the check-then-insert race the route pre-check cannot."""
        import json
        import psycopg
        source_system = normalize_source_system(source_system)  # TD-0078: canonical PK
        ents_json = json.dumps(entities if entities is not None else [])
        con = self._conn()
        try:
            con.execute(
                "INSERT INTO portal_catalog (source_system, tenant_id, display_name, "
                "login_url, success_pattern, created_by, entities, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, NOW())",
                (source_system, tenant_id, display_name, login_url, success_pattern,
                 created_by, ents_json),
            )
            con.commit()
        except psycopg.errors.UniqueViolation as exc:
            con.rollback()
            raise PortalConflict(source_system) from exc
        finally:
            con.close()

    def delete_portal(self, source_system: str, *, tenant_id: str) -> None:
        source_system = normalize_source_system(source_system)  # TD-0078: canonical PK
        con = self._conn()
        try:
            con.execute(
                "DELETE FROM portal_catalog WHERE source_system=%s AND tenant_id=%s",
                (source_system, tenant_id),
            )
            con.commit()
        finally:
            con.close()
