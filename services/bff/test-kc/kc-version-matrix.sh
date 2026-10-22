#!/usr/bin/env bash
# services/bff/test-kc/kc-version-matrix.sh — Keycloak version matrix for the BFF SSO guard
# (spec v3-identity-access-layer D-4 amendment, Reviewer Log Pass 4; handoff
# docs/_handoff/v3-sso-session-reuse-fix.md §Matrix).
#
# Question it answers: when the browser already holds a Keycloak session of a LOCAL user,
# what does an authorization request with `prompt=login` + `kc_idp_hint=<idp>` do on a given
# Keycloak version — and does the BFF's probe sequence (prompt=none ⇒ code ⇒ token ⇒
# back-channel logout ⇒ prompt=login + kc_idp_hint) always reach the broker?
#
# For each image it starts a THROWAWAY standalone container (`start-dev`, random
# 127.0.0.1 port, name iam-kc<major>), builds two realms through the admin REST API and
# drives the browser part with curl + a cookie jar, one hop at a time:
#   realm `b`  : user bob (the "company IdP"), confidential client `sim-broker`
#   realm `a`  : user alice (the "local/test account"), confidential client `app`
#                (redirect http://127.0.0.1/cb, never served — the code is read from Location),
#                identity_provider session-note mapper, OIDC IdP alias `sim` → realm b
#                (IdP config prompt=login, like ain-dev)
# Scenarios:
#   ctl   no session                      → prompt=login + kc_idp_hint=sim
#   ii0   alice logged in via the form    → kc_idp_hint=sim WITHOUT prompt (pre-!16 BFF request)
#   ii    alice logged in via the form    → prompt=login + kc_idp_hint=sim
#   iii   alice logged in via the form    → prompt=none ⇒ code ⇒ token ⇒ POST logout(refresh_token)
#                                         → prompt=login + kc_idp_hint=sim
# Each walk follows redirects inside the Keycloak host, logs in as bob when it reaches the
# realm-b form, and ends on: a code for http://127.0.0.1/cb (who: preferred_username +
# identity_provider of the access token) · a Keycloak error page · a realm-a form.
#
# Usage: services/bff/test-kc/kc-version-matrix.sh [image ...]
#        default images: quay.io/keycloak/keycloak:24.0.5 quay.io/keycloak/keycloak:26.3.3
# Needs: docker, curl, jq, openssl. Pulls the images if absent.
# Secrets: admin password, client secrets and user passwords are generated per run (openssl
# rand), live only in shell variables, are NEVER printed, and die with the container.
# Cleanup: `docker rm -f` of the containers THIS script started (trap); never prunes.
# Exit: 0 every run completed (the matrix is the output, not a pass/fail verdict) · 1 setup error.
set -euo pipefail

