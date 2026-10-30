#!/usr/bin/env bash
# Idempotent end-to-end bootstrap for the AgentOS v3 local kind sandbox.
#
# AgentOS v3 runs on its OWN kind cluster `agentos` — a SEPARATE cluster from
# AgentOS v2 (`agentos`), which keeps host ports 80/443. This one takes
# 8080/8443 (see infra/kind/cluster.yaml). B decision 2026-10-15; this amends
# ADR-0069 §1/A8, which had assumed a shared cluster with a second namespace.
#
#   app namespace   : agentos
#   infra namespace : agentos-infra   (PostgreSQL+pgvector · Keycloak · Temporal · MinIO · Redis)
#   host            : agentos.test    → https://agentos.test:8443
#
# This script NEVER touches the v2 cluster: every kubectl/helm call pins
# --context kind-agentos, and a hard guard aborts if that context resolves to
# anything else (see assert_target_cluster).
#
# /etc/hosts is deliberately NOT modified (no sudo). Reach the cluster with:
#   curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
# Add the hosts entry yourself only if you want a browser to resolve the name.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
VALUES_DIR="$REPO_ROOT/infra/helm/bootstrap/values"
CLUSTER_NAME="agentos"
KCTX="kind-agentos"
INFRA_NS="agentos-infra"
APP_NS="agentos"
INGRESS_NS="ingress-nginx"
POSTGRES_CHART_VERSION="18.6.6"
# Single pgvector version for the build arg AND the tag (must equal the Dockerfile
# ARG + the chart tag in values/postgres.values.yaml — test_pgvector_version_pin.py).
PGVECTOR_VERSION="0.8.7"
PGVECTOR_IMAGE="agentos/postgresql-pgvector:16.4-pgvector${PGVECTOR_VERSION}"
KC_REALM="agentos"
APP_SERVICES="api ui-v2 worker bff edge-gateway"

say()  { echo -e "\033[1;36m==>\033[0m $*"; }
die()  { echo -e "\033[1;31m ✗\033[0m $*" >&2; exit 1; }

# ── HARD GUARD ───────────────────────────────────────────────────────────────
# AgentOS v2 is live on this machine. A single stray `helm upgrade` in its
# namespace would take down a running system, so refuse to proceed unless the
# target really is the AgentOS cluster.
assert_target_cluster() {
  case "$CLUSTER_NAME$APP_NS$INFRA_NS$KCTX" in
    *agentops*) die "refusing to run: a target name contains 'agentops' (v2). This script only bootstraps AgentOS v3." ;;
  esac
  [ "$KCTX" = "kind-agentos" ] || die "refusing to run: kube context must be kind-agentos, got '$KCTX'."
  if kubectl config get-contexts -o name | grep >/dev/null -x "$KCTX"; then
    local current_cluster
    current_cluster="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}")"
    [ "$current_cluster" = "kind-agentos" ] \
      || die "context $KCTX points at cluster '$current_cluster', expected kind-agentos."
  fi
}
assert_target_cluster

kc()   { kubectl --context "$KCTX" "$@"; }
hlm()  { helm --kube-context "$KCTX" "$@"; }

# 1. kind cluster
say "Ensure kind cluster '$CLUSTER_NAME' (host 8080/8443)"
if ! kind get clusters 2>/dev/null | grep >/dev/null -x "$CLUSTER_NAME"; then
  kind create cluster --config "$REPO_ROOT/infra/kind/cluster.yaml"
else
  say "cluster already exists — reusing"
fi
assert_target_cluster   # re-assert: the context exists only after creation

# 2. helm repos
say "kindnet resources (no CPU limit, 256Mi): the kind default 100m/50Mi throttles the"
say "  NetworkPolicy nfqueue consumer and drops new connections under load (TD-0575)"
kc -n kube-system patch ds kindnet --type=json -p='[{"op":"replace","path":"/spec/template/spec/containers/0/resources","value":{"requests":{"cpu":"100m","memory":"64Mi"},"limits":{"memory":"256Mi"}}}]' >/dev/null
kc -n kube-system rollout status ds/kindnet --timeout=180s

