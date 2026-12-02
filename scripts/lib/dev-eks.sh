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
  local root="$1" tag sha
  # Called as EKS_TAG="$(ecr_git_tag …)": set -e does not reach inside a command substitution,
  # so a failing git used to yield the tag "dev-" and the deploy went on (#2228). Fail loud.
  sha="$(git -C "$root" rev-parse --short=12 HEAD)" && [ -n "$sha" ] \
    || _ecr_die "cannot read the commit of $root (git rev-parse failed) — no image tag"
  tag="dev-$sha"
  if [ -n "$(git -C "$root" status --porcelain 2>/dev/null)" ]; then
    tag="${tag}-dirty-$(date +%s)"
  fi
  echo "$tag"
}

DEV_EKS_HOST="${DEV_EKS_HOST:-ci-agentos.frt.vn}"
DEV_EKS_OIDC_ISSUER="${DEV_EKS_OIDC_ISSUER:-https://ci-keycloak.frt.vn/realms/ain-dev}"
# Proxies in front of the app pods: Cloudflare → ALB → Istio gateway. Measured 2026-11-17 on
# this host (XFF at ui-v2 = "<client>, <cloudflare>, <alb>", socket peer = gateway pod), so the
# client is the 3rd hop. Feeds AGENTOS_TRUST_PROXY_HOPS (api) + AGENTOS_BFF_TRUST_PROXY_HOPS.
DEV_EKS_TRUST_PROXY_HOPS="${DEV_EKS_TRUST_PROXY_HOPS:-3}"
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
  # Trusted proxy hops in front of api + BFF (spec prod-istio-routing T-3): ONE installer value
  # for both, measured on this env (Cloudflare → ALB → Envoy), never guessed here. Unset ⇒ the
  # env vars are not rendered ⇒ each app keeps its old behaviour.
  local hops_api="" hops_bff=""
  if [ -n "${DEV_EKS_TRUST_PROXY_HOPS:-}" ]; then
    printf '%s' "$DEV_EKS_TRUST_PROXY_HOPS" | grep -E >/dev/null '^[0-9]{1,2}$' \
      || _ecr_die "DEV_EKS_TRUST_PROXY_HOPS='$DEV_EKS_TRUST_PROXY_HOPS' must be an integer 0..99"
    hops_api="  AGENTOS_TRUST_PROXY_HOPS: \"$DEV_EKS_TRUST_PROXY_HOPS\""
    hops_bff="  AGENTOS_BFF_TRUST_PROXY_HOPS: \"$DEV_EKS_TRUST_PROXY_HOPS\""
  fi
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
$hops_api
EOF
    ;;
    worker)
      # #2207: the worker refreshes an item_actor_sso person's token with the BFF's client
      # (a refresh token only works with the client that issued it). Only the client ID goes
      # here, read the same way the bff block does: dev_eks_oidc_client WITHOUT an out path
      # validates the file and sets DEV_EKS_OIDC_CLIENT_ID, writing nothing. The client SECRET
      # reaches the worker through secretKeyRef agentos-bff-secret (deployment.yaml).
      dev_eks_oidc_client
      cat >"$out" <<EOF
env:
  AGENTOS_PORTAL_PUBLIC_URL: "https://$h"
  AGENTOS_S3_EXTERNAL_URL: "https://s3.$h"
  AGENTOS_S3_BUCKET: "$DEV_EKS_S3_BUCKET"
  AGENTOS_EDGE_GATEWAY_URL: "wss://$h/edge/connect"
  AGENTOS_KEYCLOAK_ISSUER: "$iss"
  AGENTOS_KEYCLOAK_JWKS_URL: "$jwks"
  AGENTOS_KEYCLOAK_INTERNAL_URL: "$iss"
  AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID: "$DEV_EKS_OIDC_CLIENT_ID"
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
  # TLS ends at the edge (Cloudflare → ALB → Istio gateway, all HTTP inside), so
  # the scheme the BFF sees is http: "auto" dropped Secure from the __Host- cookies (browser
  # rejects them ⇒ SSO callback 400) and the derived origin mismatched (password login 403
  # origin_mismatch) — found 2026-10-30, first real browser login. The public origin is known
  # (always https here): state it, don't infer it.
  AGENTOS_BFF_COOKIE_SECURE: "true"
  AGENTOS_BFF_ALLOWED_ORIGINS: "https://$h"
