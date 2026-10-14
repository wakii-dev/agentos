#!/usr/bin/env bash
#
# bootstrap_domain_pack.sh — migrate/bootstrap ONE domain pack onto a cluster.
#
# Onboards the OPERATIONAL halves of a domain pack (e.g. ecommerce) that code
# deploy alone does not cover, then verifies everything fail-closed:
#
#   1. KEYCLOAK half  — upsert the pack's realm roles + 1:1 groups (idempotent;
#                       additive only — never touches clients/users/secrets).
#   2. IMAGE GATE     — the deployed API image must ship the pack JSON and its
#                       code half (auth.VALID_ROLES). Fails with a clear
#                       "deploy first" message otherwise.
#   3. DB SoT half    — runs scripts.onboard_domain_pack inside the API pod
#                       (idempotent + seed-only; boot also auto-applies).
#   4. VERIFY         — fail-closed: Keycloak roles/groups/mappings present +
#                       scripts.verify_domain_pack (domain/NIST/redaction/
#                       department/tenant-bindings/RBAC grants) passes.
#
# Usage:
#   scripts/bootstrap_domain_pack.sh <slug> --local            # kind cluster
#   scripts/bootstrap_domain_pack.sh <slug>                    # prod/staging
#   scripts/bootstrap_domain_pack.sh <slug> --verify-only      # no writes
#   scripts/bootstrap_domain_pack.sh <slug> --kc-only|--db-only
#
# Prod/staging contract (mirrors provision-keycloak.sh; values via CI secrets):
#   KC_URL KC_ADMIN_USER KC_ADMIN_PASSWORD KC_REALM   — Keycloak admin access
#   kubectl context pointing at the target cluster; APP_NAMESPACE (default
#   ho-agentops) holding deploy/agentops-api.
#   NOTE: re-running infra/keycloak/provision-keycloak.sh also provisions the
#   roles/groups (the realm template carries them); this script is the lighter
#   additive path that works without the full template env (no client secrets).
#
# --local (kind): port-forwards svc/keycloak in INFRA_NAMESPACE (default
#   ho-agentops-infra), reads the dev admin creds from the keycloak deployment
#   env (start-dev bootstrap admin), targets realm 'ho-agentops'.
#
# Idempotent end to end — safe to re-run; a second run is a no-op + verify.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

KC_LOG_PREFIX="bootstrap-domain-pack"
# shellcheck source=../infra/keycloak/kc-lib.sh
source "${REPO_ROOT}/infra/keycloak/kc-lib.sh"

usage() {
  # Print the header comment block (from line 2 up to the first non-# line).
  awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' \
    "${BASH_SOURCE[0]}"
  exit 64
}

# ── Args ─────────────────────────────────────────────────────────────────────
SLUG=""
LOCAL=0
KC_ONLY=0
DB_ONLY=0
VERIFY_ONLY=0
for arg in "$@"; do
  case "${arg}" in
    --local)       LOCAL=1 ;;
    --kc-only)     KC_ONLY=1 ;;
    --db-only)     DB_ONLY=1 ;;
    --verify-only) VERIFY_ONLY=1 ;;
    -h|--help)     usage ;;
    -*)            fail "unknown flag: ${arg} (see --help)" ;;
    *)             [ -z "${SLUG}" ] && SLUG="${arg}" || fail "extra arg: ${arg}" ;;
  esac
done
[ -n "${SLUG}" ] || usage
[ "${KC_ONLY}" = "1" ] && [ "${DB_ONLY}" = "1" ] \
  && fail "--kc-only and --db-only are mutually exclusive"

APP_NAMESPACE="${APP_NAMESPACE:-ho-agentops}"
INFRA_NAMESPACE="${INFRA_NAMESPACE:-ho-agentops-infra}"
API_TARGET="deploy/agentops-api"

# ── Locate the pack JSON (repo side — for the role list) ─────────────────────
PACK_FILE=""
for candidate in \
  "${REPO_ROOT}/services/runtime/domain_packs/builtin/${SLUG}.json" \
  "${REPO_ROOT}/infra/domain_packs/${SLUG}.json"; do
  if [ -f "${candidate}" ]; then
    PACK_FILE="${candidate}"
    break
  fi
done
[ -n "${PACK_FILE}" ] || fail "pack JSON for slug '${SLUG}' not found (looked in \
services/runtime/domain_packs/builtin/ and infra/domain_packs/)"
jq empty "${PACK_FILE}" || fail "pack file is not valid JSON: ${PACK_FILE}"

PACK_ROLES=()
while IFS= read -r r; do
  [ -n "${r}" ] && PACK_ROLES+=("${r}")
done < <(jq -r '.roles[]? // empty' "${PACK_FILE}")
[ "${#PACK_ROLES[@]}" -gt 0 ] || fail "pack '${SLUG}' declares no roles"
log "pack '${SLUG}': ${#PACK_ROLES[@]} roles (${PACK_ROLES[*]})"

# ── Keycloak access (env for prod; auto-discovered for --local) ──────────────
PF_PID=""
cleanup() { [ -n "${PF_PID}" ] && kill "${PF_PID}" 2>/dev/null || true; }
trap cleanup EXIT

