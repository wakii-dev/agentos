# kb-v2-port — S4 preparation (2026-10-21) · nothing deployed, nothing run on kind, nothing committed

> Reads `kb-v2-port.md` (§RERANK FALLBACK), `kb-v2-port-stage-3-done.md` ("For S4"), `-s3-t17.md`, `-s3-t18.md`, `-s1-t9.md`, `-t9b.md`, `docs/runbook/etl-v2-to-v3.md` §0/§9.
> Kind was busy with another branch: only read-only `kubectl get` calls were made against it.

## What changed (tracked files)
| File | Change |
|---|---|
| `services/ui-v2/playwright.config.ts` | Project `kb-admin` (`testMatch: /kb-(admin-wave-4\|quality-wave-2)\.spec\.ts/`, depends on `kb-auth`). `playwright test --project=kb-admin --list` lists 33 tests. |
| `scripts/e2e-local.sh` | Lane `kb_admin` (`pw_run kb-admin`), full run only (dropped by `--quick`), skipped with a warning if the project leaves the config. |
| `Makefile` | `make e2e-kb-admin` = `e2e-local.sh --only kb_admin`. |
| `infra/keycloak/realm-export.json` | Users `hr.operator`, `hr.lead`, `hr.approver`: password `demo`, one role and its group each, and `chain: fptshop`, so the seeder puts each one in exactly `/chains/fptshop`. The roles and groups already existed. |
| `infra/keycloak/seed-local-users.py`, `infra/keycloak/README.md` | Docstring and README: the roster is now 10, and the hr.* users are v3 additions (v2's export does not have them). There is no logic change; the seeder reads that file. |
| `infra/helm/agentos-{api,worker}/values-local.yaml` | `AGENTOS_RERANK_BACKEND=vllm`, `_BASE_URL=https://mkp-api.fptcloud.com/v1`, `_MODEL=bge-reranker-v2-m3`, `_TIMEOUT_S=2.0`, commented with TD-0709 and the H100 switch. |
| `infra/helm/agentos-{api,worker}/secret.yaml.example` | Key name `AGENTOS_RERANK_API_KEY` only (commented placeholder). |
| `scripts/kb-v2-port-s4.sh` **new** | The combined S4 run (below). |

**Network policy (checked):** both `values-local.yaml` already allow TCP 443 to `0.0.0.0/0` except private ranges. `mkp-api.fptcloud.com` resolves to public IPs (`104.20.28.61`, `172.66.170.120`), and DNS on port 53 is in the template. The adapter posts to `{base}/rerank`, which gives `…/v1/rerank`.

## Secrets (gitignored, never printed)
- The main checkout `infra/helm/agentos-{api,worker}/secret.yaml` now has `AGENTOS_RERANK_API_KEY`. A script copied it from that file's commented `LLM_API_KEY_LIGHT` line without printing it, and checked equality by hash.
- Both files were copied byte-identical into this worktree's chart dirs (mode 600). `git check-ignore` reports `.gitignore:60 infra/helm/**/secret.yaml` for all four, and `git status` lists no `secret.yaml`.
- `helm template … -f secret.yaml` renders one `AGENTOS_RERANK_API_KEY` key in each Secret. The chart Secret ranges over `.Values.secrets`, and pods take it through `envFrom`, so it reaches `config_tunables` with no chart change.
- CI: Vault/ESO, never `env.ci` (unchanged).

## T-20 ETL — v2 local → v3 local (prepared, not run)
`scripts/kb-v2-port-s4.sh --only etl` does the following:
1. **Port-forwards.** v2 uses context `kind-ho-agentops`, reads only:
   - `pod/postgres-replica-0 → :5436`
   - `svc/minio → :9101`

   v3 uses context `kind-agentos`:
   - `pod/postgres-postgresql-0 → :5437`
   - `svc/minio → :9102`
   - `svc/keycloak → :8181`

   Every forward is killed on exit.
2. **Builds a 0600 env file** under `tmp/kb-v2-port-s4/<ts>/` (gitignored), sources it, and deletes it on exit. Each variable comes from these places (names only):

   | ETL env | Source file : key |
   |---|---|
   | `AGENTOS_ETL_SOURCE_DB_URL` | `frt-aix-bo/infra/helm/agentops-api/secret.yaml : AGENTOPS_DB_READ_URL` (falls back to `AGENTOPS_DB_URL`), host rewritten to `127.0.0.1:5436` |
   | `AGENTOS_ETL_SOURCE_S3_ACCESS_KEY` / `_SECRET_KEY` | `frt-aix-bo/infra/helm/agentops-worker/secret.yaml : AGENTOPS_S3_ACCESS_KEY` / `AGENTOPS_S3_SECRET_KEY` |
   | `AGENTOS_ETL_SOURCE_S3_ENDPOINT` / `_BUCKET` | `http://127.0.0.1:9101` / `agentops-artifacts` (v2 chart value) |
   | `AGENTOS_DB_URL` | `agentos/infra/helm/agentos-api/secret.yaml : AGENTOS_DB_URL` → `127.0.0.1:5437`. With `S4_DEST_AS_POSTGRES=1` it uses user `postgres` and the `postgres-password` key of Secret `agentos-infra/postgres-postgresql` instead (runbook §0 "Database role"). |
   | `AGENTOS_S3_ENDPOINT` / `_BUCKET` / `_ACCESS_KEY` / `_SECRET_KEY` | `http://127.0.0.1:9102` / `agentos-artifacts` / `agentos-worker/secret.yaml : AGENTOS_S3_ACCESS_KEY` / `AGENTOS_S3_SECRET_KEY` |
   | `AGENTOS_KEYCLOAK_INTERNAL_URL` / `_ADMIN_CLIENT_SECRET` | `http://127.0.0.1:8181/realms/agentos` / `agentos-api/secret.yaml : AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (R-29 tenant gate) |

   I ran a dry build of the env file, with no forwards and no cluster calls. It produces all 13 keys with mode 600. Source is `127.0.0.1:5436/agentops`, destination is `127.0.0.1:5437/agentos`, and the two DSNs differ.
3. **Runs the pass**, with reports in `tmp/kb-v2-port-s4/<ts>/etl-reports/`. The exact commands:
   ```bash
   .venv/bin/python scripts/etl/run_etl.py --dry-run --group knowledge
   .venv/bin/python scripts/etl/run_etl.py --group knowledge
   .venv/bin/python scripts/etl/run_etl.py --group knowledge        # report: new_ids = 0, 0 writes
   .venv/bin/python -m services.runtime.knowledge.reembed --check
   .venv/bin/python scripts/etl/verify_kb_migration.py              # exit 0
   ```

## `scripts/kb-v2-port-s4.sh` (stops at the first failing step; resume with `--only`)
| Step | Does |
|---|---|
| `deploy` | `./scripts/deploy-fast.sh --helm api worker`, then `./scripts/deploy-fast.sh ui-v2` |
| `realm` | `infra/keycloak/seed-local-users.py --apply`. Its own verify asserts 10 users, each in exactly one `/chains/*`. |
| `etl` | T-20, above. |
| `lanes` | `scripts/e2e-local.sh --only kb,kb_admin,golden2,intent_chat,teach` |
| `golden` | The T-18 command list, per seed 11 and 23:<br>• `kb_release_check --skip golden` covers health, auth, kb-smoke and the guard R-7 check. The guard URL defaults to `LLM_BASE_URL_GUARD` from values-local.<br>• Corpus A runs 200 conversations cold (discarded), then warm; then `kb_golden_score --dialog-gate`.<br>• Multiturn: 60 conversations.<br>• `kb_tool_calc` and `kb_feedback_lane` run on `S4_THROWAWAY_DSN` (or `AGENTOPS_TEST_PG_URL`).<br>• `kb_golden_report --compare` against v2's `20261021-w4-A-s200-seed<N>-r2`.<br>• `baseline_v1` corpus (informational). |
| `release` | `kb_release_check --run <evidence dir>` per seed; exit ≠ 0 on any FAIL or NOT_CHECKABLE. |
| `bakeoff` | T-19. Looks for `svc/agentos-vllm-embedding-{bge-m3,qwen3-0-6b}` in `agentos-infra`, or `S4_EMBED_URL_*`. If neither exists it prints SKIPPED and exits 0. |

## Gates (run)
- `npm run check:fe` exits 0.
- `helm template` api and worker with `values-local.yaml` render OK, with the 4 rerank keys present (and also with `-f secret.yaml`).
- `ruff` is clean on `seed-local-users.py`.
- `shellcheck` is clean on `e2e-local.sh` and `kb-v2-port-s4.sh`.
- `lint-guardrails.sh` (whole repo): PASSED WITH WARNINGS, 0 BLOCK.
- `secret-scan.sh` on the changed files: CLEAN (BLOCK=0, WARN=0).
- `test_rbac_hr`, `test_rbac_role_reconciliation` and `test_keycloak_realm_limits` (PG 5434, `-n 0`): 34 passed.

## Open for S4 / the orchestrator
- **`agentos.test` does not resolve on this host** (`/etc/hosts` has no entry). The Python golden and release runners need it. The script's `golden` step stops with that message; the user adds `127.0.0.1 agentos.test` with sudo. Playwright pins the host itself.
- **T-19 has no automated embedding bake-off runner.** `kb_bakeoff.py` is the evidence-gate bake-off; a new embedding model needs the `embedding_v2` column, a full re-embed, and then the golden run. If the endpoints exist, the step fails loud and says so. Ledger candidate, P2.
- **ETL DB role:** if the report header shows the app role without BYPASSRLS, rerun `--only etl` with `S4_DEST_AS_POSTGRES=1`.
- **Ledger:** TD-0709 stays Open until the reranker URL moves to H100.
