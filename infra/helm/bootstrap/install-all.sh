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
#
# TARGETS (spec dev-env-eks R-1) — default stays kind, unchanged:
#   install-all.sh                 kind cluster `agentos` on this Mac (everything below)
#   install-all.sh --target eks    the AWS EKS dev cluster, context `eks-agentos-dev` from
#                                  its own kubeconfig (DEV_EKS_KUBECONFIG, default
#                                  ~/.kube/agentos-eks-dev.yaml). Skips kind create/load,
#                                  layers values/*.values.eks.yaml, generates NEW infra
#                                  passwords once (kept in Secret agentos-infra/
#                                  agentos-dev-eks-bootstrap, never printed), exposes
#                                  ingress-nginx as an IP-allowlisted NLB, builds our images
#                                  linux/amd64 and pushes them to the dev registry
#                                  (frt/agentos/*, scripts/lib/dev-eks.sh), then the
#                                  apps with values-local.yaml + values-dev-eks.yaml.
#                                  The external MCP zone (10e/10f) is not on EKS yet.
#                                  DEV_EKS_HOST: the env's public host (default dev-agentos.frt.vn;
#                                  drives ingress/issuer/redirects — scripts/lib/dev-eks.sh).
#                                  DEV_EKS_LB_SCHEME: internal (default) | internet-facing |
#                                  none (ClusterIP — reach it in-cluster, e.g. a Cloudflare
#                                  Tunnel, or `kubectl port-forward`). An NLB that does not
#                                  provision fails the run with the controller's reason.
#                                  DEV_EKS_ALLOW_CIDRS="a.b.c.d/32[,…]": NLB source allowlist,
#                                  REQUIRED when internet-facing (interim Mac test only —
#                                  public access is meant to go through Cloudflare).
#                                  AUTH: no Keycloak on EKS — the env authenticates
#                                  against the CI realm (DEV_EKS_OIDC_ISSUER, B 2026-10-30)
#                                  with its own BFF client from tmp/dev-eks/secrets/
#                                  oidc-bff-client.json (0600; missing ⇒ fail loud before any
#                                  write). No realm provisioning runs in this mode.
#   install-all.sh --target eks --remove-local-keycloak
#                                  ONLY that: uninstall the env's former Keycloak release +
#                                  its PVC. Refuses unless the api already runs on the CI realm.
set -euo pipefail

TARGET="kind"
REMOVE_LOCAL_KC=0
while [ $# -gt 0 ]; do
  case "$1" in
    --target) TARGET="${2:-}"; shift 2 ;;
    --target=*) TARGET="${1#--target=}"; shift ;;
    --remove-local-keycloak) REMOVE_LOCAL_KC=1; shift ;;
    *) echo "unknown arg: $1 (usage: $0 [--target kind|eks] [--remove-local-keycloak])" >&2; exit 1 ;;
  esac
done
case "$TARGET" in kind|eks) ;; *) echo "--target must be kind or eks, got '$TARGET'" >&2; exit 1 ;; esac
if [ "$REMOVE_LOCAL_KC" -eq 1 ] && [ "$TARGET" != "eks" ]; then
  echo "--remove-local-keycloak is for --target eks only (kind keeps its realm)" >&2; exit 1
