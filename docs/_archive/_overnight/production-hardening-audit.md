# Production Hardening Audit

| # | Item | Current State (before) | Change Made | Commit | Test |
|---|------|----------------------|-------------|--------|------|
| 1 | CORS strict policy | `allow_origins=["*"]` in app.py L126 | Replaced with env-driven `AGENTOPS_CORS_ALLOWED_ORIGINS` (comma-split, fallback localhost:3000,5173). Helm values.yaml sets `https://agentops.test`. | `b67381d` | `test_cors_default_allows_localhost`, `test_cors_rejects_unlisted_origin`, `test_cors_allows_configured_origin` — PASS |
| 2 | JWT iss/aud strict validation | `options={"verify_aud": False, "verify_iss": False}` in auth.py `_decode_keycloak` | Flipped to `verify_aud: True, verify_iss: True` with `audience=KEYCLOAK_AUDIENCE, issuer=settings.keycloak_issuer` | `8db87c8` | `test_jwt_rejects_wrong_issuer`, `test_jwt_rejects_wrong_audience`, `test_jwt_accepts_valid_token` — PASS |
| 3 | HPA + PDB | No HPA/PDB templates in either chart | Added `templates/hpa.yaml` + `templates/pdb.yaml` to both agentops-api and agentops-worker charts, gated by `.Values.hpa.enabled` / `.Values.pdb.enabled`. Defaults: CPU 70%, mem 80%, min 2, max 5, PDB minAvailable 1. | `baada99` | `helm template` renders correctly — PASS |
| 4 | NetworkPolicy | No network policy in either chart | Added `templates/networkpolicy.yaml` to both charts, gated by `.Values.networkPolicy.enabled`. Allows ingress from same namespace + ho-agentops-infra; egress to ho-agentops-infra + cluster DNS (53/TCP+UDP). | `acea595` | `helm template` renders correctly — PASS |
| 5 | Worker HTTP probe | No health endpoint on worker; no probes in deployment | Added `_health_server()` in worker.py (aiohttp on :9101, returns 200 if Temporal client connected, 503 otherwise). Updated worker deployment.yaml with liveness+readiness probes. | `d7367ac` | `helm template` renders correctly — PASS (runtime test requires Temporal, skipped) |

## Verification Commands Run

```
helm template test-api infra/helm/agentops-api       → exit 0
helm template test-worker infra/helm/agentops-worker  → exit 0
pytest services/tests/test_production_hardening.py -v → 6 passed
```
