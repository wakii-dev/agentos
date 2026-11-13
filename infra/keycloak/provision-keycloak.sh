#!/usr/bin/env bash
#
# provision-keycloak.sh — idempotent AgentOS realm/roles/clients/mappers
# provisioner for the company's EXISTING Keycloak.
#
# Pure curl + jq + envsubst (portable). Reads ONLY env vars (CI secrets);
# never echoes secret/token values. Fail-closed: any HTTP >=400 aborts.
#
# Mechanism (Context7-validated, /keycloak/keycloak 26.x):
#   - admin token via admin-cli password grant
#   - realm "shell" create via POST /admin/realms (top-level settings only) when
#     absent — then PER-RESOURCE idempotent upsert of roles / groups / clients.
#   - We deliberately do NOT use partialImport: with ifResourceExists=OVERWRITE
#     it still 409s ("Duplicate resource error") on re-run for service-account
#     clients (the auto-created service-account user collides). Per-resource
#     upsert (GET -> create-if-missing / PUT-update) is version-robust + truly
#     idempotent. Verified by re-running this script against a live Keycloak.
#   - confidential client secrets set explicitly via PUT clients/{id}
#
# Required env (validated, never printed):
#   KC_URL KC_ADMIN_USER KC_ADMIN_PASSWORD KC_REALM WEB_ORIGIN
#   KC_FRONTEND_URL RUNTIME_SECRET RUNTIME_FPTSHOP_SECRET RUNTIME_LONGCHAU_SECRET
#
# Optional env (never printed):
#   KC_AGENTOS_ADMIN_SECRET — secret for the confidential 'agentos-admin'
#     client (the API's Keycloak Admin REST service account, /admin/users
#     feature). MUST equal the API env AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET.
#     If unset, the client's existing secret is left untouched (re-run safe).
#     The service-account realm-management role grant (view/manage/query-users)
#     runs regardless and is idempotent.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE="${SCRIPT_DIR}/agentos-realm.template.json"
RENDERED="$(mktemp /tmp/agentos-realm.XXXXXX)"
trap 'rm -f "${RENDERED}"' EXIT

# Shared curl/jq helpers (log, fail, kc_api, kc_status, get_admin_token,
# client_uuid) — also used by scripts/bootstrap_domain_pack.sh.
KC_LOG_PREFIX="provision-keycloak"
# shellcheck source=kc-lib.sh
source "${SCRIPT_DIR}/kc-lib.sh"

# ── Expected resources (drift-guarded at verify) ────────────────────────────
# EXPECTED_ROLES is derived from the rendered template at verify time (single
# source of truth). A hand-maintained list here silently drifted once already
# (13 listed vs 17 in the template — the legal.* roles were never verified).
RUNTIME_CLIENTS=(agentos-runtime agentos-runtime-fptshop agentos-runtime-long_chau)

# realm-management client roles the agentos-admin service account must hold so
# the API /admin/users feature can list users + manage realm role-mappings +
# create/enable users via the Keycloak Admin REST API.
# view-realm is REQUIRED alongside the *-users roles: reading a realm-role
# definition (GET /admin/realms/{realm}/roles/{name}) — needed to build the
# RoleRep when assigning a role to a user — is gated by view-realm, NOT by
# manage-users. Without it, PUT /admin/users/{id}/roles 403s on the role lookup.
ADMIN_REALM_MGMT_ROLES=(view-users manage-users query-users view-realm)

# Declarative user-profile policy that lets the unmanaged user attributes the
# token mappers read (`chain`, `departments`) persist. ADMIN_EDIT (TD-0628): the
# admin REST API writes them, end users cannot (ENABLED let a user edit their own
# attributes in the account console); protocol mappers read the stored UserModel
# attribute regardless of policy. Same value as seed-local-users.py. TD-0425.
USER_PROFILE_UNMANAGED_POLICY="ADMIN_EDIT"

# Human tenant = exactly ONE `/chains/<x>` group (services/api/auth_claims.py,
# TD-0628) ⇒ the human-facing client must emit the FULL-PATH `groups` claim.
CHAIN_GROUPS_MAPPER="chain-groups"

