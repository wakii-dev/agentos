# Local k8s manifests — keycloak + temporal + redis

These services run on the local `ho-agentops` kind cluster but were deployed
**ad-hoc** (no IaC source). Captured here so the running setup is reproducible.
They are intentionally lightweight (single-pod `keycloak:26.0`,
`temporalio/auto-setup:1.25.2`, `redis:7-alpine`) — *not* the heavier
`bitnami/keycloak` + `temporal/temporal` (with Cassandra) charts referenced by
`infra/helm/bootstrap/install-all.sh`.

`redis.yaml` (added 2026-06-06, sot-closeout Part C) backs the unified registry
caching layer (`services.runtime.sot_cache`). It is **optional**: the runtime is
fail-safe and degrades to direct Postgres reads when Redis is absent. Deploying it
turns on the shared L2 cache + cross-replica invalidate-on-write.

## Apply order (namespace `ho-agentops-infra`)

```bash
NS=ho-agentops-infra

# 1. Secret (copy the example, fill in local values — never commit the real one)
cp infra-local-secrets.example.yaml infra-local-secrets.yaml   # then edit
kubectl apply -n $NS -f infra-local-secrets.yaml

# 2. Keycloak realm ConfigMap (source of truth: infra/keycloak/realm-export.json)
kubectl create configmap keycloak-realm \
  --from-file=realm.json=../../keycloak/realm-export.json \
  -n $NS --dry-run=client -o yaml | kubectl apply -f -

# 3. Workloads
kubectl apply -n $NS -f keycloak.yaml
kubectl apply -n $NS -f temporal.yaml
kubectl apply -n $NS -f redis.yaml          # serving-tier cache (optional, fail-safe)
```

After the Redis pod is Ready, the api + worker reach it via the `REDIS_URL`
already wired into `infra/helm/agentops-{api,worker}/values.yaml`
(`redis://redis.ho-agentops-infra.svc.cluster.local:6379/0`); a `helm upgrade` of
each chart (or a pod restart) picks it up. To verify the cache is live:
`kubectl exec -n ho-agentops-infra deploy/redis -- redis-cli ping` → `PONG`, then
watch `sotver:*` / `sot:*` keys appear under load
(`redis-cli --scan --pattern 'sot*'`).

## Notes
- Passwords are pulled from the `infra-local-secrets` Secret (see the `.example`
  file). No credentials are committed here.
- `infra-local-secrets.yaml` (the filled copy) is gitignored.
- Postgres/MinIO/OTel remain Helm-managed; keycloak/temporal/redis live here.
- Redis is a pure cache (no RDB/AOF, LRU eviction at 256mb) — losing it only costs
  a cache rebuild; the Postgres SoT is authoritative.