$hops_bff
EOF
    ;;
    ui-v2|edge-gateway) printf 'ingress:\n  host: "%s"\n' "$h" >"$out" ;;
    mcp-gateway)
      # The CI realm carries AgentOS roles as CLIENT roles (resource_access["agentos-api"],
      # the jwtAuth audience), the local realm as realm roles — services/api/auth_claims.py
      # reads both. The RBAC rules are DERIVED from values-local.yaml (one copy of the
      # rules) with only that claim path swapped; zero rules extracted ⇒ fail loud.
      # A user-token-only rule names the local BFF client (jwt.azp == "agentos-bff"); here the
      # CI realm's BFF client id (dev_eks_oidc_client, validated [A-Za-z0-9._-]) is swapped in.
      local rules
      dev_eks_oidc_client
      rules="$(awk '/^        mcpAuthorization:/{f=1; next} f && /^ {0,8}[^ #]/{f=0} f && /^            - /{print}' \
        "$_DEV_EKS_ROOT/infra/helm/agentos-mcp-gateway/values-local.yaml" \
        | sed -e 's/jwt\.realm_access\.roles/jwt.resource_access["agentos-api"].roles/g' \
              -e "s/jwt\.azp == \"agentos-bff\"/jwt.azp == \"$DEV_EKS_OIDC_CLIENT_ID\"/g")"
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

# The public entry DevOps maps (2026-10-30): Cloudflare → ALB `istio-system/external-alb-ingress`
# → Istio Gateway `istio-system/istio-external-gateway` (host DEV_EKS_HOST, HTTP :80; TLS ends at
# the ALB). The gateway only routes hosts that have a VirtualService, so without a route every
# request is an Envoy 404.
#
# Since spec prod-istio-routing T-6 the route is the chart infra/helm/agentos-public-route (the
# SAME chart prod renders): Envoy → api / bff / edge-gateway / cowork-updates / ui-v2 directly,
# no ingress-nginx hop. Before T-6 this function kubectl-applied VS `agentos-public` (and the
# s3 Gateway/VS) into the ingress-nginx namespace, pointing at the nginx controller; that
# shape survives only in dev_eks_public_route_rollback below.
DEV_EKS_PUBLIC_GW="istio-external-gateway"
DEV_EKS_PUBLIC_GW_NS="istio-system"

# dev_eks_public_gateway_lists_host <kube-context> → 0 when DevOps' gateway lists DEV_EKS_HOST,
# 1 when it does not (or does not exist). Any other API error fails loud: it must not look like
# "no gateway" (the route would silently not be applied).
dev_eks_public_gateway_lists_host() {
  local ctx="$1" hosts gw_err="${TMPDIR:-/tmp}/agentos-gw.$$.err"
  hosts="$(kube_run "$ctx" get gateway.networking.istio.io "$DEV_EKS_PUBLIC_GW" -n "$DEV_EKS_PUBLIC_GW_NS" \
    -o jsonpath='{.spec.servers[*].hosts[*]}' 2>"$gw_err")" \
    || grep -q NotFound "$gw_err" \
    || { cat "$gw_err" >&2; rm -f "$gw_err"; _ecr_die "cannot read gateway $DEV_EKS_PUBLIC_GW_NS/$DEV_EKS_PUBLIC_GW"; }
  rm -f "$gw_err"
  case " $hosts " in
    *" $DEV_EKS_HOST "*) return 0 ;;
  esac
  printf '\033[1;33m==>\033[0m no Istio gateway %s/%s for %s — public route skipped\n' \
    "$DEV_EKS_PUBLIC_GW_NS" "$DEV_EKS_PUBLIC_GW" "$DEV_EKS_HOST"
  return 1
}