# ── 1. Validate required env (fail fast; NEVER print values) ─────────────────
require_env() {
  local missing=()
  local v
  for v in KC_URL KC_ADMIN_USER KC_ADMIN_PASSWORD KC_REALM WEB_ORIGIN \
           KC_FRONTEND_URL RUNTIME_SECRET RUNTIME_FPTSHOP_SECRET \
           RUNTIME_LONGCHAU_SECRET; do
    if [ -z "${!v:-}" ]; then
      missing+=("$v")
    fi
  done
  if [ "${#missing[@]}" -gt 0 ]; then
    fail "missing required env var(s): ${missing[*]}"
  fi
}

# HTTP helpers (kc_api / kc_status) and the admin token grant
# (get_admin_token) live in kc-lib.sh, sourced above.

# ── 3. Render template (only the known vars) ────────────────────────────────
render_template() {
  [ -f "${TEMPLATE}" ] || fail "template not found: ${TEMPLATE}"
  envsubst \
    '${KC_REALM} ${WEB_ORIGIN} ${KC_FRONTEND_URL} ${RUNTIME_SECRET} ${RUNTIME_FPTSHOP_SECRET} ${RUNTIME_LONGCHAU_SECRET}' \
    < "${TEMPLATE}" > "${RENDERED}"
  # Sanity: rendered output must be valid JSON.
  jq empty "${RENDERED}" \
    || fail "rendered realm is not valid JSON (check template / env values)"
}

# ── 4a. Ensure realm shell (top-level settings only; create if absent) ───────
ensure_realm_shell() {
  local status
  status="$(kc_status "/admin/realms/${KC_REALM}")"
  if [ "${status}" = "404" ]; then
    log "realm '${KC_REALM}' absent -> creating shell (POST /admin/realms)"
    local shell_body
    shell_body="$(mktemp /tmp/kc-shell.XXXXXX)"
    # Strip sub-resources; they are upserted individually below (idempotent).
    jq 'del(.roles, .groups, .clients, .users)' "${RENDERED}" > "${shell_body}"
    kc_api POST "/admin/realms" "${shell_body}" >/dev/null
    rm -f "${shell_body}"
    log "realm shell created"
  elif [ "${status}" = "200" ]; then
    log "realm '${KC_REALM}' exists -> reconciling resources (upsert)"
  else
    fail "unexpected HTTP ${status} probing realm '${KC_REALM}'"
  fi
}

# ── 4b. Upsert realm roles (create-if-missing; idempotent) ───────────────────
upsert_roles() {
  local roles_file rep name st rf
  roles_file="$(mktemp /tmp/kc-roles.XXXXXX)"
  jq -c '.roles.realm[]' "${RENDERED}" > "${roles_file}"
  while IFS= read -r rep; do
    [ -n "${rep}" ] || continue
    name="$(printf '%s' "${rep}" | jq -r '.name')"
    st="$(kc_status "/admin/realms/${KC_REALM}/roles/${name}")"
    if [ "${st}" = "404" ]; then
      rf="$(mktemp /tmp/kc-role.XXXXXX)"
      printf '%s' "${rep}" > "${rf}"
      kc_api POST "/admin/realms/${KC_REALM}/roles" "${rf}" >/dev/null
      rm -f "${rf}"
    fi
  done < "${roles_file}"
  rm -f "${roles_file}"
  log "roles upserted"
}

