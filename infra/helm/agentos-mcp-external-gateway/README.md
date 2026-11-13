# agentos-mcp-external-gateway

The only way AgentOS reaches vendor SaaS that has an official API (Meta, TikTok Shop, TikTok
Ads, Zalo OA, ...). Spec: [`docs/specs/mcp-external-gateway.html`](../../../docs/specs/mcp-external-gateway.html).
FRT internal systems do **not** go here; they go through aegis (ADR-0095). Sites with no API
go through Cowork.

```
worker (ns agentos) ──JWT aud=agentos-mcp-external-gateway──► gateway :4000 (agentgateway v1.6.0, jwtAuth strict)
   ──bearer──► vendor-rest adapter :8000 (profile data, no vendor code) ──CONNECT──► egress proxy :3128
   ──FQDN allow-list, TCP 443 public IPs only──► vendor API
```

Release `agentos-mcp-external-gateway`, namespace **`agentos-external`** (fixed). It is a
separate release from `agentos-mcp-gateway`: separate namespace, ConfigMaps, ServiceAccounts.

## What the chart renders

| Object | Template | Notes |
|---|---|---|
| Gateway (agentgateway-standalone subchart) | `values.yaml` `agentgateway-standalone.*` | ClusterIP only, no Ingress; JWT strict against `gatewayJwks`; `localRateLimit` |
| vendor-rest adapter | `templates/adapter.yaml` | Image built from `connectors/agentos-mcps-template/servers/vendor-rest/`; profiles + catalogs from `data/` (committed copy, below) |
| Egress proxy | `templates/egress-proxy.yaml` | agentgateway CONNECT route mode (spike AD-T2-1); routes = `egressProxy.allowList`, anything else ⇒ 404 |
| In-zone vendor mock | `templates/vendor-mock.yaml` | kind/ci only (`vendorMock.enabled`); `files/vendor_mock.py`; no egress |
| NetworkPolicies | `templates/networkpolicy.yaml` | see below |
| Guard | `templates/guard.yaml` | refuses to render on missing data, `passthrough`, missing audience, non-`SAMPLE-` sample secrets, sample secrets outside `ci` |
| Monitoring | `templates/monitoring.yaml`, `templates/prometheusrule.yaml` | PodMonitor only where the CRD is served; 5 egress alerts (`files/prometheus-rules*.yaml`, `promtool test rules`) |
| Identity | `templates/identity.yaml` | ServiceAccounts with `automountServiceAccountToken: false` (no RBAC), the gateway→adapter key Secret, the JWKS ConfigMap |

## Values

`values.yaml` ships **no environment data**: no vendor URL, no allow-listed host, no issuer,
no target, no credential. An environment needs two overlays:

1. **Data half**, rendered from the registry (`mcp_endpoints` rows with `zone='external'`):
   `scripts/render_external_gateway_values.py --env <ci|uat|prod>`. It sets `environment`,
   `egressProxy.allowList`, `adapter.servers`, `adapter.baseUrls` and the gateway targets.
   It exits 2 when a profile dials a host missing from the allow-list, when the allow-list
   holds a host no active profile dials, or when a target name differs from its server key.
2. **Environment half**: issuer, audience, gateway RBAC, images, `adapter.appCredentials`
   (an existing GitOps Secret with `<server_key>.app_key` / `.app_secret`; never in values).

Key values: `environment`, `gatewayJwks` (`--set-file`; the zone has no route to Keycloak),
`callers` (namespace + pod labels allowed to call the gateway), `adapter.*`,
`egressProxy.allowList`, `vendorMock.enabled`, `imagePullSecrets` (adapter/proxy/mock pods;
the gateway takes `agentgateway-standalone.imagePullSecrets`), `dns.*` (cluster DNS the
default-deny admits), `monitoring.*`, `agentgateway-standalone.*`.

The CI environment half is [`values-ci.example.yaml`](values-ci.example.yaml) (DevOps copies
it to GitOps as `values.ci.yaml`; `services/tests/test_ext_chart_data.py` renders it).

## Chart data (`data/`)

Helm reads only files inside the chart, so `data/` is a **committed copy** (TD-2080) of
`services/runtime/workforce_seed/vendor_profiles/` → `data/profiles/`,
`tools/mcp_mock/fixtures/<key>.json` (every profile key) → `data/catalogs/`, and
`connectors/agentos-mcps-template/servers/vendor-rest/tests/fake_vendor.py` →
`data/fake_vendor.py`. Edit the sources, then run
`python3 scripts/sync_external_gateway_chart_data.py`; `--check` (in
`test_ext_chart_data.py`) fails on drift, a missing or extra file, or a symlink. A plain
`helm template` works from a fresh clone; no pre-render step.

## NetworkPolicies (plain `networking.k8s.io/v1`)

