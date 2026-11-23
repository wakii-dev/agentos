# shellcheck shell=bash
# scripts/ci/prod-env.sh — SOURCE (không chạy) ở before_script của mọi job prod-* trên runner
# `agentos-prod-deploy` (.gitlab/ci/prod-cd.yml, docs/devops-deployment/prod-cd-gitlab.md).
# Dựng môi trường cho scripts/deploy/*.sh; không chứa logic deploy.
#
#   1. env contract prod (scripts/deploy/lib/helm-args.sh) ← biến File AGENTOS_PROD_ENV_FILE
#      (protected, scope `production`); in 16 ký tự đầu sha256, không in nội dung.
#   2. ghi đè biến do PIPELINE quyết định: PROD_CHARTS (= PROD_CD_CHARTS, đợt 1: không có 2 MCP
#      gateway ⇒ không chạm ns agentos-external), PROD_KUBE_CONTEXT, PROD_CLUSTER_NAME, IMAGE_TAG
#      + PROD_IMAGE_DIGESTS (chỉ từ dotenv của prod-build; không có thì unset).
#   3. PROD_NEEDS_KUBE=1: kubeconfig 1 context, GIỐNG scripts/ci/deploy-eks.sh (D2) — token SA
#      tĩnh PROD_EKS_DEPLOY_TOKEN, file → file (tokenFile, 600), không qua argv; tên cluster
#      "ci:cluster/<PROD_CLUSTER_NAME>" để prod_context_guard (scripts/deploy/lib/prod-common.sh) PASS.
#   4. PROD_ECR_LOGIN=crane|docker: đăng nhập ECR prod bằng profile assume-role trên VM
#      (AGENTOS_RUNNER_AWS_PROFILE do config.toml của runner cấp, không qua GitLab); mật khẩu qua
#      stdin. Credential nằm trong DOCKER_CONFIG=$PROD_WORK/docker, xoá ở after_script.
# Mọi file nhạy cảm nằm dưới PROD_WORK=$CI_PROJECT_DIR/.prod-work (700).

set +x                                   # không bao giờ trace khối này (token, CA)
set -o pipefail

_pe_die() { printf '\033[1;31m ✗\033[0m prod-env: %s\n' "$*" >&2; exit 1; }
_pe_need() { for _t in "$@"; do command -v "$_t" >/dev/null 2>&1 || _pe_die "thiếu '$_t' trên runner deploy prod"; done; }

_pe_need bash git curl python3 sha256sum base64 helm
export PROD_WORK="$CI_PROJECT_DIR/.prod-work"
rm -rf "$PROD_WORK"; mkdir -p "$PROD_WORK/docker" "$CI_PROJECT_DIR/prod-artifacts"; chmod 700 "$PROD_WORK"

# 1) env contract
if [ -z "${AGENTOS_PROD_ENV_FILE:-}" ] || [ ! -f "$AGENTOS_PROD_ENV_FILE" ]; then
  _pe_die "thiếu biến File AGENTOS_PROD_ENV_FILE (protected, scope production; mẫu scripts/deploy/prod-wave1.env.example)"
fi
printf ' ▸ env file sha256: %s… (đối chiếu bản trên prod-jump; nội dung không in)\n' "$(sha256sum "$AGENTOS_PROD_ENV_FILE" | cut -c1-16)"
set -a
# shellcheck disable=SC1090  # đường dẫn do GitLab cấp lúc chạy
. "$AGENTOS_PROD_ENV_FILE"
set +a

# 2) biến do pipeline quyết định
[ -n "${PROD_CD_CHARTS:-}" ] || _pe_die "PROD_CD_CHARTS trống (.prod-runner variables)"
export PROD_CHARTS="$PROD_CD_CHARTS"
export PROD_KUBE_CONTEXT="${PROD_CD_KUBE_CONTEXT:?}" PROD_CLUSTER_NAME="${PROD_CD_CLUSTER_NAME:?}"
if [ -n "${RELEASE_IMAGE_TAG:-}" ]; then
  [ -n "${RELEASE_IMAGE_DIGESTS:-}" ] || _pe_die "RELEASE_IMAGE_TAG có mà RELEASE_IMAGE_DIGESTS trống"
  export IMAGE_TAG="$RELEASE_IMAGE_TAG" PROD_IMAGE_DIGESTS="$RELEASE_IMAGE_DIGESTS"
