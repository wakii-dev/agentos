#!/usr/bin/env bash
# Idempotent end-to-end bootstrap of the AgentOS v3 dev environment on AWS EKS — the ONE
# dev/E2E environment (rule G13; spec dev-env-eks R-1). The local kind target was removed
# 2026-10-30 (GitLab #1579); `--target eks` is still accepted (the only target).
#
#   context         : eks-agentos-dev from its own kubeconfig (DEV_EKS_KUBECONFIG, default
#                     ~/.kube/agentos-eks-dev.yaml)
#   app namespace   : agentos
#   infra namespace : agentos-infra   (PostgreSQL+pgvector · Temporal · MinIO · Redis · OTel)
#
# This script NEVER touches AgentOps v2 (a different product, LIVE on the developer machine):
# every kubectl/helm call pins the context, and a hard guard aborts unless that context
# resolves to the dev cluster (assert_target_cluster, scripts/lib/sandbox-targets.sh).
#
# What it does: layers values/*.values.eks.yaml, generates NEW infra passwords once (kept in
# Secret agentos-infra/agentos-dev-eks-bootstrap, never printed), exposes ingress-nginx
# (ClusterIP or an internal NLB), builds our images linux/amd64 on the in-cluster BuildKit and
# pushes them to the dev registry (frt/agentos/*, scripts/lib/dev-eks.sh), then the apps with
# values-local.yaml + values-dev-eks.yaml. The external MCP zone (agentos-external) is not on
# EKS yet.
#   DEV_EKS_HOST: the env's public host (default ci-agentos.frt.vn; drives ingress/issuer/
#     redirects — scripts/lib/dev-eks.sh).
#   DEV_EKS_LB_SCHEME: internal (default) | none (ClusterIP — reach it in-cluster, through the
#     DevOps Cloudflare → ALB → Istio route, or `kubectl port-forward`). internet-facing is
#     refused (R-12). An NLB that does not provision fails the run with the controller's reason.
#   DEV_EKS_ALLOW_CIDRS="a.b.c.d/32[,…]": optional NLB source allowlist.
#   AUTH: no Keycloak — the env authenticates against the CI realm (DEV_EKS_OIDC_ISSUER,
#     B 2026-10-30) with its own BFF client from tmp/dev-eks/secrets/oidc-bff-client.json
#     (0600; missing ⇒ fail loud before any write). No realm provisioning runs here.
#
#   install-all.sh [--target eks]
#   install-all.sh --remove-local-keycloak
#       ONLY that: uninstall the env's former Keycloak release + its PVC. Refuses unless the
#       api already runs on the CI realm.
#   install-all.sh --public-route-rollback
#       ONLY that: back to the pre-T-6 public entry (spec prod-istio-routing): uninstall chart
#       agentos-public-route, re-apply VS agentos-public → ingress-nginx (needs ingress-nginx,
#       i.e. before T-9). Also revert networkPolicy.ingressController* in the api/bff/edge-gateway
#       values-dev-eks.yaml and re-deploy them (scripts/deploy-fast.sh --target eks --helm …).
#   DEV_EKS_TRUST_PROXY_HOPS: trusted proxy hops in front of api + BFF (AGENTOS_TRUST_PROXY_HOPS
#     / AGENTOS_BFF_TRUST_PROXY_HOPS, measured per env; unset ⇒ not rendered, old behaviour).
#   COWORK_FEED_HOST / _SCHEME / _BUCKET: upstream of the Cowork update feed (step 10b; all unset
#     ⇒ the non-prod S3 bucket; COWORK_FEED_HOST= (empty) ⇒ in-cluster MinIO).
set -euo pipefail

TARGET="eks"
REMOVE_LOCAL_KC=0
ROUTE_ROLLBACK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --target) TARGET="${2:-}"; shift 2 ;;
    --target=*) TARGET="${1#--target=}"; shift ;;
    --remove-local-keycloak) REMOVE_LOCAL_KC=1; shift ;;
    --public-route-rollback) ROUTE_ROLLBACK=1; shift ;;
    *) echo "unknown arg: $1 (usage: $0 [--target eks] [--remove-local-keycloak] [--public-route-rollback])" >&2; exit 1 ;;
  esac