IMAGES=("$@")
[ ${#IMAGES[@]} -gt 0 ] || IMAGES=(quay.io/keycloak/keycloak:24.0.5 quay.io/keycloak/keycloak:26.3.3)
for tool in docker curl jq openssl; do command -v "$tool" >/dev/null || { echo "missing $tool" >&2; exit 1; }; done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/kc-matrix.XXXXXX")
STARTED=()
cleanup() {
  for c in "${STARTED[@]:-}"; do [ -n "$c" ] && docker rm -f "$c" >/dev/null 2>&1 || true; done
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'echo "kc-version-matrix: failed at line $LINENO" >&2' ERR

rnd() { openssl rand -hex 16; }
CB="http://127.0.0.1/cb"
ROWS=()

# ── admin REST ────────────────────────────────────────────────────────────────
admin_token() {
  curl -sf "$BASE/realms/master/protocol/openid-connect/token" \
    --data-urlencode grant_type=password --data-urlencode client_id=admin-cli \
    --data-urlencode username=admin --data-urlencode "password=$ADMIN_PW" | jq -r .access_token
}
api() { # api METHOD PATH [JSON]
  local tok; tok=$(admin_token)
  local code
  code=$(curl -s -o "$WORK/api" -w '%{http_code}' -X "$1" "$BASE/admin$2" -H "Authorization: Bearer $tok" \
    -H 'Content-Type: application/json' ${3:+--data "$3"})
  case "$code" in 2??) ;; *) echo "admin $1 $2 → HTTP $code $(head -c 300 "$WORK/api")" >&2; return 1 ;; esac
}

setup_realms() {
  api POST /realms '{"realm":"b","enabled":true}'
  api POST /realms/b/users "$(jq -nc --arg p "$BOB_PW" '{username:"bob",enabled:true,email:"bob@b.test",emailVerified:true,firstName:"Bob",lastName:"B",credentials:[{type:"password",value:$p,temporary:false}]}')"
  api POST /realms/b/clients "$(jq -nc --arg s "$BROKER_SECRET" --arg r "$BASE/realms/a/broker/sim/endpoint" \
    '{clientId:"sim-broker",enabled:true,publicClient:false,secret:$s,redirectUris:[$r],standardFlowEnabled:true}')"

  api POST /realms '{"realm":"a","enabled":true}'
  api POST /realms/a/users "$(jq -nc --arg p "$ALICE_PW" '{username:"alice",enabled:true,email:"alice@a.test",emailVerified:true,firstName:"Alice",lastName:"A",credentials:[{type:"password",value:$p,temporary:false}]}')"
  api POST /realms/a/clients "$(jq -nc --arg s "$APP_SECRET" --arg r "$CB" '{clientId:"app",enabled:true,publicClient:false,secret:$s,
    redirectUris:[$r],standardFlowEnabled:true,
    protocolMappers:[{name:"identity-provider",protocol:"openid-connect",protocolMapper:"oidc-usersessionmodel-note-mapper",
      config:{"user.session.note":"identity_provider","claim.name":"identity_provider","jsonType.label":"String",
              "access.token.claim":"true","id.token.claim":"false","userinfo.token.claim":"false"}}]}')"
  # Browser-facing authorize URL on the published port; token URL is container-internal.
  api POST /realms/a/identity-provider/instances "$(jq -nc --arg s "$BROKER_SECRET" \
    --arg au "$BASE/realms/b/protocol/openid-connect/auth" \
    --arg tu "http://127.0.0.1:8080/realms/b/protocol/openid-connect/token" \
    '{alias:"sim",providerId:"oidc",enabled:true,trustEmail:true,
      config:{clientId:"sim-broker",clientSecret:$s,clientAuthMethod:"client_secret_post",authorizationUrl:$au,
              tokenUrl:$tu,defaultScope:"openid",prompt:"login",syncMode:"IMPORT",validateSignature:"false",
              disableUserInfo:"true",useJwksUrl:"false"}}')"
}

# ── browser part ──────────────────────────────────────────────────────────────
auth_url() { # auth_url EXTRA_QUERY
  echo "$BASE/realms/a/protocol/openid-connect/auth?client_id=app&response_type=code&scope=openid&redirect_uri=http%3A%2F%2F127.0.0.1%2Fcb&state=s$(rnd)$1"
}
form_action() { grep -o 'action="[^"]*"' "$1" | head -1 | sed -e 's/^action="//' -e 's/"$//' -e 's/&amp;/\&/g'; }

