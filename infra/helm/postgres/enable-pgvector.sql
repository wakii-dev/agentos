-- Track B (managed Postgres: AWS RDS / GCP CloudSQL) — one-time pgvector enable.
--
-- pgvector is NOT a trusted extension, so CREATE EXTENSION requires a privileged
-- role. On managed Postgres the app user (agentops) is usually NOT a superuser,
-- so the knowledge-layer migration's `CREATE EXTENSION IF NOT EXISTS vector`
-- will skip gracefully (logged) until this runs. Run ONCE per managed instance
-- as a privileged role, then restart the app so the migration provisions the KB
-- tables (kb_collection/document/chunk/citation + HNSW index).
--
-- AWS RDS (PostgreSQL >= 15.2): pgvector is in the supported-extensions list; no
--   parameter-group change and no shared_preload_libraries entry needed. Connect
--   as the master user (has rds_superuser):
--     psql "$RDS_ADMIN_URL" -f enable-pgvector.sql
--   Optionally grant the app role so future CREATE/upgrades work without admin:
--     GRANT rds_superuser TO agentops;   -- run as master user, optional
--
-- GCP CloudSQL (PostgreSQL >= 14): pgvector is supported; connect as a user with
--   the cloudsqlsuperuser role:
--     psql "$CLOUDSQL_ADMIN_URL" -f enable-pgvector.sql
--
-- Idempotent: safe to re-run.

CREATE EXTENSION IF NOT EXISTS vector;

-- Verify:
--   SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
--   The knowledge-layer migration needs HNSW (pgvector >= 0.5.0). Managed
--   providers ship varying versions (RDS/CloudSQL commonly 0.5.x–0.8.x); any
--   0.5.0+ works. To move to a newer version where the provider offers it, run
--   (after CREATE, as the privileged role):  ALTER EXTENSION vector UPDATE;