fi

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
# dev EKS runs PG 17 (parity with CI 17.5 — it holds the CI data mirror, spec dev-env-eks
# R-10); kind stays on 16.4. Same Dockerfile, base image passed as a build arg. The tag
# must equal values/postgres.values.eks.yaml image.tag (test_pgvector_version_pin.py).
PG_EKS_BASE="bitnamilegacy/postgresql:17.6.0-debian-12-r4"
PGVECTOR_IMAGE_EKS="agentos/postgresql-pgvector:17.6-pgvector${PGVECTOR_VERSION}"
KC_REALM="agentos"
APP_SERVICES="api ui-v2 worker bff edge-gateway"
if [ "$TARGET" = "eks" ]; then
  KCTX="eks-agentos-dev"
  KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
  [ -f "$KUBECONFIG" ] || { echo "dev-EKS kubeconfig not found: $KUBECONFIG (spec dev-env-eks T-1)" >&2; exit 1; }
  export KUBECONFIG
  SECRETS_DIR="$REPO_ROOT/tmp/dev-eks/secrets"   # gitignored (tmp/), 0700, never printed
  HOST_VALUES_DIR="$REPO_ROOT/tmp/dev-eks/host-values"
  # shellcheck source=../../../scripts/lib/dev-eks.sh
  . "$REPO_ROOT/scripts/lib/dev-eks.sh"
  dev_eks_check_host
  # Auth = the CI realm: the BFF client file must be there BEFORE anything is written.
  [ "$REMOVE_LOCAL_KC" -eq 1 ] || dev_eks_oidc_client
  DEV_EKS_LOCAL_CA=0; dev_eks_local_ca_host && DEV_EKS_LOCAL_CA=1
  DEV_EKS_LB_SCHEME="${DEV_EKS_LB_SCHEME:-internal}"
  case "$DEV_EKS_LB_SCHEME" in internal|internet-facing|none) ;;
    *) echo "DEV_EKS_LB_SCHEME must be internal, internet-facing or none" >&2; exit 1 ;; esac
  # R-12: the env holds a mirror of CI data — no load balancer the project opens itself may face the
  # Internet; public exposure is Cloudflare → DevOps ALB → Istio only (G13).
  [ "$DEV_EKS_LB_SCHEME" = internet-facing ] && { echo "DEV_EKS_LB_SCHEME=internet-facing refused: the env holds CI data (spec dev-env-eks R-12)" >&2; exit 1; }
fi
# shellcheck source=../../../scripts/lib/sandbox-targets.sh
. "$REPO_ROOT/scripts/lib/sandbox-targets.sh"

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
  if [ "$TARGET" = "eks" ]; then
    [ "$KCTX" = "eks-agentos-dev" ] || die "refusing to run: --target eks needs context eks-agentos-dev, got '$KCTX'."
    assert_sandbox_context "$KCTX" "$APP_NS" "$INFRA_NS" "$INGRESS_NS"
    return
  fi
  [ "$KCTX" = "kind-agentos" ] || die "refusing to run: kube context must be kind-agentos, got '$KCTX'."
  # kind: the context exists only after `kind create` — checked again right after it.
  if kubectl config get-contexts -o name | grep >/dev/null -x "$KCTX"; then
    assert_sandbox_context "$KCTX" "$APP_NS" "$INFRA_NS" "$INGRESS_NS"
  fi
}
assert_target_cluster

kc()   { kube_run "$KCTX" "$@"; }
hlm()  { helm_run "$KCTX" "$@"; }
if [ "$REMOVE_LOCAL_KC" -eq 1 ]; then dev_eks_remove_local_keycloak "$KCTX" "$INFRA_NS" "$APP_NS"; exit 0; fi

# psql as the postgres superuser INSIDE the PG pod. The password is read in the pod from
# the chart's own mounted secret file (Bitnami usePasswordFiles), so it never crosses this
# script — same command on kind (dev pair) and EKS (generated). Extra args go to psql;
# SQL on stdin with `-f -` (kubectl exec -i).
pg_super() {
  kc exec -i -n "$INFRA_NS" postgres-postgresql-0 -- sh -c \
    'PGPASSWORD="$(cat "${POSTGRES_POSTGRES_PASSWORD_FILE:-/dev/null}" 2>/dev/null)"; PGPASSWORD="${PGPASSWORD:-${POSTGRES_POSTGRES_PASSWORD:-}}"; export PGPASSWORD; exec psql -U postgres -v ON_ERROR_STOP=1 "$@"' \
    psql "$@"
}

