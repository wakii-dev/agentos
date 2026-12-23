"""The tenant row-level-security pair for one table — ONE spelling, shared.

Same policy shape as ``guard_tables`` / ``intent_gateway`` / ``kb_entity_layer``
(``<table>_tenant`` over ``current_setting('app.tenant', true)``), extracted here so
the teach-recorded-workflow tables (spec teach-recorded-workflow-e2e D-14) do not
add a fourth copy.

TD-0437 applies unchanged: ``ENABLE`` without ``FORCE`` is DECLARATIVE — the app
connects as the table owner, so isolation for these rows rests on each store's
``WHERE tenant_id = %s`` filter. The policy protects a non-owner session and is
ready for the day a non-owner runtime role lands.

Idempotent: ``ENABLE`` is a no-op when already on; the policy is created only when
``pg_policies`` does not list it.
"""
from __future__ import annotations

import re

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,55}$")


def tenant_rls_statements(table: str) -> tuple[str, str]:
    """``ENABLE ROW LEVEL SECURITY`` + the guarded ``CREATE POLICY`` for ``table``.

    ``table`` is a code-owned identifier (DDL cannot be parameterised); anything
    else fails loud instead of being interpolated."""
    if not _IDENT.match(table):
        raise ValueError(f"not a table identifier: {table!r}")
    return (
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{table}' AND policyname = '{table}_tenant') THEN
                CREATE POLICY {table}_tenant ON {table}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """,
    )


__all__ = ["tenant_rls_statements"]