- `default-deny-all` for every pod in the namespace (ingress + egress).
- `allow-dns-kube-dns-only`: UDP/TCP to the kube-dns pods on `dns.kubeDns.ports` (53; CI
  also 8053, CoreDNS's container port after the Service DNAT), plus UDP/TCP 53 to each
  `dns.nodeLocal.addresses` /32 (a hostNetwork node-local DNS cache; CI `169.254.20.10`,
  `100.64.0.10`). The guard refuses a CIDR there (TD-2082).
- `gateway`: ingress only from the worker (`callers`), egress only to the adapter.
- `adapter`: ingress only from the gateway, egress only to the proxy (+ the mock on ci).
- `egress-proxy`: ingress only from the adapter, egress only TCP 443 to public IPs (private,
  CGNAT, link-local, metadata, reserved, NAT64 ranges excluded).
- `vendor-mock`: ingress only from the adapter, no egress.

The worker needs the matching egress rule to pod `:4000`, role gateway, in ns
`agentos-external` (`infra/helm/agentos-worker/values-local.yaml`). The api has **no** rule to
this zone.

**CNI requirement.** These policies only hold where the CNI enforces them. kindnet enforces
them on kind (measured in the T-2 spike); its node-local API gap is kind-only. On CI/UAT/prod
the cluster must run a policy-enforcing CNI (Calico or Cilium). DevOps confirms with
`kubectl get pods -n kube-system -o name | grep -Ei 'calico|cilium'`. Acceptance: probes
A10/P3/P4 of `docs/_handoff/mcp-external-gateway-spike.md` must be BLOCKED.

## Install (not wired for dev EKS yet)

The kind sandbox that `install-all.sh` (steps 10e/10f) and `deploy-fast.sh mcp-external-gateway`
used to install this zone on was removed 2026-10-30 (GitLab #1579); on dev EKS the zone is not
deployed yet (spec dev-env-eks, TD-2310 = GitLab #1550). Until it is, only the manual path
below applies — a sketch for the port (images built in-cluster, `pullPolicy` overridden),
not a tested command:

```bash
curl -s "$DEV_EKS_OIDC_ISSUER/protocol/openid-connect/certs" > jwks.json   # the CI realm
helm dependency build infra/helm/agentos-mcp-external-gateway
helm --kube-context eks-agentos-dev upgrade --install agentos-mcp-external-gateway \
  infra/helm/agentos-mcp-external-gateway -n agentos-external --create-namespace \
  -f infra/helm/agentos-mcp-external-gateway/values.yaml \
  -f infra/helm/agentos-mcp-external-gateway/values-local.yaml \
  --set-file gatewayJwks=jwks.json
```

`values-local.yaml` data half is rendered from `registry-local.json` and pinned by
`services/tests/test_mcp_external_chart.py`; edit the registry and re-render, never by hand.
On kind every URL a ci profile dials is the in-zone mock; no real vendor is called.

## Install on CI / UAT / prod (DevOps)

**Deploy CI:** step-by-step runbook (Vietnamese, commands + checks + rollback):
[`docs/devops-deployment/ci-mcp-external-deploy-steps.md`](../../../docs/devops-deployment/ci-mcp-external-deploy-steps.md).

1. Confirm the CNI (above).
2. Render the data half from that environment's registry and install the release in ns
   `agentos-external` with the environment overlay + `--set-file gatewayJwks=<realm certs>`.
3. App credentials: create the GitOps Secret named by `adapter.appCredentials.existingSecret`.
4. Worker: set `AGENTOS_MCP_EXTERNAL_GATEWAY_URL=http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp`
   and the worker egress rule in `env.ci`; the api gets the same URL (it only writes it into
   the zone=external server row). See TD-2076.
5. Keycloak: client scope `agentos-mcp-external-gateway`, OPTIONAL on the runtime clients.
   `infra/keycloak/provision-mcp-external-scope.py` runs on any realm (`--plan`/`--apply`;
   `KC_URL` + master-admin creds on env/stdin, `--allow-realm` beyond ain-dev; no URL = kind).
   Applied on CI `ain-dev` 2026-10-26 (TD-2083).

What Ban công nghệ must provide per vendor (app, scopes, redirect URIs, sandbox): the
checklist "Yêu cầu chuẩn bị cho Ban công nghệ" in the spec §Design.

## Vendor profile seed

Profiles are data: `services/runtime/workforce_seed/vendor_profiles/*.json` (schema
`contracts/schemas/vendor-profile.schema.json`). The api seeds them at boot
(`_app_bootstrap.seed_vendor_profiles`): seed-owned rows are upgraded, rows edited by an admin
(`PUT /admin/vendor-profiles/{key}` or Portal "Hồ sơ hãng ngoài") are kept and reported as
drift, retired rows stay retired. The adapter reads the copies in `data/profiles/`; the two
sources are TD-2065. Adding a vendor = a profile + a catalog + a registry row; no code.