done
[ "$TARGET" = "eks" ] || { echo "--target must be eks (the kind target was removed, GitLab #1579), got '$TARGET'" >&2; exit 1; }

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
VALUES_DIR="$REPO_ROOT/infra/helm/bootstrap/values"
KCTX="eks-agentos-dev"
INFRA_NS="agentos-infra"
APP_NS="agentos"
INGRESS_NS="ingress-nginx"
POSTGRES_CHART_VERSION="18.6.6"
# Single pgvector version for the build arg AND the tag (must equal the Dockerfile
# ARG + the chart tags in values/postgres.values*.yaml — test_pgvector_version_pin.py).
PGVECTOR_VERSION="0.8.7"
# dev EKS runs PG 17 (parity with CI 17.5 — it holds the CI data mirror, spec dev-env-eks
# R-10). Same Dockerfile, base image passed as a build arg. The tag must equal
# values/postgres.values.eks.yaml image.tag (test_pgvector_version_pin.py).
PG_EKS_BASE="bitnamilegacy/postgresql:17.6.0-debian-12-r4"
PGVECTOR_IMAGE_EKS="agentos/postgresql-pgvector:17.6-pgvector${PGVECTOR_VERSION}"
APP_SERVICES="api ui-v2 worker bff edge-gateway"
KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
[ -f "$KUBECONFIG" ] || { echo "dev-EKS kubeconfig not found: $KUBECONFIG (spec dev-env-eks T-1)" >&2; exit 1; }
export KUBECONFIG
SECRETS_DIR="$REPO_ROOT/tmp/dev-eks/secrets"   # gitignored (tmp/), 0700, never printed
HOST_VALUES_DIR="$REPO_ROOT/tmp/dev-eks/host-values"
# shellcheck source=../../../scripts/lib/dev-eks.sh
. "$REPO_ROOT/scripts/lib/dev-eks.sh"
# shellcheck source=../../../scripts/lib/mcp-mail-eks.sh
. "$REPO_ROOT/scripts/lib/mcp-mail-eks.sh"
dev_eks_check_host
# Auth = the CI realm: the BFF client file must be there BEFORE anything is written.
[ "$REMOVE_LOCAL_KC" -eq 1 ] || [ "$ROUTE_ROLLBACK" -eq 1 ] || dev_eks_oidc_client
DEV_EKS_LOCAL_CA=0; dev_eks_local_ca_host && DEV_EKS_LOCAL_CA=1
DEV_EKS_LB_SCHEME="${DEV_EKS_LB_SCHEME:-internal}"
case "$DEV_EKS_LB_SCHEME" in internal|internet-facing|none) ;;
  *) echo "DEV_EKS_LB_SCHEME must be internal, internet-facing or none" >&2; exit 1 ;; esac
# R-12: the env holds a mirror of CI data — no load balancer the project opens itself may face the
# Internet; public exposure is Cloudflare → DevOps ALB → Istio only (G13).
[ "$DEV_EKS_LB_SCHEME" = internet-facing ] && { echo "DEV_EKS_LB_SCHEME=internet-facing refused: the env holds CI data (spec dev-env-eks R-12)" >&2; exit 1; }
# shellcheck source=../../../scripts/lib/sandbox-targets.sh
. "$REPO_ROOT/scripts/lib/sandbox-targets.sh"

say()  { echo -e "\033[1;36m==>\033[0m $*"; }
die()  { echo -e "\033[1;31m ✗\033[0m $*" >&2; exit 1; }

# ── HARD GUARD ───────────────────────────────────────────────────────────────
# AgentOS v2 is live on this machine. A single stray `helm upgrade` in its
# namespace would take down a running system, so refuse to proceed unless the
# target really is the AgentOS cluster.
assert_target_cluster() {
  case "$APP_NS$INFRA_NS$KCTX" in
    *agentops*) die "refusing to run: a target name contains 'agentops' (v2). This script only bootstraps AgentOS v3." ;;
  esac
  [ "$KCTX" = "eks-agentos-dev" ] || die "refusing to run: context must be eks-agentos-dev, got '$KCTX'."
  assert_sandbox_context "$KCTX" "$APP_NS" "$INFRA_NS" "$INGRESS_NS"
}
assert_target_cluster

kc()   { kube_run "$KCTX" "$@"; }
hlm()  { helm_run "$KCTX" "$@"; }
if [ "$REMOVE_LOCAL_KC" -eq 1 ]; then dev_eks_remove_local_keycloak "$KCTX" "$INFRA_NS" "$APP_NS"; exit 0; fi
if [ "$ROUTE_ROLLBACK" -eq 1 ]; then dev_eks_public_route_rollback "$KCTX" "$APP_NS" "$INGRESS_NS"; exit 0; fi

# psql as the postgres superuser INSIDE the PG pod. The password is read in the pod from
# the chart's own mounted secret file (Bitnami usePasswordFiles), so it never crosses this
# script (the password is the generated one). Extra args go to psql;
# SQL on stdin with `-f -` (kubectl exec -i).
pg_super() {
  kc exec -i -n "$INFRA_NS" postgres-postgresql-0 -- sh -c \
    'PGPASSWORD="$(cat "${POSTGRES_POSTGRES_PASSWORD_FILE:-/dev/null}" 2>/dev/null)"; PGPASSWORD="${PGPASSWORD:-${POSTGRES_POSTGRES_PASSWORD:-}}"; export PGPASSWORD; exec psql -U postgres -v ON_ERROR_STOP=1 "$@"' \
    psql "$@"
}

# ── overlays, allowlist, generated infra passwords ──────────────────────────
# vals <chart-base> → sets VALS=( -f base -f base.eks [ -f secrets/base ] ) for helm.
vals() {
  VALS=(-f "$VALUES_DIR/$1.values.yaml" -f "$VALUES_DIR/$1.values.eks.yaml")
  [ -f "$SECRETS_DIR/$1.values.yaml" ] && VALS+=(-f "$SECRETS_DIR/$1.values.yaml")
  return 0
}
# Same placement for raw manifests / probe pods as the overlays give the charts.
EKS_POD_SCHEDULING='{"nodeSelector":{"karpenter.sh/nodepool":"eks-agentos"},"tolerations":[{"key":"dedicated","operator":"Equal","value":"agentos","effect":"NoSchedule"}]}'
EKS_SECRET_NAME="agentos-dev-eks-bootstrap"
EKS_SECRET_KEYS="pg_postgres pg_app pg_temporal kc_admin kc_db kc_db_postgres minio_root kc_runtime kc_runtime_fptshop kc_runtime_longchau vault_key edge_signing_seed edge_signing_pub edge_internal_token browser_internal_token kc_admin_client fptchat_bot_token"

