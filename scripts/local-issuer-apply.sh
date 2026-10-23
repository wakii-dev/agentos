#!/usr/bin/env bash
# local-issuer-apply.sh — apply spec cowork-windows R-8 (realm-wide local issuer
# agentos.localhost → agentos.test + local CA on the ingress) to the SHARED kind cluster.
#
# WHY A SCRIPT (spec cowork-windows T-17)
#   The kind cluster `kind-agentos` is shared with other branches, and the issuer change
#   is realm-wide: API, BFF, worker, mcp-gateway and Cowork all verify ONE `iss`
#   (TD-0426 — a mismatch is a 401 on everything). So the apply must be done in one go,
#   under the shared mutex, and checked end to end before the lock is released.
#   Running from a worktree has one more trap: the charts' real values live in the
#   gitignored infra/helm/agentos-<svc>/secret.yaml of the MAIN checkout only. A helm
#   upgrade without them silently drops the secrets the cluster runs on. This script
#   copies them in for the duration of the run and always deletes them afterwards.
#
# USAGE
#   AGENTOS_MAIN_CHECKOUT=<path to the main checkout> scripts/local-issuer-apply.sh preflight
#   AGENTOS_MAIN_CHECKOUT=<path to the main checkout> scripts/local-issuer-apply.sh apply
#   scripts/local-issuer-apply.sh verify
#
#   preflight  READ-ONLY: kube context, secret.yaml presence in the main checkout (never
#              read or printed), local CA state, the issuer the cluster serves today on
#              agentos.test and agentos.localhost, and what `apply` would change.
#   apply      mutex → copy secret.yaml (temporary) → install-all.sh →
#              deploy-fast.sh --helm api worker bff → local-ca.sh apply → verify checks
#              → delete the copies + release the mutex (always, via trap).
#   verify     mutex → issuer == https://agentos.test:8443/auth/realms/agentos →
#              healthz with --cacert (TLS verified, no -k) → verify-pkce-login.py →
#              make e2e-local-quick (its lane list already includes `sso`).
#
# SAFETY: every cluster call pins --context kind-agentos; any target containing
# "agentops" (AgentOps v2, live on this machine) is refused. Secrets are never printed.
# bash 3.2-safe (macOS /bin/bash).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
KCTX="kind-agentos"
APP_NS="agentos"
INFRA_NS="agentos-infra"
HOST="agentos.test"
PORT="8443"
RESOLVE="$HOST:$PORT:127.0.0.1"
OLD_HOST="agentos.localhost"
TARGET_ISSUER="https://$HOST:$PORT/auth/realms/agentos"
CA_DIR="$HOME/.agentos/local-ca"
LOCK_DIR="/private/tmp/claude-501/kind-lock"
LOCK_OWNER="cowork-win $(date -u +%Y-%m-%dT%H:%M:%SZ) pid=$$"
# install-all.sh helm-installs every app chart with its secret.yaml when present, so
# every chart whose live Secret is NOT carried forward by the chart itself is required.
# agentos-bff keeps its live Secret through `lookup` (templates/secret.yaml) ⇒ optional.
REQUIRED_SECRET_SVCS="api worker edge-gateway"
OPTIONAL_SECRET_SVCS="bff"

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
ok()   { printf '  \033[32mOK\033[0m   %s\n' "$*"; }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$*"; }
info() { printf '  ..   %s\n' "$*"; }
die()  { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

kc() { kubectl --context "$KCTX" "$@"; }

assert_target_cluster() {
  case "$KCTX$APP_NS$INFRA_NS" in
    *agentops*) die "refusing: a target contains 'agentops' (AgentOps v2)" ;;
  esac
  kubectl config get-contexts -o name 2>/dev/null | grep >/dev/null -x "$KCTX" \
    || die "kube context $KCTX not found"
  local cluster
  cluster="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}")"
  [ "$cluster" = "kind-agentos" ] || die "context $KCTX resolves to cluster '$cluster', expected kind-agentos"
}

main_checkout() {
  [ -n "${AGENTOS_MAIN_CHECKOUT:-}" ] || die "AGENTOS_MAIN_CHECKOUT is required (path of the checkout holding infra/helm/*/secret.yaml)"
  [ -d "$AGENTOS_MAIN_CHECKOUT/infra/helm" ] || die "AGENTOS_MAIN_CHECKOUT=$AGENTOS_MAIN_CHECKOUT has no infra/helm"
  (cd "$AGENTOS_MAIN_CHECKOUT" && pwd -P)
}

# discovery_issuer <host> → the `issuer` the public discovery document advertises, or an
# error marker. Public, unauthenticated GET; -k only because this reads, never trusts.
discovery_issuer() {
  local host="$1" body
  body="$(curl -sk --max-time 10 --resolve "$host:$PORT:127.0.0.1" \
    "https://$host:$PORT/auth/realms/agentos/.well-known/openid-configuration" 2>/dev/null)" \
    || { echo "<unreachable>"; return 0; }
  printf '%s' "$body" | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("issuer","<no issuer field>"))
