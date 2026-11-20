# prod-devops-alignment — lane t2 done (T-2: R-2, R-3, R-5)

Spec `docs/specs/prod-devops-alignment.html` (approved 2026-11-18) · issue #2261 · branch
`feat/2261-prod-devops-alignment`. No git writes were made.

## Files changed (only the lane's list)

| File | Change |
|---|---|
| `infra/helm/agentos-public-route/values-prod-eks.yaml` | `gateway.create: false` (selector dropped, unused when create=false); comment says DevOps owns `istio-system/istio-external-gateway`, ref comes from env |
| `scripts/deploy/lib/helm-args.sh` | `PUBLIC_ROUTE_GATEWAY_REF` is now REQUIRED for `agentos-public-route` (`_ha_required_env`), validated in `_ha_check_one` (`^[a-z0-9-]+/[a-z0-9.-]+$`, message "PUBLIC_ROUTE_GATEWAY_REF is malformed"); the old optional block in `helm_args_check` removed; public-route argv = `--set-string host=… --set-string gateway.ref=$PUBLIC_ROUTE_GATEWAY_REF` (create=false lives only in the overlay) |
| `scripts/deploy/preflight.sh` | new check `api` (step 4, first API call): `kubectl get --raw /readyz --request-timeout=10s`; network-level error ⇒ `FAIL api … the prod EKS API is private: run preflight / deploy-prod / smoke-prod on prod-jump (<first error line>)` and stop; other errors (auth/RBAC) printed as is and stop. New check `gateway` (step 10): reads `gateway.networking.istio.io <name> -n <ns>` from `PUBLIC_ROUTE_GATEWAY_REF`, `.spec.servers[*].hosts[*]`; PASS when a host admits the route namespace (`agentos`) and PROD_HOST (Istio `[ns/]dnsName`: ns `*` or `agentos`; dnsName = PROD_HOST, `*`, or `*.<suffix>`); NotFound / host missing / read error ⇒ FAIL with the reason. Errors go to files under `$WORK`, so the ERR trap does not fire on a handled failure |
| `scripts/deploy/render-helm.sh` | after the G4 gates, prints `SECRETS MANAGER — secret → required properties (from the rendered ExternalSecrets; names only)` + one row per `spec.data[].remoteRef.key` with its sorted, unique `remoteRef.property` list (`(whole value)` when no property). Parsed from the render (awk, bash 3.2 safe, `LC_ALL=C sort`); only `kind: ExternalSecret` docs, only top-level `spec.data` (never `target.template.data`); a remoteRef without `key` ⇒ exit 1 naming the ExternalSecret; no ESO at all ⇒ visible `(none — …)` row |
| `services/tests/test_deploy_prod_plan.py` | stub answers `get --raw /readyz` (`STUB_API_ERR`) and `get gateway.networking.istio.io` (`STUB_GW_HOSTS`, `STUB_GW_ERR`); `_run` sets `PUBLIC_ROUTE_GATEWAY_REF`; new tests below. Stub log line now written with ONE append (see "Flake fixed") |

`scripts/deploy/lib/prod-common.sh`: not changed.

## Contract / shape

- Env: `PUBLIC_ROUTE_GATEWAY_REF=<namespace>/<name>`, required by helm-args (render, deploy plan/apply, preflight env check). Prod value `istio-system/istio-external-gateway` (env file). Prod host `oshin.frt.vn` is env data (`PROD_HOST`), not in code.
- Render of `agentos-public-route` with the prod overlay: no `Gateway`; `VirtualService.spec.gateways == [PUBLIC_ROUTE_GATEWAY_REF]`.
- Preflight checklist rows now: `context env tools api namespace crd store storage istio gateway images`.
- Secret table, current render (T-1 bundled layout already in the working tree):
  ```
  /agentos/prod/agentos-api                   browser-worker.internal_token, db.password, db.username, edge-signing.private_key, fptchat.bot_token, keycloak.admin_client_secret, llm.anthropic_api_key, llm.rerank_api_key, log-center.auth, redis.pubsub_url, redis.url, vault.transit_key
  /agentos/prod/agentos-bff                   bff.cookie_secret, bff.internal_token, bff.oidc_client_secret, bff.redis_url
  /agentos/prod/agentos-edge-gateway          edge-gateway.internal_token, edge-signing.public_key
  /agentos/prod/agentos-mcp-external-gateway  mcp-external.adapter_key, mcp-external.tiktok-shop.app_key, mcp-external.tiktok-shop.app_secret, mcp-external.zalo-oa.app_key, mcp-external.zalo-oa.app_secret
  /agentos/prod/agentos-worker                browser-worker.internal_token, db.password, db.username, edge-signing.private_key, fptchat.bot_token, keycloak.admin_client_secret, keycloak.client_secret_fptshop, keycloak.client_secret_long_chau, llm.anthropic_api_key, llm.rerank_api_key, log-center.auth, redis.pubsub_url, redis.url, vault.transit_key
  /agentos/prod/s3/agentos-prod               access_key, secret_key
  ```

## Tests run (real counts)

Interpreter: `/Users/koi/Documents/workspaces/agentos/.venv/bin/python` (this worktree has no `.venv`); `--noconftest` because `services/tests/conftest.py` requires a PG URL and these tests need no DB; helm v4.1.4 local `helm template` only; bash 3.2.57 (`/bin/bash`).

