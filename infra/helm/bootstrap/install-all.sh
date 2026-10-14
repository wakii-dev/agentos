#!/usr/bin/env bash
# Idempotent end-to-end bootstrap for the HO AgentOps kind sandbox.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
VALUES_DIR="$REPO_ROOT/infra/helm/bootstrap/values"
CLUSTER_NAME="ho-agentops"
INFRA_NS="ho-agentops-infra"
APP_NS="ho-agentops"
INGRESS_NS="ingress-nginx"
POSTGRES_CHART_VERSION="18.6.6"

say() { echo -e "\033[1;36m==>\033[0m $*"; }

# 1. kind cluster
say "Ensure kind cluster"
kind create cluster --name "$CLUSTER_NAME" --config "$REPO_ROOT/infra/kind/cluster.yaml" || true

# 2. helm repos
say "Add helm repos"
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx >/dev/null 2>&1 || true
helm repo add bitnami https://charts.bitnami.com/bitnami >/dev/null 2>&1 || true
helm repo add temporal https://go.temporal.io/helm-charts >/dev/null 2>&1 || true
helm repo add open-telemetry https://open-telemetry.github.io/opentelemetry-helm-charts >/dev/null 2>&1 || true
helm repo update

# 3. namespaces
say "Ensure namespaces"
for ns in "$INFRA_NS" "$APP_NS" "$INGRESS_NS"; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
done

# 4. ingress-nginx
say "Install ingress-nginx"
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  -n "$INGRESS_NS" \
  -f "$VALUES_DIR/ingress.values.yaml" \
  --wait --timeout 5m

# 5. Keycloak realm ConfigMap
say "Apply Keycloak realm ConfigMap"
kubectl create configmap keycloak-realm \
  --from-file=realm.json="$REPO_ROOT/infra/keycloak/realm-export.json" \
  -n "$INFRA_NS" --dry-run=client -o yaml | kubectl apply -f -

# 6. infra helm installs
# The pgvector PG image is built locally (not published) — build + load it first.
PGVECTOR_IMAGE="agentops/postgresql-pgvector:16.4-pgvector0.8.2"
say "Build + load $PGVECTOR_IMAGE"
if ! docker image inspect "$PGVECTOR_IMAGE" >/dev/null 2>&1; then
  DOCKER_BUILDKIT=1 docker build -t "$PGVECTOR_IMAGE" \
    -f "$REPO_ROOT/infra/postgres/pgvector.Dockerfile" "$REPO_ROOT/infra/postgres"
fi
kind load docker-image "$PGVECTOR_IMAGE" --name "$CLUSTER_NAME"

say "Install Postgres"
helm upgrade --install postgres bitnami/postgresql \
  --version "$POSTGRES_CHART_VERSION" \
  -n "$INFRA_NS" -f "$VALUES_DIR/postgres.values.yaml" --wait --timeout 10m

# The app role cannot CREATE EXTENSION (needs superuser); without it the
# knowledge-layer migration silently skips and KB vector search stays off.
say "Enable pgvector extension in agentops DB"
kubectl exec -n "$INFRA_NS" postgres-postgresql-0 -- env PGPASSWORD=postgres \
  psql -U postgres -d agentops -v ON_ERROR_STOP=1 -tAc "CREATE EXTENSION IF NOT EXISTS vector;"

say "Install Keycloak"
helm upgrade --install keycloak bitnami/keycloak \
  -n "$INFRA_NS" -f "$VALUES_DIR/keycloak.values.yaml" --wait --timeout 15m

say "Ensure Temporal role on shared Postgres"
kubectl exec -n "$INFRA_NS" postgres-postgresql-0 -- env PGPASSWORD=postgres \
  psql -U postgres -v ON_ERROR_STOP=1 -tAc \
  "DO \$\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='temporal') THEN CREATE ROLE temporal LOGIN CREATEDB PASSWORD 'temporal'; END IF; END \$\$;"

say "Install Temporal"
helm upgrade --install temporal temporal/temporal \
  --version "${TEMPORAL_CHART_VERSION:-1.7.0}" \
  -n "$INFRA_NS" -f "$VALUES_DIR/temporal.values.yaml" --wait --timeout 20m

say "Install MinIO"
helm upgrade --install minio bitnami/minio \
  -n "$INFRA_NS" -f "$VALUES_DIR/minio.values.yaml" --wait --timeout 10m

say "Install OpenTelemetry Collector"
helm upgrade --install otel open-telemetry/opentelemetry-collector \
  -n "$INFRA_NS" -f "$VALUES_DIR/otel.values.yaml" --wait --timeout 10m

say "Install Redis (serving-tier cache + SSE fan-out; app REDIS_URL targets it)"
kubectl apply -n "$INFRA_NS" -f "$REPO_ROOT/infra/k8s/local/redis.yaml"
kubectl rollout status deploy/redis -n "$INFRA_NS" --timeout=5m

# 7. Wait for keycloak realm to be importable
say "Wait for Keycloak realm 'ho-agentops'"
attempts=0
until kubectl run kc-probe-$$ --rm -i --restart=Never -n "$INFRA_NS" \
        --image=curlimages/curl:8.8.0 --quiet -- \
        curl -fsS "http://keycloak.${INFRA_NS}.svc.cluster.local/realms/ho-agentops" >/dev/null 2>&1; do
  attempts=$((attempts + 1))
  if [ "$attempts" -gt 30 ]; then
    echo "Keycloak realm not ready after 30 attempts (continuing anyway)"; break
  fi
  sleep 10
