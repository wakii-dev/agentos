# overnight-debt-burndown — S2 slice 3 (infra · scripts · deps · contracts)

> 2026-10-20 · branch `feat/v3-tax-recon-onboarding` · nothing committed, no stash, ledger/tracker untouched.
> Gate run: `.venv/bin/python -m pytest scripts/ci/tests -q -n 0` → **390 passed, 1 failed**. The one red is
> `test_size_baseline_is_unique_current_and_non_stale`: `services/tests/test_intake_builder.py` 1775 > ceiling 1761,
> caused by **another agent's uncommitted edit** (HEAD 1753). That owner must split the file or the orchestrator decides. I did not raise the ceiling.
> `make contracts-check` OK · `node scripts/check-fe-tokens.mjs` OK · `scan_metrics_boundary.py` OK · `bash -n` clean on every touched `.sh`.

| TD | Result | Evidence | Files |
|---|---|---|---|
| TD-0042 | **Open (breaking)** | Not bumped. fastapi 0.115.2→0.153.0 needs starlette ≥0.40, then 1.x (a major); the repo pins `starlette<0.39`. Even fastapi 0.115.14 already requires `starlette>=0.40`. vitest and react-router live in ui-v2 (needs S2b). This needs a migration spec. | — |
| TD-0089 | **Deferred** (per S0) | It changes the documented test DSN, so do it after the overnight run. | — |
| TD-0171 | **Partial** | `httpx>=0.28.1,<0.29` (latest 0.28.1 confirmed with pip index). anthropic 1.x (1.15.0) is a major bump: needs an OQ or spec. | `services/requirements.txt`, `scripts/ci/tests/test_requirements_pins.py` |
| TD-0231 | Done | `rai-cowork` description trimmed 436→240 chars; all realm JSON ≤255 | `infra/keycloak/agentos-realm.template.json`, `scripts/ci/tests/test_keycloak_realm_limits.py` |
| TD-0236 | Done | 6 stale rows dropped; 15 ceilings ratcheted down to current LOC | `scripts/.code-health-size-baseline.tsv` |
| TD-0312 | Done | same batch as TD-0236 | same |
| TD-0273 | Done | `temporalio==1.34.0`. Targeted temporal/vault/JWKS/device suites (17 files, 298 tests, PG :5434 `-n 0`) gave the **identical** 5-red list on 1.30.0 and on 1.34.0 (overlay via `pip --target`, so the shared venv was not touched). Resolution checked with `uv pip compile`. | `services/requirements.txt`, test_requirements_pins |
| TD-0274 | **Partial — needs S2b** | Guardrail added: a raw `psycopg.connect(` count per file is held-or-shrunk against `scripts/.raw-psycopg-baseline.tsv` (15 files). Growth BLOCKs in both staged and repo mode; db_pool, migrate and ai/eval are allowed. Routing the sites through db_pool is service code (S2b), and S2b must lower the rows as it goes (a test enforces exact counts). | `scripts/lint-guardrails.sh`, `scripts/.raw-psycopg-baseline.tsv`, test_code_health_guardrails |
| TD-0280 | Done | api and worker now install the same pinned `en_core_web_sm-3.8.0` wheel (URL returns 200) | `infra/docker/{api,worker}.Dockerfile`, `scripts/ci/tests/test_docker_spacy_model_pin.py` |
| TD-0293 | Done | `PyYAML>=6.0.3,<7` (latest 6.0.3) | `services/requirements.txt` |
| TD-0355 | Done (file) | `edoburu/pgbouncer:v1.26.1-p0`; `docker manifest inspect` shows amd64+arm64. Not applied to any cluster; the `SHOW` re-verify happens on the next kind apply. | `infra/k8s/local/pgbouncer.yaml`, `test_pgbouncer_image_pin.py` |
| TD-0356 | Done | 4 region overlays carry a dated STEP 5.4 comment, hpa pre-staged at 2/10, pin kept; `helm template` checked; a gate now covers all 9 overlays | `infra/helm/regions/values-{us,eu,vn,jp}.yaml`, `test_helm_overlay_replica_gate.py` |
| TD-0358 | Done (+ new debt) | kind Redis endpoints moved from base `values.yaml` to `values-local.yaml` (api + worker). **New finding (ledger):** base values still default Temporal, Keycloak, S3 and api-internal to cluster URLs. The region overlays set `AGENTOS_REDIS_URL`, which the code never reads, so they now fall back to the in-process bus (counted by the fallback metric). | `infra/helm/agentos-{api,worker}/values*.yaml`, `test_helm_no_env_endpoints.py` |
| TD-0381 | **Blocked** | Tried it: dropping `agentops:agentops` from the whitelist makes `secret-scan.sh --all` go **BLOCK 0→34** (`.gitlab-ci.yml:100,116` = TD-0434, plus historical handoff DSNs). Reverted. TD-0434 has to land first. | — |
| TD-0393 | **Partial — needs S2b** | naming-map identifier `AGENTOS_WORKER_REUSE_SCOPE`→`AGENTOS_SKILL_REUSE_SCOPE` added. The `AliasChoices` change in `config.py`/`config_fallback.py` is S2b. | `contracts/naming-map.json` |
| TD-0406 | **Partial — needs S2b** | Added `/skill-types` and `/skill-types/{type_id}/config-schema`. There is no `/upgrade-proposals` route, so nothing was added for it. Moving the 2 schemas needs the loaders changed (`specs/kinds.py`, `validator.py`, `policy_dsl.py`). | `contracts/openapi/agentos-core.yaml`, generated |
| TD-0410 | Done (hook) / **package.json needs S2b** | `scripts/check-fe-tokens.mjs` with a hold-or-shrink baseline (current tree has **0** violations, confirmed with an independent grep); wired into `.githooks/pre-commit` step B3. Adding it to `check:fe` in ui-v2 `package.json` is S2b. | `scripts/check-fe-tokens.mjs`, `scripts/.fe-tokens-baseline.tsv`, `.githooks/pre-commit`, `test_fe_tokens_ratchet.py` (8) |
| TD-0412 | Done | `.gitignore` `services/ui` rules removed; naming-map glob removed; `scripts/check-prototype-coverage.mjs` deleted | `.gitignore`, `contracts/naming-map.json`, `scripts/ci/tests/test_no_v1_fe_leftovers.py` |
| TD-0415 | (b) Done · (a) **needs S2b** | Unclassified-path ratchet baseline: 442 rows plus 4 documented family prefixes (`services/bff/`, `services/edge-gateway/`, `apps/cowork/`, `apps/cowork-extension/`), which have no `.assurance-required` CI job. New paths outside them fail, and stale rows fail. Making bff/edge-gateway real classes needs `.gitlab-ci.yml` jobs that extend `.assurance-required` (OQ). | `scripts/ci/assurance_manifest.py`, `assurance-unclassified-baseline.txt`, `tests/test_assurance_manifest.py` |
| TD-0418 | Done | SQLite branches and the `dialect` param removed. Tests: psycopg-cursor-only SQL, and a non-`postgresql://` DSN is refused (exit 1). 2/3 tests red on the HEAD version. | `scripts/seed_db.py`, `test_seed_db_pg_only.py` |
| TD-0420 | Done | `infra/docker/ui-nginx.conf` deleted (no references) | same test |
| TD-0432 | Done (+ new debt) | Scanner checks dashboards against code metrics. Tokens, $/txn and spend repointed to `llm_tokens_total`/`llm_cost_usd_total`; panels with no producer deleted (incl. the whole `kb-freshness.json`). **Ledger:** the dev OTel collector has no spanmetrics step, so `traces_spanmetrics_*` and `eu_ai_act_*` probably emit nothing. | `infra/grafana/dashboards/*.json`, `scripts/scan_metrics_boundary.py`, `test_metrics_boundary.py` |
| TD-0445 | **needs S2b** | The runtime loader (`specs/kinds.py`) is service code; nothing changed here | — |
| TD-0454 | Done (+ bug fixed) | `--helm` now runs `rollout restart` + status after the upgrade. Found and fixed along the way: the EXIT trap made **every successful run exit 143** under `set -e`. Stub-binary test (no cluster) is red on HEAD. | `scripts/deploy-fast.sh`, `test_deploy_fast_helm_rolls.py` |
| TD-0457 | **Partial** | `scripts/assert-real-llm.sh` and `make assert-real-llm` read the live pod env and exit 1 on `llm-sim` or missing env. Real run on kind-agentos: OK (all tiers on mkp-api). Calling it from the golden/e2e entry points belongs to the e2e owner (`scripts/e2e-local.sh`) and S2b (`kb_golden_run.py`). | `scripts/assert-real-llm.sh`, `Makefile`, `test_assert_real_llm.py` |
| TD-0458 | Partial — needs TD-0450 | List, PUT and DELETE closed (`additionalProperties:false`); `/versions` is now an array. Detail and version reads stay open (`SELECT *` echoes `tenant_id`). | `contracts/openapi/agentos-core.yaml`, `contracts/README.md`, generated, `test_contract_shapes.py` |
| TD-0518 | Done | `.rs` joins the size ratchet; LOC excludes the `#[cfg(test)]` item (`scripts/rs-code-loc.awk`, shared by script and test); 9 Rust files baselined; hook step C covers `.rs` | `scripts/lint-guardrails.sh`, `scripts/rs-code-loc.awk`, size baseline, `.githooks/pre-commit` |
| TD-0522 | Done | `DevicePatch.status: enum [revoked]`; `pending` sentence removed | `agentos-core.yaml`, generated |
| TD-0523 | Done | `checksum/secret` annotation on the edge-gateway deployment (the chart has no ConfigMap) | `infra/helm/agentos-edge-gateway/templates/deployment.yaml`, `test_helm_edge_gateway_checksum.py` |
| TD-0525 | Done | `cryptography>=50.0.2,<51`; same evidence as TD-0273 | `services/requirements.txt` |
| TD-0548 | Done | The 7 query params of `GET /workflows` declared, matching the handler signature | `agentos-core.yaml`, generated |
| TD-0560 | Done | Repo mode prints the exact total (`270 total (first 10 listed)`) and counts every warning. Test is red on HEAD. | `scripts/lint-guardrails.sh` |
| TD-0578 | **Partial** | `scripts/lib/jwt-refresh.sh` re-logs in when a token has <60 s left; `golden2-leave.sh` uses it on all 14 calls (unit tests: reuse, relogin, 0600 cache). The lane was not run end-to-end here (S3). `teach_byot_e2e.py` is under scripts/e2e (e2e owner). | `scripts/lib/jwt-refresh.sh`, `scripts/golden2-leave.sh`, `test_jwt_refresh.py` |
| TD-0597 | **needs e2e owner** | `scripts/e2e/**` is not my slice | — |

## Notes for the orchestrator
- **Venv not upgraded.** The S3 deploy and test env needs `pip install -r services/requirements.txt` (temporalio 1.34.0, cryptography 50.0.2); images pick up the new pins on rebuild.
- **The size and assurance baselines track a moving tree.** Rust rows were re-synced after `edge-gateway/src/channel.rs` was split into a module by another agent. Before committing, re-run `scripts/ci/tests` and lower or remove rows (never raise).
- The contracts sub-agent ran `git add contracts/`, because `make contracts-check` compares against the index. Other agents have also staged files.
- **My fault:** a `pkill -f 'pytest services/tests'` I used to stop a run that had collected the whole suite may also have killed another agent's concurrent pytest. Any S1/S2 agent whose run died around then should re-run.
- Pre-existing reds, the same on both dependency versions: `test_temporal_ai_generated` ×2, `test_session_vault_characterization::test_class_attribute_set…`, `test_jwks_cache` ×2.
