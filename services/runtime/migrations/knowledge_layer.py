"""Knowledge layer schema: kb_collection, kb_document, kb_chunk, kb_citation.

WS 2.4 — per-tenant knowledge base with vector embeddings (pgvector).

Wave B1 changes:
* Embedding column dim is **config-driven** (``Settings.embedding_dim``, default
  768 for ``multilingual-e5-base``) instead of a hard-coded ``vector(1536)``
  (which only matched OpenAI). An existing column of a different dim is migrated
  in place — its stale vectors are cleared (``USING NULL``) and must be rebuilt
  via :func:`reembed_all`.
* The vector index is **HNSW** (``vector_cosine_ops``) instead of IVFFlat —
  Context7-verified superior query performance + no training step (so it builds
  on empty/new-tenant tables). An existing IVFFlat index is dropped and rebuilt.
* **RLS policies** are provisioned on the three tenant-scoped tables as
  defense-in-depth (keyed on the ``app.tenant`` GUC; see ``knowledge/rls.py``).
  RLS is ENABLED but not FORCEd, so the current owner connection is unaffected;
  the active guarantee remains the repository-layer ``WHERE tenant_id`` filter +
  fail-closed ingestor/retriever. Flipping to a least-privilege role + FORCE is
  a follow-up.
"""
from __future__ import annotations

import logging

from psycopg.errors import LockNotAvailable

logger = logging.getLogger(__name__)

# HNSW build params (Context7 pgvector docs): m=16 / ef_construction=64 are the
# documented defaults — good speed/recall tradeoff at MVP scale.
_HNSW_M = 16
_HNSW_EF_CONSTRUCTION = 64


def _embedding_dim() -> int:
    """Configured embedding dim (falls back to 768 if config import fails)."""
    try:
        from services.api.config import get_embedding_dim

        return get_embedding_dim()
    except Exception:  # noqa: BLE001 - migration must not hard-depend on app config
        return 768