done

# 8. Build images
say "Build docker images"
docker build -t agentops-api:dev    -f "$REPO_ROOT/infra/docker/api.Dockerfile"    "$REPO_ROOT"
docker build -t agentops-worker:dev -f "$REPO_ROOT/infra/docker/worker.Dockerfile" "$REPO_ROOT"
docker build -t agentops-ui:dev     -f "$REPO_ROOT/infra/docker/ui.Dockerfile"     "$REPO_ROOT"
docker build -t agentops-ui-v2:dev  -f "$REPO_ROOT/infra/docker/ui-v2.Dockerfile"  "$REPO_ROOT"

# 9. Load into kind
say "kind load docker-image"
kind load docker-image agentops-api:dev    --name "$CLUSTER_NAME"
kind load docker-image agentops-worker:dev --name "$CLUSTER_NAME"
kind load docker-image agentops-ui:dev     --name "$CLUSTER_NAME"
kind load docker-image agentops-ui-v2:dev  --name "$CLUSTER_NAME"

# 10. App helm installs
say "Install agentops apps"
# The app charts ship `secrets.AGENTOPS_DB_URL: REPLACE-ME-DB-URL` as a deliberate
# placeholder, and since 2026-07-27 (TD-0133) rendering it FAILS the chart: the Secret is
# listed after the ConfigMap in envFrom, so the placeholder would win and the pods would
# report Ready while every /teams/* request 500s. This bootstrap installs the local
# Postgres itself (step 5, values/postgres.values.yaml), so it supplies that DSN here — a
# chart-local `secret.yaml` (gitignored), when present, still wins.
LOCAL_DB_URL="postgresql://agentops:agentops@postgres-postgresql.${INFRA_NS}.svc.cluster.local:5432/agentops"
CHART_SECRET_ARGS=()
chart_secret_args() {  # $1 = chart dir name → sets CHART_SECRET_ARGS
  local secret_file="$REPO_ROOT/infra/helm/$1/secret.yaml"
  if [ -f "$secret_file" ]; then
    CHART_SECRET_ARGS=(-f "$secret_file")
  else
    CHART_SECRET_ARGS=(--set-string "secrets.AGENTOPS_DB_URL=$LOCAL_DB_URL")
  fi
}
chart_secret_args agentops-api
API_EXTRA_ARGS=("${CHART_SECRET_ARGS[@]}")
API_LOCAL_VALUES="$REPO_ROOT/infra/helm/agentops-api/values-local.yaml"
[ -f "$API_LOCAL_VALUES" ] && API_EXTRA_ARGS+=(-f "$API_LOCAL_VALUES")
# The pre-install migrate hook envFroms {release}-config/-secret, which do not exist
# yet on a FIRST install (non-hook manifests apply after hooks) → the Job hangs in
# CreateContainerConfigError. First install skips hooks (boot-time migrate runs);
# every later upgrade runs the gated migrate hook normally.
if ! helm status agentops-api -n "$APP_NS" >/dev/null 2>&1; then
  API_EXTRA_ARGS+=(--no-hooks)
fi
helm upgrade --install agentops-api    "$REPO_ROOT/infra/helm/agentops-api"    -n "$APP_NS" "${API_EXTRA_ARGS[@]}" --wait --timeout 5m
WORKER_LOCAL_VALUES="$REPO_ROOT/infra/helm/agentops-worker/values.local.yaml"
chart_secret_args agentops-worker
WORKER_EXTRA_ARGS=("${CHART_SECRET_ARGS[@]}")
# Local kind: HPA minReplicas=2 x 2Gi request does not fit a typical Docker Desktop
# node (second pod stays Pending, --wait times out). One replica is enough locally.
WORKER_EXTRA_ARGS+=(--set hpa.enabled=false --set replicaCount=1)
[ -f "$WORKER_LOCAL_VALUES" ] && WORKER_EXTRA_ARGS+=(-f "$WORKER_LOCAL_VALUES")
helm upgrade --install agentops-worker "$REPO_ROOT/infra/helm/agentops-worker" -n "$APP_NS" "${WORKER_EXTRA_ARGS[@]}" --wait --timeout 5m
helm upgrade --install agentops-ui     "$REPO_ROOT/infra/helm/agentops-ui"     -n "$APP_NS" --wait --timeout 5m
helm upgrade --install agentops-ui-v2  "$REPO_ROOT/infra/helm/agentops-ui-v2"  -n "$APP_NS" --wait --timeout 5m

# 11. /etc/hosts
say "Ensure /etc/hosts has agentops.test + agentops-v2.test + keycloak.test"
if ! grep -q "agentops.test" /etc/hosts; then
  echo "127.0.0.1 agentops.test keycloak.test" | sudo tee -a /etc/hosts >/dev/null
fi
# v2 runs on its own host (agentops-v2.test); add it independently — the grep above
# for "agentops.test" also matches this line, so it must be checked on its own.
if ! grep -q "agentops-v2.test" /etc/hosts; then
  echo "127.0.0.1 agentops-v2.test" | sudo tee -a /etc/hosts >/dev/null
fi

# 12. Done
say "READY: python3 scripts/demo_e2e.py"