# ── 4c. Upsert groups + their realm-role mappings (idempotent) ───────────────
upsert_groups() {
  local groups_file grep_ gname gid gf rolename role_rep mf
  groups_file="$(mktemp /tmp/kc-groups.XXXXXX)"
  jq -c '.groups[]' "${RENDERED}" > "${groups_file}"
  while IFS= read -r grep_; do
    [ -n "${grep_}" ] || continue
    gname="$(printf '%s' "${grep_}" | jq -r '.name')"
    gid="$(kc_api GET "/admin/realms/${KC_REALM}/groups?search=${gname}" \
      | jq -r --arg n "${gname}" 'map(select(.name==$n)) | .[0].id // empty')"
    if [ -z "${gid}" ]; then
      gf="$(mktemp /tmp/kc-group.XXXXXX)"
      printf '%s' "${grep_}" | jq '{name}' > "${gf}"
      kc_api POST "/admin/realms/${KC_REALM}/groups" "${gf}" >/dev/null
      rm -f "${gf}"
      gid="$(kc_api GET "/admin/realms/${KC_REALM}/groups?search=${gname}" \
        | jq -r --arg n "${gname}" 'map(select(.name==$n)) | .[0].id // empty')"
    fi
    [ -n "${gid}" ] || fail "group '${gname}' not found after create"
    # Ensure each declared realm role is mapped to the group (re-POST is a no-op).
    while IFS= read -r rolename; do
      [ -n "${rolename}" ] || continue
      role_rep="$(kc_api GET "/admin/realms/${KC_REALM}/roles/${rolename}")"
      mf="$(mktemp /tmp/kc-rolemap.XXXXXX)"
      printf '%s' "${role_rep}" | jq '[{id, name}]' > "${mf}"
      kc_api POST "/admin/realms/${KC_REALM}/groups/${gid}/role-mappings/realm" "${mf}" >/dev/null
      rm -f "${mf}"
    done < <(printf '%s' "${grep_}" | jq -r '.realmRoles[]? // empty')
    upsert_subgroups "${gid}" "${grep_}"
  done < "${groups_file}"
  rm -f "${groups_file}"
  log "groups + role-mappings upserted"
}

# Child groups (e.g. /chains/<tenant>, TD-0628): create-if-missing under the parent.
upsert_subgroups() {
  local parent_id="$1" rep="$2" child have cf
  while IFS= read -r child; do
    [ -n "${child}" ] || continue
    have="$(kc_api GET "/admin/realms/${KC_REALM}/groups/${parent_id}/children?max=500" \
      | jq -r --arg n "${child}" 'any(.[]; .name == $n)')"
    if [ "${have}" != "true" ]; then
      cf="$(mktemp /tmp/kc-subgroup.XXXXXX)"
      jq -n --arg n "${child}" '{name: $n}' > "${cf}"
      kc_api POST "/admin/realms/${KC_REALM}/groups/${parent_id}/children" "${cf}" >/dev/null
      rm -f "${cf}"
      log "subgroup '${child}' created"
    fi
  done < <(printf '%s' "${rep}" | jq -r '.subGroups[]?.name // empty')
}

# ── 4d. Upsert clients (create with mappers; update settings, keep mappers) ──
upsert_clients() {
  local clients_file crep cid uuid cf
  clients_file="$(mktemp /tmp/kc-clients.XXXXXX)"
  jq -c '.clients[]' "${RENDERED}" > "${clients_file}"
  while IFS= read -r crep; do
    [ -n "${crep}" ] || continue
    cid="$(printf '%s' "${crep}" | jq -r '.clientId')"
    uuid="$(client_uuid "${cid}")"
    cf="$(mktemp /tmp/kc-client.XXXXXX)"
    if [ -z "${uuid}" ]; then
      # Create with protocolMappers (Keycloak materializes them on create).
      printf '%s' "${crep}" > "${cf}"
      kc_api POST "/admin/realms/${KC_REALM}/clients" "${cf}" >/dev/null
    else
      # Update settings only; drop protocolMappers (already created — re-sending
      # would 409 on duplicate mapper names). Mapper defs here are stable.
      printf '%s' "${crep}" | jq --arg id "${uuid}" 'del(.protocolMappers) + {id:$id}' > "${cf}"
      kc_api PUT "/admin/realms/${KC_REALM}/clients/${uuid}" "${cf}" >/dev/null
      add_missing_mappers "${uuid}" "${crep}"
    fi
    rm -f "${cf}"
  done < "${clients_file}"
  rm -f "${clients_file}"
  log "clients upserted"
}