def _build_ddl(dim: int) -> list[str]:
    return [
        "CREATE EXTENSION IF NOT EXISTS vector",
        """
        CREATE TABLE IF NOT EXISTS kb_collection (
            id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            name TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'manual',
            freshness_ttl INTEGER NOT NULL DEFAULT 86400,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE(tenant_id, name)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_collection_tenant ON kb_collection(tenant_id)",
        """
        CREATE TABLE IF NOT EXISTS kb_document (
            id BIGSERIAL PRIMARY KEY,
            collection_id BIGINT NOT NULL REFERENCES kb_collection(id),
            source_uri TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL DEFAULT '',
            hash TEXT NOT NULL DEFAULT '',
            version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_document_collection ON kb_document(collection_id)",
        "CREATE INDEX IF NOT EXISTS idx_kb_document_hash ON kb_document(hash)",
        f"""
        CREATE TABLE IF NOT EXISTS kb_chunk (
            id BIGSERIAL PRIMARY KEY,
            document_id BIGINT NOT NULL REFERENCES kb_document(id),
            ord INTEGER NOT NULL DEFAULT 0,
            text TEXT NOT NULL,
            embedding vector({dim}),
            metadata JSONB NOT NULL DEFAULT '{{}}'
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_chunk_document ON kb_chunk(document_id)",
        # Migrate an existing embedding column of a *different* dim: clear stale
        # vectors (they were produced by a different model and cannot be compared)
        # and resize. reembed_all() then rebuilds them.
        f"""
        DO $$
        DECLARE cur_dim integer;
        BEGIN
            SELECT atttypmod INTO cur_dim
            FROM pg_attribute
            WHERE attrelid = 'kb_chunk'::regclass AND attname = 'embedding';
            IF cur_dim IS NOT NULL AND cur_dim <> {dim} THEN
                EXECUTE 'DROP INDEX IF EXISTS idx_kb_chunk_embedding';
                EXECUTE 'ALTER TABLE kb_chunk ALTER COLUMN embedding TYPE vector({dim}) USING NULL';
                RAISE NOTICE 'kb_chunk.embedding resized to {dim}; run reembed_all() to rebuild vectors';
            END IF;
        END $$
        """,
        # Swap any legacy IVFFlat index for HNSW (idempotent — only drops when the
        # existing index is IVFFlat; HNSW survives re-runs via IF NOT EXISTS).
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_indexes
                WHERE indexname = 'idx_kb_chunk_embedding'
                  AND indexdef ILIKE '%ivfflat%'
            ) THEN
                EXECUTE 'DROP INDEX idx_kb_chunk_embedding';
            END IF;
        END $$
        """,
        f"""
        CREATE INDEX IF NOT EXISTS idx_kb_chunk_embedding
        ON kb_chunk USING hnsw (embedding vector_cosine_ops)
        WITH (m = {_HNSW_M}, ef_construction = {_HNSW_EF_CONSTRUCTION})
        """,
        """
        CREATE TABLE IF NOT EXISTS kb_citation (
            id BIGSERIAL PRIMARY KEY,
            run_id TEXT NOT NULL,
            chunk_id BIGINT NOT NULL REFERENCES kb_chunk(id),
            score REAL NOT NULL DEFAULT 0.0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_citation_run ON kb_citation(run_id)",
    ]


# RLS provisioning (R-03 defense-in-depth). Keyed on the app.tenant GUC; the
# collection owns tenant_id, documents/chunks inherit via subquery. ENABLE (not
# FORCE) keeps the owner connection unaffected today while the policies stand
# ready for a least-privilege role.
_RLS_DDL = [
    "ALTER TABLE kb_collection ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE kb_document ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE kb_chunk ENABLE ROW LEVEL SECURITY",
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_policies
                       WHERE tablename='kb_collection' AND policyname='kb_collection_tenant') THEN
            CREATE POLICY kb_collection_tenant ON kb_collection
                USING (tenant_id = current_setting('app.tenant', true))
                WITH CHECK (tenant_id = current_setting('app.tenant', true));
        END IF;
    END $$
    """,
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_policies
                       WHERE tablename='kb_document' AND policyname='kb_document_tenant') THEN
            CREATE POLICY kb_document_tenant ON kb_document
                USING (EXISTS (SELECT 1 FROM kb_collection c
                               WHERE c.id = kb_document.collection_id
                                 AND c.tenant_id = current_setting('app.tenant', true)))
                WITH CHECK (EXISTS (SELECT 1 FROM kb_collection c
                                    WHERE c.id = kb_document.collection_id
                                      AND c.tenant_id = current_setting('app.tenant', true)));
        END IF;
    END $$
    """,
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_policies
                       WHERE tablename='kb_chunk' AND policyname='kb_chunk_tenant') THEN
            CREATE POLICY kb_chunk_tenant ON kb_chunk
                USING (EXISTS (SELECT 1 FROM kb_document d
                               JOIN kb_collection c ON c.id = d.collection_id
                               WHERE d.id = kb_chunk.document_id
                                 AND c.tenant_id = current_setting('app.tenant', true)))
                WITH CHECK (EXISTS (SELECT 1 FROM kb_document d
                                    JOIN kb_collection c ON c.id = d.collection_id
                                    WHERE d.id = kb_chunk.document_id
                                      AND c.tenant_id = current_setting('app.tenant', true)));
        END IF;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    """Apply knowledge layer tables to PostgreSQL. Idempotent.

    pgvector is an optional *system* extension. When it is not installed on the
    Postgres server (e.g. a vanilla image without pgvector), the entire knowledge
    layer — which is built on the ``vector`` column type and an HNSW index —
    cannot be provisioned. Rather than hard-crashing application boot, we degrade
    gracefully: log a clear warning and skip the KB migration. KB vector search
    is then unavailable until pgvector is installed, but the rest of the platform
    runs normally. (Install pgvector and restart to provision the KB layer.)
    """
    dim = _embedding_dim()
    # Provision the extension in its own transaction so a failure can be rolled
    # back cleanly without poisoning the subsequent DDL.
    with conn.cursor() as cur:
        try:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.commit()
        except LockNotAvailable:
            # A lock timeout is NOT "pgvector unavailable": swallowing it would skip the whole
            # KB layer silently. Let the sweep's retry (``_lock_retry``) see it (#2666).
            conn.rollback()
            raise
        except Exception as exc:  # noqa: BLE001 - optional extension; boot must survive
            conn.rollback()
            logger.warning(
                "pgvector extension unavailable or not creatable — skipping "
                "knowledge-layer migration (KB vector search disabled). On managed "
                "Postgres (RDS/CloudSQL) the app user may lack privilege to "
                "CREATE EXTENSION; run infra/helm/postgres/enable-pgvector.sql once "
                "as a privileged role, then restart: %s", exc,
            )
            return
    with conn.cursor() as cur:
        for ddl in _build_ddl(dim):
            # The extension is already handled above; don't re-issue it here.
            if ddl.strip().upper().startswith("CREATE EXTENSION"):
                continue
            cur.execute(ddl)
        for ddl in _RLS_DDL:
            cur.execute(ddl)
    conn.commit()


def reembed_all(conn, batch_size: int = 128) -> int:
    """Rebuild every kb_chunk embedding with the currently-configured provider.

    Thin wrapper kept for callers of the migration module; the implementation (and
    the faq / intent tables) lives in :mod:`services.runtime.knowledge.reembed`.
    """
    from services.runtime.knowledge.reembed import TABLES, reembed_table

    return reembed_table(conn, TABLES[0], batch_size)