# ── dev-EKS only: overlays, allowlist, generated infra passwords ─────────────
# vals <chart-base> → sets VALS=( -f base [ -f base.eks -f secrets/base ] ) for helm.
vals() {
  VALS=(-f "$VALUES_DIR/$1.values.yaml")
  if [ "$TARGET" = "eks" ]; then
    VALS+=(-f "$VALUES_DIR/$1.values.eks.yaml")
    [ -f "$SECRETS_DIR/$1.values.yaml" ] && VALS+=(-f "$SECRETS_DIR/$1.values.yaml")
  fi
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
# $SECRETS_DIR for this run; nothing is echoed. Never the kind/CI values.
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
    printf 'secrets:\n  AGENTOS_DB_URL: "%s"\n  AGENTOS_S3_ACCESS_KEY: "minioadmin"\n  AGENTOS_S3_SECRET_KEY: "%s"\n  AGENTOS_FPTCHAT_BOT_TOKEN: "%s"\n  AGENTOPS_VAULT_KEY: "%s"\n  BROWSER_WORKER_INTERNAL_TOKEN: "%s"\n  AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET: "%s"\n  AGENTOS_EDGE_SIGNING_KEY: "%s"\n' \
      "$db" "$(pw minio_root)" "$(pw fptchat_bot_token)" "$(pw vault_key)" "$(pw browser_internal_token)" "$(pw kc_admin_client)" "$(pw edge_signing_seed)" \
      > "$SECRETS_DIR/agentos-api.secret.yaml"
    printf 'secrets:\n  AGENTOS_DB_URL: "%s"\n  AGENTOS_S3_ACCESS_KEY: "minioadmin"\n  AGENTOS_S3_SECRET_KEY: "%s"\n  AGENTOPS_VAULT_KEY: "%s"\n  AGENTOS_KEYCLOAK_CLIENT_SECRET: "%s"\n  AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP: "%s"\n  AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU: "%s"\n  AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET: "%s"\n  BROWSER_WORKER_INTERNAL_TOKEN: "%s"\n  ANTHROPIC_API_KEY: ""\n  AGENTOS_EDGE_SIGNING_KEY: "%s"\n' \
      "$db" "$(pw minio_root)" "$(pw vault_key)" "$(pw kc_runtime)" "$(pw kc_runtime_fptshop)" "$(pw kc_runtime_longchau)" \
      "$(pw kc_admin_client)" "$(pw browser_internal_token)" "$(pw edge_signing_seed)" > "$SECRETS_DIR/agentos-worker.secret.yaml"
    printf 'secrets:\n  AGENTOS_EDGE_INTERNAL_TOKEN: "%s"\n  AGENTOS_EDGE_SIGNING_PUBKEY: "%s"\n' \
      "$(pw edge_internal_token)" "$(pw edge_signing_pub)" > "$SECRETS_DIR/agentos-edge-gateway.secret.yaml"
  )
}

# 1. kind cluster
if [ "$TARGET" = "kind" ]; then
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
else
  say "Target: dev EKS (context $KCTX) — no kind create, no kindnet patch"
  EKS_ALLOW_LIST=""
  if [ "$DEV_EKS_LB_SCHEME" = "internet-facing" ] || [ -n "${DEV_EKS_ALLOW_CIDRS:-}" ]; then
    EKS_ALLOW_LIST="$(eks_allow_cidrs)"
  fi
  say "public host $DEV_EKS_HOST · NLB scheme $DEV_EKS_LB_SCHEME"
  mkdir -p "$HOST_VALUES_DIR"
  ecr_login
  trap 'eks_docker_config_cleanup' EXIT
  # Every EKS image is built by the in-cluster BuildKit (scripts/lib/eks-builder.sh, spec
  # dev-env-eks T-10, G13): no local daemon; unreachable builder ⇒ stop here.
  eks_builder_ensure "$KCTX"
  EKS_TAG="$(ecr_git_tag "$REPO_ROOT")"
  say "dev registry resolved (prefix $DEV_EKS_ECR_PREFIX); app image tag $EKS_TAG"
fi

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
[ "$TARGET" = "eks" ] && eks_infra_secrets

# 4. ingress-nginx
# Default certificate from the local CA (spec cowork-windows R-8): a leaf for
# agentos.test / s3.agentos.test / agentos.localhost, so a test machine that imported
# ~/.agentos/local-ca/local-ca.cer verifies TLS instead of disabling it. No app ingress
# has a `tls:` block, so every host is served with this default certificate. The secret
# exists BEFORE the controller starts; the secret name must equal SECRET_NAME in
# scripts/local-ca.sh. The CA key stays in ~/.agentos/local-ca (outside the repo).
if [ "$TARGET" = "eks" ] && [ "$DEV_EKS_LOCAL_CA" -eq 0 ]; then
  say "Ingress default certificate: self-signed leaf for $DEV_EKS_HOST (local CA is .test-only)"
  dev_eks_tls_secret "$INFRA_NS" agentos-local-tls "$KCTX"
