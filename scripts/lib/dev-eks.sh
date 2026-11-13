# shellcheck shell=bash
# scripts/lib/dev-eks.sh — the dev-EKS image registry (spec dev-env-eks T-3/T-4).
#
# Sourced by infra/helm/bootstrap/install-all.sh --target eks and scripts/deploy-fast.sh
# --target eks. The registry HOST is read from the AWS API on every run, never written into
# the repo (it carries the AWS account id). DevOps policy: every repository lives under the
# prefix `frt/agentos/` (agentos-api, agentos-worker, …, postgresql-pgvector).
#
#   DEV_EKS_AWS_PROFILE   AWS CLI profile (default agentos-dev; keys stay in ~/.aws)
#   DEV_EKS_ECR_PREFIX    repository prefix (default frt/agentos)
#   DEV_EKS_HOST          public host of this env (default ci-agentos.frt.vn since 2026-11-11:
#                         the FCI CI cluster was migrated here and its host moved with it,
#                         dev-agentos.frt.vn retired — GitLab #1996). Public via Cloudflare →
#                         ALB → Istio; s3.<host> must have its own DNS record too. It alone
#                         drives the ingress hosts, redirect URIs, the BFF origin and the app
#                         URLs: switch = one value + re-run (+ the ALB/Gateway host, DevOps side).
#   DEV_EKS_OIDC_ISSUER   the realm this env authenticates against: the CI realm, NOT an own
#                         Keycloak (B 2026-10-30, spec dev-env-eks R-9). The ONE copy: api/
#                         worker issuer + JWKS + token URL, BFF issuer, mcp-gateway jwtAuth.
#   DEV_EKS_OIDC_CLIENT_FILE  0600 JSON {"client_id","client_secret"} of this env's BFF client
#                         on that realm (default tmp/dev-eks/secrets/oidc-bff-client.json).
#                         Missing ⇒ every config-writing run fails loud (no local fallback).
#   DEV_EKS_IDP_ALIASES   seed of the SSO IdP list (AGENTOS_KEYCLOAK_IDP_ALIASES JSON).
# bash 3.2-safe.

DEV_EKS_AWS_PROFILE="${DEV_EKS_AWS_PROFILE:-agentos-dev}"
DEV_EKS_AWS_REGION="${DEV_EKS_AWS_REGION:-ap-southeast-1}"
DEV_EKS_ECR_PREFIX="${DEV_EKS_ECR_PREFIX:-frt/agentos}"
# Registry auth handed in by the caller (CI, spec ci-deploy-eks): DEV_EKS_REGISTRY = host and
# DEV_EKS_REGISTRY_AUTH_FILE = a dockerconfigjson holding its auth. Both set ⇒ no AWS CLI.
DEV_EKS_REGISTRY="${DEV_EKS_REGISTRY:-}"
DEV_EKS_REGISTRY_AUTH_FILE="${DEV_EKS_REGISTRY_AUTH_FILE:-}"
ECR_REGISTRY=""
# In-cluster builder + registry auth (spec dev-env-eks T-10).
# shellcheck source=./eks-builder.sh
. "$(dirname "${BASH_SOURCE[0]}")/eks-builder.sh"

_ecr_die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

# ecr_login → sets ECR_REGISTRY (host, no scheme) and points DOCKER_CONFIG at a throwaway
# config holding only this registry's auth (eks_docker_config, scripts/lib/eks-builder.sh):
# no `docker login`, no credential helper, no local daemon. Callers clean it up on EXIT
# (eks_docker_config_cleanup).
ecr_login() {
  local endpoint log
  if [ -n "$DEV_EKS_REGISTRY_AUTH_FILE" ]; then
    [ -n "$DEV_EKS_REGISTRY" ] || _ecr_die "DEV_EKS_REGISTRY_AUTH_FILE is set but DEV_EKS_REGISTRY is empty"
    ECR_REGISTRY="$DEV_EKS_REGISTRY"
    eks_docker_config "$ECR_REGISTRY"
    return 0
  fi
  log="$(mktemp)"
  endpoint="$(aws ecr get-authorization-token --profile "$DEV_EKS_AWS_PROFILE" \
    --region "$DEV_EKS_AWS_REGION" --query 'authorizationData[0].proxyEndpoint' --output text 2>"$log")" || {
    sed 's/^/    /' "$log" >&2; rm -f "$log"
    _ecr_die "ECR get-authorization-token failed (profile $DEV_EKS_AWS_PROFILE) — needs ecr:GetAuthorizationToken (OQ-1)"; }
  rm -f "$log"
  ECR_REGISTRY="${endpoint#https://}"
  eks_docker_config "$ECR_REGISTRY"
}

