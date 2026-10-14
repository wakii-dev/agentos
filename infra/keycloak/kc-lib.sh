#!/usr/bin/env bash
#
# kc-lib.sh — shared Keycloak Admin REST helpers (pure curl + jq; no kcadm).
#
# Sourced by:
#   - infra/keycloak/provision-keycloak.sh   (full realm provisioner, CI)
#   - scripts/bootstrap_domain_pack.sh       (per-pack role/group migrate)
#
# Contract:
#   - caller sets KC_URL before calling any helper
#   - get_admin_token sets the global ADMIN_TOKEN (admin-cli password grant,
#     reads KC_ADMIN_USER / KC_ADMIN_PASSWORD)
#   - client_uuid additionally needs KC_REALM
#   - set KC_LOG_PREFIX before sourcing to brand log lines
#
# Fail-closed: kc_api aborts the whole script on any HTTP >= 400 or transport
# failure. Secrets/tokens are NEVER echoed (error paths print the Keycloak
# response body only, never the request or Authorization header).
#
# Portable down to bash 3.2 (macOS) — no mapfile/associative arrays, and no
# mktemp suffix after XXXXXX (BSD mktemp treats a suffixed template literally:
# no randomization, and it FAILS on a leftover file from a crashed prior run).

KC_LOG_PREFIX="${KC_LOG_PREFIX:-kc}"

log()  { printf '[%s] %s\n' "${KC_LOG_PREFIX}" "$*"; }
fail() { printf '[%s] ERROR: %s\n' "${KC_LOG_PREFIX}" "$*" >&2; exit 1; }

# kc_api <method> <path> [json_body_file] -> echoes response body.
# Token via global ADMIN_TOKEN (Authorization header). Aborts on >= 400.
kc_api() {
  local method="$1" path="$2" body="${3:-}"
  local url="${KC_URL}${path}"
  local tmp_body status
  tmp_body="$(mktemp /tmp/kc-resp.XXXXXX)"
  local curl_args=(-sS -o "${tmp_body}" -w '%{http_code}'
                   -X "${method}"
                   -H "Authorization: Bearer ${ADMIN_TOKEN}")
  if [ -n "${body}" ]; then
    curl_args+=(-H 'Content-Type: application/json' --data-binary "@${body}")
  fi
  status="$(curl "${curl_args[@]}" "${url}")" || {
    rm -f "${tmp_body}"
    fail "curl transport failure: ${method} ${path}"
  }
  if [ "${status}" -ge 400 ]; then
    # Print response body (Keycloak error JSON) but NOT the request/token.
    log "HTTP ${status} from ${method} ${path}:"
    cat "${tmp_body}" >&2 || true
    rm -f "${tmp_body}"
    fail "aborting on HTTP ${status} (${method} ${path})"
  fi
  cat "${tmp_body}"
  rm -f "${tmp_body}"
  return 0
}

# kc_status <path> -> echoes ONLY the HTTP status (no abort on >= 400).
kc_status() {
  local path="$1"
  curl -sS -o /dev/null -w '%{http_code}' \
    -H "Authorization: Bearer ${ADMIN_TOKEN}" \
    "${KC_URL}${path}"
}

# Admin token via admin-cli password grant against /realms/master.
get_admin_token() {
  local resp
  resp="$(curl -fsS \
    -d client_id=admin-cli \
    -d "username=${KC_ADMIN_USER}" \
    --data-urlencode "password=${KC_ADMIN_PASSWORD}" \
    -d grant_type=password \
    "${KC_URL}/realms/master/protocol/openid-connect/token")" \
    || fail "admin token request failed (check KC_URL / admin creds)"
  ADMIN_TOKEN="$(printf '%s' "${resp}" | jq -r '.access_token // empty')"
  if [ -z "${ADMIN_TOKEN}" ]; then
    fail "admin token empty (auth rejected)"
  fi
}

# client_uuid <clientId> -> echoes the client's internal UUID (empty if absent).
client_uuid() {
  local client_id="$1" resp
  resp="$(kc_api GET "/admin/realms/${KC_REALM}/clients?clientId=${client_id}")"
  printf '%s' "${resp}" | jq -r '.[0].id // empty'
}

# upsert_realm_role <role-name> — create the realm role if missing (idempotent).
upsert_realm_role() {
  local name="$1" st rf
  st="$(kc_status "/admin/realms/${KC_REALM}/roles/${name}")"
  if [ "${st}" = "404" ]; then
    rf="$(mktemp /tmp/kc-role.XXXXXX)"
    jq -n --arg n "${name}" '{name: $n}' > "${rf}"
    kc_api POST "/admin/realms/${KC_REALM}/roles" "${rf}" >/dev/null
    rm -f "${rf}"
    log "role '${name}' created"
  fi
}

# upsert_group_for_role <role-name> — ensure a same-named group exists and maps
# exactly that realm role (re-POSTing an existing mapping is a Keycloak no-op).
upsert_group_for_role() {
  local gname="$1" gid gf role_rep mf
  gid="$(kc_api GET "/admin/realms/${KC_REALM}/groups?search=${gname}" \
    | jq -r --arg n "${gname}" 'map(select(.name==$n)) | .[0].id // empty')"
  if [ -z "${gid}" ]; then
    gf="$(mktemp /tmp/kc-group.XXXXXX)"
    jq -n --arg n "${gname}" '{name: $n}' > "${gf}"
    kc_api POST "/admin/realms/${KC_REALM}/groups" "${gf}" >/dev/null
    rm -f "${gf}"
    gid="$(kc_api GET "/admin/realms/${KC_REALM}/groups?search=${gname}" \
      | jq -r --arg n "${gname}" 'map(select(.name==$n)) | .[0].id // empty')"
    log "group '${gname}' created"
  fi
  [ -n "${gid}" ] || fail "group '${gname}' not found after create"
  role_rep="$(kc_api GET "/admin/realms/${KC_REALM}/roles/${gname}")"
  mf="$(mktemp /tmp/kc-rolemap.XXXXXX)"
  printf '%s' "${role_rep}" | jq '[{id, name}]' > "${mf}"
  kc_api POST "/admin/realms/${KC_REALM}/groups/${gid}/role-mappings/realm" "${mf}" >/dev/null
  rm -f "${mf}"
}
