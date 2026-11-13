# scripts/lib/jwt-refresh.sh — re-login before an access token expires (TD-0578).
#
# Source it from a bash lane that logs in once and then runs for minutes: the
# `agentos` realm issues 300 s access tokens, so a lane longer than 5 minutes turned
# every later call into `401 Signature has expired` and cascaded into false FAILs.
# Bash twin of the Python helper in scripts/e2e/device_e2e_lib.py.
#
# The caller defines `login <username>` (prints an access token). Tokens are cached
# in a 0600 file per role, so `$(jwt_token <cache> <user>)` works from subshells too,
# and they never appear on a command line (the exp claim is read from stdin).
#
#   JWT_MIN_TTL   seconds of validity required before reuse (default 60)
#   JWT_PY        python interpreter (default python3)

jwt_exp() { # jwt_exp <<< token → exp claim (epoch seconds), 0 when unreadable
  "${JWT_PY:-python3}" -c 'import base64, json, sys
try:
    part = sys.stdin.read().strip().split(".")[1]
    part += "=" * (-len(part) % 4)
    print(int(json.loads(base64.urlsafe_b64decode(part)).get("exp", 0)))
except Exception:
    print(0)'
}

jwt_token() { # jwt_token <cache-file> <username> → a token valid ≥ JWT_MIN_TTL s
  local cache="$1" user="$2" token exp
  if [ -s "$cache" ]; then
    token="$(cat "$cache")"
    exp="$(printf '%s' "$token" | jwt_exp)"
    if [ $(( exp - $(date +%s) )) -gt "${JWT_MIN_TTL:-60}" ]; then
      printf '%s' "$token"
      return 0
    fi
  fi
  token="$(login "$user")" || return 1
  [ -n "$token" ] || return 1
  ( umask 077; printf '%s' "$token" > "$cache" )
  printf '%s' "$token"
}