# A mapper added to the template AFTER a client was created (e.g. chain-groups,
# TD-0628) never reached it: add every template mapper whose NAME is absent.
# Additive only — existing mappers are left as they are.
add_missing_mappers() {
  local uuid="$1" crep="$2" have m mf
  have="$(kc_api GET "/admin/realms/${KC_REALM}/clients/${uuid}/protocol-mappers/models")"
  while IFS= read -r m; do
    [ -n "${m}" ] || continue
    if [ "$(printf '%s' "${have}" | jq -r --argjson m "${m}" 'any(.[]; .name == $m.name)')" != "true" ]; then
      mf="$(mktemp /tmp/kc-mapper.XXXXXX)"
      printf '%s' "${m}" > "${mf}"
      kc_api POST "/admin/realms/${KC_REALM}/clients/${uuid}/protocol-mappers/models" "${mf}" >/dev/null
      rm -f "${mf}"
      log "mapper '$(printf '%s' "${m}" | jq -r .name)' added to existing client"
    fi
  done < <(printf '%s' "${crep}" | jq -c '.protocolMappers[]?')
}

# ── 5. Set confidential client secrets explicitly (from env, never in JSON) ──
# (client_uuid comes from kc-lib.sh)
set_client_secret() {
  local client_id="$1" secret_value="$2" uuid body
  uuid="$(client_uuid "${client_id}")"
  [ -n "${uuid}" ] || fail "client '${client_id}' not found after import"
  body="$(mktemp /tmp/kc-secret.XXXXXX)"
  jq -n --arg s "${secret_value}" '{secret: $s}' > "${body}"
  kc_api PUT "/admin/realms/${KC_REALM}/clients/${uuid}" "${body}" >/dev/null
  rm -f "${body}"
  log "secret set for client '${client_id}'"
}

set_runtime_secrets() {
  set_client_secret agentos-runtime          "${RUNTIME_SECRET}"
  set_client_secret agentos-runtime-fptshop  "${RUNTIME_FPTSHOP_SECRET}"
  set_client_secret agentos-runtime-long_chau "${RUNTIME_LONGCHAU_SECRET}"
}

# ── 5b. agentos-admin secret (optional env; never printed) ──────────────────
# The API reads this same value from env AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET.
# Set it here via KC_AGENTOS_ADMIN_SECRET so the confidential secret lives in
# the secret manager (not in the realm JSON), mirroring the runtime secrets.
# Optional: if unset we leave the client's existing secret untouched (so a
# previously-set value, or the realm-export dev placeholder, survives a re-run).
set_admin_secret() {
  if [ -z "${KC_AGENTOS_ADMIN_SECRET:-}" ]; then
    log "KC_AGENTOS_ADMIN_SECRET unset -> leaving 'agentos-admin' secret unchanged (set it in prod = same value as API env AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET)"
    return 0
  fi
  set_client_secret agentos-admin "${KC_AGENTOS_ADMIN_SECRET}"
}

