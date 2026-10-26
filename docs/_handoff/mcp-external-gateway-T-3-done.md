# mcp-external-gateway — T-3 done (EB-chart, Stage B) · 2026-10-25

> Owner KhoiPD@fpt.com · Spec `docs/specs/mcp-external-gateway.html` (T-3 row ✅, §Design AD-T3-1)
> · Also covers T-5 integration requests 3 (adapter args, gateway→adapter auth, header
> forwarding) and 4 (in-zone vendor mock). **Not committed.** The release is **left installed** on
> kind for Stage D. Kind work ran under `/private/tmp/claude-501/kind-agentos-lock` with
> `--context kind-agentos` only. The lock has been released.

## Harness location (§13.1)
- **Components:** Security (namespace + NetworkPolicy + egress proxy + no SA token, R-1..R-4), Tool (one generic adapter fed by data, R-13), Governance (per-target/per-tool CEL RBAC, R-4).
- **Templates:**
  - `infra/helm/agentos-mcp-gateway` (subchart pin, `guard.yaml` style, values / values-local split);
  - the T-2 spike manifests `infra/kind/spike-external-egress/*` (proxy config and policy shapes, unchanged);
  - `scripts/import_mcp_endpoints.py` (the store door, reused via `_open_store`).
- **Canonical paths reused:**
  - `mcp_endpoints.render_gateway_values` (the allow-list) and `vendor_profiles.profile_host_gaps`;
  - the vendor-rest image and its CLI (T-5);
  - `fake_vendor.FakeVendor` (the mock, not rewritten);
  - the agentgateway v1.6.0 image (gateway and proxy).

