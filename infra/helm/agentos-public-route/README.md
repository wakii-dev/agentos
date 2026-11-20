# agentos-public-route

Public entry of AgentOS on Istio (spec `docs/specs/prod-istio-routing.html`, T-1):
Cloudflare (TLS) → ALB → Istio external gateway (HTTP :80) → **one** VirtualService →
the AgentOS Services. No ingress-nginx.

## What it renders

| Object | When | Notes |
|---|---|---|
| `Gateway` `agentos-public` | `gateway.create=true` (default) | `selector: {istio: external-gateway}`, host = `host`, HTTP :80 |
| `VirtualService` `agentos-public` | always | binds to the own Gateway, or to `gateway.ref` when `create=false` |

Routes, evaluated in order (first match wins; no route sets `timeout` — Istio's default is no total ceiling; deny routes answer directly):

| # | Match | Action |
|---|---|---|
| 0 | regex `(?i).*%(2f\|5c).*` | 400 (encoded `/` `\` are not decoded by BASE normalization) |
| 1 | regex `(?i)/+api/+(metrics\|internal/+bff)(/.*)?` | 403 |
| 2 | regex `(?i)/+bff/+metrics(/.*)?` | 403 |
| 3 | prefix `/api/`, exact `/api` | rewrite → `/`, `agentos-api:8000` |
| 4 | prefix `/healthz` | `agentos-api:8000` |
| 5 | prefix `/bff/`, exact `/bff` | rewrite → `/`, `agentos-bff:8081` |
| 6 | prefix `/edge/` | `agentos-edge-gateway:8080`, no rewrite |
| 7 | prefix `/cowork/updates` (`backends.coworkUpdates.enabled`) | `cowork-updates:80` |
| 8 | prefix `/` | `agentos-ui-v2:80` |

All routes of the host live in this one VirtualService on purpose: Istio merges several
VirtualServices for one host in an undefined order, so a deny rule elsewhere could land
after the catch-all.

## Values

- `host` — **required**, the environment's public host (render fails without it).
- `gateway.create` / `gateway.selector` / `gateway.port` — own Gateway.
- `gateway.ref` — `<namespace>/<name>` of a Gateway someone else owns; required when
  `create=false`. Never create a Gateway for a host another Gateway already serves on the
  same pods/port (conflict).
- `backends.*` — Service name + port per backend (namespace = release namespace).

## Environments

- **Dev EKS** — `values-dev-eks.yaml`: `gateway.create=false`, `ref:
  istio-system/istio-external-gateway` (DevOps' Gateway already lists the dev host).
  `infra/helm/bootstrap/install-all.sh` step 10c calls
  `scripts/lib/dev-eks.sh::dev_eks_public_route`, which — only when that Gateway lists
  `$DEV_EKS_HOST` (an API error other than NotFound fails the run) — runs
  `helm upgrade --install agentos-public-route … -n agentos -f values.yaml -f values-dev-eks.yaml
  --set-string host=$DEV_EKS_HOST`, then deletes the pre-T-6 kubectl-applied objects from the
  `ingress-nginx` namespace (`VirtualService agentos-public` → nginx, `agentos-public-s3`,
  `Gateway agentos-public-extra`; only objects without `app.kubernetes.io/managed-by: Helm`).
  `s3.<host>` keeps its own Gateway `agentos-public-extra` + VS `agentos-public-s3`, now in
  `agentos` and routed straight to `minio.agentos-infra:9000` (Host passed through for SigV4,
  CORS for `https://<host>` on the VS, no route timeout). Outage: none on the main host (old and
  new VS overlap briefly), a few seconds on `s3.<host>` (two Gateways for one host conflict, so
  the old one goes first). App NetworkPolicies on dev admit `istio-system` pods
  `istio: external-gateway` (`networkPolicy.ingressController*` in the api/bff/edge-gateway
  `values-dev-eks.yaml`). Trusted proxy hops: `DEV_EKS_TRUST_PROXY_HOPS=<n>` renders
  `AGENTOS_TRUST_PROXY_HOPS` (api) + `AGENTOS_BFF_TRUST_PROXY_HOPS` (BFF); set to empty ⇒ not rendered.
  **Measured on dev (2026-11-17, `ci-agentos.frt.vn`): hops = 3** — the app sees
  `X-Forwarded-For: <client>, <Cloudflare edge>, <ALB>` with the gateway as socket peer, so
  `DEV_EKS_TRUST_PROXY_HOPS` defaults to 3; a login with a spoofed XFF audits the real client IP.
- **Prod** — `values-prod-eks.yaml`: `gateway.create=false`. DevOps owns the prod Gateway
  `istio-system/istio-external-gateway` (handed over 2026-11-18), so the chart renders only the
  VirtualService. `scripts/deploy/lib/helm-args.sh` passes `host=$PROD_HOST` (prod:
  `oshin.frt.vn`) and `gateway.ref=$PUBLIC_ROUTE_GATEWAY_REF`; the env var is **required** for
  this chart (prod value `istio-system/istio-external-gateway`). `scripts/deploy/preflight.sh`
  (check `gateway`) fails when that Gateway is missing or none of its hosts serves `PROD_HOST`
  for the `agentos` namespace (spec `docs/specs/prod-devops-alignment.html` R-3).
  `values-prod.example.yaml` mirrors this.

```bash
helm lint infra/helm/agentos-public-route --set host=agentos.example.com
helm template agentos-public-route infra/helm/agentos-public-route -n agentos \
  -f infra/helm/agentos-public-route/values-dev-eks.yaml --set host="$DEV_EKS_HOST"
```

## Rollback (dev EKS, while ingress-nginx is still installed — before T-9)

Rollback restores the ingress-nginx path (Cloudflare → ALB → Istio gateway → VS → ingress-nginx →
the charts' Ingress objects). Drilled on dev 2026-11-17: after rollback the probes answer 200/403
through nginx; re-switching to this chart worked.

```bash
bash infra/helm/bootstrap/install-all.sh --public-route-rollback
```

Uninstalls the release, removes the `agentos`-namespace s3 Gateway/VS and re-applies the pre-T-6
objects in `ingress-nginx` (VS `agentos-public` → `ingress-nginx-controller:80`, `s3.<host>` →
nginx → Ingress `agentos-minio`). Then revert `networkPolicy.ingressControllerNamespace`
(→ `ingress-nginx`) and `ingressControllerPodLabels` (→ `{}`) in
`infra/helm/agentos-{api,bff,edge-gateway}/values-dev-eks.yaml` and re-deploy those charts
(`scripts/deploy-fast.sh --target eks --helm api bff edge-gateway`); unset
`DEV_EKS_TRUST_PROXY_HOPS` too if it was measured for the Envoy path.

Contract test (path → 400/403/backend + rewritten path):
`services/tests/test_public_route_render.py`.