say "Add helm repos"
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx >/dev/null 2>&1 || true
helm repo add bitnami https://charts.bitnami.com/bitnami >/dev/null 2>&1 || true
helm repo add temporal https://go.temporal.io/helm-charts >/dev/null 2>&1 || true
helm repo add open-telemetry https://open-telemetry.github.io/opentelemetry-helm-charts >/dev/null 2>&1 || true
helm repo update >/dev/null

# 3. namespaces
say "Ensure namespaces"
for ns in "$INFRA_NS" "$APP_NS" "$INGRESS_NS"; do
  kc create namespace "$ns" --dry-run=client -o yaml | kc apply -f -
done

# 4. ingress-nginx
# Default certificate from the local CA (spec cowork-windows R-8): a leaf for
# agentos.test / s3.agentos.test / agentos.localhost, so a test machine that imported
# ~/.agentos/local-ca/local-ca.cer verifies TLS instead of disabling it. No app ingress
# has a `tls:` block, so every host is served with this default certificate. The secret
# exists BEFORE the controller starts; the secret name must equal SECRET_NAME in
# scripts/local-ca.sh. The CA key stays in ~/.agentos/local-ca (outside the repo).
say "Local CA: ingress default certificate (scripts/local-ca.sh)"
LOCAL_CA_SKIP_CONTROLLER_CHECK=1 bash "$REPO_ROOT/scripts/local-ca.sh" apply

say "Install ingress-nginx"
hlm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  -n "$INGRESS_NS" -f "$VALUES_DIR/ingress.values.yaml" \
  --set-string "controller.extraArgs.default-ssl-certificate=$INFRA_NS/agentos-local-tls" \
  --wait --timeout 6m

# 5. Keycloak realm ConfigMap — rendered from the template, secrets from the env
# The template carries ${...} placeholders for the 3 confidential client secrets.
# Real values come from a gitignored env file (infra/keycloak/.env, matched by the
# repo's `.env` ignore rule); without it, obvious dev placeholders are used so a
# fresh clone still boots. The rendered realm lands under tmp/ (gitignored) — it
# is never written back into infra/keycloak/.
say "Render + apply Keycloak realm ConfigMap (realm=$KC_REALM)"
KC_ENV_FILE="$REPO_ROOT/infra/keycloak/.env"
if [ -f "$KC_ENV_FILE" ]; then
  say "loading client secrets from infra/keycloak/.env (gitignored)"
  # shellcheck disable=SC1090
  set -a; . "$KC_ENV_FILE"; set +a
