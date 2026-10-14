#!/bin/sh
# UI container entrypoint — generate the FE runtime endpoint config from env, then
# start nginx. This lets ONE built image be deployed to many environments (different
# API / WS hosts, multi-pod k8s) WITHOUT a rebuild: set AGENTOPS_API_BASE /
# AGENTOPS_WS_BASE via a k8s ConfigMap and they land in window.__APP_CONFIG__.
#
# Empty values are fine — the FE then falls back to VITE_* (build-time) then
# same-origin "/api" (single-host deploy / local dev). See src/lib/runtimeConfig.ts.
set -eu

# These come from a trusted k8s ConfigMap, not user input. Even so, strip any
# character that could break out of the JS string literal we emit below — `"`,
# backslash, `<` (would-be `</script>`) and CR/LF. A legitimate endpoint base
# (a URL/path) never contains these, so this only neutralises a malformed/hostile
# config value; it never alters a valid one. Defense-in-depth, fail-safe.
_sanitize() { printf '%s' "$1" | tr -d '"\\<\r\n'; }
API_BASE=$(_sanitize "${AGENTOPS_API_BASE:-}")
WS_BASE=$(_sanitize "${AGENTOPS_WS_BASE:-}")

# ui-v2 nginx conf carries an API upstream placeholder (v1 conf does not → no-op).
CONF=/etc/nginx/conf.d/default.conf
if [ -f "$CONF" ] && grep -q '__AGENTOPS_API_UPSTREAM__' "$CONF"; then
  UPSTREAM="${AGENTOPS_API_UPSTREAM:-agentops-api.ho-agentops.svc.cluster.local}"
  case "$UPSTREAM" in
    *[!A-Za-z0-9.:-]*|'') echo "ui-entrypoint: invalid AGENTOPS_API_UPSTREAM='$UPSTREAM'" >&2; exit 1 ;;
  esac
  sed -i "s/__AGENTOPS_API_UPSTREAM__/$UPSTREAM/g" "$CONF"
  echo "ui-entrypoint: api upstream = $UPSTREAM"
fi

cat > /usr/share/nginx/html/config.js <<EOF
window.__APP_CONFIG__ = {
  apiBase: "${API_BASE}",
  wsBase: "${WS_BASE}"
};
EOF

echo "ui-entrypoint: wrote /config.js (apiBase='${API_BASE}' wsBase='${WS_BASE}')"
exec nginx -g 'daemon off;'