## Files
New:
- `infra/helm/agentos-mcp-external-gateway/` contains:
  - chart files: `Chart.yaml`, `Chart.lock`, `charts/agentgateway-standalone-v1.6.0.tgz` (byte-identical to the internal chart's tgz), `.helmignore`;
  - values: `values.yaml` (no defaults), `values-local.yaml` (kind/ci overlay), `registry-local.json` (the kind `mcp_endpoints` rows, which are data);
  - `files/vendor_mock.py`;
  - symlinks `data/profiles` → `services/runtime/workforce_seed/vendor_profiles`, `data/catalogs` → `tools/mcp_mock/fixtures`, `data/fake_vendor.py` → `connectors/agentos-mcps-template/servers/vendor-rest/tests/fake_vendor.py`;
  - `templates/`: `_helpers.tpl`, `guard.yaml`, `identity.yaml` (ServiceAccounts, adapter-key Secret, SAMPLE app-cred Secret, JWKS ConfigMap), `adapter.yaml`, `egress-proxy.yaml`, `vendor-mock.yaml`, `networkpolicy.yaml`.
- `scripts/render_external_gateway_values.py`: the registry → values data overlay (`--env ci|uat|prod`).
- `services/tests/test_mcp_external_chart.py` (377 LOC).

Edited:
- `scripts/deploy-fast.sh`: new target `mcp-external-gateway` (not part of `all`). The `agentops` / context / ns guard now also covers `EXT_NS=agentos-external`.
- `infra/helm/bootstrap/install-all.sh`: step 10e.
- Spec: T-3 row and AD-T3-1 only.

## Contracts / shapes
- **Objects:** release `agentos-mcp-external-gateway`, ns `agentos-external` (all 26 objects; nothing in `agentos`).
- **Services (ClusterIP):**
  - `agentos-mcp-external-gateway:80→4000` (MCP `/mcp`, `prefixMode: always`, tools `<server_key>_<tool>`);
  - `agentos-mcp-ext-adapter:8000` (`/<key>/mcp`);
  - `agentos-mcp-ext-proxy:3128` (CONNECT);
  - `vendor-mock:8000` (ci only).
- **Gateway URL for T-10:** `AGENTOS_MCP_EXTERNAL_GATEWAY_URL=http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp`.
- **Labels:** policies key on `agentos.io/ext-role` ∈ gateway | adapter | egress-proxy | vendor-mock. Services select `app` (gateway: the subchart labels), so a probe pod that borrows a role label never becomes an endpoint.
- **NetworkPolicy chain:**
  - default-deny for the whole zone, plus DNS to kube-dns only;
  - worker (`ns agentos`, `app: agentos-worker`) → gateway :4000 → adapter :8000 → proxy :3128 → `0.0.0.0/0`/`::/0` TCP 443, except `10/8 172.16/12 192.168/16 169.254/16 127/8 ::1 fc00::/7 fe80::/10`;
  - (ci) adapter → vendor-mock :8000; the mock has no egress.
- **Gateway auth:**
  - `jwtAuth` strict, issuer = the realm, audience `agentos-mcp-external-gateway` (the guard refuses `agentos-api`);
  - `jwks: {file: /var/run/ext-gateway/jwks/jwks.json}`, taken from `--set-file gatewayJwks=<realm certs JSON>`.
- **Gateway → adapter:** `backendAuth.key.value.file=/var/run/ext-gateway/adapter-key/key` (Secret `agentos-mcp-ext-adapter-key`, generated once, kept via `lookup`). The guard refuses `passthrough` and any target host other than `http://agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000/<name>/mcp`.
- **Header forwarding (verified):** agentgateway v1.6.0 forwards the client's `X-Vendor-Token`, `X-Vendor-Account` and `X-AgentOS-Tenant` to the adapter unchanged, and replaces `Authorization` with the backend key. Measured with a local docker trio (same images, same config shape, a local test JWKS):
  - no JWT ⇒ 401;
  - wrong audience ⇒ 401 `InvalidAudience`;
  - valid token ⇒ `tools/list` 5 tools and `tools/call meta-pages_list_comments` 200 (mock `/__stats` 1);
  - without `X-Vendor-Token` ⇒ the tool error "thiếu X-Vendor-Token";
  - the token never appeared in the adapter log.
- **Adapter args:**
  - `--profiles-dir/--catalog-dir` (ConfigMaps `agentos-mcp-ext-adapter-{profiles,catalogs}`, built from `adapter.servers` via the data symlinks);
  - `--environment`;
  - `--allowed-hosts` = `egressProxy.allowList` (+ the mock host when the mock is on);
  - `--egress-proxy=http://agentos-mcp-ext-proxy.agentos-external.svc.cluster.local:3128`;
  - `--app-credentials-dir` (Secret items `<key>.app_key|app_secret` → `<key>/app_key|app_secret`);
  - `--base-url key=url` from `adapter.baseUrls`.
- **Render overlay** (`render_overlay(conn, env)`) returns `environment`, `egressProxy.allowList` (= `egress_allow_list`), `adapter.servers`, `adapter.baseUrls`, and the gateway `targets`. It raises `RenderRefused` in three cases:
  - `profile_host_gaps` is non-empty;
  - `gateway_target ≠ server_key`;
  - no external target resolves.
  The CLI exits with 2 on a refusal.
- **Vendor mock:**
  - `/<key>/<vendor path>` = `FakeVendor.answer`;
  - `GET /__stats` returns `{key: requests}`;
  - `PUT /__modes` takes `{key: {tool: mode}}`;
  - `GET /healthz`.
- **RBAC (values-local):**
  - `platform.admin` (catalog refresh);
  - one runtime rule per target: `mcp.tool.target == "<key>" && mcp.tool.name in [<catalog tools>] && jwt.azp in [runtime clients]`. The hidden `oauth_*` tools are therefore never visible to the runtime (test-pinned).

## Kind evidence (commands + output in the scratchpad; summary)
| Check | Result |
|---|---|
| Pods Ready | gateway, adapter, proxy and vendor-mock are 1/1 Running. Helm rev 5. `deploy-fast.sh mcp-external-gateway` ✓ |
| `helm lint` / `kubectl apply --dry-run=server` | 0 failed (INFO: icon) / 26 objects "(server dry run)", no error |
| Worker → gateway | Worker egress as deployed today ⇒ **timeout** (the worker chart has no rule; T-10). With the T-10 rule applied temporarily (`t3-tmp-worker-to-external-gateway`, deleted after): CONNECTED. MCP with no JWT ⇒ `401 no bearer token`. Forged JWT with the realm's real kid ⇒ `401 InvalidSignature`, which proves the JWKS file is loaded |
| Other callers | agentos-api, agentos-bff, a pod in ns `default`, a pod in `agentos-external` with no role ⇒ all **timeout** |
| Gateway serves tools from the mock vendors | From a gateway-role probe pod through the real adapter: `tools/list` ok for all 6 (meta-pages 5, meta-instagram 3, meta-whatsapp 3, tiktok-shop 3, tiktok-ads 3, zalo-oa 3). `tools/call meta-pages.list_comments` and `tiktok-shop.list_orders` (HMAC with SAMPLE app creds) ⇒ 200 with mock data. Mock `/__stats` meta-pages 1, tiktok-shop 1. The gateway hop with a realm token is **not** proven in-cluster: no runtime token carries the new audience yet (request 2). The same config shape is proven in local docker (above) |
| Isolation | The real adapter pod, the real mock pod, and probe pods for the gateway, egress-proxy and no-role roles were each tested against `agentos-mcp-gateway.agentos:80`, `agentos-api`, `postgres-postgresql.agentos-infra:5432`, `keycloak.agentos-infra:80`, `169.254.169.254:80` and `10.0.0.1:443`: **all BLOCKED (timeout)**. Direct `api.github.com:443` / `graph.facebook.com:443` from the adapter ⇒ BLOCKED. Only the proxy role reaches public :443 |
| Non-allow-listed host refused at the proxy | From the adapter: CONNECT `example.com:443` ⇒ **404**. CONNECT `postgres…agentos-infra:5432` and `169.254.169.254:80` ⇒ 404. Allow-listed `graph.facebook.com:443` ⇒ 200 (tunnel only; no HTTP request sent). `graph.facebook.com:80` ⇒ timeout (proxy NetworkPolicy allows 443 only). The proxy access log shows `route not found … status=404` per refusal |
| Internal gateway unchanged | Before and after: helm rev 8, Deployment generation 8, `checksum/config` 8e07586c…, ConfigMap sha256 0668bcda…, same pod (age 7h40m). The `agentos`/`agentos-infra` NetworkPolicy lists are identical. The only change is the 6 new policies in `agentos-external` |
| Refusals | `KUBE_CONTEXT=kind-ho-agentops` and `APP_NAMESPACE=ho-agentops` ⇒ deploy-fast exits 1 ("refusing to run … agentops") |

Known kind gap (AD-T2-2) still applies: the node-local k8s API is not policed. Compensated: every pod uses a chart ServiceAccount with `automountServiceAccountToken: false`, and there is no RBAC object.

## Tests
- `services/tests/test_mcp_external_chart.py` (PG :5434, `-n 0`): **34 passed**. It covers:
  - zone shape (ns, SA, no token, no RBAC, hardened containers, ClusterIP);
  - no defaults;
  - the exact NetworkPolicy chain (with and without the mock);
  - allow-list → proxy routes and adapter args;
  - 19 guard refusals, plus wrong namespace, plus 3 JWKS refusals;
  - values-local data == render of `registry-local.json` on PG, per-tool RBAC == catalog, and render refusals;
  - the vendor mock (routing, 404, stats, modes).
- **Red when reverted:** 7/7 mutations went red (passthrough guard, SA token, proxy port 443, metadata except, audience guard, proxy allow-list source, render allow-list). One real bug was found and fixed: a `jwks` map that carried both `file` and `url` passed the guard.
- Neighbours on PG: `test_helm_secret_placeholder_guard`, `test_mcp_mock_catalog`, `test_ext_t4_endpoint_zone` plus mine = 268 passed.
- Ruff (line 100) clean. `secret-scan.sh` on every file I touched: CLEAN (INFO=2, the SAMPLE placeholders). `legacy_name_gate.py --staged <my files>`: 0.

## Verified versions
- agentgateway-standalone chart **v1.6.0** (`helm show chart oci://cr.agentgateway.dev/charts/agentgateway-standalone` ⇒ 1.6.0; `helm dependency build` digest `sha256:08b78d4e…`, same tgz as the internal chart). Image `cr.agentgateway.dev/agentgateway:v1.6.0`.
- Context7 `/websites/agentgateway_dev`: `backendAuth.key.value.file` (per-target key from a file), per-target backendAuth (not `requestHeaderModifier`), JWT inline/local JWKS. `jwks.file` for standalone was verified by running it.
- helm v4.1.4 (follows chart symlinks, logs INFO) · kind node v1.35.0 · vendor-rest image built from the current worktree (mcp 2.3.0 / httpx2 2.16.0 per T-5). Note: the base image is amd64 and runs emulated on the arm64 kind node, as `mcp-mock` already does.

## Decisions
AD-T3-1 (a)–(i) in the spec. The ones to know:
- The JWKS comes from a file, because the zone has no egress to Keycloak (R-3).
- On the gateway→adapter hop, the static key only satisfies the SDK. The real authorisation of that hop is the NetworkPolicy.
- Data reaches the chart through symlinks, so it has a single source.
- The mock is FakeVendor itself.
- `acme-social` is out of the kind overlay for now (request 3).

## Integration requests
1. **T-10 (worker chart + hub):**
   - add to `infra/helm/agentos-worker/values-local.yaml` `networkPolicy.extraEgress`:
     ```yaml
     - to:
         - namespaceSelector: { matchLabels: { kubernetes.io/metadata.name: agentos-external } }
           podSelector: { matchLabels: { agentos.io/ext-role: gateway } }
       ports: [{ protocol: TCP, port: 4000 }]
     ```
     The same rule is needed in env.ci and prod. Without it the worker times out (measured);
   - set `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` as above;
   - the hub sends `X-Vendor-Token`, `X-Vendor-Account` and `X-AgentOS-Tenant` (forwarded as-is, verified) and the idempotency `_meta`.
2. **T-10 / T-12 (Keycloak realm, `infra/keycloak/*`):** runtime client tokens (`agentos-runtime-fptshop`, `agentos-runtime-long_chau`) and the admin catalog-refresh token need the audience **`agentos-mcp-external-gateway`** (an audience mapper). Until then every in-cluster call is 401 by design, and the gateway hop with a realm token stays unproven on kind.
3. **EB-oauth (owner of `vendor-rest/` + the OAuth flow):**
   - (a) `synthetic/acme-social.json` OAuth URLs point at `acme-social-oauth.agentos-external.svc.cluster.local`, which is not a Service, so the adapter (`vr_oauth._check_token_hosts`) refuses to start. Change them to `http://vendor-mock.agentos-external.svc.cluster.local:8000/acme-social/oauth/...`. Then the T-3 owner (or Stage D) adds the `acme-social` row back to `registry-local.json` and re-renders `values-local.yaml` (the test fails until the two match).
   - (b) On kind the ci token URLs of meta-* and tiktok-shop are real hosts (`graph.facebook.com`, `auth.tiktok-shops.com`). An OAuth exchange from kind would leave through the proxy to the real vendor. Decide a kind-only override (as `--base-url` does for API calls), or ci profiles → mock.
   - (c) The vendor mock has no OAuth routes. FakeVendor serves only the profile `tools` paths, so OAuth E2E against the mock needs `vendor_http` entries for the token endpoints.
4. **T-11:** `templates/prometheusrule.yaml` belongs in this chart dir (agreed in the spec T-11 row). A per-target `localRateLimit` can sit on each target in the render (`render_external_gateway_values.gateway_target`).
5. **T-12:** reuse the probes:
   - `netprobe.py`: TCP/CONNECT probes via `kubectl exec -i … python - < probe`;
   - role-labelled probe pods, which are safe because Services select `app`.
   Keep A10 (k8s API) as the kind exception. Run the gateway hop with a real runtime token once request 2 lands.
6. **Orchestrator:**
   - (a) the T-2 request to update the §Design tech table rows "Egress proxy (FQDN)" and "CNI…" is still open; I only touched T-3 and AD-T3-1;
   - (b) ledger candidates:
     - the adapter SDK accepts any bearer (the hop is protected only by NetworkPolicy), so `agentos_mcp_sdk` could verify a configured key;
     - JWKS rotation requires re-running the deploy step;
     - the vendor-rest base image is amd64-only (emulated on arm64 kind).
