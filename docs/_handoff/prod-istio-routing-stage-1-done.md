# prod-istio-routing — stage 1 done (2026-11-17)

## Files
- T-1/T-5: `infra/helm/agentos-public-route/**` (Gateway optional + one VS, routes #0–#8), `services/tests/test_public_route_render.py` (25 probes, order, timeout), `scripts/deploy/render-helm.sh` (+chart, `PUBLIC_ROUTE_GATEWAY_REF`), `services/tests/test_deploy_render_helm.py` (CHARTS +1).
- T-2: `infra/helm/agentos-{api,bff,edge-gateway}/{templates/networkpolicy.yaml,values.yaml}` — `networkPolicy.ingressControllerPodLabels` (AND with namespaceSelector; empty ⇒ byte-identical render).
- T-3: BFF `configParse.ts` `parseTrustProxy`, `config.ts`, new `clientIp.ts` `trustProxyOption` (hop fn `(_a,hop)=>hop<hops`; Fastify 5 numeric trustProxy is fail-closed), `server.ts`; tests `trustProxy.test.ts`, `loginGuard.test.ts`. API `config_infra.get_trust_proxy_hops()` (`AGENTOS_TRUST_PROXY_HOPS`), `routes_auth.client_ip_from_forwarded`; test `test_auth_client_ip_forwarded.py`. Unset ⇒ old behaviour.
- T-4: `infra/docker/ui-v2-nginx.conf` (`location /api/` removed), `ui-entrypoint.sh`, `agentos-ui-v2` chart (`endpoints.apiUpstream`/`AGENTOS_API_UPSTREAM` removed).
- T-7 manifest: `infra/k8s/local/cowork-updates.yaml` upstream swappable by install-all sed anchors; https upstream gets `proxy_ssl_*`.

## Contracts
- BFF→core audit body unchanged `{username,outcome,client_ip,user_agent}`; only `request.ip` value changes when hops set.
- Deny routes (`directResponse`) carry no timeout; every forwarding route `timeout: 0s` (orchestrator change after agent A).

## Gates (orchestrator re-ran)
- pytest `--noconftest` (conftest needs PG URL): 59 passed (render 33 + deploy-render 10 + client-ip 16).
- BFF vitest trustProxy+loginGuard 24 passed; agent: `npm run check` 312 passed.
- helm lint all touched charts clean (agents).

## Open for stage 2/3
- VS name `agentos-public` already exists on dev (kubectl-applied) → delete/adopt before helm install.
- Dev uses DevOps Gateway (`gateway.create=false`, ref `istio-system/istio-external-gateway`).
- Hop counts (`AGENTOS_BFF_TRUST_PROXY_HOPS`, `AGENTOS_TRUST_PROXY_HOPS`) to measure on dev E2E (Cloudflare → ALB → Envoy).
- `render-helm.sh:153` `endpoints.apiUpstream` leftover; docs `agentos-v3-environment.{html,md}` mention `AGENTOS_API_UPSTREAM` (T-10).
- Not verified: `nginx -t` (docker down), CA bundle path in nginx-unprivileged, Istio acceptance of the VS (no istioctl).