fi
export KC_REALM
# PUBLIC base of Keycloak as a BROWSER on this machine sees it (B decision
# 2026-10-17, closes OQ-2). Same host as everything else, under /auth — the ingress
# in infra/k8s/local/keycloak-ingress.yaml strips that prefix, while Keycloak keeps
# serving on the root context path INSIDE the cluster, so every in-cluster URL in the
# app charts (JWKS, ROPC token endpoint) is unchanged.
#
# This one value decides the `iss` claim of every token — Cowork's PKCE login, the
# core's ROPC /api/auth/login and the BFF all end up with the SAME issuer:
#   https://agentos.test:8443/auth/realms/agentos
# which is what AGENTOS_KEYCLOAK_ISSUER (api/worker), AGENTOS_BFF_OIDC_ISSUER (bff) and
# the mcp-gateway jwtAuth issuer must equal in their local overlays. If they ever
# disagree, every endpoint answers 401 "Invalid issuer" — TD-0426.
# Why agentos.test and not agentos.localhost (spec cowork-windows R-8): a Windows test
# machine forces every `*.localhost` name to ITS OWN loopback, so an agentos.localhost
# issuer sends the Windows browser to the wrong machine when kind runs on the Mac.
# agentos.test is resolved through the hosts file on every client instead — on the Mac
# a browser needs `127.0.0.1 agentos.test s3.agentos.test` in /etc/hosts (already
# required for the Portal; TD-0469 for machines without sudo), on Windows the Mac's
# LAN IP. The ingress certificate for these names comes from scripts/local-ca.sh.
KC_PUBLIC_BASE="${KC_PUBLIC_BASE:-https://agentos.test:8443/auth}"
export KC_FRONTEND_URL="${KC_FRONTEND_URL:-${KC_PUBLIC_BASE}/}"
export WEB_ORIGIN="${WEB_ORIGIN:-https://agentos.test:8443}"
export RUNTIME_SECRET="${RUNTIME_SECRET:-change-me-dev}"
export RUNTIME_FPTSHOP_SECRET="${RUNTIME_FPTSHOP_SECRET:-change-me-dev}"
export RUNTIME_LONGCHAU_SECRET="${RUNTIME_LONGCHAU_SECRET:-change-me-dev}"
RENDERED_REALM="$REPO_ROOT/tmp/agentos-realm.rendered.json"
mkdir -p "$REPO_ROOT/tmp"
envsubst < "$REPO_ROOT/infra/keycloak/agentos-realm.template.json" > "$RENDERED_REALM"
# Validate the rendered realm BEFORE it reaches Keycloak. Two checks, both of
# which previously cost a crash-loop to discover:
#   1. valid JSON at all;
#   2. no string longer than 255 chars. Keycloak stores CLIENT.NAME /
#      CLIENT.DESCRIPTION / role descriptions in varchar(255), and the importer
#      aborts the WHOLE realm import on overflow ("value too long for type
#      character varying(255)") — the pod then CrashLoopBackOffs with the real
#      cause buried in a JDBC batch dump. Failing here names the JSON path.
python3 - "$RENDERED_REALM" <<'PYEOF' || die "rendered realm failed validation: $RENDERED_REALM"
import json, sys
path = sys.argv[1]
try:
    doc = json.load(open(path))
except Exception as exc:                      # noqa: BLE001 - report and exit
    print(f"  not valid JSON: {exc}")
    raise SystemExit(1)
LIMIT = 255
bad = []
def walk(node, where=""):
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, f"{where}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{where}[{i}]")
    elif isinstance(node, str) and len(node) > LIMIT:
        bad.append((len(node), where))
walk(doc)
for n, where in bad:
    print(f"  {n} chars > {LIMIT} at {where}  (Keycloak varchar(255) — import would abort)")
raise SystemExit(1 if bad else 0)
PYEOF
kc create configmap keycloak-realm \
  --from-file=realm.json="$RENDERED_REALM" \
  -n "$INFRA_NS" --dry-run=client -o yaml | kc apply -f -

# 6. infra helm installs
# The pgvector PG image is built locally (never published) — build + load first.
say "Build + load $PGVECTOR_IMAGE"
if ! docker image inspect "$PGVECTOR_IMAGE" >/dev/null 2>&1; then
  DOCKER_BUILDKIT=1 docker build -t "$PGVECTOR_IMAGE" \
    --build-arg "PGVECTOR_VERSION=v${PGVECTOR_VERSION}" \
    -f "$REPO_ROOT/infra/postgres/pgvector.Dockerfile" "$REPO_ROOT/infra/postgres"
fi
kind load docker-image "$PGVECTOR_IMAGE" --name "$CLUSTER_NAME"

say "Install Postgres"
hlm upgrade --install postgres bitnami/postgresql \
  --version "$POSTGRES_CHART_VERSION" \
  -n "$INFRA_NS" -f "$VALUES_DIR/postgres.values.yaml" --wait --timeout 10m

# The app role cannot CREATE EXTENSION (needs superuser); without it the
# knowledge-layer migration silently skips and KB vector search stays off.
say "Enable pgvector extension in the agentos DB"
kc exec -n "$INFRA_NS" postgres-postgresql-0 -- env PGPASSWORD=postgres \
  psql -U postgres -d agentos -v ON_ERROR_STOP=1 -tAc "CREATE EXTENSION IF NOT EXISTS vector;"
