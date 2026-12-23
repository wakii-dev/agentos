"""Migration: Intent Gateway tables (SDD ch.3.3) — ``intent_example`` + ``intent_event``.

The DDL TEXT is **not** here. It lives in
:mod:`services.runtime.intent.schema_ddl`, which the gateway's own tests and the
eval runner already execute, so the migration and the tests apply the SAME
statements — one schema path, no second copy to drift (handoff intent IR-1).

Two things this module adds on top of that text:

* **the embedding dimension** — ``intent_example.embedding`` is ``vector(dim)``
  with ``dim`` from ``config.get_embedding_dim()``, resolved the same fail-safe
  way :mod:`services.runtime.migrations.knowledge_layer` does it (a config import
  failure must not stop the boot migration, so it falls back to the documented
  768 of ``multilingual-e5-base``);
* **RLS** on both tables, the same uniform ``app.tenant`` GUC policy the KB layer
  provisions (``knowledge_policy_kb_tables._rls_ddl``). As there, RLS is ENABLED
  but not FORCEd: the active guarantee stays the repository-layer
  ``WHERE tenant_id`` filter (``intent/router.py`` filters RBAC + tenant INSIDE
  the SQL, before the kNN), and this is defence in depth.

Idempotent: every statement is ``IF NOT EXISTS`` / catalog-guarded, so two passes
are a no-op (asserted by the migrate-twice gate).

Ordering: runs AFTER the knowledge layer, because both create the ``vector``
extension and the KB step is the one that owns the pgvector baseline.

``intent_event`` is also read by the product-funnel exporter (P-2 time-to-first-
workflow, P-5 clarify ratio — ``runtime/metrics/product_funnel_queries``). Those
two probes switch from a proxy to the real definition the moment this table
exists, so the columns they name — ``tenant_id``, ``principal_sub``, ``decision``,
``created_at`` — must keep their names (handoff metrics IR #2).
"""
from __future__ import annotations

import logging

from ..intent.schema_ddl import TABLE_EVENT, TABLE_EXAMPLE, statements

logger = logging.getLogger(__name__)

#: Tables carrying a direct ``tenant_id`` column → one uniform RLS policy each.
RLS_TABLES = (TABLE_EXAMPLE, TABLE_EVENT)


def _embedding_dim() -> int:
    """Configured embedding dim (falls back to 768 if the config import fails)."""
    try:
        from services.api.config import get_embedding_dim

        return get_embedding_dim()
    except Exception:  # noqa: BLE001 — a migration must not hard-depend on app config
        return 768


def _rls_ddl() -> list[str]:
    # TD-0437 — DECLARATIVE ONLY. ``ENABLE`` without ``FORCE`` means the policy
    # below is NOT enforced for the table owner, and the app connects AS the owner
    # (no separate non-owner runtime role yet). So these policies document intent
    # and protect only a non-owner session; tenant isolation for intent rows rests
    # on the repository ``WHERE tenant_id`` filter in ``intent/router.py``. Making
    # it real (non-owner role + ``FORCE ROW LEVEL SECURITY``) is DevOps/infra work,
    # and it is one of the preconditions ``workers/ho_access.CROSS_TENANT_READ_ENABLED``
    # waits on — do not count this as "RLS enforced".
    ddl: list[str] = []
    for table in RLS_TABLES:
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
    return ddl


def apply_postgres(conn) -> None:
    """Apply the intent-gateway tables + RLS to PostgreSQL. Idempotent."""
    dim = _embedding_dim()
    with conn.cursor() as cur:
        for sql in statements(dim):
            cur.execute(sql)
        for sql in _rls_ddl():
            cur.execute(sql)
    conn.commit()
    logger.info("intent gateway schema applied (embedding dim=%d)", dim)


__all__ = ["RLS_TABLES", "apply_postgres"]