else
say "Local CA: ingress default certificate (scripts/local-ca.sh)"
LOCAL_CA_CONTEXT="$KCTX" LOCAL_CA_SKIP_CONTROLLER_CHECK=1 bash "$REPO_ROOT/scripts/local-ca.sh" apply
fi

say "Install ingress-nginx"
if [ "$TARGET" = "eks" ]; then
  # STANDALONE file on EKS (NLB, no hostPort) + the IP allowlist (R-4).
  INGRESS_ARGS=(-f "$VALUES_DIR/ingress.values.eks.yaml")
  if [ "$DEV_EKS_LB_SCHEME" = "none" ]; then
    INGRESS_ARGS+=(--set controller.service.type=ClusterIP)
  else
    INGRESS_ARGS+=(--set-string "controller.service.annotations.service\.beta\.kubernetes\.io/aws-load-balancer-scheme=$DEV_EKS_LB_SCHEME")
  fi
  [ -n "$EKS_ALLOW_LIST" ] && INGRESS_ARGS+=(--set "controller.service.loadBalancerSourceRanges=$EKS_ALLOW_LIST")
else
  INGRESS_ARGS=(-f "$VALUES_DIR/ingress.values.yaml")
fi
hlm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  -n "$INGRESS_NS" "${INGRESS_ARGS[@]}" \
  --set-string "controller.extraArgs.default-ssl-certificate=$INFRA_NS/agentos-local-tls" \
  --wait --timeout 6m
[ "$TARGET" = "eks" ] && dev_eks_public_route "$KCTX" "$INGRESS_NS"
# CI deployer (spec ci-deploy-eks): ECR push token from External Secrets + least-privilege SA.
[ "$TARGET" = "eks" ] && kc apply -f "$REPO_ROOT/infra/eks/ci-deployer.yaml" >/dev/null
if [ "$TARGET" = "eks" ] && [ "$DEV_EKS_LB_SCHEME" != "none" ]; then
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

# 5. Keycloak realm ConfigMap — rendered from the template, secrets from the env
# The template carries ${...} placeholders for the 3 confidential client secrets.
# Real values come from a gitignored env file (infra/keycloak/.env, matched by the
# repo's `.env` ignore rule); without it, obvious dev placeholders are used so a
# fresh clone still boots. The rendered realm lands under tmp/ (gitignored) — it
# is never written back into infra/keycloak/.
# dev EKS has NO Keycloak (spec dev-env-eks R-9): steps 5, Keycloak, 7-7e, 10c/10d are kind-only.
if [ "$TARGET" = "kind" ]; then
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
fi   # kind: realm ConfigMap

# 6. infra helm installs
# The pgvector PG image is built locally (never published) — build + load first.
if [ "$TARGET" = "kind" ]; then
say "Build + load $PGVECTOR_IMAGE"
if ! docker image inspect "$PGVECTOR_IMAGE" >/dev/null 2>&1; then
  DOCKER_BUILDKIT=1 docker build -t "$PGVECTOR_IMAGE" \
    --build-arg "PGVECTOR_VERSION=v${PGVECTOR_VERSION}" \
    -f "$REPO_ROOT/infra/postgres/pgvector.Dockerfile" "$REPO_ROOT/infra/postgres"
fi
kind load docker-image "$PGVECTOR_IMAGE" --name "$CLUSTER_NAME"
else
  # Same Dockerfile as kind on the PG 17 base, built linux/amd64 and pushed once per tag
  # (tag = PG + pgvector).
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
fi

say "Install Postgres"
vals postgres
[ "$TARGET" = "eks" ] && VALS+=(--set "image.registry=$ECR_REGISTRY" --set "image.repository=$DEV_EKS_ECR_PREFIX/postgresql-pgvector")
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

if [ "$TARGET" = "kind" ]; then
say "Install Keycloak"
vals keycloak
hlm upgrade --install keycloak bitnami/keycloak \
  -n "$INFRA_NS" "${VALS[@]}" --wait --timeout 15m