# ecr_repo <name> → full repository ref (registry/prefix/name)
ecr_repo() { echo "$ECR_REGISTRY/$DEV_EKS_ECR_PREFIX/$1"; }

# ecr_tag_exists <name> <tag> → 0 when the image tag is already in the registry
ecr_tag_exists() {
  if [ -n "$DEV_EKS_REGISTRY_AUTH_FILE" ]; then   # no AWS CLI: ask the registry itself
    docker buildx imagetools inspect "$(ecr_repo "$1"):$2" >/dev/null 2>&1
    return
  fi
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

DEV_EKS_HOST="${DEV_EKS_HOST:-ci-agentos.frt.vn}"
DEV_EKS_OIDC_ISSUER="${DEV_EKS_OIDC_ISSUER:-https://ci-keycloak.frt.vn/realms/ain-dev}"
# (a literal default: `}` inside ${VAR:-…} would end the expansion early)
_DEV_EKS_IDP_DEFAULT='[{"alias":"frt-identity","label":"FPTShop"},{"alias":"frt-identity-lc","label":"Long Châu"}]'
DEV_EKS_IDP_ALIASES="${DEV_EKS_IDP_ALIASES:-$_DEV_EKS_IDP_DEFAULT}"
# Public, password-grant-only client of THIS env on the CI realm, for the core /api/auth/login
# (seed scripts, k6, Cowork dev login). ain-dev's agentos-web has direct grants off and is CI's.
DEV_EKS_ROPC_CLIENT_ID="${DEV_EKS_ROPC_CLIENT_ID:-agentos-ropc-dev-eks}"
# The env mirrors CI (B 2026-10-30): mirrored rows carry CI's bucket name inside their
# minio:// refs and read_ref refuses a foreign bucket ⇒ the EKS MinIO bucket IS CI's name.
# Public object URLs go through Cloudflare (https) — s3.<host> via dev_eks_public_route.
DEV_EKS_S3_BUCKET="${DEV_EKS_S3_BUCKET:-agentos-ci}"
_DEV_EKS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Generated per-run files AND the hand-made env files (BFF client, E2E accounts) share one
# gitignored, 0700 directory of this checkout.
DEV_EKS_SECRETS_DIR="$_DEV_EKS_ROOT/tmp/dev-eks/secrets"
DEV_EKS_OIDC_CLIENT_FILE="${DEV_EKS_OIDC_CLIENT_FILE:-$DEV_EKS_SECRETS_DIR/oidc-bff-client.json}"
DEV_EKS_OIDC_CLIENT_ID=""

# dev_eks_check_host → fail loud on a host that is not a plain lowercase DNS name, or an
# issuer that is not an https Keycloak realm URL.
dev_eks_check_host() {
  printf '%s' "$DEV_EKS_HOST" | grep -E >/dev/null '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$' \
    || _ecr_die "DEV_EKS_HOST='$DEV_EKS_HOST' is not a DNS host name"
  case "$DEV_EKS_OIDC_ISSUER" in
    https://*/realms/?*) ;;
    *) _ecr_die "DEV_EKS_OIDC_ISSUER='$DEV_EKS_OIDC_ISSUER' is not an https Keycloak realm URL" ;;
  esac
}

