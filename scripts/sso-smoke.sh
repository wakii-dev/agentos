#!/usr/bin/env bash
# scripts/sso-smoke.sh — read-only SSO redirect-chain smoke (spec v3-identity-access-layer R-6b / T-6).
#
# Walks the company-SSO login chain WITHOUT any credential, one hop at a time:
#
#   bff-start      <base>/bff/auth/oidc/start?idp=<alias>   (BFF → 302 to Keycloak)
#   keycloak-auth  <keycloak>/realms/<realm>/protocol/openid-connect/auth   (kc_idp_hint → broker)
#   broker         <keycloak>/realms/<realm>/broker/<alias>/login           (→ company IdP)
#   idp-login      every hop after the broker; the chain must end on a 2xx login page
#
# Prints one row per hop: hop name · URL host+path (NEVER the query string — it carries
# state / nonce / code_challenge / session_code) · HTTP status · Location host.
# Exits non-zero naming the broken hop on: a 4xx/5xx, a redirect without Location, a
# Keycloak error page ("We are sorry" / kc-error-message), too many hops, or the chain
# ending (2xx) before the company IdP login page.
#
# Usage:
#   scripts/sso-smoke.sh <base-url> [--idp <alias>]... [--insecure]
#   scripts/sso-smoke.sh --help
#
#   --idp <alias>  IdP alias (repeatable). Default: frt-identity frt-identity-lc — the
#                  company IdPs of the realm (spec v3-sso-login R-2; the local kind realm
#                  carries the same aliases, backed by the simulated IdP of
#                  infra/keycloak/provision-idp-sim.py).
#   --insecure     skip TLS verification — ONLY for *.test / *.localhost / localhost /
#                  127.0.0.1 hosts (refused for the base otherwise; never applied to a
#                  non-local hop).
#
# Plain http is accepted only for localhost / 127.0.0.1 (base and every hop).
# Safety: curl runs with -q (no ~/.curlrc), no user cookie, no credential, no auth header.
# The only cookies sent are the transient ones the chain itself sets, kept in a mktemp jar
# deleted on exit. Response headers / Set-Cookie values are never printed.
#
# Exit: 0 every chain reached the IdP login page · 1 a chain is broken · 2 usage error.
# bash 3.2 safe (macOS): no associative arrays, no mapfile, no ${var,,}.
set -u

MAX_HOPS=12
DEFAULT_IDPS="frt-identity frt-identity-lc"
START_PATH="/bff/auth/oidc/start"

usage() { sed -n '2,34p' "$0" | sed 's/^# \{0,1\}//'; }
die_usage() { echo "sso-smoke: $1" >&2; echo "Try: $0 --help" >&2; exit 2; }

BASE=""
IDPS=""
INSECURE=0
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --idp)
      [ $# -ge 2 ] || die_usage "--idp needs an alias"
      case "$2" in
        ''|*[!A-Za-z0-9._-]*) die_usage "invalid idp alias: $2" ;;
      esac
      IDPS="$IDPS $2"; shift 2 ;;
    --insecure) INSECURE=1; shift ;;
    -*) die_usage "unknown option: $1" ;;
    *)
      [ -z "$BASE" ] || die_usage "only one <base-url> allowed"
      BASE="$1"; shift ;;
  esac
done
[ -n "$BASE" ] || die_usage "missing <base-url>"
[ -n "$IDPS" ] || IDPS="$DEFAULT_IDPS"
command -v curl >/dev/null 2>&1 || { echo "sso-smoke: curl not found" >&2; exit 2; }

# ── URL helpers (pure string ops) ─────────────────────────────────────────────
url_scheme() { echo "$1" | sed -n 's#^\([A-Za-z][A-Za-z0-9+.-]*\)://.*#\1#p' | tr 'A-Z' 'a-z'; }
# host[:port], lower-cased, userinfo dropped
url_hostport() { echo "$1" | sed -e 's#^[A-Za-z][A-Za-z0-9+.-]*://##' -e 's#[/?\#].*$##' -e 's#^.*@##' | tr 'A-Z' 'a-z'; }
url_host() { url_hostport "$1" | sed -e 's#^\[\([^]]*\)\].*#\1#' -e 's#:[0-9]*$##'; }
# host+path — scheme, userinfo, query and fragment dropped
url_safe() {
  local rest
  rest=$(echo "$1" | sed -e 's#^[A-Za-z][A-Za-z0-9+.-]*://##' -e 's#[?\#].*$##')
  case "$rest" in */*) echo "$(url_hostport "$1")/${rest#*/}" ;; *) url_hostport "$1" ;; esac
}
url_path() { local s; s=$(url_safe "$1"); case "$s" in */*) echo "/${s#*/}" ;; *) echo "/" ;; esac; }

is_loopback() { case "$1" in localhost|127.0.0.1|::1) return 0 ;; esac; return 1; }
is_local_dev() {
  is_loopback "$1" && return 0
  case "$1" in *.test|*.localhost) return 0 ;; esac
  return 1
}