setup_keycloak_access() {
  if [ "${LOCAL}" = "1" ]; then
    KC_REALM="${KC_REALM:-ho-agentops}"
    # Dev-only bootstrap admin creds live in the local keycloak deployment env
    # (infra/k8s/local/keycloak.yaml) — read them, never hardcode.
    KC_ADMIN_USER="$(kubectl get deploy keycloak -n "${INFRA_NAMESPACE}" -o \
      jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="KC_BOOTSTRAP_ADMIN_USERNAME")].value}')"
    KC_ADMIN_PASSWORD="$(kubectl get deploy keycloak -n "${INFRA_NAMESPACE}" -o \
      jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="KC_BOOTSTRAP_ADMIN_PASSWORD")].value}')"
    [ -n "${KC_ADMIN_USER}" ] && [ -n "${KC_ADMIN_PASSWORD}" ] \
      || fail "--local: could not read bootstrap admin creds from deploy/keycloak in ${INFRA_NAMESPACE}"
    local port="${LOCAL_KC_PORT:-18080}"
    kubectl port-forward -n "${INFRA_NAMESPACE}" svc/keycloak "${port}:80" \
      >/dev/null 2>&1 &
    PF_PID=$!
    KC_URL="http://127.0.0.1:${port}"
    local tries=0
    until curl -fsS -o /dev/null "${KC_URL}/realms/master" 2>/dev/null; do
      # A failed bind (port in use) makes kubectl exit immediately and silently
      # (its output is discarded) — surface that instead of timing out against
      # a possibly-stale listener on the same port.
      kill -0 "${PF_PID}" 2>/dev/null \
        || fail "--local: port-forward exited early (port ${port} in use? set LOCAL_KC_PORT to override)"
      tries=$((tries + 1))
      [ "${tries}" -le 40 ] || fail "--local: keycloak port-forward not ready after 20s"
      sleep 0.5
    done
    log "--local: port-forward ready (${KC_URL}, realm ${KC_REALM})"
  else
    local missing=() v
    for v in KC_URL KC_ADMIN_USER KC_ADMIN_PASSWORD KC_REALM; do
      [ -n "${!v:-}" ] || missing+=("${v}")
    done
    [ "${#missing[@]}" -eq 0 ] \
      || fail "missing required env var(s): ${missing[*]} (or use --local for kind)"
  fi
}

# ── Phase 1: Keycloak roles + 1:1 groups (idempotent, additive) ──────────────
kc_apply() {
  local r
  for r in "${PACK_ROLES[@]}"; do
    upsert_realm_role "${r}"
    upsert_group_for_role "${r}"
  done
  log "keycloak: ${#PACK_ROLES[@]} roles + groups upserted"
}

# ── Phase 2/3: image gate + DB SoT half (inside the API pod) ─────────────────
api_exec() {
  kubectl exec -n "${APP_NAMESPACE}" "${API_TARGET}" -- "$@"
}

image_gate() {
  log "image gate: pack shipped + code half present in the deployed API image?"
  if ! api_exec python -m scripts.verify_domain_pack "${SLUG}" --code-only; then
    fail "deployed API image is missing the pack JSON or its VALID_ROLES code \
half — deploy the image carrying pack '${SLUG}' first, then re-run"
  fi
}

db_apply() {
  log "db half: scripts.onboard_domain_pack ${SLUG} (idempotent, seed-only)"
  api_exec python -m scripts.onboard_domain_pack "${SLUG}"
}

# ── Phase 4: verify (fail-closed) ────────────────────────────────────────────
kc_verify() {
  local r st gid mapped missing=()
  for r in "${PACK_ROLES[@]}"; do
    st="$(kc_status "/admin/realms/${KC_REALM}/roles/${r}")"
    [ "${st}" = "200" ] || missing+=("role:${r}")
    gid="$(kc_api GET "/admin/realms/${KC_REALM}/groups?search=${r}" \
      | jq -r --arg n "${r}" 'map(select(.name==$n)) | .[0].id // empty')"
    if [ -z "${gid}" ]; then
      missing+=("group:${r}")
      continue
    fi
    mapped="$(kc_api GET "/admin/realms/${KC_REALM}/groups/${gid}/role-mappings/realm" \
      | jq -r --arg n "${r}" 'any(.[]; .name == $n)')"
    [ "${mapped}" = "true" ] || missing+=("group-mapping:${r}")
  done
  if [ "${#missing[@]}" -gt 0 ]; then
    fail "keycloak verify FAILED — missing: ${missing[*]}"
  fi
  log "keycloak verify OK: ${#PACK_ROLES[@]} roles + groups + mappings present"
}

db_verify() {
  log "db verify: scripts.verify_domain_pack ${SLUG} (read-only, fail-closed)"
  api_exec python -m scripts.verify_domain_pack "${SLUG}" \
    || fail "db verify FAILED — see report above"
}

main() {
  command -v jq >/dev/null   || fail "jq not installed"
  command -v curl >/dev/null || fail "curl not installed"
  # kubectl is only needed for --local (port-forward + creds) and for the pod
  # phases (image gate / DB half / DB verify) — NOT for prod --kc-only.
  if [ "${LOCAL}" = "1" ] || [ "${KC_ONLY}" != "1" ]; then
    command -v kubectl >/dev/null || fail "kubectl not installed"
  fi

  if [ "${DB_ONLY}" != "1" ]; then
    setup_keycloak_access
    get_admin_token
    [ "${VERIFY_ONLY}" = "1" ] || kc_apply
  fi
  if [ "${KC_ONLY}" != "1" ]; then
    image_gate
    [ "${VERIFY_ONLY}" = "1" ] || db_apply
  fi

  # Verify always runs for the halves in scope (fail-closed).
  [ "${DB_ONLY}" = "1" ] || kc_verify
  [ "${KC_ONLY}" = "1" ] || db_verify

  log "SUCCESS — pack '${SLUG}' bootstrapped + verified \
(kc=$([ "${DB_ONLY}" = "1" ] && echo skipped || echo ok), \
db=$([ "${KC_ONLY}" = "1" ] && echo skipped || echo ok))"
}

main
