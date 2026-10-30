# dev-env-eks — stage 4 (data): CI → EKS data mirror + PG 17 on EKS

> Spec: `docs/specs/dev-env-eks.html` (amendment proposed below — the orchestrator merges
> the text; this stage did NOT edit the spec). B decision 2026-10-30: "option 2" = FULL
> clone incl. vault-encrypted credential rows + the CI vault key (moved by the
> orchestrator, never by M). M did not connect to CI, did not touch any secret file.

## Files

| File | Change |
|---|---|
| `infra/postgres/pgvector.Dockerfile` | PG major documented as build arg `BITNAMI_BASE` (default unchanged = 16.4 for kind) |
| `infra/helm/bootstrap/install-all.sh` | new `PG_EKS_BASE` + `PGVECTOR_IMAGE_EKS`; `--target eks` builds/pushes `17.6-pgvector0.8.7` with `--build-arg BITNAMI_BASE=…`. kind path untouched |
| `infra/helm/bootstrap/values/postgres.values.eks.yaml` | `image.tag: 17.6-pgvector0.8.7` (kind values stay 16.4) |
| `services/tests/test_pgvector_version_pin.py` | EKS values joins the pgvector pin set + new test: EKS base/tag/values = PG 17, kind = 16.4 |
| `scripts/data/mirror_config.py` | the ONE env-reading module (DSN/keys by env-var NAME; kubeconfig) |
| `scripts/data/_mirror_catalog.py` | catalog: tables, column intersection, exclusions, sequences, FK-referenced set |
| `scripts/data/_mirror_copy.py` | connections (source read-only asserted, target superuser asserted), per-table copy, retry, sequences, verify, masking |
| `scripts/data/ci_to_eks_mirror.py` | CLI `--plan/--apply/--verify`, `--only`, `--skip-done`, progress file |
| `scripts/data/_objects_keys.py` · `scripts/data/ci_to_eks_objects.py` | object-key discovery from the DB + copy CLI (port-forward to EKS MinIO) |
| `.gitignore` | `!scripts/data/` — the repo-wide `data/` ignore swallowed the new CLI dir |
| `services/tests/test_ci_to_eks_mirror.py` | 11 tests (real throwaway DBs on PG :5434 + fake S3) |

Tests: `pytest services/tests/test_ci_to_eks_mirror.py services/tests/test_pgvector_version_pin.py`
→ **14 passed** (PG :5434, under the mutex). Red-when-reverted checked: dropping
`SET LOCAL session_replication_role = replica` fails 2 tests. `ruff` clean; `secret-scan.sh` CLEAN.
Sizes: largest file 231 LOC.

## Design (harness: Orchestration/infra L1 — dev env parity; fail-loud at every boundary)

- **Path:** Mac only (VPN → CI PG; `kubectl port-forward` → EKS PG). psycopg 3.3.6 (latest,
  `pip index versions`), binary `COPY (SELECT cols FROM t) TO STDOUT` streamed chunk by chunk
  into `COPY t (cols) FROM STDIN` — no dump file on disk.
- **Source:** `default_transaction_read_only=on` (re-checked after connect, refuses otherwise),
  autocommit, `statement_timeout` 45 min, TCP keepalives. Only SELECT/COPY TO.
- **Target:** must be superuser (checked). One transaction per table:
  `SET LOCAL session_replication_role=replica` → `TRUNCATE ONLY` (no inbound FK) or `DELETE`
  (referenced table — a per-table `TRUNCATE … CASCADE` would wipe children already copied in a
  resumed run) → COPY. A dropped link rolls back the whole table; retry = exp backoff + full
  jitter, reconnect, 5 attempts (`QueryCanceled` is not retried).
- **Schema = target's** (EKS migrations of the branch). Column intersection; source-only column
  ⇒ WARN (data not copied); target-only nullable/defaulted ⇒ WARN; target-only NOT NULL **without
  default** ⇒ that table FAILS (exit 1) — a defaulted one is allowed because COPY fills the
  default (not silent-wrong, reported). Type differs / OID-bound type (composite, array of user
  type) ⇒ TEXT COPY. Generated columns skipped. Leaf tables (`relkind='r'`), extension-owned
  tables skipped, all non-system schemas (CI: `public`, `domain`).
