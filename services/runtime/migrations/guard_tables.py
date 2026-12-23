"""Migration: platform guardrail tables (spec ``llm-guardrails`` T-1, R-2/R-10).

Two tables for the content-safety layer, mirroring the KB-policy migration shape
(one ``apply_postgres(conn)``, idempotent DDL + idempotent seed):

  * ``guard_policy`` — policy-as-DATA: per-category action+describe (JSONB), allow
    examples, ``fail_closed``, ``support_contact`` (OQ-2 = ``AIX``), scoped by
    ``surface`` and ``tenant_id`` (``NULL`` = the platform default). One row per
    scope; an admin edit UPDATEs in place and bumps ``version`` (see
    ``services.runtime.ai.guard.policy_store``). Soft-delete via ``status``.
  * ``guard_event`` — one row per guard decision (the REDACTED text, category,
    action, source, model, latency) for the admin audit view (R-10). 90-day
    retention via ``status`` (soft-delete).

RLS: ``guard_event`` carries a non-null ``tenant_id`` → one uniform per-tenant
policy. ``guard_policy`` allows ``tenant_id IS NULL`` (the platform default,
readable by every tenant) — same posture as ``kb_scope``. RLS is ENABLED, not
FORCED (the owner/app connection filters by tenant in SQL), matching the KB tables.

The default policy row (``tenant_id NULL, surface '*'``) is seeded from the tracked
fixture ``services/runtime/ai/guard/default_policy.json`` so a fresh DB enforces the
proven bake-off policy out of the box. Every statement is idempotent
(``IF NOT EXISTS`` / catalog-guarded ``DO`` block / ``WHERE NOT EXISTS`` seed), so
``apply_postgres`` runs on every boot. Wired into ``migrations/__init__.apply`` via
``_apply_guard_tables_postgres``.
"""
from __future__ import annotations

#: ``guard_event.direction`` / ``.action`` / ``.source`` / ``.status`` vocabularies.
#: Shared with the guard runtime (Stage 2) + the admin query (Stage 3) so the
#: enum values cannot drift between the schema and its readers.
GUARD_EVENT_DIRECTIONS = ("input", "output")
GUARD_ACTIONS = ("allow", "block", "escalate")
GUARD_SOURCES = ("fastpath", "cache", "model", "error")
GUARD_STATUSES = ("active", "archived")

#: Tables with a non-null ``tenant_id`` → one uniform per-tenant RLS policy.
#: ``guard_policy`` is handled separately (NULL tenant = platform default).
GUARD_RLS_TABLES = ("guard_event",)


def _in(values: tuple[str, ...]) -> str:
    """SQL ``IN (...)`` literal list — values are fixed vocabulary constants above,
    never user input (no interpolation of untrusted data)."""
    return ", ".join(f"'{v}'" for v in values)


def _tables_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS guard_policy (
            id              BIGSERIAL PRIMARY KEY,
            tenant_id       TEXT,
            surface         TEXT NOT NULL DEFAULT '*',
            version         INTEGER NOT NULL DEFAULT 1,
            categories      JSONB NOT NULL DEFAULT '{{}}',
            allow_examples  JSONB NOT NULL DEFAULT '[]',
            fail_closed     BOOLEAN NOT NULL DEFAULT TRUE,
            support_contact TEXT NOT NULL DEFAULT 'AIX',
            status          TEXT NOT NULL DEFAULT 'active'
                            CHECK (status IN ({_in(GUARD_STATUSES)})),
            updated_by      TEXT NOT NULL DEFAULT 'seed',
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # One policy per (tenant, surface) incl. the NULL "platform default" row.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_guard_policy_scope "
        "ON guard_policy (coalesce(tenant_id, ''), surface)",
        f"""
        CREATE TABLE IF NOT EXISTS guard_event (
            id             BIGSERIAL PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            surface        TEXT NOT NULL,
            direction      TEXT NOT NULL CHECK (direction IN ({_in(GUARD_EVENT_DIRECTIONS)})),
            category       TEXT NOT NULL DEFAULT 'none',
            action         TEXT NOT NULL CHECK (action IN ({_in(GUARD_ACTIONS)})),
            source         TEXT NOT NULL CHECK (source IN ({_in(GUARD_SOURCES)})),
            text_redacted  TEXT NOT NULL DEFAULT '',
            model          TEXT NOT NULL DEFAULT '',
            latency_ms     INTEGER,
            turn_id        TEXT,
            policy_version INTEGER NOT NULL DEFAULT 0,
            status         TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ({_in(GUARD_STATUSES)})),
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # The admin "last 7 days of blocks" list (R-10) + the per-category filter.
        "CREATE INDEX IF NOT EXISTS idx_guard_event_recent "
        "ON guard_event (tenant_id, created_at DESC) WHERE status = 'active'",
        "CREATE INDEX IF NOT EXISTS idx_guard_event_category "
        "ON guard_event (tenant_id, direction, category, created_at DESC) "
        "WHERE status = 'active'",
    ]


def _rls_ddl() -> list[str]:
    ddl: list[str] = []
    for table in GUARD_RLS_TABLES:
        ddl += [f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{table}' AND policyname = '{table}_tenant') THEN
                CREATE POLICY {table}_tenant ON {table}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """]
    # guard_policy: NULL tenant = platform default, readable by every tenant
    # (same posture as kb_scope). Writes still scope to the acting tenant.
    ddl += ["ALTER TABLE guard_policy ENABLE ROW LEVEL SECURITY", """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_policies
                       WHERE tablename = 'guard_policy' AND policyname = 'guard_policy_tenant') THEN
            CREATE POLICY guard_policy_tenant ON guard_policy
                USING (tenant_id IS NULL OR tenant_id = current_setting('app.tenant', true))
                WITH CHECK (tenant_id = current_setting('app.tenant', true));
        END IF;
    END $$
    """]
    return ddl