# dev_eks_oidc_client [<secret-values-out>] — validate the BFF client file (exists, owner-only,
# JSON with non-empty string client_id + client_secret) and set DEV_EKS_OIDC_CLIENT_ID. With
# an out path, also write the BFF chart's secret values (AGENTOS_BFF_OIDC_CLIENT_SECRET), 0600.
# The secret goes file → python → file: never a shell variable, argv or log line.
# NO fallback to a local realm: a missing/bad file stops the run (spec dev-env-eks R-9).
dev_eks_oidc_client() {
  local f="$DEV_EKS_OIDC_CLIENT_FILE" out="${1:-}" id
  [ -f "$f" ] || _ecr_die "BFF OIDC client file missing: $f
    This env authenticates against $DEV_EKS_OIDC_ISSUER (no own Keycloak, spec dev-env-eks R-9).
    Put {\"client_id\": \"…\", \"client_secret\": \"…\"} there (chmod 600) and re-run."
  case "$(ls -l "$f" | cut -c5-10)" in
    ------) ;;
    *) _ecr_die "$f is readable by group/other — chmod 600 it" ;;
  esac
  id="$(umask 077; python3 -I -c '
import json, sys
src, out = sys.argv[1], sys.argv[2]
try:
    data = json.load(open(src, encoding="utf-8"))
except ValueError as exc:
    sys.exit("not valid JSON (%s)" % exc.__class__.__name__)
if not (isinstance(data, dict) and all(isinstance(data.get(k), str) and data[k].strip()
                                       for k in ("client_id", "client_secret"))):
    sys.exit("needs non-empty string fields client_id and client_secret")
if out:
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("secrets:\n  AGENTOS_BFF_OIDC_CLIENT_SECRET: %s\n"
                 % json.dumps(data["client_secret"].strip()))
print(data["client_id"].strip())' "$f" "$out")" || _ecr_die "BFF OIDC client file $f is invalid (see above)"
  printf '%s' "$id" | grep -E >/dev/null '^[A-Za-z0-9._-]+$' \
    || _ecr_die "client_id in $f has unexpected characters"
  DEV_EKS_OIDC_CLIENT_ID="$id"
}

# dev_eks_host_values <svc> <out-file> — the host- and realm-derived helm values of one app
# chart, generated per run (tmp/, never committed) so values-dev-eks.yaml carries neither.
# Auth = DEV_EKS_OIDC_ISSUER (the CI realm): issuer, JWKS and the server-side token URL all
# derive from that one public URL (a pod reaches it over HTTPS); nothing names an own Keycloak.
dev_eks_host_values() {
  local svc="$1" out="$2" h="$DEV_EKS_HOST" iss="$DEV_EKS_OIDC_ISSUER"
  local jwks="$DEV_EKS_OIDC_ISSUER/protocol/openid-connect/certs"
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
  AGENTOS_S3_EXTERNAL_URL: "https://s3.$h"
  AGENTOS_S3_BUCKET: "$DEV_EKS_S3_BUCKET"
  AGENTOS_EDGE_GATEWAY_URL: "wss://$h/edge/connect"
  AGENTOS_KEYCLOAK_ISSUER: "$iss"
  AGENTOS_KEYCLOAK_JWKS_URL: "$jwks"
  AGENTOS_KEYCLOAK_INTERNAL_URL: "$iss"
  AGENTOS_KEYCLOAK_IDP_ALIASES: '$DEV_EKS_IDP_ALIASES'
  AGENTOS_KEYCLOAK_ROPC_CLIENT_ID: "$DEV_EKS_ROPC_CLIENT_ID"
EOF
    ;;
    worker) cat >"$out" <<EOF
env:
  AGENTOS_PORTAL_PUBLIC_URL: "https://$h"
  AGENTOS_S3_EXTERNAL_URL: "https://s3.$h"
  AGENTOS_S3_BUCKET: "$DEV_EKS_S3_BUCKET"
  AGENTOS_EDGE_GATEWAY_URL: "wss://$h/edge/connect"
  AGENTOS_KEYCLOAK_ISSUER: "$iss"
  AGENTOS_KEYCLOAK_JWKS_URL: "$jwks"
  AGENTOS_KEYCLOAK_INTERNAL_URL: "$iss"