# walk JAR URL → sets WALK_OUT ("code:<code>" | "error:<text>" | "form:a" | "page:<status>")
# and WALK_TRACE (hop path list, no query strings). Logs in as bob on the realm-b form.
walk() {
  local jar="$1" url="$2" hop=0 meta status loc body="$WORK/body"
  WALK_TRACE=""; WALK_OUT=""
  while [ $hop -lt 20 ]; do
    hop=$((hop + 1))
    meta=$(curl -s -b "$jar" -c "$jar" -o "$body" -w '%{http_code} %{redirect_url}' "$url")
    status=${meta%% *}; loc=${meta#* }
    WALK_TRACE="$WALK_TRACE > $(echo "$url" | sed -e 's#^https\?://[^/]*##' -e 's#?.*##')[$status]"
    case "$status" in
      3??)
        case "$loc" in
          "$CB"*) WALK_OUT="code:$(echo "$loc" | sed -n 's/.*[?&]code=\([^&]*\).*/\1/p')"; return ;;
        esac
        url="$loc" ;;
      200)
        if grep -qi 'different user' "$body"; then WALK_OUT="error:different_user_authenticated"; return; fi
        if grep -qiE 'We are sorry|kc-error-message|alert-error' "$body" && ! grep -q 'kc-form-login' "$body"; then
          WALK_OUT="error:$(grep -oiE 'We are sorry[^<]*|kc-error-message' "$body" | head -1)"; return
        fi
        case "$url" in
          */realms/b/*)
            grep -q 'kc-form-login' "$body" || { WALK_OUT="page:b-200"; return; }
            url=$(form_action "$body")
            meta=$(curl -s -b "$jar" -c "$jar" -o "$body" -w '%{http_code} %{redirect_url}' \
              --data-urlencode username=bob --data-urlencode "password=$BOB_PW" "$url")
            status=${meta%% *}; loc=${meta#* }
            WALK_TRACE="$WALK_TRACE > b:login-post[$status]"
            [ "${status:0:1}" = 3 ] || { WALK_OUT="page:b-post-$status"; return; }
            case "$loc" in "$CB"*) WALK_OUT="code:$(echo "$loc" | sed -n 's/.*[?&]code=\([^&]*\).*/\1/p')"; return ;; esac
            url="$loc" ;;
          *) if grep -q 'kc-form-login' "$body"; then WALK_OUT="form:a"; else WALK_OUT="page:a-200"; fi; return ;;
        esac ;;
      *)
        if grep -qi 'different user' "$body"; then WALK_OUT="error:different_user_authenticated($status)"
        else WALK_OUT="page:$status"; fi
        return ;;
    esac
  done
  WALK_OUT="page:too-many-hops"
}

login_alice() { # login_alice JAR → code (prints nothing on success)
  local jar="$1" body="$WORK/la" action meta
  curl -s -b "$jar" -c "$jar" -o "$body" "$(auth_url '')"
  action=$(form_action "$body")
  meta=$(curl -s -b "$jar" -c "$jar" -o /dev/null -w '%{redirect_url}' \
    --data-urlencode username=alice --data-urlencode "password=$ALICE_PW" "$action")
  case "$meta" in "$CB"*) ;; *) echo "alice form login failed" >&2; return 1 ;; esac
}

tokens_for() { # tokens_for CODE → JSON token response
  curl -s "$BASE/realms/a/protocol/openid-connect/token" --data-urlencode grant_type=authorization_code \
    --data-urlencode "code=$1" --data-urlencode "redirect_uri=$CB" --data-urlencode client_id=app \
    --data-urlencode "client_secret=$APP_SECRET"
}
who() { # who TOKEN_JSON → "user=<u> idp=<idp|->"
  jq -r '.access_token' <<<"$1" | cut -d. -f2 | tr '_-' '/+' | awk '{l=length($0)%4; if(l==2)$0=$0"=="; else if(l==3)$0=$0"="; print}' \
    | base64 -d 2>/dev/null | jq -r '"user=\(.preferred_username) idp=\(.identity_provider // "-")"'
}
outcome() { # outcome → human row cell from WALK_OUT
  case "$WALK_OUT" in
    code:*) echo "code ($(who "$(tokens_for "${WALK_OUT#code:}")"))" ;;
    *) echo "$WALK_OUT" ;;
  esac
}
saw_broker() { case "$WALK_TRACE" in *"/realms/a/broker/sim/login"*|*"/realms/b/"*) echo yes ;; *) echo no ;; esac; }

