# scripts/lib/dev-eks.sh — the dev-EKS image registry (spec dev-env-eks T-3/T-4).
#
# Sourced by infra/helm/bootstrap/install-all.sh --target eks and scripts/deploy-fast.sh
# --target eks. The registry HOST is read from the AWS API on every run, never written into
# the repo (it carries the AWS account id). DevOps policy: every repository lives under the
# prefix `frt/agentos/` (agentos-api, agentos-worker, …, postgresql-pgvector).
#
#   DEV_EKS_AWS_PROFILE   AWS CLI profile (default agentos-dev; keys stay in ~/.aws)
#   DEV_EKS_ECR_PREFIX    repository prefix (default frt/agentos)
#   DEV_EKS_HOST          public host of this env (default agentos.test until DNS exists;
#                         planned dev-agentos.frt.vn behind Cloudflare). It alone drives the
#                         ingress hosts, Keycloak public base / issuer, client redirect URIs,
#                         the BFF origin and the app URLs: switch = one value + re-run.
# bash 3.2-safe.

DEV_EKS_AWS_PROFILE="${DEV_EKS_AWS_PROFILE:-agentos-dev}"
DEV_EKS_AWS_REGION="${DEV_EKS_AWS_REGION:-ap-southeast-1}"
DEV_EKS_ECR_PREFIX="${DEV_EKS_ECR_PREFIX:-frt/agentos}"
ECR_REGISTRY=""

_ecr_die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

# ecr_login → sets ECR_REGISTRY (host, no scheme) and logs docker in (password via stdin).
ecr_login() {
  local endpoint log
  log="$(mktemp)"
  endpoint="$(aws ecr get-authorization-token --profile "$DEV_EKS_AWS_PROFILE" \
    --region "$DEV_EKS_AWS_REGION" --query 'authorizationData[0].proxyEndpoint' --output text 2>"$log")" || {
    sed 's/^/    /' "$log" >&2; rm -f "$log"
    _ecr_die "ECR get-authorization-token failed (profile $DEV_EKS_AWS_PROFILE) — needs ecr:GetAuthorizationToken (OQ-1)"; }
  ECR_REGISTRY="${endpoint#https://}"
  aws ecr get-login-password --profile "$DEV_EKS_AWS_PROFILE" --region "$DEV_EKS_AWS_REGION" \
    | docker login --username AWS --password-stdin "$ECR_REGISTRY" >/dev/null 2>"$log" || {
    sed 's/^/    /' "$log" >&2; rm -f "$log"; _ecr_die "docker login to the dev-EKS registry failed"; }
  rm -f "$log"
}

# ecr_repo <name> → full repository ref (registry/prefix/name)
ecr_repo() { echo "$ECR_REGISTRY/$DEV_EKS_ECR_PREFIX/$1"; }

# ecr_tag_exists <name> <tag> → 0 when the image tag is already in the registry
ecr_tag_exists() {
  aws ecr describe-images --profile "$DEV_EKS_AWS_PROFILE" --region "$DEV_EKS_AWS_REGION" \
    --repository-name "$DEV_EKS_ECR_PREFIX/$1" --image-ids "imageTag=$2" >/dev/null 2>&1
}

# ecr_git_tag <repo-root> → dev-<sha12> for a clean tree; dev-<sha12>-dirty-<epoch> otherwise,
# so a build of uncommitted code never reuses (or overwrites) a commit's tag and every such
# build is a new tag (pullPolicy IfNotPresent + `kubectl set image` then really roll).
ecr_git_tag() {
  local root="$1" tag
  tag="dev-$(git -C "$root" rev-parse --short=12 HEAD)"
  if [ -n "$(git -C "$root" status --porcelain 2>/dev/null)" ]; then
    tag="${tag}-dirty-$(date +%s)"
  fi
  echo "$tag"
}

DEV_EKS_HOST="${DEV_EKS_HOST:-agentos.test}"

# dev_eks_check_host → fail loud on anything that is not a plain lowercase DNS name.
dev_eks_check_host() {
  printf '%s' "$DEV_EKS_HOST" | grep -E >/dev/null '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$' \
    || _ecr_die "DEV_EKS_HOST='$DEV_EKS_HOST' is not a DNS host name"
}

# dev_eks_host_values <svc> <out-file> — the host-derived helm values of one app chart,
# generated per run (tmp/, never committed) so values-dev-eks.yaml carries no host.
dev_eks_host_values() {
  local svc="$1" out="$2" h="$DEV_EKS_HOST"
  local issuer="https://$h/auth/realms/agentos"
  case "$svc" in
    api) cat >"$out" <<EOF
ingress:
  host: "$h"
minio:
  ingress:
    host: "s3.$h"
    corsAllowOrigin: "https://$h"
env:
  AGENTOS_PORTAL_PUBLIC_URL: "https://$h"
  AGENTOS_CORS_ALLOWED_ORIGINS: "https://$h"
  AGENTOS_S3_EXTERNAL_URL: "http://s3.$h"
  AGENTOS_EDGE_GATEWAY_URL: "wss://$h/edge/connect"
  AGENTOS_KEYCLOAK_ISSUER: "$issuer"
EOF
    ;;
    worker) cat >"$out" <<EOF
env:
  AGENTOS_PORTAL_PUBLIC_URL: "https://$h"
  AGENTOS_S3_EXTERNAL_URL: "http://s3.$h"
  AGENTOS_EDGE_GATEWAY_URL: "wss://$h/edge/connect"
  AGENTOS_KEYCLOAK_ISSUER: "$issuer"
EOF
    ;;
    bff) cat >"$out" <<EOF
ingress:
  host: "$h"
env:
  AGENTOS_BFF_OIDC_ISSUER: "$issuer"
  AGENTOS_BFF_OIDC_REDIRECT_URI: "https://$h/bff/auth/callback"
  AGENTOS_BFF_OIDC_POST_LOGOUT_URI: "https://$h/login"
EOF
    ;;
    ui-v2|edge-gateway) printf 'ingress:\n  host: "%s"\n' "$h" >"$out" ;;
    mcp-gateway) cat >"$out" <<EOF
agentgateway-standalone:
  config:
    mcp:
      policies:
        jwtAuth:
          issuer: "$issuer"
EOF
    ;;
    *) _ecr_die "dev_eks_host_values: unknown chart $svc" ;;
  esac
}
