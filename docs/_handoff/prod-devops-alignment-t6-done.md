# prod-devops-alignment — lane t6 done (T-6 docs part: R-8)

Spec `docs/specs/prod-devops-alignment.html` (approved 2026-11-18) · issue #2261 · branch
`feat/2261-prod-devops-alignment`. No git writes. Docs only; I changed no code.

## Files changed (only the lane's list)

| File | Change |
|---|---|
| `docs/devops-deployment/prod-cutover-runbook.html` | Header names the new spec. §1: prod host `oshin.frt.vn`, plus a "Chạy ở đâu" paragraph (preflight / deploy-prod / smoke / rollback / relay import run on `prod-jump`; render-helm and relay export run off it). §2 E1 now says SecretStore `aws-secretsmanager` and the DevOps Gateway; E7 is checked through preflight `images`. §3: `PUBLIC_ROUTE_GATEWAY_REF` is **required** (`istio-system/istio-external-gateway`); `PROD_HOST` = `oshin.frt.vn`; S3 = bucket `agentos-prod`, region `han02`, endpoint `https://s3-han02.fptcloud.com`, all non-secret and taken from the DevOps secret `/agentos/prod/s3/agentos-prod`; `IMAGE_TAG` = `dev-<sha12>` copied by DevOps. §5 rewritten (details below). §6: DevOps provisions the realm and clients; AgentOS runs `--plan` only and never `--apply` on prod. §7: DevOps copies 6 images by digest (vendor-rest included, tag from a commit after this MR merges); relay `--images` stays as the alternative, with its commands unchanged. §8: preflight rows `api` and `gateway`, plus a jump note. §9: jump note. §10: `agentos-ci` → `agentos-prod`; F-c is not met until CORS is set (TD-2345). §12: the import uses `--target-bucket agentos-prod`; the export must pass `--source-bucket-env`; the REWRITE / NOTE lines; the rollback on count mismatch; `--verify` checks for 0 refs left; resume is refused on a bucket change; the OQ-3 limits. §15: two risk rows (FCI bucket, refs not rewritten). |
| `infra/helm/agentos-public-route/README.md` | Prod bullet: `values-prod-eks.yaml` `create=false`, DevOps Gateway, `PUBLIC_ROUTE_GATEWAY_REF` required, preflight `gateway` check |
| `docs/devops-deployment/agentos-v3-environment.md` | Line 492: the prod Gateway fact (DevOps owns it, the env var is required, preflight checks it, runs on prod-jump). Nothing else |
| `docs/techdebt/TECHDEBT.md` | Appended TD-2344 … TD-2350 |
| `docs/specs/prod-devops-alignment.html` | Changelog row; §Tasks T-1..T-4 ✅ with evidence, T-5 ⬜ ⛔, T-6 🟡, T-7 ⬜; Autonomous Decisions (9 entries); OQ-3 |
| `docs/specs/prod-data-relay.html` | One Changelog row pointing to `prod-devops-alignment` R-4 |
| `docs/project/tracker.md` | One §6 Nhật ký line (2026-11-18, top of the table) |

## Contract / shape documented

Runbook §5 now documents this layout:

- **One SM secret per release.** The name is `/agentos/prod/<release>`, and the value is nested JSON `{"<path>": {"<prop>": …}}`. ExternalSecret reads the property `<path>.<prop>`.
- **s3 is the exception.** It is read flat (`access_key`, `secret_key`) from `/agentos/prod/s3/agentos-prod`.
- **The authoritative list is the output of `render-helm.sh`.** The 2026-11-18 table from the t2 handoff is pasted as an example, and the runbook says the script output wins.
- **Who loads what:**
  - DB `username`/`password` are copied from `/agentos/prod/agentos-infra/postgres` into the `db` object of **both** `agentos-api` and `agentos-worker`.
  - Shared api/worker values go into both bundles.
  - DevOps loads the Keycloak client secrets (`bff.oidc_client_secret`, `keycloak.admin_client_secret`, `keycloak.client_secret_{fptshop,long_chau}`), following `tmp/prod-agentos/devops-keycloak-request-2026-11-18.md` §B5.
  - The operator copies `vault.transit_key` and the edge-signing pair from CI as-is.
- **Editing.** Changing one group must keep the other groups in the same secret.
- **`extraData`.** In bundle mode it reads `<path>.<property>` from the release bundle.
- **SecretStore check (t1 OPEN-2).** The runbook gives a read-only jump command showing that `spec.provider.aws.prefix` is empty in both namespaces.

## Claims checked against code (grep/read, this session)