# ── 5c. Grant agentos-admin's service account the realm-management roles ─────
# Idempotent: POST /users/{sa}/role-mappings/clients/{rm} with role reps already
# present is a no-op (HTTP 204). We diff against the SA's current client-role
# mappings first so we only POST roles that are missing. Required so the service
# account can call the Admin REST API (view-users / manage-users / query-users).
grant_admin_realm_management_roles() {
  local admin_uuid sa_uuid rm_uuid sa_user
  admin_uuid="$(client_uuid agentos-admin)"
  [ -n "${admin_uuid}" ] || fail "client 'agentos-admin' not found after import"

  # Service-account user for the client (auto-created when serviceAccountsEnabled).
  sa_user="$(kc_api GET "/admin/realms/${KC_REALM}/clients/${admin_uuid}/service-account-user")"
  sa_uuid="$(printf '%s' "${sa_user}" | jq -r '.id // empty')"
  [ -n "${sa_uuid}" ] \
    || fail "service-account user for 'agentos-admin' not found (serviceAccountsEnabled?)"

  # realm-management is a built-in client; resolve its uuid.
  rm_uuid="$(client_uuid realm-management)"
  [ -n "${rm_uuid}" ] || fail "built-in client 'realm-management' not found"

  # Roles already mapped to the SA from realm-management (for idempotency diff).
  local current_json
  current_json="$(kc_api GET \
    "/admin/realms/${KC_REALM}/users/${sa_uuid}/role-mappings/clients/${rm_uuid}")"

  # Build the JSON array of MISSING role reps to add (each rep needs id + name).
  local to_add rolename has rrep mf
  to_add="$(mktemp /tmp/kc-admin-roles.XXXXXX)"
  printf '[]' > "${to_add}"
  for rolename in "${ADMIN_REALM_MGMT_ROLES[@]}"; do
    has="$(printf '%s' "${current_json}" \
      | jq -r --arg n "${rolename}" 'any(.[]; .name == $n)')"
    if [ "${has}" = "true" ]; then
      continue
    fi
    # Fetch the role rep (id+name) from the realm-management client.
    rrep="$(kc_api GET \
      "/admin/realms/${KC_REALM}/clients/${rm_uuid}/roles/${rolename}")"
    # Append {id,name} to the accumulator.
    mf="$(mktemp /tmp/kc-admin-role.XXXXXX)"
    jq -n --slurpfile acc "${to_add}" --argjson r "${rrep}" \
      '$acc[0] + [{id: $r.id, name: $r.name}]' > "${mf}"
    mv "${mf}" "${to_add}"
  done

  if [ "$(jq 'length' "${to_add}")" -gt 0 ]; then
    kc_api POST \
      "/admin/realms/${KC_REALM}/users/${sa_uuid}/role-mappings/clients/${rm_uuid}" \
      "${to_add}" >/dev/null
    log "granted realm-management roles to 'agentos-admin' service account: $(jq -r 'map(.name) | join(",")' "${to_add}")"
  else
    log "'agentos-admin' service account already has realm-management roles (${ADMIN_REALM_MGMT_ROLES[*]}) — no-op"
  fi
  rm -f "${to_add}"
}

# ── 5d. User-profile unmanagedAttributePolicy (TD-0425) ─────────────────────
# Both realm files declare the policy as a realm ATTRIBUTE
# (`kc.user.profile.config`), but Keycloak 26 reads the user profile from the
# `declarative-user-profile` COMPONENT, so on a freshly provisioned realm the
# effective policy is still the default (field absent = DISABLED) and Keycloak
# SILENTLY DROPS `chain`/`departments` on every user write -> tokens without
# `chain` -> every request 403 NO_TENANT. Reconcile it through the canonical
# Admin REST surface (GET/PUT /admin/realms/{realm}/users/profile, UPConfig),
# keeping the managed attribute/group definitions. Idempotent; fail-closed.
# Note: `DISABLED` is not a writable value (PUT -> 400); the default is absence.
user_profile_policy() {
  kc_api GET "/admin/realms/${KC_REALM}/users/profile" \
    | jq -r '.unmanagedAttributePolicy // empty'
}

ensure_user_profile_policy() {
  local current body after
  current="$(user_profile_policy)"
  if [ "${current}" = "${USER_PROFILE_UNMANAGED_POLICY}" ]; then
    log "user-profile unmanagedAttributePolicy already ${USER_PROFILE_UNMANAGED_POLICY}"
    return 0
  fi
  body="$(mktemp /tmp/kc-userprofile.XXXXXX)"
  kc_api GET "/admin/realms/${KC_REALM}/users/profile" \
    | jq --arg p "${USER_PROFILE_UNMANAGED_POLICY}" '. + {unmanagedAttributePolicy: $p}' \
    > "${body}"
  kc_api PUT "/admin/realms/${KC_REALM}/users/profile" "${body}" >/dev/null
  rm -f "${body}"
  after="$(user_profile_policy)"
  [ "${after}" = "${USER_PROFILE_UNMANAGED_POLICY}" ] \
    || fail "unmanagedAttributePolicy is '${after:-<absent>}' after PUT, expected ${USER_PROFILE_UNMANAGED_POLICY} (chain/departments would be dropped)"
  log "user-profile unmanagedAttributePolicy '${current:-<absent>}' -> ${USER_PROFILE_UNMANAGED_POLICY}"
}