- **Sequences:** every target sequence → `setval(next = max(source next value, owner max+1), false)`;
  standalone sequences keep CI's position. `--verify` fails when next ≤ max(id). Then `ANALYZE`.
- **No DSN leak:** DSNs/keys only via env-var NAMES; errors print class + SQLSTATE + primary
  message with the DSN, host, user, password masked (test pins a distinctive password).
- **Objects:** key set from the DB (CI app creds cannot ListObjects): (1) text columns named
  `object_key`/`source_key`/`*_object_key`/`storage_key`/`s3_key`/`file_key`/`blob_key`/
  `artifact_key` + explicit `artifacts.path` (`Store.add_artifact`); (2) every
  `minio://|s3://<bucket>/<key>` inside any text/JSON column (server-side regex per table).
  Each value validated by the canonical `services.runtime.object_refs.parse_ref`; invalid /
  foreign-bucket values counted per column (never printed). Copy via the canonical
  `services.infra.s3_client.get_s3_client_for` (metered); idempotent = same size + remembered
  source ETag (`mirror-source-etag` metadata); every upload read back + SHA-256 compared.
  Port-forward `svc/minio` on 127.0.0.1:19000 with `--context eks-agentos-dev` (refuses 80/443/
  8080/8443/9000), stopped on exit.

### Exclusions (only environment-local by nature)

| Table | Why |
|---|---|
| `public.schema_migrations` | deploy ledger — which image migrated THIS DB (`migrations.record_version`); CI rows would fake EKS's history |
| `_*` (e.g. `_advlock_probe`, `_db_test`) | pytest probe tables, not created by migrations |
| Temporal DBs (`temporal`, `temporal_visibility`) | separate databases — not touched by design |