except Exception: print("<not JSON>")'
}

# ── mutex + temporary secrets (released/deleted by one EXIT trap) ────────────────────
LOCK_HELD=0
COPIED=""

lock_take() {
  if mkdir "$LOCK_DIR" 2>/dev/null; then
    printf '%s\n' "$LOCK_OWNER" >"$LOCK_DIR/owner"
    LOCK_HELD=1
    say "kind mutex taken: $LOCK_OWNER"
  else
    die "kind mutex $LOCK_DIR is held by: $(cat "$LOCK_DIR/owner" 2>/dev/null || echo '<no owner file>') — wait for it"
  fi
}

lock_release() {
  [ "$LOCK_HELD" -eq 1 ] || return 0
  if [ "$(cat "$LOCK_DIR/owner" 2>/dev/null || true)" = "$LOCK_OWNER" ]; then
    rm -f "$LOCK_DIR/owner" && rmdir "$LOCK_DIR" && say "kind mutex released"
  else
    printf '\033[1;31m ✗\033[0m mutex owner changed under us — NOT releasing %s\n' "$LOCK_DIR" >&2
  fi
  LOCK_HELD=0
}

secrets_delete() {
  local f failed=0
  for f in $COPIED; do
    rm -f "$f"
    if [ -e "$f" ]; then
      printf '\033[1;31m ✗\033[0m could not delete temporary %s — delete it by hand\n' "$f" >&2
      failed=1
    else
      info "deleted temporary ${f#"$REPO_ROOT"/}"
    fi
  done
  COPIED=""
  return "$failed"
}

cleanup() {
  local rc=$?
  secrets_delete || rc=1
  lock_release
  exit "$rc"
}

secrets_copy() {
  local main="$1" svc rel src dst
  if [ "$main" = "$REPO_ROOT" ]; then
    say "running in the main checkout — secret.yaml used in place, nothing copied"
    return 0
  fi
  for svc in $REQUIRED_SECRET_SVCS $OPTIONAL_SECRET_SVCS; do
    rel="infra/helm/agentos-$svc/secret.yaml"
    src="$main/$rel"; dst="$REPO_ROOT/$rel"
    if [ ! -f "$src" ]; then
      case " $REQUIRED_SECRET_SVCS " in
        *" $svc "*) die "missing $src (required)" ;;
        *) info "$rel absent in main checkout — chart keeps the live Secret (lookup)"; continue ;;
      esac
    fi
    git -C "$REPO_ROOT" check-ignore -q "$rel" || die "refusing: $rel is not gitignored in this worktree"
    [ ! -e "$dst" ] || die "refusing: $dst already exists (not created by this script) — remove or move it first"
    cp "$src" "$dst"
    chmod 600 "$dst"
    COPIED="$COPIED $dst"
    info "copied (temporary) $rel"
  done
}

# ── checks shared by apply and verify ────────────────────────────────────────────────
run_checks() {
  local issuer
  say "issuer on $HOST"
  issuer="$(discovery_issuer "$HOST")"
  if [ "$issuer" != "$TARGET_ISSUER" ]; then bad "issuer = $issuer (want $TARGET_ISSUER)"; return 1; fi
  ok "issuer = $issuer"

  say "healthz with TLS verified against the local CA (no -k)"
  [ -f "$CA_DIR/ca.crt" ] || { bad "$CA_DIR/ca.crt missing"; return 1; }
  if ! curl -sS --fail --max-time 15 --cacert "$CA_DIR/ca.crt" --resolve "$RESOLVE" \
    "https://$HOST:$PORT/api/healthz" >/dev/null; then
    bad "healthz failed"; return 1
  fi
  ok "https://$HOST:$PORT/api/healthz = 2xx"

  say "PKCE login through the ingress (infra/keycloak/verify-pkce-login.py)"
  python3 "$REPO_ROOT/infra/keycloak/verify-pkce-login.py"

  say "make e2e-local-quick (lanes: golden2 teach_byot device1 device2 device_recon parity sso mcp_admin mcp_onboarding)"
  make -C "$REPO_ROOT" e2e-local-quick
}

