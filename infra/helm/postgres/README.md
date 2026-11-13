# Postgres + pgvector — per-environment wiring

Enables the `vector` extension so the knowledge-layer (KB / semantic memory)
migration provisions its tables on every deployment target. Spec + design:
[`docs/specs/pgvector-image-enablement.html`](../../../docs/specs/pgvector-image-enablement.html).

Two tracks, by how each environment runs Postgres:

| Environment | Postgres | Track | Wiring |
|---|---|---|---|
| local (kind) | Bitnami chart | A | `infra/helm/bootstrap/values/postgres.values.yaml` (already applied + live) |
| on-prem | Bitnami chart (`postgres.agentos`) | A | `values-on-prem.yaml` |
| fpt-cloud | Bitnami chart (`postgres.agentos`) | A | `values-fpt-cloud.yaml` |
| fpt-ai-factory | Bitnami chart (`postgres-ha.agentos-infra`, standalone†) | A | `values-fpt-ai-factory.yaml` |
| region eu | Bitnami chart (`postgres-eu.agentos`) | A | `values-eu.yaml` |
| region us | Bitnami chart (`postgres-us.agentos`) | A | `values-us.yaml` |
| region vn | Bitnami chart (`postgres-vn.agentos`) | A | `values-vn.yaml` |
| region jp | Bitnami chart (`postgres-jp.agentos`) | A | `values-jp.yaml` |
| hyperscaler-aws | **managed RDS** | B | `enable-pgvector.sql` (run once) |
| hyperscaler-gcp | **managed CloudSQL** | B | `enable-pgvector.sql` (run once) |

† The `postgres-ha` name is a convention; the overlay deploys standalone. Enabling
Bitnami `architecture: replication` would rename the R/W service to
`postgres-ha-primary` and break the env's `AGENTOS_DB_URL` — see the overlay note.

## Track A — self-hosted (Bitnami chart)

1. Build + push the image to the env's registry (one-time; the overlay's
   `image.registry`/`repository` point at it; pin by `@sha256` digest in prod):
   ```sh
   docker build -f infra/postgres/pgvector.Dockerfile \
     -t <env-registry>/agentos/postgresql-pgvector:16.4-pgvector0.8.7 infra/postgres
   docker push <env-registry>/agentos/postgresql-pgvector:16.4-pgvector0.8.7
   ```
2. Create the auth secret the base values expects (`agentos-postgres-secret`
   with keys `postgres-password` + `password`).
3. Apply the chart with the base + the env overlay (note each env's namespace):
   ```sh
   helm upgrade --install postgres bitnami/postgresql -n agentos \
     -f infra/helm/postgres/pgvector.base.values.yaml \
     -f infra/helm/postgres/values-on-prem.yaml
   ```
   The overlay's `fullnameOverride` makes the service DNS match that env's
   `AGENTOS_DB_URL` host. `initdb.scripts` creates the extension as the
   superuser on fresh init; the app migration's `CREATE EXTENSION IF NOT EXISTS`
   then no-ops.
4. Restart api/worker → the KB migration runs. Verify:
   ```sh
   psql -c "ALTER EXTENSION vector UPDATE"   # existing DB after an image bump; no-op on fresh init
   psql -c "SELECT extversion FROM pg_extension WHERE extname='vector'"  # Track-A image ships 0.8.7 (HNSW needs >= 0.5.0)
   psql -c "\d kb_chunk"   # embedding vector(768) + HNSW idx_kb_chunk_embedding
   ```

## Track B — managed (RDS / CloudSQL)

No Helm Postgres. Run `enable-pgvector.sql` once as a privileged role
(rds_superuser / cloudsqlsuperuser), then restart api/worker. The app migration
is fail-safe: until the extension exists it logs a warning and skips the KB
layer — the rest of the platform runs normally.

## Notes
- The migration (`services/runtime/migrations/knowledge_layer.py`) is already
  pgvector-ready (HNSW `vector_cosine_ops`, config-driven dim 768) and degrades
  gracefully when the extension is absent **or** the app user lacks privilege.
- Embedding dim is `Settings.embedding_dim` (default 768, `multilingual-e5-base`);
  changing it triggers the migration's resize-and-rebuild path.
