# Production Hardening Evidence

Run date: 2026-05-18 17:55 +07

## Unit / Contract Gate

```text
python -m pytest services/tests/test_production_hardening.py services/tests/test_auth.py services/tests/test_routes_notification.py -q
20 passed, 3 warnings
```

## Helm Render Gate

Production-style render used `PROD_HOST=agentops.frt.example.com` as a placeholder production hostname.

```text
G4 render gate PASS: manifests are in /tmp/agentops-rendered-prod
AGENTOPS_CORS_ALLOWED_ORIGINS: "https://agentops.frt.example.com"
HPA: minReplicas=2, maxReplicas=5, CPU 70%, memory 80%
PDB: minAvailable=1
NetworkPolicy: rendered for API and worker
Secrets: rendered as __SET_BY_SECRET_MANAGER__
```

## Local Kind Apply Gate

Context: `kind-ho-agentops`, namespace `ho-agentops`.

```text
helm upgrade agentops-api infra/helm/agentops-api -n ho-agentops --server-side=false
helm upgrade agentops-worker infra/helm/agentops-worker -n ho-agentops --server-side=false
kubectl -n ho-agentops rollout status deploy/agentops-api --timeout=120s
kubectl -n ho-agentops rollout status deploy/agentops-worker --timeout=120s
```

Result:

- HPA objects created for `agentops-api` and `agentops-worker`.
- PDB objects created for `agentops-api` and `agentops-worker`.
- HPA scaled API/worker to `minReplicas=2`.
- API resources: requests `cpu=100m`, `memory=256Mi`; limits `cpu=500m`, `memory=512Mi`.
- Worker resources: requests `cpu=100m`, `memory=256Mi`; limits `cpu=1000m`, `memory=1Gi`.

## Remaining SRE Gate

Metrics-based load validation is still pending. The local kind cluster does not expose `pods.metrics.k8s.io`, so HPA reports CPU/memory as `<unknown>` and cannot validate threshold behavior under load.

SRE must run the final HPA/PDB load-test on a staging or production-like cluster with metrics-server or the approved metrics pipeline enabled.