# ── subcommands ──────────────────────────────────────────────────────────────────────
cmd_preflight() {
  local main svc rel rc=0 issuer_new issuer_old
  say "kube context"
  assert_target_cluster && ok "$KCTX → cluster kind-agentos (no 'agentops' target)"

  say "main checkout secret.yaml (existence only — never read)"
  main="$(main_checkout)"
  info "AGENTOS_MAIN_CHECKOUT=$main  worktree=$REPO_ROOT"
  for svc in $REQUIRED_SECRET_SVCS $OPTIONAL_SECRET_SVCS; do
    rel="infra/helm/agentos-$svc/secret.yaml"
    if [ -f "$main/$rel" ]; then ok "$rel present"
    else
      case " $REQUIRED_SECRET_SVCS " in
        *" $svc "*) bad "$rel MISSING (required — install-all.sh would drop its live secrets)"; rc=1 ;;
        *) info "$rel absent — optional (chart keeps the live Secret via lookup)" ;;
      esac
    fi
    if [ "$main" != "$REPO_ROOT" ] && [ -e "$REPO_ROOT/$rel" ]; then
      bad "$REPO_ROOT/$rel already exists in the worktree — apply would refuse"; rc=1
    fi
    git -C "$REPO_ROOT" check-ignore -q "$rel" || { bad "$rel not gitignored here"; rc=1; }
  done

  say "local CA ($CA_DIR)"
  if [ -f "$CA_DIR/ca.crt" ]; then
    ok "CA present: $(openssl x509 -in "$CA_DIR/ca.crt" -noout -subject -enddate 2>/dev/null | tr '\n' ' ')"
  else
    info "no CA yet — apply creates it (key 0600, outside the repo) and exports local-ca.cer"
  fi
  if kc get secret agentos-local-tls -n "$INFRA_NS" >/dev/null 2>&1; then
    ok "ingress default-cert secret agentos-local-tls exists"
  else
    info "ingress default-cert secret agentos-local-tls absent — apply creates it"
  fi

  say "issuer served today (public discovery, read-only)"
  issuer_new="$(discovery_issuer "$HOST")"; info "via $HOST:      $issuer_new"
  issuer_old="$(discovery_issuer "$OLD_HOST")"; info "via $OLD_HOST: $issuer_old"
  say "Keycloak ingress hosts"
  kc get ingress -n "$INFRA_NS" -o custom-columns='NAME:.metadata.name,HOSTS:.spec.rules[*].host' 2>/dev/null \
    | sed 's/^/  ..   /' || info "<cannot list ingresses>"

  say "kind mutex"
  if [ -d "$LOCK_DIR" ]; then info "HELD by: $(cat "$LOCK_DIR/owner" 2>/dev/null || echo '<no owner>') — apply would refuse"
  else info "free"; fi

  say "what apply would change"
  if [ "$issuer_new" = "$TARGET_ISSUER" ]; then
    info "issuer already $TARGET_ISSUER — apply re-runs idempotently"
  else
    info "realm frontendUrl / issuer: $issuer_new → $TARGET_ISSUER (API, BFF, worker, mcp-gateway, Cowork)"
  fi
  info "infra/k8s/local/keycloak-ingress.yaml: /auth served on $HOST only ($OLD_HOST rule removed)"
  info "ingress-nginx default certificate → leaf from the local CA (agentos.test, s3.agentos.test, agentos.localhost)"
  info "images rebuilt from THIS worktree ($(git -C "$REPO_ROOT" rev-parse --abbrev-ref HEAD)@$(git -C "$REPO_ROOT" rev-parse --short HEAD)) for: api ui-v2 worker bff edge-gateway"
  info "current images:"
  kc get deploy -n "$APP_NS" -o custom-columns='DEPLOY:.metadata.name,IMAGE:.spec.template.spec.containers[0].image' 2>/dev/null \
    | sed 's/^/         /' || true
  if [ "$rc" -eq 0 ]; then say "preflight: READY (not applied)"; else say "preflight: NOT READY"; fi
  return "$rc"
}

cmd_apply() {
  local main
  assert_target_cluster
  main="$(main_checkout)"
  trap cleanup EXIT
  trap 'exit 130' INT TERM
  lock_take
  secrets_copy "$main"
  say "install-all.sh (realm issuer, keycloak ingress, local CA, apps, mcp-gateway)"
  bash "$REPO_ROOT/infra/helm/bootstrap/install-all.sh"
  say "deploy-fast.sh --helm api worker bff"
  "$REPO_ROOT/scripts/deploy-fast.sh" --helm api worker bff
  say "local-ca.sh apply"
  bash "$REPO_ROOT/scripts/local-ca.sh" apply
  secrets_delete
  run_checks
  say "R-8 applied and verified"
}

cmd_verify() {
  assert_target_cluster
  trap cleanup EXIT
  trap 'exit 130' INT TERM
  lock_take
  run_checks
  say "R-8 verified"
}

case "${1:-}" in
  preflight) cmd_preflight ;;
  apply)     cmd_apply ;;
  verify)    cmd_verify ;;
  *) die "usage: AGENTOS_MAIN_CHECKOUT=<main checkout> $0 preflight|apply  ·  $0 verify" ;;
esac