run_scenarios() {
  local v="$1" jar res tok
  jar="$WORK/jar-ctl"; : >"$jar"
  walk "$jar" "$(auth_url '&prompt=login&kc_idp_hint=sim')"
  ROWS+=("$v|ctl  no session → prompt=login+hint|broker=$(saw_broker)|$(outcome)")

  jar="$WORK/jar-ii"; : >"$jar"; login_alice "$jar"
  walk "$jar" "$(auth_url '&prompt=login&kc_idp_hint=sim')"
  ROWS+=("$v|ii   alice session → prompt=login+hint|broker=$(saw_broker)|$(outcome)")
  echo "  [$v] ii trace:$WALK_TRACE" >&2

  jar="$WORK/jar-ii0"; : >"$jar"; login_alice "$jar"
  walk "$jar" "$(auth_url '&kc_idp_hint=sim')"
  ROWS+=("$v|ii0  alice session → hint only (no prompt)|broker=$(saw_broker)|$(outcome)")

  jar="$WORK/jar-iii"; : >"$jar"; login_alice "$jar"
  walk "$jar" "$(auth_url '&prompt=none')"
  res="$WALK_OUT"
  case "$res" in
    code:*)
      tok=$(tokens_for "${res#code:}")
      ROWS+=("$v|iii-a alice session → prompt=none|broker=$(saw_broker)|code ($(who "$tok"))")
      status=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/realms/a/protocol/openid-connect/logout" \
        --data-urlencode client_id=app --data-urlencode "client_secret=$APP_SECRET" \
        --data-urlencode "refresh_token=$(jq -r .refresh_token <<<"$tok")")
      ROWS+=("$v|iii-b POST logout(refresh_token)|-|HTTP $status") ;;
    *) ROWS+=("$v|iii-a alice session → prompt=none|-|$res") ;;
  esac
  walk "$jar" "$(auth_url '&prompt=login&kc_idp_hint=sim')"
  ROWS+=("$v|iii-c after logout → prompt=login+hint|broker=$(saw_broker)|$(outcome)")
  echo "  [$v] iii-c trace:$WALK_TRACE" >&2
}

for image in "${IMAGES[@]}"; do
  ver=${image##*:}; name="iam-kc${ver%%.*}"
  # Never remove a container this run did not start: a leftover/foreign one ⇒ stop, let a human decide.
  if docker container inspect "$name" >/dev/null 2>&1; then
    echo "container $name already exists (not started by this run) — remove it yourself, then rerun" >&2; exit 1
  fi
  ADMIN_PW=$(rnd); BOB_PW=$(rnd); ALICE_PW=$(rnd); APP_SECRET=$(rnd); BROKER_SECRET=$(rnd)
  echo "==> $image as $name" >&2
  docker run -d --name "$name" -p 127.0.0.1::8080 \
    -e KEYCLOAK_ADMIN=admin -e KEYCLOAK_ADMIN_PASSWORD="$ADMIN_PW" \
    -e KC_BOOTSTRAP_ADMIN_USERNAME=admin -e KC_BOOTSTRAP_ADMIN_PASSWORD="$ADMIN_PW" \
    "$image" start-dev >/dev/null
  STARTED+=("$name")
  PORT=$(docker port "$name" 8080/tcp | head -1 | sed 's/.*://')
  BASE="http://127.0.0.1:$PORT"
  for _ in $(seq 1 120); do curl -sf "$BASE/realms/master" >/dev/null 2>&1 && break; sleep 2; done
  curl -sf "$BASE/realms/master" >/dev/null || { echo "$name never became ready" >&2; exit 1; }
  # Token URL above is container-internal: Keycloak listens on 8080 inside the container.
  setup_realms
  run_scenarios "$ver"
  docker rm -f "$name" >/dev/null 2>&1 || true
done

printf '\n%-8s | %-42s | %-10s | %s\n' "KC" "scenario" "broker?" "outcome"
for r in "${ROWS[@]}"; do IFS='|' read -r a b c d <<<"$r"; printf '%-8s | %-42s | %-10s | %s\n' "$a" "$b" "$c" "$d"; done