# Assertion used by verify(): the EFFECTIVE policy (the users/profile component,
# not the realm attribute) must be the one chain/departments need.
verify_user_profile_policy() {
  local effective
  effective="$(user_profile_policy)"
  [ "${effective}" = "${USER_PROFILE_UNMANAGED_POLICY}" ] \
    || fail "verify: user-profile unmanagedAttributePolicy is '${effective:-<absent>}', expected ${USER_PROFILE_UNMANAGED_POLICY} (chain/departments would be dropped -> 403 NO_TENANT)"
}

# TD-0628: the human tenant source must exist — a full-path `groups` mapper on
# agentos-web AND at least one /chains/<tenant> group — else every human 403s.
verify_chain_groups() {
  local web_mappers="$1" mapper_ok chains_id kids
  mapper_ok="$(printf '%s' "${web_mappers}" | jq -r --arg n "${CHAIN_GROUPS_MAPPER}" \
    'any(.[]; .name == $n and .protocolMapper == "oidc-group-membership-mapper"
         and .config["claim.name"] == "groups" and .config["full.path"] == "true")')"
  [ "${mapper_ok}" = "true" ] \
    || fail "verify: agentos-web missing full-path '${CHAIN_GROUPS_MAPPER}' groups mapper (human tenant -> 403 NO_TENANT)"
  chains_id="$(kc_api GET "/admin/realms/${KC_REALM}/groups?search=chains" \
    | jq -r 'map(select(.path == "/chains")) | .[0].id // empty')"
  [ -n "${chains_id}" ] || fail "verify: group /chains missing"
  kids="$(kc_api GET "/admin/realms/${KC_REALM}/groups/${chains_id}/children?max=500" | jq 'length')"
  [ "${kids}" -gt 0 ] || fail "verify: no /chains/<tenant> group"
}

