# prod-readiness — stage 1 done (2026-11-17)

## T-1 S3 (R-1, R-2)
- `config_infra.get_s3_region()` (`AGENTOS_S3_REGION`, default us-east-1), `get_s3_addressing_style()` (`AGENTOS_S3_ADDRESSING_STYLE`, unset=None), `assert_no_dev_s3_fallback(...)`; `config_fallback.DEV_S3_ENDPOINT/DEV_S3_ACCESS_KEY`.
- `s3_client.get_s3_client_for(region=None, addressing_style=…)`; presign built through it; `kb_faq_golden_source` uses it.
- Boot guard: `services/runtime/store_boot.assert_boot_config()` first in `store_with_retry` (api + worker + kb_reingest).
- Tests: `test_s3_region_and_prod_boot_guard.py` (14).

## T-2 ExternalSecret (R-3)
- ES for api, worker, bff (new), edge-gateway (new), mcp-external-gateway (new); target `{release}-secret`; Vault paths `<keyPrefix>/{db,redis,vault,browser-worker,keycloak,fptchat,edge-signing,s3,llm,log-center,bff,edge-gateway,mcp-external}`; property list in agent report (orchestrator log).
- Values: `externalSecrets.{useExternalSecrets,storeName,storeKind,keyPrefix,refreshInterval,db.{host,port,name,directHost,directPort},keycloakChains,extraData}`; `db.host/name/directHost` required under ESO; render fails if an ESO-owned key is also in `.Values.env`.
- Plain Secrets of bff/edge/mcp-external gated off under ESO. `externalsecret-minio.yaml` deleted; one S3 path `s3`. `minio.ingress.enabled` (default true) gates minio-ingress + minio-external-svc.
- Keycloak admin secret property `admin_client_secret`; dead `AGENTOS_KEYCLOAK_CLIENT_SECRET` removed (still written by `install-all.sh:239`).
- Tests: `test_externalsecrets_render.py` (23).

## T-3 probes/PDB (R-11)
- ui-v2 readiness/liveness on `/config.js` (values `probes`), `pdb` values; new `pdb.yaml` in ui-v2, bff, edge (`(.Values.pdb).enabled`). PDB needs replicaCount ≥ 2.
- Tests: `test_probes_pdb_render.py` (11).

## T-4 Keycloak (R-10)
- `agentos-web` removed from `provision_ain_realm.py` (stop managing, not delete); `_chain_groups.HUMAN_CLIENTS = (agentos-bff, rai-cowork)`; `verify-pkce-login.py --issuer/--app-host/--me-path`; mcp-external scope already supports `--allow-realm`.
- Tests: 59 pass across keycloak test files.

## T-5 probes (R-8)
- `infra/helm/agentos-public-route/probes.yaml` (25 probes, `live_status`), render test loads it.

## Gate (orchestrator re-run)
- 168 passed; 2 expected reds `test_helm_secret_placeholder_guard.py::test_the_external_secrets_path_renders[api|worker]` (needs `externalSecrets.db.*`) → stage 2.
- Pre-existing reds on clean `ci` (proved): `test_config_owner_split_4p.py` ×2 → ledger.

## For stage 2
- Overlay must set `externalSecrets.useExternalSecrets=true`, db values, `env.AGENTOS_BFF_REDIS_URL: null`, `minio.ingress.enabled=false`, `replicaCount ≥ 2` with `pdb.enabled`, `AGENTOS_S3_REGION`/`AGENTOS_S3_ADDRESSING_STYLE`, `AGENTOS_ENVIRONMENT=production`.
- Remove dead key line in `install-all.sh:239`.