# _dev_eks_delete_unless_helm <kube-context> <ns> <kind> <name> — delete a kubectl-applied object
# that is in the way of a helm release (helm refuses to adopt an object without its ownership
# labels). An object helm already owns is left alone; an absent one is a no-op.
_dev_eks_delete_unless_helm() {
  local ctx="$1" ns="$2" kind="$3" name="$4" owner err="${TMPDIR:-/tmp}/agentos-vs.$$.err"
  owner="$(kube_run "$ctx" get "$kind" "$name" -n "$ns" \
    -o 'jsonpath={.metadata.labels.app\.kubernetes\.io/managed-by}' 2>"$err")" || {
    grep -q NotFound "$err" && { rm -f "$err"; return 0; }
    cat "$err" >&2; rm -f "$err"; _ecr_die "cannot read $kind $ns/$name"; }
  rm -f "$err"
  [ "$owner" = "Helm" ] && return 0
  kubectl --context "$ctx" delete "$kind" "$name" -n "$ns" --ignore-not-found >/dev/null
  printf '\033[1;36m==>\033[0m deleted %s %s/%s (managed-by=%s, not helm)\n' "$kind" "$ns" "$name" "${owner:-none}"
}

# dev_eks_public_route <kube-context> <app-ns> <legacy-ns> — install the public route chart in the
# app namespace (gateway.create=false: binds to DevOps' gateway, values-dev-eks.yaml) and the
# s3.<host> route straight to MinIO; then remove the pre-T-6 objects from <legacy-ns> (the
# ingress-nginx namespace). Applied only when DevOps' gateway lists DEV_EKS_HOST.
#
# Outage window (accepted on dev, spec prod-istio-routing T-6): the main host has none — the
# chart's VS lands in <app-ns> next to the legacy one in <legacy-ns> (both route to live
# backends while they overlap), then the legacy one is deleted. s3.<host> has a few seconds:
# two Gateways listing the same host on the same gateway pods/port conflict, so the legacy
# Gateway goes first and the new one is applied right after.
dev_eks_public_route() {
  local ctx="$1" ns="$2" legacy="$3"
  local chart="$_DEV_EKS_ROOT/infra/helm/agentos-public-route"
  dev_eks_public_gateway_lists_host "$ctx" || return 0
  # Same name in the release namespace but not helm's (hand-applied) ⇒ helm would refuse.
  _dev_eks_delete_unless_helm "$ctx" "$ns" virtualservice.networking.istio.io agentos-public
  helm_run "$ctx" upgrade --install agentos-public-route "$chart" -n "$ns" \
    -f "$chart/values.yaml" -f "$chart/values-dev-eks.yaml" --set-string "host=$DEV_EKS_HOST" >/dev/null
  printf '\033[1;36m==>\033[0m public route: https://%s → %s/%s → chart agentos-public-route (%s)\n' \
    "$DEV_EKS_HOST" "$DEV_EKS_PUBLIC_GW_NS" "$DEV_EKS_PUBLIC_GW" "$ns"
  if [ "$legacy" != "$ns" ]; then
    _dev_eks_delete_unless_helm "$ctx" "$legacy" virtualservice.networking.istio.io agentos-public
    _dev_eks_delete_unless_helm "$ctx" "$legacy" virtualservice.networking.istio.io agentos-public-s3
    _dev_eks_delete_unless_helm "$ctx" "$legacy" gateway.networking.istio.io agentos-public-extra
  fi
  dev_eks_public_route_s3 "$ctx" "$ns" minio
}