# ── 6. Verify (fail-closed) ─────────────────────────────────────────────────
verify() {
  # Derive the expected role set from the rendered template (the SoT) so the
  # verify list can never drift from what upsert_roles just provisioned.
  local EXPECTED_ROLES=() r
  while IFS= read -r r; do
    [ -n "${r}" ] && EXPECTED_ROLES+=("${r}")
  done < <(jq -r '.roles.realm[].name' "${RENDERED}")
  [ "${#EXPECTED_ROLES[@]}" -gt 0 ] \
    || fail "verify: no realm roles found in rendered template"

  local roles_json present role missing=()
  roles_json="$(kc_api GET "/admin/realms/${KC_REALM}/roles")"
  for role in "${EXPECTED_ROLES[@]}"; do
    present="$(printf '%s' "${roles_json}" \
      | jq -r --arg r "${role}" 'any(.[]; .name == $r)')"
    if [ "${present}" != "true" ]; then
      missing+=("${role}")
    fi
  done
  if [ "${#missing[@]}" -gt 0 ]; then
    fail "verify: realm roles missing: ${missing[*]}"
  fi
  local role_count="${#EXPECTED_ROLES[@]}"

  local web_uuid api_uuid chain_present aud_present
  web_uuid="$(client_uuid agentos-web)"
  api_uuid="$(client_uuid agentos-api)"
  [ -n "${web_uuid}" ] || fail "verify: client 'agentos-web' missing"
  [ -n "${api_uuid}" ] || fail "verify: client 'agentos-api' missing"

  # agentos-web must carry the chain attribute mapper + the api audience mapper.
  local web_mappers
  web_mappers="$(kc_api GET "/admin/realms/${KC_REALM}/clients/${web_uuid}/protocol-mappers/models")"
  chain_present="$(printf '%s' "${web_mappers}" \
    | jq -r 'any(.[]; .config["user.attribute"] == "chain")')"
  aud_present="$(printf '%s' "${web_mappers}" \
    | jq -r 'any(.[]; .config["included.client.audience"] == "agentos-api")')"
  [ "${chain_present}" = "true" ] \
    || fail "verify: agentos-web missing 'chain' attribute mapper"
  [ "${aud_present}" = "true" ] \
    || fail "verify: agentos-web missing 'agentos-api' audience mapper"
  verify_chain_groups "${web_mappers}"

  # worker_id is a NEW claim in AgentOS (v2 had no agent_id mapper at all — SDD
  # ch.2.4 / B-P1-05). Assert it on every runtime service-account client so a
  # missing mapper fails LOUDLY here instead of silently yielding service tokens
  # with no worker identity. NOTE: upsert_clients only sends protocolMappers on
  # CREATE, so on a realm that predates this mapper the fix is to add it by hand
  # (or recreate the client) — this check is what surfaces that.
  local rt_client rt_uuid rt_mappers worker_present
  for rt_client in "${RUNTIME_CLIENTS[@]}"; do
    rt_uuid="$(client_uuid "${rt_client}")"
    [ -n "${rt_uuid}" ] || fail "verify: runtime client '${rt_client}' missing"
    rt_mappers="$(kc_api GET "/admin/realms/${KC_REALM}/clients/${rt_uuid}/protocol-mappers/models")"
    worker_present="$(printf '%s' "${rt_mappers}" \
      | jq -r 'any(.[]; .config["claim.name"] == "worker_id")')"
    [ "${worker_present}" = "true" ] \
      || fail "verify: runtime client '${rt_client}' missing 'worker_id' claim mapper"
  done

  # agentos-admin: client exists + its service account holds the
  # realm-management roles required by the /admin/users feature.
  local admin_uuid admin_sa admin_rm admin_roles_json present_role role
  admin_uuid="$(client_uuid agentos-admin)"
  [ -n "${admin_uuid}" ] || fail "verify: client 'agentos-admin' missing"
  admin_sa="$(kc_api GET "/admin/realms/${KC_REALM}/clients/${admin_uuid}/service-account-user" \
    | jq -r '.id // empty')"
  [ -n "${admin_sa}" ] || fail "verify: 'agentos-admin' service-account user missing"
  admin_rm="$(client_uuid realm-management)"
  [ -n "${admin_rm}" ] || fail "verify: built-in client 'realm-management' missing"
  admin_roles_json="$(kc_api GET \
    "/admin/realms/${KC_REALM}/users/${admin_sa}/role-mappings/clients/${admin_rm}")"
  for role in "${ADMIN_REALM_MGMT_ROLES[@]}"; do
    present_role="$(printf '%s' "${admin_roles_json}" \
      | jq -r --arg r "${role}" 'any(.[]; .name == $r)')"
    [ "${present_role}" = "true" ] \
      || fail "verify: 'agentos-admin' service account missing realm-management role '${role}'"
  done

  verify_user_profile_policy

  log "SUCCESS — realm='${KC_REALM}' roles=${role_count}/${role_count} present; clients agentos-web + agentos-api present; chain + audience + chain-groups mappers present; /chains groups present; worker_id claim mapper present on ${#RUNTIME_CLIENTS[@]} runtime clients; ${#RUNTIME_CLIENTS[@]} runtime client secrets set; agentos-admin service account holds realm-management roles (${ADMIN_REALM_MGMT_ROLES[*]}); user-profile unmanagedAttributePolicy=${USER_PROFILE_UNMANAGED_POLICY}."
}

main() {
  require_env
  command -v jq >/dev/null       || fail "jq not installed"
  command -v envsubst >/dev/null || fail "envsubst (gettext) not installed"
  command -v curl >/dev/null     || fail "curl not installed"
  get_admin_token
  render_template
  ensure_realm_shell
  upsert_roles
  upsert_groups
  upsert_clients
  set_runtime_secrets
  set_admin_secret
  grant_admin_realm_management_roles
  ensure_user_profile_policy
  verify
}

# Run only when executed; sourcing (services/tests/test_provision_keycloak_user_profile.py)
# loads the functions without touching any Keycloak.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