EOF
    ;;
    bff)
      ( umask 077; mkdir -p "$DEV_EKS_SECRETS_DIR" )
      dev_eks_oidc_client "$DEV_EKS_SECRETS_DIR/agentos-bff.secret.yaml"
      cat >"$out" <<EOF
ingress:
  host: "$h"
env:
  AGENTOS_BFF_OIDC_ISSUER: "$iss"
  AGENTOS_BFF_OIDC_INTERNAL_ISSUER: "$iss"
  AGENTOS_BFF_OIDC_ALLOW_INSECURE: "false"
  AGENTOS_BFF_OIDC_CLIENT_ID: "$DEV_EKS_OIDC_CLIENT_ID"
  AGENTOS_BFF_OIDC_REDIRECT_URI: "https://$h/bff/auth/callback"
  AGENTOS_BFF_OIDC_POST_LOGOUT_URI: "https://$h/login"
  # TLS ends at the edge (Cloudflare → ALB → Istio gateway → ingress-nginx, all HTTP inside), so
  # the scheme the BFF sees is http: `auto` dropped Secure from the __Host- cookies (browser
  # rejects them ⇒ SSO callback 400) and the derived origin mismatched (password login 403
  # origin_mismatch) — found 2026-10-30, first real browser login. The public origin is known
  # (always https here): state it, don't infer it.
  AGENTOS_BFF_COOKIE_SECURE: "true"
  AGENTOS_BFF_ALLOWED_ORIGINS: "https://$h"
EOF
    ;;
    ui-v2|edge-gateway) printf 'ingress:\n  host: "%s"\n' "$h" >"$out" ;;
    mcp-gateway)
      # The CI realm carries AgentOS roles as CLIENT roles (resource_access["agentos-api"],
      # the jwtAuth audience), the local realm as realm roles — services/api/auth_claims.py
      # reads both. The RBAC rules are DERIVED from values-local.yaml (one copy of the
      # rules) with only that claim path swapped; zero rules extracted ⇒ fail loud.
      local rules
      rules="$(awk '/^        mcpAuthorization:/{f=1; next} f && /^ {0,8}[^ #]/{f=0} f && /^            - /{print}' \
        "$_DEV_EKS_ROOT/infra/helm/agentos-mcp-gateway/values-local.yaml" \
        | sed 's/jwt\.realm_access\.roles/jwt.resource_access["agentos-api"].roles/g')"
      [ -n "$rules" ] || _ecr_die "no mcpAuthorization rules found in agentos-mcp-gateway/values-local.yaml"
      cat >"$out" <<EOF
agentgateway-standalone:
  config:
    mcp:
      policies:
        jwtAuth:
          issuer: "$iss"
          jwks:
            url: "$jwks"
        mcpAuthorization:
          rules:
$rules
EOF
    ;;
    *) _ecr_die "dev_eks_host_values: unknown chart $svc" ;;
  esac
}

# dev_eks_tls_secret <ns> <secret-name> <kube-context> — the ingress default certificate.
# A .test/.localhost host keeps the local CA leaf (scripts/local-ca.sh). Any other host gets a
# SELF-SIGNED leaf for "$h s3.$h": the local CA is name-constrained to .test/.localhost on
# purpose (it sits in test machines' trust stores and must never vouch for a company domain).
# Key outside the repo (~/.agentos/dev-eks-tls, 0600), reused until 30 days before expiry.
# Clients already skip verification on this env; the public edge (Cloudflare) terminates TLS.
dev_eks_tls_secret() {
  local ns="$1" name="$2" ctx="$3" h="$DEV_EKS_HOST"
  local dir="${DEV_EKS_TLS_DIR:-$HOME/.agentos/dev-eks-tls}"
  local key="$dir/$h.key" crt="$dir/$h.crt"
  ( umask 077; mkdir -p "$dir" ); chmod 700 "$dir"
  if ! { [ -f "$key" ] && [ -f "$crt" ] && openssl x509 -in "$crt" -noout -checkend 2592000 >/dev/null 2>&1 \
         && openssl x509 -in "$crt" -noout -text | grep >/dev/null "DNS:s3.$h"; }; then
    ( umask 077; openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 397 -subj "/CN=$h" \
        -keyout "$key" -out "$crt" -addext "subjectAltName=DNS:$h,DNS:s3.$h" \
        -addext "extendedKeyUsage=serverAuth" >/dev/null 2>&1 ) \
      || _ecr_die "could not issue a self-signed leaf for $h (openssl with -addext needed)"
  fi
  kubectl --context "$ctx" create secret tls "$name" -n "$ns" --cert="$crt" --key="$key" \
    --dry-run=client -o yaml | kubectl --context "$ctx" apply -f - >/dev/null
}