def _seed_row(cur, surface: str, pol: dict) -> int:
    """Insert the platform row ``(NULL, surface)`` from ``pol`` if absent, and refresh it
    while it is still OWNED BY THE SEED. Returns the refreshed row count."""
    from psycopg.types.json import Json

    values = (Json(pol.get("categories") or {}), Json(pol.get("allow_examples") or []),
              bool(pol.get("fail_closed", True)), str(pol.get("support_contact", "AIX")))
    cur.execute(
        "INSERT INTO guard_policy "
        "(tenant_id, surface, version, categories, allow_examples, fail_closed, "
        " support_contact, updated_by) "
        "SELECT NULL, %s, 1, %s, %s, %s, %s, 'seed' "
        "WHERE NOT EXISTS "
        "  (SELECT 1 FROM guard_policy WHERE tenant_id IS NULL AND surface = %s)",
        (surface, *values, surface),
    )
    # A row still OWNED BY THE SEED follows the tracked fixture: when the fixture changes
    # (a reviewed policy edit in git) the row is refreshed and its version bumped, which
    # also rotates every cached guard verdict. A row an admin has edited
    # (updated_by <> 'seed') is never touched.
    cur.execute(
        "UPDATE guard_policy SET categories = %s, allow_examples = %s, "
        "  fail_closed = %s, support_contact = %s, version = version + 1, "
        "  updated_at = NOW() "
        "WHERE tenant_id IS NULL AND surface = %s AND updated_by = 'seed' "
        "  AND (categories IS DISTINCT FROM %s::jsonb OR allow_examples IS DISTINCT FROM %s::jsonb "
        "       OR fail_closed IS DISTINCT FROM %s OR support_contact IS DISTINCT FROM %s)",
        (*values, surface, *values),
    )
    return cur.rowcount


def _seed(conn) -> None:
    """Seed the platform default policy (``tenant_id NULL, surface '*'``) from the
    tracked fixture, plus one ``(NULL, surface)`` row per layer in
    ``surface_policies.json`` (that surface's stricter policy, e.g. ``external_publish``
    — mcp-external-gateway R-6). ``WHERE NOT EXISTS`` so a re-run (or an admin edit) is
    never clobbered — the fixtures are shared with ``policy_store`` so DB seed and code
    fallback agree.
    """
    from services.runtime.ai.guard.policy_store import (
        layered_policy_fixture,
        load_default_policy_fixture,
        surface_policy_layers,
    )

    with conn.cursor() as cur:
        refreshed = _seed_row(cur, "*", load_default_policy_fixture())
        for surface in sorted(surface_policy_layers()):
            refreshed += _seed_row(cur, surface, layered_policy_fixture(surface))
    conn.commit()
    if refreshed:
        # Effective policy is read through sot_cache — drop it so every replica
        # picks the refreshed default immediately.
        try:
            from services.runtime import sot_cache

            sot_cache.invalidate("guard_policy")
        except Exception:  # noqa: BLE001 - cache outage must not fail boot; TTL heals it
            pass


def apply_postgres(conn) -> None:
    """Apply ``guard_policy`` + ``guard_event`` (DDL + RLS) then seed the default
    policy. Idempotent — safe to run on every boot."""
    with conn.cursor() as cur:
        for ddl in (*_tables_ddl(), *_rls_ddl()):
            cur.execute(ddl)
    conn.commit()
    _seed(conn)


__all__ = [
    "GUARD_ACTIONS", "GUARD_EVENT_DIRECTIONS", "GUARD_RLS_TABLES", "GUARD_SOURCES",
    "GUARD_STATUSES", "apply_postgres",
]