- `pytest services/tests/test_deploy_prod_plan.py` with the PROD_ENV entry from OPEN-1 supplied by a test-only plugin: **51 passed** (27 before this lane; +24 new cases).
- Same plus `test_deploy_render_helm.py` + `test_public_route_render.py`: **121 passed, 1 failed** — the failure is `test_deploy_render_helm.py::test_prod_secrets_come_from_the_aws_secretsmanager_store` (asserts keys start with `agentos/`; the T-1 prod overlay now renders `/agentos/prod/…`). Not caused by this lane, see OPEN-2.
- Without the OPEN-1 entry: 15 failed / 7 errors in those two files, all `Missing required env: PUBLIC_ROUTE_GATEWAY_REF` (expected: the shared fixture env lacks the now-required var).
- `shellcheck -x` on render-helm.sh, helm-args.sh: clean; preflight.sh: only the existing SC2013 info on the images loop (line not touched). `ruff check` on the test file: clean.

Plugin used to supply OPEN-1 without editing the other file (`PYTHONPATH=/tmp/t2plug:. … -p t2_gwref_env`):
```python
from services.tests import test_deploy_render_helm as m
m.PROD_ENV.setdefault("PUBLIC_ROUTE_GATEWAY_REF", "istio-system/istio-external-gateway")
```

New tests: `test_plan_fails_loud_on_missing_env[ref missing | ref malformed]`, `test_preflight_passes_on_a_ready_prod_cluster` (now asserts `api` + `gateway` rows and the Gateway get argv), `test_preflight_names_prod_jump_when_the_api_is_unreachable` ×3, `test_preflight_api_error_that_is_not_network_is_printed_as_is`, `test_preflight_gateway_serves_the_prod_host` ×6, `test_preflight_fails_when_the_gateway_does_not_serve_the_host` ×7, `test_prod_public_route_binds_to_the_devops_gateway`, `test_secret_table_is_every_rendered_remote_ref` (table == pairs PyYAML reads from the real render, layout-agnostic), `test_secret_table_shape_and_order` (fake helm, exact rows, template data and non-ESO docs excluded), `test_secret_table_says_none_when_nothing_reads_a_secret`, `test_secret_table_fails_loud_on_a_remote_ref_without_key`.

## Red when reverted (each proved once: mutate a copy in place, run, `cp` back; full file 51 passed after restore)

| Revert | Red tests |
|---|---|
| overlay `create: true` | `test_prod_public_route_binds_to_the_devops_gateway` |
| ref not required (`echo "PROD_HOST"`) | `test_plan_fails_loud_on_missing_env` [missing], [malformed] |
| api probe disabled | 4 api tests |
| gateway host match disabled | 5 `…does_not_serve_the_host` cases |
| table print disabled | `test_secret_table_is_every_rendered_remote_ref`, `…shape_and_order`, `…says_none…` |

## Flake fixed (in this lane's test file)

`test_apply_runs_the_steps_in_order_with_ownership` was flaky at HEAD (1 of 8 runs red on a `git archive HEAD` copy): the stub wrote its log line arg by arg, and the piped `kubectl label | kubectl annotate` stubs run concurrently, so lines interleaved. The stub now builds the line and appends once. After the fix: 12/12 runs green.

## OPEN (files outside this lane)

1. **`services/tests/test_deploy_render_helm.py`** — add `"PUBLIC_ROUTE_GATEWAY_REF": "istio-system/istio-external-gateway"` to `PROD_ENV`. Without it, 15 tests there and in test_deploy_prod_plan.py fail (`_helm_command` / `_run` use `PROD_ENV`). Also worth adding `"PUBLIC_ROUTE_GATEWAY_REF"` to its `test_a_missing_required_env_fails_naming_it` list.
2. **`services/tests/test_deploy_render_helm.py::test_prod_secrets_come_from_the_aws_secretsmanager_store`** — still asserts `k.startswith("agentos/")`; the T-1 overlay renders `/agentos/prod/<release>` and `/agentos/prod/s3/agentos-prod`. Owner: T-1 / orchestrator.
3. **`infra/helm/agentos-public-route/values-prod.example.yaml`** — still says `gateway.create: true` and "NO Gateway object exists"; should mirror the overlay (create=false, ref DevOps' Gateway, host example `oshin.frt.vn`).
4. **Docs (T-6)**: `infra/helm/agentos-public-route/README.md` line ~65 ("set PUBLIC_ROUTE_GATEWAY_REF if DevOps owns the Gateway") and `docs/devops-deployment/agentos-v3-environment.md` line 492 ("Prod: chart tự tạo Gateway…") are stale; runbook must list `PUBLIC_ROUTE_GATEWAY_REF=istio-system/istio-external-gateway` in the prod env file, say preflight/deploy/smoke run on prod-jump, and point the secret section at the `render-helm.sh` table.
5. **`scripts/deploy/smoke-prod.sh`** has no reachability check of its own (R-5 asked only for preflight). It reaches the API via kubectl for rollout/restarts; if run off-jump it times out. deploy-prod runs preflight first, so only a standalone smoke run is affected.