# An existing DB keeps the OLD extension version after an image bump until it is
# updated explicitly; idempotent (a no-op when already at the image's version).
kc exec -n "$INFRA_NS" postgres-postgresql-0 -- env PGPASSWORD=postgres \
  psql -U postgres -d agentos -v ON_ERROR_STOP=1 -tAc "ALTER EXTENSION vector UPDATE;"

# The core migration wants to create two NOLOGIN roles (domain_reader /
# domain_writer) for DB-level domain isolation. The app role cannot: only a role
# with CREATEROLE may create roles, so without this the migration logs
#   "domain reader/writer DB sandbox NOT provisioned — app DB role lacks privilege"
# and silently degrades to app-layer validation only. Granting CREATEROLE to the
# app role here (superuser step, same class as CREATE EXTENSION above) turns the
# isolation ON instead of leaving a security feature quietly off.
say "Grant CREATEROLE to the agentos app role (enables the domain reader/writer sandbox)"
kc exec -n "$INFRA_NS" postgres-postgresql-0 -- env PGPASSWORD=postgres \
  psql -U postgres -v ON_ERROR_STOP=1 -tAc "ALTER ROLE agentos CREATEROLE;"

say "Install Keycloak"
hlm upgrade --install keycloak bitnami/keycloak \
  -n "$INFRA_NS" -f "$VALUES_DIR/keycloak.values.yaml" --wait --timeout 15m

# Browser-reachable Keycloak at $KC_PUBLIC_BASE (OQ-2). The chart's own ingress
# cannot express this: it would need the host to carry :8443 (invalid in an Ingress
# `host:`) and it derives KC_HOSTNAME from that host+path. So the Ingress is a plain
# manifest, with an ALLOWLIST of the three path families a login flow needs — the
# admin console and admin REST API stay off the LAN (kind publishes 0.0.0.0:8443).
say "Apply Keycloak ingress (/auth on $KC_PUBLIC_BASE — login surface only)"
kc apply -f "$REPO_ROOT/infra/k8s/local/keycloak-ingress.yaml"

say "Ensure Temporal role on the agentos Postgres"
kc exec -n "$INFRA_NS" postgres-postgresql-0 -- env PGPASSWORD=postgres \
  psql -U postgres -v ON_ERROR_STOP=1 -tAc \
  "DO \$\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='temporal') THEN CREATE ROLE temporal LOGIN CREATEDB PASSWORD 'temporal'; END IF; END \$\$;"

say "Install Temporal"
hlm upgrade --install temporal temporal/temporal \
  --version "${TEMPORAL_CHART_VERSION:-1.7.0}" \
  -n "$INFRA_NS" -f "$VALUES_DIR/temporal.values.yaml" --wait --timeout 20m

say "Install MinIO"
hlm upgrade --install minio bitnami/minio \
  -n "$INFRA_NS" -f "$VALUES_DIR/minio.values.yaml" --wait --timeout 10m

say "Install OpenTelemetry Collector"
hlm upgrade --install otel open-telemetry/opentelemetry-collector \
  -n "$INFRA_NS" -f "$VALUES_DIR/otel.values.yaml" --wait --timeout 10m

say "Install Redis (serving-tier cache + SSE fan-out; app REDIS_URL targets it)"
kc apply -n "$INFRA_NS" -f "$REPO_ROOT/infra/k8s/local/redis.yaml"
kc rollout status deploy/redis -n "$INFRA_NS" --timeout=5m