# ── base-url policy ──────────────────────────────────────────────────────────
BASE=${BASE%/}
BASE_SCHEME=$(url_scheme "$BASE")
BASE_HOST=$(url_host "$BASE")
[ -n "$BASE_HOST" ] || die_usage "cannot parse host from base url"
case "$BASE_SCHEME" in
  https) ;;
  http) is_loopback "$BASE_HOST" || die_usage "plain http is allowed only for localhost/127.0.0.1 (got $BASE_HOST)" ;;
  *) die_usage "base url must be http(s)://…" ;;
esac
if [ "$INSECURE" = 1 ] && ! is_local_dev "$BASE_HOST"; then
  die_usage "--insecure refused for non-local host $BASE_HOST (only *.test, *.localhost, localhost, 127.0.0.1)"
fi

WORK=$(mktemp -d "${TMPDIR:-/tmp}/sso-smoke.XXXXXX") || { echo "sso-smoke: mktemp failed" >&2; exit 2; }
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT
trap 'exit 130' INT TERM

ROW_FMT="%-16s %-14s %-76s %-6s %s\n"
FAILED=""

# check_chain <alias> — returns 0 when the chain reaches the IdP login page
check_chain() {
  local idp="$1" url hop=0 name="" rc status loc loc_host scheme host path seen_broker=0 tls
  local jar="$WORK/jar-$idp" body="$WORK/body" meta
  : > "$jar"
  url="$BASE$START_PATH?idp=$idp"
  while :; do
    hop=$((hop + 1))
    if [ "$hop" -gt "$MAX_HOPS" ]; then
      echo "FAIL [$idp] $name: more than $MAX_HOPS hops without reaching the IdP login page" >&2
      return 1
    fi
    path=$(url_path "$url")
    if [ "$hop" = 1 ]; then name="bff-start"
    else
      case "$path" in
        */broker/*/login) name="broker"; seen_broker=1 ;;
        *) if [ "$seen_broker" = 1 ]; then name="idp-login"; else name="keycloak-auth"; fi ;;
      esac
    fi
    scheme=$(url_scheme "$url"); host=$(url_host "$url")
    case "$scheme" in
      https) ;;
      http) if ! is_loopback "$host"; then
              echo "FAIL [$idp] $name: plain-http hop to non-local host $host" >&2; return 1
            fi ;;
      *) echo "FAIL [$idp] $name: unsupported URL scheme" >&2; return 1 ;;
    esac
    tls=""
    if [ "$INSECURE" = 1 ] && is_local_dev "$host"; then tls="-k"; fi
    : > "$body"
    # -q first: ignore ~/.curlrc. No -L: one hop per request. Cookie jar = transient only.
    # shellcheck disable=SC2086
    meta=$(curl -q -sS $tls --max-redirs 0 --connect-timeout 10 --max-time 30 \
             -A "agentos-sso-smoke/1" -b "$jar" -c "$jar" -o "$body" \
             -w '%{http_code} %{redirect_url}' "$url" 2>"$WORK/err")
    rc=$?
    if [ "$rc" -ne 0 ]; then
      printf "$ROW_FMT" "$idp" "$name" "$(url_safe "$url")" "ERR" "-"
      echo "FAIL [$idp] $name: request failed (curl exit $rc)" >&2
      return 1
    fi
    status=${meta%% *}
    loc=""; case "$meta" in *" "*) loc=${meta#* } ;; esac
    loc_host="-"; [ -n "$loc" ] && loc_host=$(url_hostport "$loc")
    printf "$ROW_FMT" "$idp" "$name" "$(url_safe "$url")" "$status" "$loc_host"

    if grep -qiE 'We are sorry|kc-error-message' "$body" 2>/dev/null; then
      echo "FAIL [$idp] $name: Keycloak error page (HTTP $status)" >&2; return 1
    fi
    case "$status" in
      [45]??) echo "FAIL [$idp] $name: HTTP $status" >&2; return 1 ;;
      3??)
        if [ -z "$loc" ]; then
          echo "FAIL [$idp] $name: HTTP $status redirect without Location" >&2; return 1
        fi
        url="$loc" ;;
      2??)
        if [ "$name" = "idp-login" ]; then return 0; fi
        echo "FAIL [$idp] $name: chain ended (HTTP $status) before the IdP login page" >&2
        return 1 ;;
      *) echo "FAIL [$idp] $name: unexpected HTTP status ${status:-none}" >&2; return 1 ;;
    esac
  done
}

echo "sso-smoke: base=$(url_safe "$BASE")  idps:$IDPS"
printf "$ROW_FMT" "IDP" "HOP" "URL (host+path)" "STATUS" "LOCATION HOST"
for idp in $IDPS; do
  if check_chain "$idp"; then
    echo "OK   [$idp] reached the IdP login page"
  else
    FAILED="$FAILED $idp"
  fi
done
if [ -n "$FAILED" ]; then
  echo "sso-smoke: BROKEN chain(s):$FAILED" >&2
  exit 1
fi
echo "sso-smoke: all chains OK"
exit 0