else
  unset IMAGE_TAG PROD_IMAGE_DIGESTS
fi
export KUBECONFIG="$PROD_WORK/kubeconfig" DOCKER_CONFIG="$PROD_WORK/docker" TMPDIR="$PROD_WORK"
unset AWS_PROFILE PROD_AWS_PROFILE AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN

# 3) kubectl/helm (D2)
if [ "${PROD_NEEDS_KUBE:-1}" = 1 ]; then
  _pe_need kubectl
  for _v in PROD_EKS_API_SERVER PROD_EKS_CA_B64 PROD_EKS_DEPLOY_TOKEN; do
    [ -n "${!_v:-}" ] || _pe_die "thiếu biến CI $_v (protected, masked, scope production)"
  done
  # URL hostname của endpoint (aws eks describe-cluster … cluster.endpoint) — cert ký theo hostname.
  case "$PROD_EKS_API_SERVER" in https://*) ;; *) _pe_die "PROD_EKS_API_SERVER phải là URL https" ;; esac
  printf '%s' "$PROD_EKS_CA_B64" | base64 -d > "$PROD_WORK/ca.crt" || _pe_die "PROD_EKS_CA_B64 không phải base64"
  ( umask 077; printf '%s' "$PROD_EKS_DEPLOY_TOKEN" > "$PROD_WORK/token" )
  cat > "$KUBECONFIG" <<EOF
apiVersion: v1
kind: Config
clusters: [{name: "ci:cluster/$PROD_CLUSTER_NAME", cluster: {server: "$PROD_EKS_API_SERVER", certificate-authority: "$PROD_WORK/ca.crt"}}]
users: [{name: gitlab-prod-deployer, user: {tokenFile: "$PROD_WORK/token"}}]
contexts: [{name: "$PROD_KUBE_CONTEXT", context: {cluster: "ci:cluster/$PROD_CLUSTER_NAME", user: gitlab-prod-deployer, namespace: agentos}}]
current-context: "$PROD_KUBE_CONTEXT"
EOF
  chmod 600 "$KUBECONFIG" "$PROD_WORK/token" "$PROD_WORK/ca.crt"
fi

# 4) ECR prod (build: docker login để buildx push; còn lại: crane cho digest/kiểm image)
case "${PROD_ECR_LOGIN:-none}" in
  none) ;;
  crane|docker)
    _pe_need aws crane
    [ "$PROD_ECR_LOGIN" = crane ] || _pe_need docker
    [ -n "${AGENTOS_RUNNER_AWS_PROFILE:-}" ] || _pe_die "runner chưa khai AGENTOS_RUNNER_AWS_PROFILE (config.toml [[runners]] environment)"
    export AWS_PROFILE="$AGENTOS_RUNNER_AWS_PROFILE" PROD_AWS_PROFILE="$AGENTOS_RUNNER_AWS_PROFILE"
    _pe_host="${PROD_ECR_PREFIX:-}"; _pe_host="${_pe_host%%/*}"
    _pe_region="$(printf '%s' "$_pe_host" | sed -nE 's/^[0-9]{12}\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com$/\1/p')"
    [ -n "$_pe_region" ] || _pe_die "PROD_ECR_PREFIX (env file) không phải <account>.dkr.ecr.<region>.amazonaws.com/<path>"
    printf ' ▸ AWS: %s\n' "$(aws sts get-caller-identity --query Arn --output text)"   # ARN role, không phải secret
    if [ "$PROD_ECR_LOGIN" = docker ]; then
      aws ecr get-login-password --region "$_pe_region" \
        | docker login --username AWS --password-stdin "$_pe_host" >/dev/null
    else
      aws ecr get-login-password --region "$_pe_region" \
        | crane auth login "$_pe_host" -u AWS --password-stdin >/dev/null
    fi ;;
  *) _pe_die "PROD_ECR_LOGIN phải là none|crane|docker" ;;
esac
unset _pe_host _pe_region _v _t