# 7. Wait for the realm to be importable
say "Wait for Keycloak realm '$KC_REALM'"
attempts=0
until kc run "kc-probe-$$" --rm -i --restart=Never -n "$INFRA_NS" \
        --image=curlimages/curl:8.8.0 --quiet -- \
        curl -fsS "http://keycloak.${INFRA_NS}.svc.cluster.local/realms/${KC_REALM}" >/dev/null 2>&1; do
  attempts=$((attempts + 1))
  if [ "$attempts" -gt 30 ]; then
    echo "Keycloak realm not ready after 30 attempts (continuing anyway)"; break
  fi
  sleep 10
done

# 7b. Seed LOCAL demo users into the realm (TD-0424)
# The realm template ships `users: []` on purpose (that file is also the PROD
# artifact), so without this step the cluster has no way to log in: no browser
# login, no Playwright, no golden run through the ingress. The seeder clones the
# demo roster from infra/keycloak/realm-export.json via the Keycloak Admin REST API
# (idempotent upsert — a re-run updates, never duplicates) and refuses to run
# outside this sandbox. LOCAL ONLY: it sets the dev password `demo`, so it must
# never run against a real Keycloak — its own guards enforce that, and nothing in
# scripts/deploy/** calls it.
# Fail-loud on purpose: a bootstrap that "succeeds" with an unloggable realm is the
# exact failure TD-0424 recorded.
say "Seed LOCAL demo users into realm '$KC_REALM' (dev password; local sandbox only)"
python3 "$REPO_ROOT/infra/keycloak/seed-local-users.py" \
  --apply --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 7b2. KB authorization groups kb/<department>/<author|lead> (ADR-0097, T-12)
# AgentOS holds no KB membership: Cấp 1 / Cấp 2 per department come from the token's
# `groups` claim. Kind preset: hr.operator → kb/hr/author, hr.lead → kb/hr/lead,
# finance.lead → kb/finance-accounting/lead (+ the full-path groups mapper). Idempotent;
# never removes a membership.
say "Provision KB authorization groups in realm '$KC_REALM' (kind preset)"
python3 "$REPO_ROOT/infra/keycloak/provision-kb-groups.py" \
  --apply --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 7c. Reconcile realm-level settings into a LIVE realm (OQ-2)
# `--import-realm` only applies on the FIRST boot, so on an existing cluster a
# template edit changes nothing: the realm would keep serving the old issuer and the
# 30-minute default SSO idle timeout. This reconciles exactly the realm fields the
# template owns (attributes.frontendUrl + the session/token lifespans) from the SAME
# rendered file applied above, so import-time and reconcile-time cannot drift. It is
# idempotent (a second run reports "nothing to do") and fail-loud: it asserts the
# realm really SERVES the expected issuer before returning.
say "Reconcile realm settings (issuer=$KC_PUBLIC_BASE/realms/$KC_REALM + session lifespans)"
KC_RENDERED_REALM="$RENDERED_REALM" python3 "$REPO_ROOT/infra/keycloak/provision-realm-settings.py" \
  --apply --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 7d. The rai-cowork PKCE client (T-5, ADR-0059 §1)
# Ships in the realm template too, so a fresh cluster imports it; this upsert is what
# makes an ALREADY-RUNNING realm pick it up. Public client, no secret to print.
say "Provision the rai-cowork PKCE client in realm '$KC_REALM'"
python3 "$REPO_ROOT/infra/keycloak/provision-rai-cowork.py" \
  --apply --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 7e. agentos-admin service account (spec v3-v2-parity P-7): realm import leaves the
# client with a random secret and no realm-management roles ⇒ /admin/users 503. Aligns
# the secret with the API's Secret and grants the roles. Needs the agentos-api Secret,
# so on a FIRST install it runs after the apps (step 10c); on re-runs it is a no-op.

# 8. Build images
say "Build docker images (agentos-<svc>:dev)"
for svc in $APP_SERVICES; do
  DOCKER_BUILDKIT=1 docker build -t "agentos-${svc}:dev" \
    -f "$REPO_ROOT/infra/docker/${svc}.Dockerfile" "$REPO_ROOT"
done