# Browser-reachable Keycloak at $KC_PUBLIC_BASE (OQ-2). The chart's own ingress
# cannot express this: it would need the host to carry :8443 (invalid in an Ingress
# `host:`) and it derives KC_HOSTNAME from that host+path. So the Ingress is a plain
# manifest, with an ALLOWLIST of the three path families a login flow needs — the
# admin console and admin REST API stay off the LAN (kind publishes 0.0.0.0:8443).
say "Apply Keycloak ingress (/auth on $KC_PUBLIC_BASE — login surface only)"
kc apply -f "$REPO_ROOT/infra/k8s/local/keycloak-ingress.yaml"
fi   # kind: Keycloak

say "Ensure Temporal role on the agentos Postgres"
# Password: the dev literal on kind; the generated one on EKS — piped on stdin, never argv.
TEMPORAL_DB_PW="temporal"
[ "$TARGET" = "eks" ] && TEMPORAL_DB_PW="$(cat "$SECRETS_DIR/raw/pg_temporal")"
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
[ "$TARGET" = "eks" ] && dev_eks_sync_minio_root "$KCTX" "$INFRA_NS" "$SECRETS_DIR/raw/minio_root"

say "Install OpenTelemetry Collector"
vals otel
hlm upgrade --install otel open-telemetry/opentelemetry-collector \
  -n "$INFRA_NS" "${VALS[@]}" --wait --timeout 10m

say "Install Redis (serving-tier cache + SSE fan-out; app REDIS_URL targets it)"
kc apply -n "$INFRA_NS" -f "$REPO_ROOT/infra/k8s/local/redis.yaml"
if [ "$TARGET" = "eks" ]; then   # idempotent merge patch; `apply` keeps fields it never set
  kc patch deploy redis -n "$INFRA_NS" --type merge \
    -p "{\"spec\":{\"template\":{\"spec\":$EKS_POD_SCHEDULING}}}" >/dev/null
fi
kc rollout status deploy/redis -n "$INFRA_NS" --timeout=5m

# 7. Wait for the realm to be importable
if [ "$TARGET" = "kind" ]; then
say "Wait for Keycloak realm '$KC_REALM'"
attempts=0
PROBE_ARGS=()
[ "$TARGET" = "eks" ] && PROBE_ARGS=(--overrides "{\"spec\":$EKS_POD_SCHEDULING}")
until kc run "kc-probe-$$" --rm -i --restart=Never -n "$INFRA_NS" \
        --image=curlimages/curl:8.8.0 --quiet ${PROBE_ARGS[@]:+"${PROBE_ARGS[@]}"} -- \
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
fi   # kind: realm steps 7-7e

# 8. Build images
if [ "$TARGET" = "kind" ]; then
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
else
# 8-9 (EKS). linux/amd64 builds pushed to the dev registry, in parallel; a clean tree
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
fi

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
  if [ "$TARGET" = "eks" ]; then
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
    return 0
  fi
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

# 10a (EKS). The api reads the BFF's and the Edge Gateway's internal tokens from THEIR
# Secrets (secretKeyRef optional: true), which exist only after those charts installed —
# i.e. after the api pod started on a first install. A pod resolves env at start, so it
# would run without them and both doors fail closed (BFF password login 503). Restart the
# api once when that is the case; a no-op on re-runs. (Same gap on kind: TECHDEBT.)
if [ "$TARGET" = "eks" ]; then
  if ! kc exec -n "$APP_NS" deploy/agentos-api -c api -- \
       sh -c '[ -n "$AGENTOS_BFF_INTERNAL_TOKEN" ] && [ -n "$AGENTOS_EDGE_INTERNAL_TOKEN" ]' 2>/dev/null; then
    say "api started before the bff/edge Secrets existed — restarting it to pick them up"
    kc rollout restart deploy/agentos-api -n "$APP_NS" >/dev/null
    kc rollout status deploy/agentos-api -n "$APP_NS" --timeout=6m
  fi
fi

# 10c. agentos-admin service account (see 7e)
if [ "$TARGET" = "kind" ]; then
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
fi   # kind: 10c/10d

# 10b. RAI Cowork update feed — read-only front door to MinIO bucket
# cowork-releases/updates (infra/k8s/local/cowork-updates.yaml). The bucket itself is
# created by scripts/cowork-release.sh on the first release (mc runs inside the MinIO
# pod, so root credentials never leave it).
say "Apply Cowork update feed (/cowork/updates — GET/HEAD only)"
if [ "$TARGET" = "eks" ]; then
  sed "s#host: agentos.test#host: $DEV_EKS_HOST#" "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml" | kc apply -n "$APP_NS" -f -
