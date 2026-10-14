# Verification Blockers (sandbox environment)

This file records the original sandbox blockers plus the latest 15/05/2026 verification status.

The original implementation subagent ran in a sandbox where the following were unavailable:

1. **Docker** — required to bring up Postgres / Keycloak / Temporal / MinIO. The
   `infra/docker-compose.dev.yml` and `infra/keycloak/realm-export.json` are
   delivered as artifacts ready to run on a normal dev machine.
2. **Arbitrary `python3` / `pytest` / `npm` execution** — the original harness refused
   permission for most shell invocations beyond very narrow read-only tooling.

## Current status (15/05/2026)

- `pytest services/tests -q` now runs locally and passes 13/13.
- `npm --prefix services/ui run build` starts but fails because `vite` is not installed in local `node_modules`.
- Legacy `frtai-core` / `frtai-af` / `frt-aix-bo-af` sibling packages have been ported into `services/domain/tax_reconciliation/` and removed from the repo (see commits `3b282be`, `bfe1880`); the prior collection/import collision no longer applies.
- Docker/kind/Helm smoke tests were not run in this status refresh.

<!-- senior-review 2026-05-17: re-scoped mitigations section so readers do not misread these as production posture -->
## Mitigations applied (historical sandbox workarounds — NOT the production path)

> **Scope:** the mitigations below were used only in the original constrained
> sandbox and in local unit-test runs. They are **never** active in the Helm/k8s
> production path. The local kind cluster pins Postgres, Keycloak, Temporal, and
> MinIO via Helm values; `AGENTOPS_DEV_AUTH=0` is set in cluster-deployed
> manifests, the Temporal worker connects to a real Temporal server, and
> artifacts are written to MinIO. The fallbacks below remain only as opt-in
> defaults for local/unit-test convenience and are overridden by Helm values
> for any deployed environment.

- **In-process runtime** (`services/runtime/executor.py`) — used as a test
  double for unit tests. Production uses Temporal via
  `services/runtime/worker.py` against the Temporal server deployed by Helm.
- **SQLite** (`services/runtime/store.py`) — local-only fallback. Production
  uses PostgreSQL (`AGENTOPS_DB_URL=postgresql://…` from Helm values).
- **Filesystem artifact store** — local-only fallback. Production writes to
  MinIO (`AGENTOPS_S3_ENDPOINT=http://minio…` from Helm values) with the same
  artifact-row contract.
- **Dev JWT** (`services/api/auth.py`, `AGENTOPS_DEV_AUTH=1`) — local-only
  fallback. Production has `AGENTOPS_DEV_AUTH=0` and validates Keycloak-issued
  tokens via JWKS; the `Principal` model and role mapping are identical.

## How to verify on a normal machine

```bash
# 1. infra
docker compose -f infra/docker-compose.dev.yml up -d

# 2. dependencies
pip install -r services/requirements.txt

# 3. e2e demo
python scripts/generate_sample_data.py
python scripts/demo_e2e.py    # prints PASS/FAIL per acceptance criterion

# 4. API + UI
python -m services.api               # http://localhost:8080
cd services/ui && npm install && npm run dev   # http://localhost:5173

# 5. unit tests
pytest services/
```