# 9. Load into kind
say "kind load docker-image"
for svc in $APP_SERVICES; do
  kind load docker-image "agentos-${svc}:dev" --name "$CLUSTER_NAME"
done

# 10. App helm installs
# The app charts ship `secrets.AGENTOS_DB_URL: REPLACE-ME-DB-URL` as a deliberate
# placeholder and REFUSE to render while it is unchanged (the Secret is listed
# after the ConfigMap in envFrom, so a placeholder would win and pods would report
# Ready while every DB-backed request 500s). This bootstrap owns the local
# Postgres, so it supplies the DSN here; a chart-local `secret.yaml` (gitignored)
# still wins when present.
say "Install agentos apps"
LOCAL_DB_URL="postgresql://agentos:agentos@postgres-postgresql.${INFRA_NS}.svc.cluster.local:5432/agentos"
chart_args() {   # $1 = service → echoes the -f / --set-string args for that chart
  local svc="$1" chart="$REPO_ROOT/infra/helm/agentos-$1" args=()
  if [ -f "$chart/secret.yaml" ]; then
    args+=(-f "$chart/secret.yaml")
  elif [ -f "$chart/secret.yaml.example" ]; then
    args+=(--set-string "secrets.AGENTOS_DB_URL=$LOCAL_DB_URL")
  fi
  [ -f "$chart/values-local.yaml" ] && args+=(-f "$chart/values-local.yaml")
  printf '%s\n' "${args[@]:-}"
}
for svc in $APP_SERVICES; do
  EXTRA=()
  while IFS= read -r line; do [ -n "$line" ] && EXTRA+=("$line"); done < <(chart_args "$svc")
  # The api chart's pre-install migrate hook envFroms {release}-config/-secret,
  # which do not exist yet on a FIRST install (non-hook manifests apply after
  # hooks) → the Job would hang in CreateContainerConfigError. First install
  # skips hooks (boot-time migrate runs); later upgrades run the hook normally.
  if [ "$svc" = "api" ] && ! hlm status agentos-api -n "$APP_NS" >/dev/null 2>&1; then
    EXTRA+=(--no-hooks)
  fi
  say "helm upgrade --install agentos-$svc"
  hlm upgrade --install "agentos-$svc" "$REPO_ROOT/infra/helm/agentos-$svc" \
    -n "$APP_NS" ${EXTRA[@]:+"${EXTRA[@]}"} --wait --timeout 6m
done

# 10c. agentos-admin service account (see 7e)
say "Provision the agentos-admin service account in realm '$KC_REALM'"
python3 "$REPO_ROOT/infra/keycloak/provision-admin-client.py" --apply \
  --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 10d. The confidential agentos-bff client (TD-0800, fix/v3-login-single-client).
# Same client as CI `ain-dev`: the BFF runs SSO, the password form and refresh through
# it. Needs the agentos-bff Secret (writes AGENTOS_BFF_OIDC_CLIENT_SECRET there when
# missing, never printed) and verifies a real password grant. Idempotent.
say "Provision the agentos-bff client in realm '$KC_REALM'"
WEB_ORIGIN="$WEB_ORIGIN" python3 "$REPO_ROOT/infra/keycloak/provision-bff-client.py" --apply \
  --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 10b. RAI Cowork update feed — read-only front door to MinIO bucket
