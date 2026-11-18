# prod-devops-alignment — T-1 done (R-1: bundled ExternalSecret layout)

Spec: `docs/specs/prod-devops-alignment.html` (approved 2026-11-18) · issue #2261 · branch
`feat/2261-prod-devops-alignment`. No git writes were made.

## Files changed

| File | Change |
|---|---|
| `infra/helm/agentos-{api,worker,bff,edge-gateway}/templates/_helpers.tpl` | **new**: named template `agentos.esRemoteRef` |
| `infra/helm/agentos-mcp-external-gateway/templates/_helpers.tpl` | same block appended (file already existed) |
| `infra/helm/agentos-{api,worker,bff,edge-gateway,mcp-external-gateway}/templates/externalsecret.yaml` | every `remoteRef` body (row loop, the `db` pair in api/worker, `mcp-external[/<server>]`) now comes from `include "agentos.esRemoteRef"`; header comment documents the bundle layout (mcp: the nested JSON shape) |
| `infra/helm/agentos-*/values.yaml` (5) | declare `externalSecrets.bundle: ""` and `externalSecrets.pathOverrides: {}` with comments |
| `infra/helm/agentos-*/values-prod-eks.yaml` (5) | `keyPrefix: /agentos/prod`, `bundle: <chart name>`; api + worker `pathOverrides: {s3: s3/agentos-prod}`; stale comments ("secret name = <keyPrefix>/<path>", worker "Store/prefix: chart defaults") updated |
| `services/tests/test_externalsecrets_render.py` | new R-1 tests (below) |

The row tables (ENV → path, property) in each template are unchanged and stay the only source.
The duplicate-key and env-collision guards are untouched.

## Contract / shape

`agentos.esRemoteRef` takes `dict "es" .Values.externalSecrets "prefix" <keyPrefix without trailing /> "path" <row path> "property" <row property>` and renders `key:` + `property:` lines, which the caller places with `| nindent 8`:

| Condition | key | property |
|---|---|---|
| `pathOverrides[path]` set (wins) | `<prefix>/<override>` | `<property>` (flat) |
| `bundle` set | `<prefix>/<bundle>` | `<path with / → .>.<property>` |
| neither (default, dev/local) | `<prefix>/<path>` | `<property>` (today) |

