# prod-readiness — stage 2 done (2026-11-17)

## T-6 overlay + helm-args (R-4, R-5)
- New `infra/helm/<chart>/values-prod-eks.yaml` × 8 (api, worker, bff, edge-gateway, ui-v2, mcp-gateway, mcp-external-gateway, public-route).
- `scripts/deploy/lib/helm-args.sh`: `helm_args_check $HELM_ARGS_CHARTS` (validate env once), `helm_command template|upgrade <chart>` → `HELM_CMD` array (same argv, verb differs). `HELM_ARGS_CHARTS` = deploy order; release = chart name; `-n` included (agentos / agentos-external).
- Env contract (all required): PROD_ECR_PREFIX, IMAGE_TAG, PROD_HOST, AGENTOS_KEYCLOAK_ISSUER, AGENTOS_KEYCLOAK_JWKS_URL, PROD_KEYCLOAK_ROPC_CLIENT_ID, AGENTOS_TEMPORAL_HOST, AGENTOS_S3_{ENDPOINT,EXTERNAL_URL,BUCKET,REGION,ADDRESSING_STYLE}, PROD_DB_{HOST,NAME,DIRECT_HOST}, PROD_LLM_BASE_URL, PROD_OTEL_ENDPOINT, PROD_FPTCHAT_ESCALATION_{GROUP,EMAIL}, PROD_LOG_CENTER_INDEX_PREFIX, PROD_EGRESS_{LLM,OIDC,S3,HTTPS,MCP} (`CIDR:PORT[,…]`, no /0), PROD_MCP_GATEWAY_VALUES, PROD_MCP_EXTERNAL_GATEWAY_VALUES, PROD_OIDC_JWKS_FILE. Optional: TRUST_PROXY_HOPS, PUBLIC_ROUTE_GATEWAY_REF, OUTPUT_DIR.
- `render-helm.sh` rewritten on the lib (8 charts; G4 also rejects REPLACE-ME). NetworkPolicy `networkPolicy.egressCidrs` hook in api/worker/bff (refuses /0). nodeSelector/tolerations hooks added to mcp-external-gateway adapter + egress-proxy.
- `install-all.sh` dead key removed; superseded headers on values-prod-selfhost.example.yaml ×2 + values-fpt-cloud.yaml.

## T-7 migrate tool (R-9)
- `scripts/data/_mirror_guard.py` (new): cluster guard (kubectl config view --minify, typed confirm / `--confirm-target`), overwrite guard (DB: user_domain_assignments/runs/audit_events; objects: foreign objects without mirror-sha256), `--create-bucket` only.
- Flags: `--target-context --kubeconfig --state-dir --confirm-target --allow-nonempty-target`; objects: `--source-region --target-region --target-prefix --create-bucket --source-local-port`, `--source-endpoint-env` optional. Streaming copy + sha256 + resume.
- Behaviour change on dev: missing bucket now needs `--create-bucket`.

## T-8a promote (R-6)
- `scripts/deploy/promote-images.sh` `--plan|--resolve|--apply`; crane (v0.22.1 verified on GitHub releases 2026-11-17); per-registry login into temp DOCKER_CONFIG; digest verify; IMMUTABLE conflict detect. Temporal/OTel images to add via `IMAGES` once DevOps pins tags.

## Gate (orchestrator re-run)
- 229 passed (stage 1+2 suites, --noconftest). 3 errors = PG-fixture tests in test_mcp_external_chart.py (need conftest+PG) → run in stage 4 with PG, plus 9 PG tests of test_ci_to_eks_mirror.py.

## Gaps → ledger
- agentos-mcp-gateway chart has no NetworkPolicy (egress unrestricted).
- api ConfigMap duplicates AGENTOS_DB_POOL_MAX_SIZE on dev (pre-existing).