eks_allow_cidrs() {   # DEV_EKS_ALLOW_CIDRS → helm list literal {a,b}; fail loud (R-4)
  local raw="${DEV_EKS_ALLOW_CIDRS:-}" c out=""
  [ -n "$raw" ] || die "DEV_EKS_ALLOW_CIDRS is required for an internet-facing NLB (IP allowlist, R-4), e.g. DEV_EKS_ALLOW_CIDRS=\$(curl -s https://checkip.amazonaws.com)/32"
  for c in $(printf '%s' "$raw" | tr ', ' '  '); do
    printf '%s' "$c" | grep -E >/dev/null '^([0-9]{1,3}\.){3}[0-9]{1,3}/([0-9]|[12][0-9]|3[0-2])$' \
      || die "DEV_EKS_ALLOW_CIDRS: '$c' is not an IPv4 CIDR"
    case "$c" in 0.0.0.0/*) die "DEV_EKS_ALLOW_CIDRS: refusing an open range ($c) — demo users live here (R-4)" ;; esac
    out="${out:+$out,}$c"
  done
  [ -n "$out" ] || die "DEV_EKS_ALLOW_CIDRS has no CIDR"
  printf '{%s}' "$out"
}

# Generate the env's infra passwords ONCE and keep them in a cluster Secret (the source of
# truth — a PG/Keycloak PVC keeps the password it was initialised with, so a re-run must
# reuse, never regenerate). Materialised as 0600 files + per-chart helm values under
# $SECRETS_DIR for this run; nothing is echoed. Never the CI values.
eks_infra_secrets() {
  local k raw="$SECRETS_DIR/raw" args=() PY="${DEV_EKS_PYTHON:-}" cand
  # Needs `cryptography` (Fernet, Ed25519): the repo venv — in a git worktree, the main
  # checkout's — else python3; checked up front so a missing module fails before any write.
  if [ -z "$PY" ]; then
    for cand in "$REPO_ROOT/.venv/bin/python" \
                "$(cd "$(git -C "$REPO_ROOT" rev-parse --git-common-dir)/.." 2>/dev/null && pwd)/.venv/bin/python" python3; do
      if "$cand" -c 'import cryptography' >/dev/null 2>&1; then PY="$cand"; break; fi
    done
  fi
  [ -n "$PY" ] || die "no python with the 'cryptography' module (set DEV_EKS_PYTHON)"
  ( umask 077; mkdir -p "$raw" ); chmod 700 "$SECRETS_DIR" "$raw"
  # Only a NotFound means "first run": any other read failure (Forbidden, API still down after
  # kube_run's retries) must STOP — regenerating would overwrite vault_key (the env's mirrored CI
  # key: every vault row becomes undecryptable) and pg_postgres (PG keeps its old one). Review !98.
  local eks_err
  if eks_err="$(kc get secret "$EKS_SECRET_NAME" -n "$INFRA_NS" -o name 2>&1 >/dev/null)"; then
    say "infra passwords: reusing Secret $INFRA_NS/$EKS_SECRET_NAME"
    for k in $EKS_SECRET_KEYS; do
      ( umask 077; kc get secret "$EKS_SECRET_NAME" -n "$INFRA_NS" -o "jsonpath={.data.$k}" | base64 -d > "$raw/$k" )
    done
  else
    # A pattern match, not `printf | grep -q`: under pipefail grep -q exits on the first match
    # and printf's SIGPIPE turned a FOUND NotFound into "not found" (TD-1148, #1581).
    case "$eks_err" in
      *NotFound*) ;;
      *) die "cannot read Secret $INFRA_NS/$EKS_SECRET_NAME (refusing to regenerate the env's keys): $eks_err" ;;
    esac
  fi
  # Generate every key that is missing (first run, or a key added later) — existing keys
  # are never regenerated. Fernet + Ed25519 keys need their own formats.
  local missing=0
  for k in $EKS_SECRET_KEYS; do
    [ -s "$raw/$k" ] && continue
    missing=1
    case "$k" in
      vault_key|edge_signing_pub) ;;   # derived/created below
      edge_signing_seed)
        ( umask 077; "$PY" -c 'import base64,sys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as s
k=Ed25519PrivateKey.generate()
e=lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
open(sys.argv[1],"w").write(e(k.private_bytes(s.Encoding.Raw,s.PrivateFormat.Raw,s.NoEncryption())))
open(sys.argv[2],"w").write(e(k.public_key().public_bytes(s.Encoding.Raw,s.PublicFormat.Raw)))' \
          "$raw/edge_signing_seed" "$raw/edge_signing_pub" ) ;;
      *) ( umask 077; openssl rand -hex 24 | tr -d '\n' > "$raw/$k" ) ;;
    esac
  done
  if [ ! -s "$raw/vault_key" ]; then
    ( umask 077; "$PY" -c 'import sys
from cryptography.fernet import Fernet
open(sys.argv[1],"w").write(Fernet.generate_key().decode())' "$raw/vault_key" )
  fi
  if [ "$missing" -eq 1 ]; then
    say "infra passwords: generated the missing keys → Secret $INFRA_NS/$EKS_SECRET_NAME"
    for k in $EKS_SECRET_KEYS; do
      [ -s "$raw/$k" ] || die "could not generate $k"
      args+=("--from-file=$k=$raw/$k")
    done
    kc create secret generic "$EKS_SECRET_NAME" -n "$INFRA_NS" "${args[@]}" \
      --dry-run=client -o yaml | kc apply -f - >/dev/null
  fi
  pw() { cat "$raw/$1"; }
  # Optional key, NOT in EKS_SECRET_KEYS: a Keycloak-issued client secret must never be generated
  # here. Empty ⇒ the embed SSO exchange stays off (503 embed_misconfigured). Spec
  # kb-chat-mobile-embed T-6; set it with `kubectl patch secret … kc_embed_client` after
  # infra/keycloak/provision-embed-client.py --apply.
  local embed_secret=""
  embed_secret="$(kc get secret "$EKS_SECRET_NAME" -n "$INFRA_NS" -o 'jsonpath={.data.kc_embed_client}' 2>/dev/null | base64 -d 2>/dev/null || true)"
  ( umask 077
    printf 'auth:\n  postgresPassword: "%s"\n  password: "%s"\n' "$(pw pg_postgres)" "$(pw pg_app)" \
      > "$SECRETS_DIR/postgres.values.yaml"
    printf 'auth:\n  adminPassword: "%s"\npostgresql:\n  auth:\n    postgresPassword: "%s"\n    password: "%s"\n' \
      "$(pw kc_admin)" "$(pw kc_db_postgres)" "$(pw kc_db)" > "$SECRETS_DIR/keycloak.values.yaml"
    printf 'server:\n  config:\n    persistence:\n      datastores:\n        default:\n          sql:\n            password: "%s"\n        visibility:\n          sql:\n            password: "%s"\n' \
      "$(pw pg_temporal)" "$(pw pg_temporal)" > "$SECRETS_DIR/temporal.values.yaml"
    printf 'auth:\n  rootPassword: "%s"\n' "$(pw minio_root)" > "$SECRETS_DIR/minio.values.yaml"
    # App charts' real-values files (the dev-EKS twin of the gitignored chart secret.yaml;
    # scripts/deploy-fast.sh --target eks --helm reads the SAME files).
    # DSN built from the generated password (user `agentos` = postgres.values.yaml auth.username).
    local cred db
    cred="agentos:$(pw pg_app)"
    db="postgresql://${cred}@postgres-postgresql.${INFRA_NS}.svc.cluster.local:5432/agentos"
    # The api PRESIGNS S3 URLs (edge uploads, downloads): it needs the SAME MinIO pair as
    # the worker — without it it signs with the code default and MinIO answers 403.
    printf 'secrets:\n  AGENTOS_DB_URL: "%s"\n  AGENTOS_S3_ACCESS_KEY: "minioadmin"\n  AGENTOS_S3_SECRET_KEY: "%s"\n  AGENTOS_FPTCHAT_BOT_TOKEN: "%s"\n  AGENTOPS_VAULT_KEY: "%s"\n  BROWSER_WORKER_INTERNAL_TOKEN: "%s"\n  AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET: "%s"\n  AGENTOS_EDGE_SIGNING_KEY: "%s"\n  AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET: "%s"\n' \
      "$db" "$(pw minio_root)" "$(pw fptchat_bot_token)" "$(pw vault_key)" "$(pw browser_internal_token)" "$(pw kc_admin_client)" "$(pw edge_signing_seed)" "$embed_secret" \
      > "$SECRETS_DIR/agentos-api.secret.yaml"
    printf 'secrets:\n  AGENTOS_DB_URL: "%s"\n  AGENTOS_S3_ACCESS_KEY: "minioadmin"\n  AGENTOS_S3_SECRET_KEY: "%s"\n  AGENTOPS_VAULT_KEY: "%s"\n  AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP: "%s"\n  AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU: "%s"\n  AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET: "%s"\n  BROWSER_WORKER_INTERNAL_TOKEN: "%s"\n  ANTHROPIC_API_KEY: ""\n  AGENTOS_EDGE_SIGNING_KEY: "%s"\n' \
      "$db" "$(pw minio_root)" "$(pw vault_key)" "$(pw kc_runtime_fptshop)" "$(pw kc_runtime_longchau)" \
      "$(pw kc_admin_client)" "$(pw browser_internal_token)" "$(pw edge_signing_seed)" > "$SECRETS_DIR/agentos-worker.secret.yaml"
    printf 'secrets:\n  AGENTOS_EDGE_INTERNAL_TOKEN: "%s"\n  AGENTOS_EDGE_SIGNING_PUBKEY: "%s"\n' \
      "$(pw edge_internal_token)" "$(pw edge_signing_pub)" > "$SECRETS_DIR/agentos-edge-gateway.secret.yaml"
  )
}

# 1. registry + in-cluster builder
say "Target: dev EKS (context $KCTX)"
EKS_ALLOW_LIST=""
if [ "$DEV_EKS_LB_SCHEME" = "internet-facing" ] || [ -n "${DEV_EKS_ALLOW_CIDRS:-}" ]; then
  EKS_ALLOW_LIST="$(eks_allow_cidrs)"
fi
say "public host $DEV_EKS_HOST · NLB scheme $DEV_EKS_LB_SCHEME"
mkdir -p "$HOST_VALUES_DIR"
ecr_login
trap 'eks_docker_config_cleanup' EXIT
# Every image is built by the in-cluster BuildKit (scripts/lib/eks-builder.sh, spec
# dev-env-eks T-10, G13): no local daemon; unreachable builder ⇒ stop here.
eks_builder_ensure "$KCTX"
EKS_TAG="$(ecr_git_tag "$REPO_ROOT")"
say "dev registry resolved (prefix $DEV_EKS_ECR_PREFIX); app image tag $EKS_TAG"

# 2. helm repos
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
eks_infra_secrets

# 4. ingress-nginx
# Default certificate: a .test/.localhost host keeps the local CA leaf (scripts/local-ca.sh,
# spec cowork-windows R-8); any other host gets a self-signed leaf (dev_eks_tls_secret). The
# secret exists BEFORE the controller starts; its name must equal SECRET_NAME in
# scripts/local-ca.sh.
if [ "$DEV_EKS_LOCAL_CA" -eq 0 ]; then
  say "Ingress default certificate: self-signed leaf for $DEV_EKS_HOST (local CA is .test-only)"
  dev_eks_tls_secret "$INFRA_NS" agentos-local-tls "$KCTX"
else
  say "Local CA: ingress default certificate (scripts/local-ca.sh)"
  LOCAL_CA_CONTEXT="$KCTX" LOCAL_CA_SKIP_CONTROLLER_CHECK=1 bash "$REPO_ROOT/scripts/local-ca.sh" apply
fi

say "Install ingress-nginx"
# STANDALONE values file (NLB or ClusterIP, no hostPort) + the optional IP allowlist (R-4).
INGRESS_ARGS=(-f "$VALUES_DIR/ingress.values.eks.yaml")
if [ "$DEV_EKS_LB_SCHEME" = "none" ]; then
  INGRESS_ARGS+=(--set controller.service.type=ClusterIP)
else
  INGRESS_ARGS+=(--set-string "controller.service.annotations.service\.beta\.kubernetes\.io/aws-load-balancer-scheme=$DEV_EKS_LB_SCHEME")
fi
[ -n "$EKS_ALLOW_LIST" ] && INGRESS_ARGS+=(--set "controller.service.loadBalancerSourceRanges=$EKS_ALLOW_LIST")
hlm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  -n "$INGRESS_NS" "${INGRESS_ARGS[@]}" \
  --set-string "controller.extraArgs.default-ssl-certificate=$INFRA_NS/agentos-local-tls" \
  --wait --timeout 6m
# The public route itself is installed after the apps (step 10c): it targets their Services.
# CI deployer (spec ci-deploy-eks): ECR push token from External Secrets + least-privilege SA.
kc apply -f "$REPO_ROOT/infra/eks/ci-deployer.yaml" >/dev/null
if [ "$DEV_EKS_LB_SCHEME" != "none" ]; then
  # helm --wait does not wait for a cloud LB: an NLB AWS refuses stays <pending> forever
  # with the reason only in the controller's events. Fail loud with that reason instead.
  say "Wait for the NLB ($DEV_EKS_LB_SCHEME) to be provisioned"
  lb_wait=0
  until [ -n "$(kc get svc ingress-nginx-controller -n "$INGRESS_NS" -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null)" ]; do
    lb_wait=$((lb_wait + 10))
    if [ "$lb_wait" -gt 300 ]; then
      lb_reason="$(kc get events -n "$INGRESS_NS" --field-selector involvedObject.name=ingress-nginx-controller,type=Warning \
        --sort-by=.lastTimestamp -o jsonpath='{range .items[-1:]}{.message}{end}' 2>/dev/null)"
      die "NLB not provisioned after 300s: ${lb_reason:-no controller event}. Use DEV_EKS_LB_SCHEME=none (ClusterIP) until DevOps provides an entry point."
    fi
    sleep 10
  done
fi

# 5. No Keycloak (spec dev-env-eks R-9): the env authenticates against the CI realm.

# 6. infra helm installs
# The pgvector PG image (infra/postgres/pgvector.Dockerfile on the PG 17 base), built
# linux/amd64 in-cluster and pushed once per tag (tag = PG + pgvector).
PGV_REPO="postgresql-pgvector"; PGV_TAG="${PGVECTOR_IMAGE_EKS##*:}"
if ecr_tag_exists "$PGV_REPO" "$PGV_TAG"; then
  say "pgvector image $DEV_EKS_ECR_PREFIX/$PGV_REPO:$PGV_TAG already in the dev registry"
else
  say "Build linux/amd64 + push $DEV_EKS_ECR_PREFIX/$PGV_REPO:$PGV_TAG"
  mkdir -p "$REPO_ROOT/tmp/dev-eks"
  eks_build_push "$REPO_ROOT/infra/postgres/pgvector.Dockerfile" "$REPO_ROOT/infra/postgres" \
    "$(ecr_repo "$PGV_REPO"):$PGV_TAG" "$REPO_ROOT/tmp/dev-eks/build-pgvector.log" \
    --build-arg "BITNAMI_BASE=${PG_EKS_BASE}" --build-arg "PGVECTOR_VERSION=v${PGVECTOR_VERSION}" \
    || die "pgvector build/push failed (tmp/dev-eks/build-pgvector.log)"
fi

say "Install Postgres"
vals postgres
VALS+=(--set "image.registry=$ECR_REGISTRY" --set "image.repository=$DEV_EKS_ECR_PREFIX/postgresql-pgvector")
hlm upgrade --install postgres bitnami/postgresql \
  --version "$POSTGRES_CHART_VERSION" \
  -n "$INFRA_NS" "${VALS[@]}" --wait --timeout 10m

# The app role cannot CREATE EXTENSION (needs superuser); without it the
# knowledge-layer migration silently skips and KB vector search stays off.
say "Enable pgvector extension in the agentos DB"
pg_super -d agentos -tAc "CREATE EXTENSION IF NOT EXISTS vector;" </dev/null
# An existing DB keeps the OLD extension version after an image bump until it is
# updated explicitly; idempotent (a no-op when already at the image's version).
pg_super -d agentos -tAc "ALTER EXTENSION vector UPDATE;" </dev/null

# The core migration wants to create two NOLOGIN roles (domain_reader /
# domain_writer) for DB-level domain isolation. The app role cannot: only a role
# with CREATEROLE may create roles, so without this the migration logs
#   "domain reader/writer DB sandbox NOT provisioned — app DB role lacks privilege"
# and silently degrades to app-layer validation only. Granting CREATEROLE to the
# app role here (superuser step, same class as CREATE EXTENSION above) turns the
# isolation ON instead of leaving a security feature quietly off.
say "Grant CREATEROLE to the agentos app role (enables the domain reader/writer sandbox)"
pg_super -tAc "ALTER ROLE agentos CREATEROLE;" </dev/null

say "Ensure Temporal role on the agentos Postgres"
# Password: the generated one — piped on stdin, never argv.
TEMPORAL_DB_PW="$(cat "$SECRETS_DIR/raw/pg_temporal")"
printf "DO \$\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='temporal') THEN CREATE ROLE temporal LOGIN CREATEDB PASSWORD '%s'; END IF; END \$\$;\n" \
  "$TEMPORAL_DB_PW" | pg_super -q -f - >/dev/null

say "Install Temporal"
vals temporal
hlm upgrade --install temporal temporal/temporal \
  --version "${TEMPORAL_CHART_VERSION:-1.7.0}" \
  -n "$INFRA_NS" "${VALS[@]}" --wait --timeout 20m

say "Install MinIO"
vals minio
hlm upgrade --install minio bitnami/minio \
  -n "$INFRA_NS" "${VALS[@]}" --wait --timeout 10m
dev_eks_sync_minio_root "$KCTX" "$INFRA_NS" "$SECRETS_DIR/raw/minio_root"

say "Install OpenTelemetry Collector"
vals otel
hlm upgrade --install otel open-telemetry/opentelemetry-collector \
  -n "$INFRA_NS" "${VALS[@]}" --wait --timeout 10m

say "Install Redis (serving-tier cache + SSE fan-out; app REDIS_URL targets it)"
kc apply -n "$INFRA_NS" -f "$REPO_ROOT/infra/k8s/local/redis.yaml"
# idempotent merge patch; `apply` keeps fields it never set
kc patch deploy redis -n "$INFRA_NS" --type merge \
  -p "{\"spec\":{\"template\":{\"spec\":$EKS_POD_SCHEDULING}}}" >/dev/null
kc rollout status deploy/redis -n "$INFRA_NS" --timeout=5m

# 8-9. linux/amd64 builds pushed to the dev registry, in parallel; a clean tree
# reuses a tag that is already there.
say "Build linux/amd64 + push agentos-<svc>:$EKS_TAG (parallel; logs tmp/dev-eks/build-<svc>.log)"
mkdir -p "$REPO_ROOT/tmp/dev-eks"
BUILD_PIDS=""
for svc in $APP_SERVICES; do
  if ecr_tag_exists "agentos-$svc" "$EKS_TAG"; then say "  agentos-$svc:$EKS_TAG already pushed"; continue; fi
  eks_build_push "$REPO_ROOT/infra/docker/${svc}.Dockerfile" "$REPO_ROOT" \
    "$(ecr_repo "agentos-$svc"):$EKS_TAG" "$REPO_ROOT/tmp/dev-eks/build-$svc.log" &
  BUILD_PIDS="$BUILD_PIDS $!:$svc"
done
BUILD_FAIL=0
for entry in $BUILD_PIDS; do
  wait "${entry%%:*}" || { BUILD_FAIL=1; echo " ✗ build/push failed: ${entry#*:} (tmp/dev-eks/build-${entry#*:}.log)" >&2; }
done
[ "$BUILD_FAIL" -eq 0 ] || die "image build/push failed"

# 10. App helm installs
say "Install agentos apps"
chart_args() {   # $1 = service → echoes the -f / --set-string args for that chart
  local svc="$1" chart="$REPO_ROOT/infra/helm/agentos-$1" args=()
  # values.yaml → values-local.yaml (shared sandbox wiring) → values-dev-eks.yaml, the
  # generated real-values file, and the pushed image (registry host never in the repo).
  [ -f "$chart/values-local.yaml" ] && args+=(-f "$chart/values-local.yaml")
  args+=(-f "$chart/values-dev-eks.yaml")
  # Host values first: for bff they also (re)write its secret values file (OIDC client).
  dev_eks_host_values "$svc" "$HOST_VALUES_DIR/agentos-$svc.yaml"
  [ -f "$SECRETS_DIR/agentos-$svc.secret.yaml" ] && args+=(-f "$SECRETS_DIR/agentos-$svc.secret.yaml")
  args+=(-f "$HOST_VALUES_DIR/agentos-$svc.yaml")
  args+=(--set "image.repository=$(ecr_repo "agentos-$svc")" --set-string "image.tag=$EKS_TAG")
  # `deploy-fast.sh --target eks` rolls images with `kubectl set image`, which takes field
  # ownership of .image; helm (server-side apply) is the declared owner, so it reclaims it.
  args+=(--force-conflicts)
  if [ "$svc" = "worker" ]; then
    args+=(--set "browserWorker.image.repository=$(ecr_repo agentos-worker)" --set-string "browserWorker.image.tag=$EKS_TAG")
  fi
  printf '%s\n' "${args[@]}"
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

# 10a. The api reads the BFF's and the Edge Gateway's internal tokens from THEIR
# Secrets (secretKeyRef optional: true), which exist only after those charts installed —
# i.e. after the api pod started on a first install. A pod resolves env at start, so it
# would run without them and both doors fail closed (BFF password login 503). Restart the
if ! kc exec -n "$APP_NS" deploy/agentos-api -c api -- \
     sh -c '[ -n "$AGENTOS_BFF_INTERNAL_TOKEN" ] && [ -n "$AGENTOS_EDGE_INTERNAL_TOKEN" ]' 2>/dev/null; then
  say "api started before the bff/edge Secrets existed — restarting it to pick them up"
  kc rollout restart deploy/agentos-api -n "$APP_NS" >/dev/null
  kc rollout status deploy/agentos-api -n "$APP_NS" --timeout=6m
fi

# 10b. RAI Cowork update feed — read-only front door (infra/k8s/local/cowork-updates.yaml) to the
# bucket the release job writes. Default = the non-prod S3 bucket of job cowork-release-ci (ITBU-12996;
# anonymous s3:GetObject on updates/*). COWORK_FEED_HOST= (empty) keeps the manifest's in-cluster MinIO.
# The three values replace the documented anchors of the manifest (its header; spec prod-istio-routing
# T-7). An external upstream also needs a NetworkPolicy egress rule (the manifest allows MinIO :9000
# only) — not created here; this cluster does not enforce policies today.
if [ -z "${COWORK_FEED_HOST+set}${COWORK_FEED_SCHEME:-}${COWORK_FEED_BUCKET:-}" ]; then
  COWORK_FEED_HOST=s3-han02.fptcloud.com COWORK_FEED_SCHEME=https COWORK_FEED_BUCKET=agentos-cowork-releases-nonprod
fi
COWORK_SED=(-e "s#host: agentos.test#host: $DEV_EKS_HOST#")
if [ -n "${COWORK_FEED_HOST:-}" ]; then
  COWORK_FEED_SCHEME="${COWORK_FEED_SCHEME:-http}" COWORK_FEED_BUCKET="${COWORK_FEED_BUCKET:-cowork-releases}"
  case "$COWORK_FEED_SCHEME" in http|https) ;; *) die "COWORK_FEED_SCHEME must be http or https" ;; esac
  printf '%s' "$COWORK_FEED_HOST" | grep -E >/dev/null '^[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]{1,5})?$' \
    || die "COWORK_FEED_HOST='$COWORK_FEED_HOST' is not host[:port]"
  printf '%s' "$COWORK_FEED_BUCKET" | grep -E >/dev/null '^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$' \
    || die "COWORK_FEED_BUCKET='$COWORK_FEED_BUCKET' is not a bucket name"
  COWORK_SED+=(-e "s#proxy_pass http://minio.agentos-infra.svc.cluster.local:9000/#proxy_pass $COWORK_FEED_SCHEME://$COWORK_FEED_HOST/#"
               -e "s#\"minio.agentos-infra.svc.cluster.local:9000\";#\"$COWORK_FEED_HOST\";#"
               -e "s#/cowork-releases/updates/;#/$COWORK_FEED_BUCKET/updates/;#")
  say "Cowork update feed upstream: $COWORK_FEED_SCHEME://$COWORK_FEED_HOST/$COWORK_FEED_BUCKET"
elif [ -n "${COWORK_FEED_SCHEME:-}${COWORK_FEED_BUCKET:-}" ]; then
  die "COWORK_FEED_SCHEME / COWORK_FEED_BUCKET is set but COWORK_FEED_HOST is empty"
fi
say "Apply Cowork update feed (/cowork/updates — GET/HEAD only)"
sed "${COWORK_SED[@]}" "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml" | kc apply -n "$APP_NS" -f -
COWORK_DEPLOY="$(kc get -f "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml" -n "$APP_NS" -o name | grep '^deployment' || true)"
if [ -n "$COWORK_DEPLOY" ]; then
  kc patch "$COWORK_DEPLOY" -n "$APP_NS" --type merge -p "{\"spec\":{\"template\":{\"spec\":$EKS_POD_SCHEDULING}}}" >/dev/null
fi

# 10c. Public route (spec prod-istio-routing T-6): chart agentos-public-route in the app
# namespace on DevOps' Istio gateway → the app Services directly; removes the pre-T-6 objects
# from the ingress-nginx namespace. Rollback: install-all.sh --public-route-rollback.
dev_eks_public_route "$KCTX" "$APP_NS" "$INGRESS_NS"

# 10d. MCP: mock company systems + the ONE MCP gateway (spec mcp-enablement R-11)
# The mocks (infra/eks/mcp-mocks.yaml) stand in
# for Inside / SSC; agentgateway (infra/helm/agentos-mcp-gateway, upstream chart pinned
# v1.6.0) is the only MCP endpoint AgentOS calls: JWT strict against the CI realm, per-tool
# CEL RBAC, caller-token passthrough, OTel traces. ClusterIP only — no Ingress for either.
say "Build + push the MCP mock image, apply the mocks"
# The manifest names `mcp-mock:dev`: swapped for our pushed image; placement patched in.
MOCK_IMG="$(ecr_repo mcp-mock):$EKS_TAG"
ecr_tag_exists mcp-mock "$EKS_TAG" || eks_build_push "$REPO_ROOT/tools/mcp_mock/Dockerfile" "$REPO_ROOT" \
  "$MOCK_IMG" "$REPO_ROOT/tmp/dev-eks/build-mcp-mock.log" \
  || die "mcp-mock build/push failed (tmp/dev-eks/build-mcp-mock.log)"
sed -e "s#image: mcp-mock:dev#image: $MOCK_IMG#" -e "s#imagePullPolicy: Never#imagePullPolicy: IfNotPresent#" \
  "$REPO_ROOT/infra/eks/mcp-mocks.yaml" | kc apply -f -
for d in $(sed -e "s#image: mcp-mock:dev#image: $MOCK_IMG#" "$REPO_ROOT/infra/eks/mcp-mocks.yaml" | kc get -f - -o name | grep '^deployment'); do
  kc patch "$d" -n "$APP_NS" --type merge -p "{\"spec\":{\"template\":{\"spec\":$EKS_POD_SCHEDULING}}}" >/dev/null
done
# The real mail MCP server (spec mail-worker T-4, infra/eks/mcp-mail.yaml, ns agentos-mcps):
# Aegis reaches it through Kong AgentOS. Its three Secrets come from files outside the repo;
# a missing file skips mcp-mail with a warning (the platform does not depend on it), a
# present but incomplete one stops.
dev_eks_mcp_mail "$KCTX" "$REPO_ROOT" "$EKS_TAG" "$EKS_POD_SCHEDULING"
# The teach_byot lane's own login portal (GitLab #1601, infra/eks/byot-mock-portal.yaml) runs
# on that same mcp-mock image + placement: ONE apply path, shared with the lane's verify (the
# sources' sha on the pod template), so the lane never sees a portal built from other files.
say "Apply the teach_byot mock portal (byot-mock-portal, ClusterIP only)"
E2E_KCTX="$KCTX" python3 "$REPO_ROOT/scripts/e2e/teach_byot_portal.py" --apply \
  || die "byot-mock-portal apply failed (python3 scripts/e2e/teach_byot_portal.py --apply)"
dev_eks_host_values mcp-gateway "$HOST_VALUES_DIR/agentos-mcp-gateway.yaml"
MCPGW_EXTRA=(-f "$MCPGW_CHART/values-dev-eks.yaml" -f "$HOST_VALUES_DIR/agentos-mcp-gateway.yaml")
say "helm upgrade --install agentos-mcp-gateway (agentgateway v1.6.0)"
helm dependency build "$MCPGW_CHART" >/dev/null
hlm upgrade --install agentos-mcp-gateway "$MCPGW_CHART" -n "$APP_NS" \
  -f "$MCPGW_CHART/values.yaml" -f "$MCPGW_CHART/values-local.yaml" ${MCPGW_EXTRA[@]:+"${MCPGW_EXTRA[@]}"} --wait --timeout 4m

# The external MCP zone (10e/10f: own namespace, egress proxy, vendor-rest adapter) is
# not wired for EKS yet — the core path above does not depend on it.
NLB_HOST="$(kc get svc ingress-nginx-controller -n "$INGRESS_NS" -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true)"
say "READY (dev EKS). External MCP zone: not on EKS yet."
if [ "$DEV_EKS_LB_SCHEME" = "none" ]; then
  cat <<EOF
  ingress-nginx is ClusterIP (no cloud LB). Reach it through the API server:
  kubectl --context $KCTX port-forward -n $INGRESS_NS svc/ingress-nginx-controller 18443:443 &
  curl -sk --connect-to $DEV_EKS_HOST:443:127.0.0.1:18443 https://$DEV_EKS_HOST/api/healthz
EOF
else
  cat <<EOF
  NLB: $NLB_HOST
  curl -sk --resolve $DEV_EKS_HOST:443:\$(dig +short $NLB_HOST | head -1) https://$DEV_EKS_HOST/api/healthz
EOF
fi
cat <<EOF
  auth: CI realm $DEV_EKS_OIDC_ISSUER, BFF client $DEV_EKS_OIDC_CLIENT_ID (no Keycloak here)
  E2E:  bash scripts/e2e-local.sh --quick   (accounts: tmp/dev-eks/secrets/e2e-users.json)
  KUBECONFIG=$KUBECONFIG kubectl --context $KCTX get pods -n $APP_NS
EOF