- In bundle mode, a path segment or property outside `[A-Za-z0-9_-]` fails the render, because gjson treats `. * ? | # @ ! = < > % \` as syntax. An empty override value also fails (`required`).
- Nested shape for the external gateway: `{"mcp-external": {"adapter_key": …, "<server>": {"app_key", "app_secret", "client_id"}}}`, so the properties are `mcp-external.adapter_key` and `mcp-external.<server>.app_key`.
- Prod remote layout. `render-helm.sh` already prints this table when it runs with lane T-2's current files plus `PUBLIC_ROUTE_GATEWAY_REF`; I checked it by running the script with the test's fake env and got `G4 render gate PASS`:
  - `/agentos/prod/agentos-api`: `db.{username,password}`, `redis.{url,pubsub_url}`, `vault.transit_key`, `browser-worker.internal_token`, `keycloak.admin_client_secret`, `fptchat.bot_token`, `edge-signing.private_key`, `llm.{anthropic_api_key,rerank_api_key}`, `log-center.auth`
  - `/agentos/prod/agentos-worker`: the api set plus `keycloak.client_secret_{fptshop,long_chau}`
  - `/agentos/prod/agentos-bff`: `bff.{cookie_secret,internal_token,oidc_client_secret,redis_url}`
  - `/agentos/prod/agentos-edge-gateway`: `edge-gateway.internal_token`, `edge-signing.public_key`
  - `/agentos/prod/agentos-mcp-external-gateway`: `mcp-external.adapter_key`, `mcp-external.<server>.{app_key,app_secret[,client_id]}`
  - `/agentos/prod/s3/agentos-prod` (flat, from DevOps): `access_key`, `secret_key`

## Freshness (Context7, `/external-secrets/external-secrets`)

- **Dotted property = nested JSON path: verified.** The aws-secrets-manager provider doc ("JSON Secret Values") says nested values are read with gjson syntax in `remoteRef.property`, for example `name.first` and `friends.1.first`.
- **Key with a leading `/`: partly verified.** The docs say the AWS SM `remoteKey`/`key` is the secret name. The only change ESO makes is to prepend the SecretStore `prefix`, if one is set, with no separator. AWS SM allows `/` in names. No doc mentions a leading `/` for AWS SM specifically (Infisical documents its own leading-slash rule). Treat it as **unverified until the first `SecretSynced` on prod**; see OPEN-2.

## Tests run

`.venv` does not exist in this worktree, so I used `../agentos/.venv/bin/python`. `services/tests/conftest.py` raises without a PG URL, and these tests need no DB, so I ran:

```
../agentos/.venv/bin/python -m pytest services/tests/test_externalsecrets_render.py -q -p no:cacheprovider --noconftest -o addopts=''
→ 48 passed
```

New tests:
- `test_eso_render_without_bundle_is_unchanged_from_head`: api/worker/bff/edge-gateway with ESO on, with no overlay and with each existing overlay (`values-local`, `values-dev-eks`, `values-perf`). It checks the stdout is byte-identical to the `HEAD` chart. The `values-local` case fails the same env-collision error before and after the change; only the template line number in the message differs, because the header grew.
- `test_external_gateway_eso_render_without_bundle_is_unchanged_from_head`: the same check for the external gateway.
- `test_prod_overlay_reads_one_bundle_per_release` (4 charts): bundle = chart name, keyPrefix = `/agentos/prod`, and every row maps to the exact expected key and property, including the `db` pair and the `s3` override.
- `test_prod_overlay_samples_read_the_exact_secret_and_property`: spot-checks `db.password`, `keycloak.admin_client_secret`, s3 flat in api and worker, `keycloak.client_secret_long_chau`, `bff.oidc_client_secret` and `edge-signing.public_key`.
- `test_external_gateway_prod_overlay_nests_servers_under_mcp_external`: the adapter key, every server's `app_key`/`app_secret`, and `client_id`.
- `test_path_override_reads_flat_and_wins_over_bundle`
- `test_bundle_refuses_a_name_gjson_would_misread` (cases `path=llm.v2` and `property=api*key`)
- `test_remote_ref_builder_is_the_same_in_every_chart`: the helper body is identical in all 5 charts.

I also checked by hand, before writing the tests: I rendered every chart × overlay with ESO on and off, before and after the change, and compared them with `cmp`. All were SAME, apart from the values the chart generates randomly in ESO-off mode.

## Red when reverted (done once, then restored)

1. I replaced the 5 `externalsecret.yaml` with `git show HEAD:<file>` while keeping the new values and overlays. Result: **9 failed, 39 passed**. The failures were all 4 `prod_overlay_reads_one_bundle_per_release` cases, `samples`, `external_gateway_prod…`, `path_override…` and both `bundle_refuses…` cases. After restoring: 48 passed.
2. I changed the dev branch of the helper in api to `| quote` the key. Result: **4 failed**: the 3 api `…unchanged_from_head` cases and the parity test. After restoring: 48 passed.

Secret scan on all lane files (`scripts/secret-scan.sh <paths>`): BLOCK=0 WARN=0 → CLEAN. I deleted the temporary files I made in `/tmp`.

## OPEN

1. **`services/tests/test_deploy_render_helm.py::test_prod_secrets_come_from_the_aws_secretsmanager_store`** (not my file) asserts `k.startswith("agentos/")`. With the new prod prefix it will go red. Change it to `k.startswith("/agentos/prod/")`, or better, assert the exact set `{"/agentos/prod/<chart>"} ∪ {"/agentos/prod/s3/agentos-prod" for api/worker}`. Its comment "SM names agentos/<path>" also needs updating. I could not run that module green right now: its fixture env lacks `PUBLIC_ROUTE_GATEWAY_REF`, which T-2's in-progress `helm-args.sh` now requires. That belongs to T-2.
2. **Leading slash + SecretStore prefix.** If DevOps' `SecretStore aws-secretsmanager` sets `spec.provider.aws.prefix`, ESO prepends it to `/agentos/prod/…` and the name breaks. Preflight or DevOps should confirm the store has no `prefix` (read-only `kubectl get secretstore -o yaml` on the jump). Lane T-2 / T-7.
3. **Runbook (R-2/R-8, T-6).** DB `username`/`password` must be copied from `/agentos/prod/agentos-infra/postgres` into the `db` object of **both** `/agentos/prod/agentos-api` and `/agentos/prod/agentos-worker`. Values shared by api and worker (redis, vault, browser-worker, keycloak admin, fptchat, edge-signing private key, llm, log-center) must be loaded into both bundles. `edge-signing.public_key` goes into the edge-gateway bundle.
4. **`extraData` in prod.** Conditional keys added with `externalSecrets.extraData` (`LLM_API_KEY_<TIER>`, …) follow the same rule: in bundle mode they read `<path>.<property>` from the release bundle. The runbook table should list any that prod turns on.