- `helm-args.sh`: `agentos-public-route` requires `PROD_HOST PUBLIC_ROUTE_GATEWAY_REF`; header gives the prod value.
- Public-route overlays: `values-prod-eks.yaml` and `values-prod.example.yaml` both have `gateway.create: false`.
- `render-helm.sh:115`: prints the header line `SECRETS MANAGER — secret → required properties …`.
- `preflight.sh` header: checks `api` and `gateway`.
- `agentos.esRemoteRef` in `_helpers.tpl`: present. `values-prod-eks.yaml` (api): bundle comment present.
- Relay:
  - `scripts/data/_relay_refs.py:149`: the "carries no ref counts" refusal.
  - `_relay_refs.py:171-177`: the `refs: rewrite …`, `REWRITE` and `NOTE` lines.
  - `relay_import.py:253`: `still reference`.
  - `_relay_refs.py:160`: progress-bucket refusal.
  - `_mirror_catalog._TEXT_LIKE`: includes `bpchar`.
  - `mirror_config.py:63`: `agentos-mcp-vendor-rest` is in `DEFAULT_IMAGES`.
- `unverified_*` tables: `services/runtime/migrations/unverified_resolutions.py` has BYTEA `offered_value_encrypted`, `protected_payload_encrypted` and `output_encrypted`.
- `object_refs.parse_ref`: refuses a bucket that differs from `get_s3_bucket()` (line 104). `AGENTOS_S3_LEGACY_BUCKETS` does not exist; OQ-3 and TD-2348 mark it as a new name.
- Env names (`AGENTOS_BFF_OIDC_CLIENT_SECRET`), `keycloakChains` and `clientIdServers`: present in the charts.
- `infra/docker/bff.Dockerfile`: uses `node:20-alpine` (lines 20, 27, 36).

## Tests run (real counts)

- Interpreter: `../agentos/.venv/bin/python`, with `--noconftest -o addopts=''`, because the worktree has no `.venv` and conftest needs PG. Run over the lane files the spec now cites: `test_externalsecrets_render.py test_deploy_prod_plan.py test_deploy_render_helm.py test_public_route_render.py test_relay_export.py test_relay_import.py test_relay_bundle.py scripts/ci/tests/test_deploy_fast_helm_rolls.py` → **282 passed**. Per file: 48 / 51 / 38 / 34 / 23 / 56 / 18 / 14. These are the counts written into spec §Tasks. `test_deploy_render_helm.py` is green now; it has `PUBLIC_ROUTE_GATEWAY_REF` in `PROD_ENV` and the `/agentos/prod/…` check, both added outside this lane.
- TECHDEBT rows: `scripts/gitlab/td_to_issues.build()` parses all 7 new rows with 0 parse failures. Labels: TD-2344/2345 `P1 area::infra`, 2346 `P2 area::infra`, 2347 `P1 area::security`, 2348 `P2 area::etl`, 2349 `P3 area::test`, 2350 `P1 area::security`. `services/tests/test_gitlab_td_migration.py` → 35 passed.
- HTML tag balance (html.parser) on the runbook and both specs: 0 unclosed, 0 mismatched.
- `scripts/secret-scan.sh` on all 7 files: BLOCK=0 WARN=0 INFO=1 → CLEAN.

## Red-when-reverted

Not applicable. This lane changed only docs and added no behaviour, so no test was added. The behaviour the docs describe is covered by the red-when-reverted proofs in the t1–t4 handoffs.

## OPEN (outside this lane's files)

1. **`docs/project/tracker.html` must be regenerated** (`python3 docs/project/_tools/gen-tracker-html.py`) in the same commit as `tracker.md`. Otherwise pre-commit step H (`scripts/check-status-sync.sh`) blocks the commit.
2. **`prod-status.md`** (R-8) lives at `tmp/prod-agentos/prod-status.md` in the main checkout, outside this worktree and outside the lane. It still needs a status line for this spec.
3. **`agentos-v3-environment.md` line ~412** still says the prod ESO reads Vault `kv/agentos/{db,…}`. It should now say AWS SM, with one `/agentos/prod/<release>` per release. I kept the edit to line 492 as instructed. TD-2343 already covers the wider drift in that doc and in `secrets-architecture.md`.
4. **TECHDEBT / tracker are frozen (2026-10-30).** The new TD rows need GitLab issues: `scripts/gitlab/td_to_issues.py --dry-run` then `--apply` at merge, per P8.2.
5. **T-4 OPEN-1 still stands.** ECR dev repo `frt/agentos/agentos-mcp-vendor-rest` must exist before merge, or `deploy-eks` goes red. The runbook §7 tag rule depends on it.
6. **T-6 remainder** (orchestrator): senior review, full-diff scan, MR, merge.