else
  kc apply -n "$APP_NS" -f "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml"
fi
COWORK_DEPLOY="$(kc get -f "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml" -n "$APP_NS" -o name | grep '^deployment' || true)"
if [ "$TARGET" = "eks" ] && [ -n "$COWORK_DEPLOY" ]; then
  kc patch "$COWORK_DEPLOY" -n "$APP_NS" --type merge -p "{\"spec\":{\"template\":{\"spec\":$EKS_POD_SCHEDULING}}}" >/dev/null
fi
# 10d. MCP: mock company systems + the ONE MCP gateway (spec mcp-enablement R-11)
# The mocks (infra/kind/mcp-mocks.yaml) stand in for Inside / SSC; agentgateway
# (infra/helm/agentos-mcp-gateway, upstream chart pinned v1.6.0) is the only MCP
# endpoint AgentOS calls: JWT strict against realm $KC_REALM, per-tool CEL RBAC,
# caller-token passthrough, OTel traces. ClusterIP only — no Ingress for either.
say "Build + load the MCP mock image, apply the mocks"
MCPGW_CHART="$REPO_ROOT/infra/helm/agentos-mcp-gateway"
if [ "$TARGET" = "kind" ]; then
DOCKER_BUILDKIT=1 docker build -t mcp-mock:dev -f "$REPO_ROOT/tools/mcp_mock/Dockerfile" "$REPO_ROOT"
kind load docker-image mcp-mock:dev --name "$CLUSTER_NAME"
kc apply -f "$REPO_ROOT/infra/kind/mcp-mocks.yaml"
MCPGW_EXTRA=()
else
  # Same manifest, our pushed image instead of the kind-loaded one; placement patched in.
  MOCK_IMG="$(ecr_repo mcp-mock):$EKS_TAG"
  ecr_tag_exists mcp-mock "$EKS_TAG" || eks_build_push "$REPO_ROOT/tools/mcp_mock/Dockerfile" "$REPO_ROOT" \
    "$MOCK_IMG" "$REPO_ROOT/tmp/dev-eks/build-mcp-mock.log" \
    || die "mcp-mock build/push failed (tmp/dev-eks/build-mcp-mock.log)"
  sed -e "s#image: mcp-mock:dev#image: $MOCK_IMG#" -e "s#imagePullPolicy: Never#imagePullPolicy: IfNotPresent#" \
    "$REPO_ROOT/infra/kind/mcp-mocks.yaml" | kc apply -f -
  for d in $(sed -e "s#image: mcp-mock:dev#image: $MOCK_IMG#" "$REPO_ROOT/infra/kind/mcp-mocks.yaml" | kc get -f - -o name | grep '^deployment'); do
    kc patch "$d" -n "$APP_NS" --type merge -p "{\"spec\":{\"template\":{\"spec\":$EKS_POD_SCHEDULING}}}" >/dev/null
  done
  dev_eks_host_values mcp-gateway "$HOST_VALUES_DIR/agentos-mcp-gateway.yaml"
  MCPGW_EXTRA=(-f "$MCPGW_CHART/values-dev-eks.yaml" -f "$HOST_VALUES_DIR/agentos-mcp-gateway.yaml")
fi
say "helm upgrade --install agentos-mcp-gateway (agentgateway v1.6.0)"
helm dependency build "$MCPGW_CHART" >/dev/null
hlm upgrade --install agentos-mcp-gateway "$MCPGW_CHART" -n "$APP_NS" \
  -f "$MCPGW_CHART/values.yaml" -f "$MCPGW_CHART/values-local.yaml" ${MCPGW_EXTRA[@]:+"${MCPGW_EXTRA[@]}"} --wait --timeout 4m

if [ "$TARGET" = "eks" ]; then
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
  E2E:  bash scripts/e2e-local.sh --target eks --quick   (accounts: tmp/dev-eks/secrets/e2e-users.json)
  KUBECONFIG=$KUBECONFIG kubectl --context $KCTX get pods -n $APP_NS
EOF
  exit 0
fi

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
