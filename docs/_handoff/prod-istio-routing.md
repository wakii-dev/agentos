# prod-istio-routing — Execution Prompt
> Plan: docs/specs/prod-istio-routing.html (B duyệt 2026-11-17, v2) · Stages: 4 · Deliverables: T-1..T-10

## TASK
EKS public routing: Istio Gateway + one VirtualService straight to services (no ingress-nginx); keep path/deny contract; XFF hop-count; remove ui-v2 `/api/` proxy; Cowork feed upstream configurable.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos-wt-prod-routing`, branch `feat/prod-istio-routing` (from `ci` @ 3d578c71). Main checkout `/Users/koi/Documents/workspaces/agentos` is on `ci` and dirty — never touch it.

## CONTEXT
- Prod: Istio 1.30.0 ambient, gateway pod label `istio=external-gateway`, no Gateway object for external host yet.
- Dev EKS: VS `agentos-public` → ingress-nginx (ns `ingress-nginx`) today (`scripts/lib/dev-eks.sh::dev_eks_public_route`). Kind removed 2026-10-30.
- Tests: helm v4 local; `.venv` in main checkout; PG tests need `AGENTOPS_TEST_PG_URL` (not available offline — pure tests only unless noted).

## QUYẾT ĐỊNH B
Option B (VS direct) approved; every route `timeout: 0s`; `%2F`/`%5C` → 400; nginx removed after E2E (T-9).

## CONSTRAINTS
rules §0/§5/§6/§13; no commit inside stages; no kubectl/helm against clusters in stages 1–2; never read secret files.

## STAGES (DAG)
### Stage 1 (parallel, disjoint files)
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1, T-5 | `infra/helm/agentos-public-route/**`, `services/tests/test_public_route_render.py`, `scripts/deploy/render-helm.sh` (only if it lists charts) |
| B | T-2 | `infra/helm/agentos-{api,bff,edge-gateway}/templates/networkpolicy.yaml`, `infra/helm/agentos-{api,bff,edge-gateway}/values.yaml` |
| C | T-3 | `services/bff/src/**` (config/server/auth + tests), `services/api/routes_auth.py`, `services/api/config*.py` if a setting is needed, `services/tests/test_*auth*` |
| D | T-4, T-7 (manifest part) | `infra/docker/ui-v2-nginx.conf`, `infra/docker/ui-entrypoint.sh`, `infra/k8s/local/cowork-updates.yaml` |
- Exit gate: `helm lint`/`helm template` new chart; pytest render test; bff `npm run check`; api pure tests; grep proofs.
- Handoff: `docs/_handoff/prod-istio-routing-stage-1-done.md`

### Stage 2: T-6 + T-7 plumbing (`scripts/lib/dev-eks.sh`, `infra/helm/bootstrap/install-all.sh`, chart values-dev-eks for bff/api env)
### Stage 3: T-8 E2E on dev EKS (deploy branch, switch route, probes, lanes, rollback drill)
### Stage 4: T-9 remove nginx + ADR, T-10 docs sync → senior review loop → scan → commit after B confirms test

## ORCHESTRATOR
Re-read spec each stage; verify exit gates by command; FAIL ⇒ §13.3 in-stage.