# dev_eks_public_route_s3 <kube-context> <ns> minio|nginx — s3.<host> (browser/Cowork presigned
# URLs). DevOps' Gateway only lists the main host, so this env declares its OWN Gateway on the
# same ingress gateway pods (never edits istio-system objects). The ALB in front still needs a
# rule for the host — DevOps side. `minio`: Envoy → the MinIO Service (agentos-infra, :9000)
# directly; Host is passed through unchanged (SigV4 presigned URLs are signed for s3.<host>) and
# the CORS the nginx Ingress agentos-minio used to add moves here (fetch()-based downloads).
# `nginx`: the pre-T-6 shape (→ ingress-nginx → Ingress agentos-minio), for the rollback only.
dev_eks_public_route_s3() {
  local ctx="$1" ns="$2" via="$3" dest cors=""
  case "$via" in
    minio)
      dest="minio.agentos-infra.svc.cluster.local"
      cors="      corsPolicy:
        allowOrigins: [{exact: \"https://$DEV_EKS_HOST\"}]
        allowMethods: [GET, HEAD, OPTIONS]
        allowHeaders: [DNT, Keep-Alive, User-Agent, X-Requested-With, If-Modified-Since, Cache-Control, Content-Type, Range, Authorization]
        exposeHeaders: [Content-Length, Content-Range, ETag]" ;;
    nginx) dest="ingress-nginx-controller.$ns.svc.cluster.local" ;;
    *) _ecr_die "dev_eks_public_route_s3: via must be minio or nginx, got '$via'" ;;
  esac
  local port=80; [ "$via" = minio ] && port=9000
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
    - name: s3
$cors
      route:
        - destination:
            host: $dest
            port: {number: $port}
YAML
  printf '\033[1;36m==>\033[0m public route: https://s3.%s → %s/agentos-public-extra → %s:%s\n' \
    "$DEV_EKS_HOST" "$ns" "$dest" "$port"
}

# dev_eks_public_route_rollback <kube-context> <app-ns> <legacy-ns> — back to the pre-T-6 entry
# (install-all.sh --public-route-rollback): uninstall the chart, drop the app-ns s3 objects and
# re-apply the old VS → ingress-nginx in <legacy-ns>. Needs ingress-nginx still installed
# (valid until T-9 removes it). Also revert networkPolicy.ingressController* in
# infra/helm/agentos-{api,bff,edge-gateway}/values-dev-eks.yaml (→ ingress-nginx, {}) and
# re-deploy those charts with --helm, or nginx → app traffic is denied where policies are enforced.
dev_eks_public_route_rollback() {
  local ctx="$1" ns="$2" legacy="$3"
  dev_eks_public_gateway_lists_host "$ctx" || return 0
  # Legacy VS FIRST: while both exist they merge on the host and both reach live backends, so
  # the main host never has a gap; the chart's VS is removed only once nginx is routable.
  kubectl --context "$ctx" apply -f - >/dev/null <<YAML
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: agentos-public
  namespace: $legacy
  labels: {app.kubernetes.io/part-of: agentos, app.kubernetes.io/managed-by: install-all}
spec:
  hosts: ["$DEV_EKS_HOST"]
  gateways: ["$DEV_EKS_PUBLIC_GW_NS/$DEV_EKS_PUBLIC_GW"]
  http:
    - timeout: 600s
      route:
        - destination:
            host: ingress-nginx-controller.$legacy.svc.cluster.local
            port: {number: 80}
YAML
  if helm_run "$ctx" status agentos-public-route -n "$ns" >/dev/null 2>&1; then
    helm_run "$ctx" uninstall agentos-public-route -n "$ns" >/dev/null
    printf '\033[1;36m==>\033[0m uninstalled helm release %s/agentos-public-route\n' "$ns"
  fi
  # s3.<host>: two Gateways listing it on the same pods/port conflict ⇒ drop the app-ns pair,
  # then re-apply the legacy pair (a few seconds without s3, as on the way forward).
  if [ "$legacy" != "$ns" ]; then
    kubectl --context "$ctx" delete virtualservice.networking.istio.io agentos-public-s3 -n "$ns" --ignore-not-found >/dev/null
    kubectl --context "$ctx" delete gateway.networking.istio.io agentos-public-extra -n "$ns" --ignore-not-found >/dev/null
  fi
  printf '\033[1;36m==>\033[0m public route ROLLED BACK: https://%s → %s/%s → ingress-nginx\n' \
    "$DEV_EKS_HOST" "$DEV_EKS_PUBLIC_GW_NS" "$DEV_EKS_PUBLIC_GW"
  dev_eks_public_route_s3 "$ctx" "$legacy" nginx
}