Considered and **kept** (B wants a full clone): `edge_devices`/`edge_pairings` (devices stay paired
to CI's gateway; EKS has its own signing key ⇒ they show offline until re-paired),
`resolution_dispatch_outbox` (pending rows signal Temporal workflows that do not exist on EKS ⇒
fail + retry harmlessly), `etl_*` (describes the v2→v3 ETL of the same rows), `workflow_schedules`
(DB rows only; Temporal schedules are NOT copied ⇒ no CI schedule fires on EKS).

## Run order (orchestrator) — env var NAMES, set them yourself, never echo

```
export KUBECONFIG=~/.kube/agentos-eks-dev.yaml; C="--context eks-agentos-dev"
# 0. PG 17 on EKS (section below) — before the first mirror.
# 1. Vault key: put CI's AGENTOPS_VAULT_KEY into Secret agentos-infra/agentos-dev-eks-bootstrap key
#    vault_key, then  bash infra/helm/bootstrap/install-all.sh --target eks  (re-reads the Secret,
#    regenerates tmp/dev-eks/secrets/agentos-{api,worker}.secret.yaml) and
#    ./scripts/deploy-fast.sh --target eks --helm api worker.
# 2. Bucket: rows embed CI's bucket name in minio:// refs and read_ref refuses a foreign bucket ⇒
#    EKS AGENTOS_S3_BUCKET (api + worker values-dev-eks) must equal CI's bucket name (OQ-D2).
# 3. Stop writers on EKS (keep infra up):
kubectl $C -n agentos scale deploy/agentos-api deploy/agentos-worker deploy/agentos-worker-browser --replicas=0
# 4. PG tunnel (not 5432-5434: v2 / kind / test PG):
kubectl $C -n agentos-infra port-forward --address 127.0.0.1 svc/postgres-postgresql 15432:5432 &
#    env MIRROR_SOURCE_DSN = CI agentos DB (read role is enough)
#    env MIRROR_TARGET_DSN = EKS postgres superuser @127.0.0.1:15432/agentos (pw = bootstrap pg_postgres)
PY=.venv/bin/python   # main checkout venv
$PY scripts/data/ci_to_eks_mirror.py --plan  --source-dsn-env MIRROR_SOURCE_DSN --target-dsn-env MIRROR_TARGET_DSN
$PY scripts/data/ci_to_eks_mirror.py --apply --source-dsn-env MIRROR_SOURCE_DSN --target-dsn-env MIRROR_TARGET_DSN
#    interrupted? add --skip-done (progress: tmp/dev-eks/mirror/progress.json); one table: --only schema.table
# 5. Scale back to 1, migrate TWICE, restart (the script prints these lines):
kubectl $C -n agentos exec deploy/agentos-api -- python -m services.runtime.migrate   # ×2
kubectl $C -n agentos rollout restart deployment/agentos-api deployment/agentos-worker deployment/agentos-worker-browser
# 6. Objects (keys from the EKS DB just mirrored):
#    env MIRROR_SRC_S3_ENDPOINT / _BUCKET / _ACCESS_KEY / _SECRET_KEY (CI store),
#    env MIRROR_DST_S3_ACCESS_KEY (=minioadmin) / MIRROR_DST_S3_SECRET_KEY (bootstrap minio_root)
$PY scripts/data/ci_to_eks_objects.py --plan --keys-dsn-env MIRROR_TARGET_DSN \
  --source-endpoint-env MIRROR_SRC_S3_ENDPOINT --source-bucket-env MIRROR_SRC_S3_BUCKET \
  --source-access-key-env MIRROR_SRC_S3_ACCESS_KEY --source-secret-key-env MIRROR_SRC_S3_SECRET_KEY \
  --target-access-key-env MIRROR_DST_S3_ACCESS_KEY --target-secret-key-env MIRROR_DST_S3_SECRET_KEY
#    then the same with --apply, then --verify
# 7. $PY scripts/data/ci_to_eks_mirror.py --verify …  (CI is live: re-run --apply --only <drifted>)
# 8. e2e-local.sh --target eks quick lanes.
```

**Estimate (not measured):** ~560 MB on disk, ~300–400 MB COPY stream. VPN at 5–20 MB/s ⇒ 1–2 min
transfer; the target side dominates — HNSW/GIN index maintenance on `kb_intent_example`,
`kb_faq_variant`, `kb_chunk`, `intent_example` ⇒ **expect 10–30 min** for `--apply`, a few minutes
for `--plan`/`--verify` (exact `count(*)` both sides) and the ref scan. EKS PG: 8 Gi gp2, limit 2 Gi RAM — enough.

**Snapshot caveat:** source is autocommit ⇒ each table is consistent, the set is not (CI keeps
writing). Replica mode tolerates the resulting few orphans; `--verify` shows the drift.

## PG 17 re-create procedure (EKS data is disposable; NOT run by M)

Base verified (Docker Hub API, 2026-10-30): `bitnamilegacy/postgresql:17.6.0-debian-12-r4`
(amd64+arm64, digest `sha256:926356130b77…`) = newest 17.x in the **frozen** bitnamilegacy catalogue
(no 17.7+ will appear — same freshness debt as TD-0232 for kind 16.4). CI runs 17.5; a 17.5→17.6
minor difference is fine for COPY. pgvector stays v0.8.7 (≥ CI's 0.8.5; compiles against PG 13+).
`install-all.sh` path supports the image: `ecr_tag_exists` misses the new tag ⇒ it buildx-builds
and pushes it itself. A major change cannot reuse the 16 data dir ⇒ drop the PVC:

```
export KUBECONFIG=~/.kube/agentos-eks-dev.yaml; C="--context eks-agentos-dev"
kubectl $C -n agentos scale deploy --all --replicas=0
kubectl $C -n agentos-infra scale deploy -l app.kubernetes.io/instance=temporal --replicas=0
helm   --kube-context eks-agentos-dev -n agentos-infra uninstall postgres
kubectl $C -n agentos-infra delete pvc -l app.kubernetes.io/instance=postgres
bash infra/helm/bootstrap/install-all.sh --target eks     # push 17.6 image, fresh initdb with the SAME
                                                          # passwords (bootstrap Secret), vector ext,
                                                          # CREATEROLE, temporal role, Temporal (schema jobs)
kubectl $C -n agentos-infra exec postgres-postgresql-0 -- sh -c 'postgres --version'   # expect 17.6
# check: Temporal schema jobs Completed; api/worker Running; /api/healthz 200; then the mirror.
```
Standalone build if wanted: `docker buildx build --platform linux/amd64 --push -t <ecr>/frt/agentos/postgresql-pgvector:17.6-pgvector0.8.7 --build-arg BITNAMI_BASE=bitnamilegacy/postgresql:17.6.0-debian-12-r4 --build-arg PGVECTOR_VERSION=v0.8.7 -f infra/postgres/pgvector.Dockerfile infra/postgres`.

**Rollback:** same procedure (uninstall PG + delete PVC + `install-all.sh --target eks`) ⇒ empty,
seed-only DB; objects: delete the EKS bucket contents (`mc rm --recursive`) or keep (unreferenced
objects are harmless). Back to 16: revert the 3 infra lines + same procedure.

## Open questions for B / orchestrator

- **OQ-D1** CI source role: a read-only DB role is enough (no superuser on CI needed).
- **OQ-D2** EKS `AGENTOS_S3_BUCKET` must equal CI's bucket (refs carry it) — set it in
  `values-dev-eks.yaml` (api, worker); `ci_to_eks_objects.py` defaults the target bucket to the
  source name. Not done here (files outside this slice).
- **OQ-D3** Real external side effects: EKS now has real workflows + vault credentials. Bot token
  on EKS is its own (random) ⇒ no FPT Chat sends; MCP endpoints are cross-env ⇒ a manual run on
  EKS hits the same real systems as CI. Decide if EKS should run "write" MCP tools at all.
- **OQ-D4** Not covered: objects only reachable by naming convention with no row naming them
  (e.g. `runs/<id>/sources/*` written before the row) — plan reports the referenced set only.

## Proposed spec text (merge into dev-env-eks.html)

**Changelog 2026-10-30** — B (chat) "option 2": EKS dev holds a full mirror of the CI application
DB (incl. vault-encrypted credentials + CI vault key) and the objects it references; feature
branches are built and tested on EKS with real data, then promoted to `ci`. R-6 (synthetic only)
is superseded by R-10/R-12. EKS PG moves to 17.6 (CI 17.5); kind stays 16.4.

| ID | Requirement | Acceptance | Priority |
|---|---|---|---|
| R-10 | **Data mirror CI → EKS.** `scripts/data/ci_to_eks_mirror.py` (`--plan/--apply/--verify`) copies every application table of the CI DB into the EKS DB (column intersection on the branch schema, replica-mode FK, sequences ≥ max, ANALYZE), resumable; excludes only `schema_migrations` + `_*` probes; Temporal DBs not copied. `ci_to_eks_objects.py` copies every object a row references (DB-driven, idempotent, SHA-256 verified). Source read-only; DSNs/keys only by env-var name. EKS PG major = CI major. | `--verify` exit 0 after apply (or only live-drift tables listed); objects `--verify` 0; migrate ×2 green; E2E quick on `--target eks` same list as kind. | Must |
| R-11 | **Branch → EKS → ci promotion.** A feature branch is deployed to EKS (`deploy-fast.sh --target eks`), migrated on top of the mirrored data (migrations must be idempotent over real data), E2E-tested there, then MR into `ci`. Re-mirror before a branch whose migration rewrites data; EKS is single-tenant per branch (one branch at a time, announced). | MR description cites the EKS E2E run on mirrored data; migrate twice on EKS green. | Must |
| R-12 | **Data classification.** EKS dev now holds real company data (HR/finance, credentials) ⇒ same class as CI: no public exposure except Cloudflare with access restriction (Access policy, company SSO); no NLB `internet-facing` with this data; mirror tooling runs only from an authorised Mac; no dump file written to disk; DSN/keys never in argv/logs. | Ingress reachable only via Cloudflare Access / internal LB; secret-scan clean; no `*.dump` in tmp/. | Must |

**Future direction (B):** the CI cluster may be retired and UAT/PROD move to EKS — the mirror is
then the migration path (same tool, PROD→UAT masked copy would need a redaction step first).