# cowork-releases/updates (infra/k8s/local/cowork-updates.yaml). The bucket itself is
# created by scripts/cowork-release.sh on the first release (mc runs inside the MinIO
# pod, so root credentials never leave it).
say "Apply Cowork update feed (/cowork/updates — GET/HEAD only)"
kc apply -n "$APP_NS" -f "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml"
# 10d. MCP: mock company systems + the ONE MCP gateway (spec mcp-enablement R-11)
# The mocks (infra/kind/mcp-mocks.yaml) stand in for Inside / SSC; agentgateway
# (infra/helm/agentos-mcp-gateway, upstream chart pinned v1.6.0) is the only MCP
# endpoint AgentOS calls: JWT strict against realm $KC_REALM, per-tool CEL RBAC,
# caller-token passthrough, OTel traces. ClusterIP only — no Ingress for either.
say "Build + load the MCP mock image, apply the mocks"
DOCKER_BUILDKIT=1 docker build -t mcp-mock:dev -f "$REPO_ROOT/tools/mcp_mock/Dockerfile" "$REPO_ROOT"
kind load docker-image mcp-mock:dev --name "$CLUSTER_NAME"
kc apply -f "$REPO_ROOT/infra/kind/mcp-mocks.yaml"
say "helm upgrade --install agentos-mcp-gateway (agentgateway v1.6.0)"
MCPGW_CHART="$REPO_ROOT/infra/helm/agentos-mcp-gateway"
helm dependency build "$MCPGW_CHART" >/dev/null
hlm upgrade --install agentos-mcp-gateway "$MCPGW_CHART" -n "$APP_NS" \
  -f "$MCPGW_CHART/values.yaml" -f "$MCPGW_CHART/values-local.yaml" --wait --timeout 4m

# 10e. External MCP zone (spec mcp-external-gateway T-3): ns agentos-external, default-deny,
# agentgateway → vendor-rest adapter → FQDN allow-list egress proxy, + the in-zone vendor
# mock (no real vendor is called from kind). The gateway has no egress to Keycloak (R-3), so
# the realm's PUBLIC JWKS is passed as a file. Same steps as `deploy-fast.sh mcp-external-gateway`.
say "Build + load the vendor-rest adapter, helm upgrade --install agentos-mcp-external-gateway"
EXTGW_CHART="$REPO_ROOT/infra/helm/agentos-mcp-external-gateway"
DOCKER_BUILDKIT=1 docker build -t agentos-mcp-vendor-rest:dev \
  -f "$REPO_ROOT/connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile" \
  "$REPO_ROOT/connectors/agentos-mcps-template"
kind load docker-image agentos-mcp-vendor-rest:dev --name "$CLUSTER_NAME"
EXTGW_JWKS="$(mktemp)"
curl -sfk --max-time 15 --resolve agentos.test:8443:127.0.0.1 \
  https://agentos.test:8443/auth/realms/agentos/protocol/openid-connect/certs >"$EXTGW_JWKS"
helm dependency build "$EXTGW_CHART" >/dev/null
hlm upgrade --install agentos-mcp-external-gateway "$EXTGW_CHART" -n agentos-external \
  --create-namespace -f "$EXTGW_CHART/values.yaml" -f "$EXTGW_CHART/values-local.yaml" \
  --set-file "gatewayJwks=$EXTGW_JWKS" --wait --timeout 4m
rm -f "$EXTGW_JWKS"

# 10f. The external gateway's audience (spec mcp-external-gateway R-4 / T-10): OPTIONAL client
# scope `agentos-mcp-external-gateway` on the runtime clients — the worker asks for it, a
# default runtime token never carries it. Idempotent; verifies with Keycloak's example token.
say "Provision the external MCP gateway audience scope in realm '$KC_REALM'"
python3 "$REPO_ROOT/infra/keycloak/provision-mcp-external-scope.py" --apply \
  --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 10g. The KB regression-replay identity (spec kb-learning-loop R-3): OPTIONAL client scope
# `kb-regression-replay` on the runtime clients — the nightly replay asks /kb/chat with it, a
# default runtime token never carries it. Same reconcile as 10f; verifies the `scope` claim.
say "Provision the KB regression-replay scope in realm '$KC_REALM'"
python3 "$REPO_ROOT/infra/keycloak/provision-kb-replay-scope.py" --apply \
  --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"

# 11. Done — verify without touching /etc/hosts
say "READY. Verify (no sudo, no /etc/hosts edit needed):"
cat <<EOF
  curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
  curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/
  kubectl --context kind-agentos get pods -n $APP_NS
  kubectl --context kind-agentos get pods -n $INFRA_NS
EOF