# dev_eks_local_ca_host → 0 when DEV_EKS_HOST is under a suffix the local CA may sign.
dev_eks_local_ca_host() {
  case "$DEV_EKS_HOST" in *.test|*.localhost) return 0 ;; esac
  return 1
}

# dev_eks_remove_local_keycloak <kube-context> <infra-ns> <app-ns> — the explicit cleanup
# after the flip to the CI realm (install-all.sh --target eks --remove-local-keycloak): the
# env's former Keycloak release, its PVC, realm ConfigMap and /auth ingress. Refuses unless
# the api ALREADY verifies tokens of DEV_EKS_OIDC_ISSUER, so it can never strand a live env.
dev_eks_remove_local_keycloak() {
  local ctx="$1" infra="$2" app="$3" live
  live="$(kubectl --context "$ctx" get configmap agentos-api-config -n "$app" \
    -o jsonpath='{.data.AGENTOS_KEYCLOAK_ISSUER}' 2>/dev/null)"
  [ "$live" = "$DEV_EKS_OIDC_ISSUER" ] \
    || _ecr_die "refusing: the api still verifies '${live:-?}', not $DEV_EKS_OIDC_ISSUER — flip first (install-all.sh --target eks)"
  printf '\033[1;36m==>\033[0m removing the local Keycloak of this env (api is on %s)\n' "$live"
  if helm --kube-context "$ctx" status keycloak -n "$infra" >/dev/null 2>&1; then
    helm --kube-context "$ctx" uninstall keycloak -n "$infra" --wait --timeout 5m
  fi
  kubectl --context "$ctx" delete pvc -n "$infra" -l app.kubernetes.io/instance=keycloak --ignore-not-found
  kubectl --context "$ctx" delete configmap keycloak-realm -n "$infra" --ignore-not-found
  kubectl --context "$ctx" delete ingress keycloak -n "$infra" --ignore-not-found
}

# dev_eks_sync_minio_root <kube-context> <infra-ns> <password-file> — the Bitnami chart keeps
# its Secret `minio` across upgrades (password lookup), so a rotated `minio_root` in the env's
# bootstrap Secret never reaches MinIO while api/worker already use the new value ⇒
# SignatureDoesNotMatch (found 2026-10-30 rotating a leaked password). Make the bootstrap value
# win: patch `root-password` when it differs, then restart MinIO. Values never printed.
dev_eks_sync_minio_root() {
  local ctx="$1" ns="$2" want="$3" tmp
  tmp="$(mktemp -d)"; chmod 700 "$tmp"
  kubectl --context "$ctx" get secret minio -n "$ns" -o jsonpath='{.data.root-password}' \
    | base64 -d > "$tmp/live"
  if cmp -s "$tmp/live" "$want"; then rm -rf "$tmp"; return 0; fi
  ( umask 077; base64 < "$want" | tr -d '\n' \
      | awk '{printf "{\"data\":{\"root-password\":\"%s\"}}", $0}' > "$tmp/patch.json" )
  kubectl --context "$ctx" patch secret minio -n "$ns" --patch-file "$tmp/patch.json" >/dev/null
  rm -rf "$tmp"
  printf '\033[1;36m==>\033[0m MinIO root password changed in the bootstrap Secret — synced, restarting MinIO\n'
  kubectl --context "$ctx" rollout restart deploy/minio -n "$ns" >/dev/null
  kubectl --context "$ctx" rollout status deploy/minio -n "$ns" --timeout=5m
}

# dev_eks_public_route <kube-context> <ingress-ns> — the public entry DevOps maps (2026-10-30):
# Cloudflare → ALB `istio-system/external-alb-ingress` → Istio Gateway
# `istio-system/istio-external-gateway` (host DEV_EKS_HOST, HTTP :80; TLS ends at the ALB). The
# gateway only routes hosts that have a VirtualService, so without this every request is an
# Envoy 404 that never reaches ingress-nginx. Applied only when that gateway serves our host;
# absent ⇒ a note, not an error (ClusterIP + port-forward still works).
dev_eks_public_route() {
  local ctx="$1" ns="$2" gw="istio-external-gateway" gwns="istio-system" hosts
  local gw_err="${TMPDIR:-/tmp}/agentos-gw.$$.err"
  # An API error must not look like "no gateway" (the route would silently not be applied).
  hosts="$(kube_run "$ctx" get gateway.networking.istio.io "$gw" -n "$gwns" \
    -o jsonpath='{.spec.servers[*].hosts[*]}' 2>"$gw_err")" \
    || grep -q NotFound "$gw_err" || { cat "$gw_err" >&2; rm -f "$gw_err"; _ecr_die "cannot read gateway $gwns/$gw"; }
  rm -f "$gw_err"
  case " $hosts " in
    *" $DEV_EKS_HOST "*) ;;
    *) printf '\033[1;33m==>\033[0m no Istio gateway %s/%s for %s — public route skipped\n' \
         "$gwns" "$gw" "$DEV_EKS_HOST"; return 0 ;;
  esac
  kubectl --context "$ctx" apply -f - >/dev/null <<YAML
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: agentos-public
  namespace: $ns
  labels: {app.kubernetes.io/part-of: agentos, app.kubernetes.io/managed-by: install-all}
spec:
  hosts: ["$DEV_EKS_HOST"]
  gateways: ["$gwns/$gw"]
  http:
    - timeout: 600s
      route:
        - destination:
            host: ingress-nginx-controller.$ns.svc.cluster.local
            port: {number: 80}
YAML
  printf '\033[1;36m==>\033[0m public route: https://%s → %s/%s → ingress-nginx\n' "$DEV_EKS_HOST" "$gwns" "$gw"
  # s3.<host> (browser/Cowork presigned urls): DevOps' Gateway only lists the main host, so
  # this env declares its OWN Gateway on the same ingress gateway pods (never edits istio-system
  # objects). The ALB in front still needs a rule for the host — DevOps side.
  kubectl --context "$ctx" apply -f - >/dev/null <<YAML
apiVersion: networking.istio.io/v1
kind: Gateway
metadata:
  name: agentos-public-extra
  namespace: $ns
  labels: {app.kubernetes.io/part-of: agentos, app.kubernetes.io/managed-by: install-all}
spec:
  selector: {istio: external-gateway}
  servers:
    - hosts: ["s3.$DEV_EKS_HOST"]
      port: {name: http-agentos-extra, number: 80, protocol: HTTP}
---
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: agentos-public-s3
  namespace: $ns
  labels: {app.kubernetes.io/part-of: agentos, app.kubernetes.io/managed-by: install-all}
spec:
  hosts: ["s3.$DEV_EKS_HOST"]
  gateways: ["$ns/agentos-public-extra"]
  http:
    - timeout: 600s
      route:
        - destination:
            host: ingress-nginx-controller.$ns.svc.cluster.local
            port: {number: 80}
YAML
  printf '\033[1;36m==>\033[0m public route: https://s3.%s → %s/agentos-public-extra → ingress-nginx\n' "$DEV_EKS_HOST" "$ns"
}
