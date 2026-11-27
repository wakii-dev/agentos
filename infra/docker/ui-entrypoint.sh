#!/bin/sh
# UI container entrypoint — generate the FE runtime endpoint config from env, then
# start nginx. This lets ONE built image be deployed to many environments (different
# API / WS hosts, multi-pod k8s) WITHOUT a rebuild: set AGENTOS_API_BASE /
# AGENTOS_WS_BASE via a k8s ConfigMap and they land in window.__APP_CONFIG__.
#
# Empty values are fine — the FE then falls back to VITE_* (build-time) then
# same-origin "/api" (single-host deploy / local dev). See src/lib/runtimeConfig.ts.
# Same-origin "/api" is served by the edge's /api route, never by this pod's nginx
# (it no longer proxies /api — spec prod-istio-routing T-4).
set -eu

# These come from a trusted k8s ConfigMap, not user input. Even so, strip any
# character that could break out of the JS string literal we emit below — `"`,
# backslash, `<` (would-be `</script>`) and CR/LF. A legitimate endpoint base
# (a URL/path) never contains these, so this only neutralises a malformed/hostile
# config value; it never alters a valid one. Defense-in-depth, fail-safe.
_sanitize() { printf '%s' "$1" | tr -d '"\\<\r\n'; }
API_BASE=$(_sanitize "${AGENTOS_API_BASE:-}")
WS_BASE=$(_sanitize "${AGENTOS_WS_BASE:-}")
# Jira root for the approval card's "open in Jira" link (spec ams-approval-card-ticket-info
# R-11). Same sanitising; the FE also refuses anything that is not https://.
JIRA_BROWSE_BASE=$(_sanitize "${AGENTOS_JIRA_BROWSE_BASE:-}")
# API root of the mobile-embed chat page (spec kb-chat-mobile-embed): the app backend's relay,
# e.g. https://relay.example/kb-chat-api. The user's bearer token is sent to exactly this address.
# Empty ⇒ the page uses the portal's OWN same-origin API (apiBase, default /api): the token never
# leaves the page's origin, and an image-only deploy (CI `deploy-eks` runs no helm, so a chart
# change never reaches the cluster) still works. A value that is SET but malformed is NOT replaced
# by that default: the page reports "not configured" and sends nothing anywhere.
# The FE re-validates it (src/embed/embedApiBase.ts: https only, no userinfo/query).
EMBED_API_BASE=$(_sanitize "${AGENTOS_EMBED_API_BASE:-}")

# The web root is read-only (#2327 H-1): the file lives under /tmp and nginx serves it at
# /config.js by alias (ui-v2-nginx.conf).
CONFIG_DIR=/tmp/ui-runtime
mkdir -p "$CONFIG_DIR"
cat > "$CONFIG_DIR/config.js" <<EOF
window.__APP_CONFIG__ = {
  apiBase: "${API_BASE}",
  wsBase: "${WS_BASE}",
  jiraBrowseBase: "${JIRA_BROWSE_BASE}",
  embedApiBase: "${EMBED_API_BASE}"
};
EOF

# CSP of the embed page (nginx `include`s this inside `location = /embed-kb-chat.html`). connect-src
# is 'self' plus the relay's origin ONLY when EMBED_API_BASE is an absolute https URL of the strict
# shape below — the regex keeps `;`, spaces and quotes out of a header value built from env.
# Anything else leaves connect-src at 'self', so a malformed value fails loud (fetch blocked)
# instead of widening the policy.
EMBED_CONNECT="'self'"
EMBED_ORIGIN=$(printf '%s' "$EMBED_API_BASE" | sed -nE 's#^(https://[A-Za-z0-9.-]+(:[0-9]+)?)(/.*)?$#\1#p')
if [ -n "$EMBED_ORIGIN" ]; then EMBED_CONNECT="'self' $EMBED_ORIGIN"; fi
cat > "$CONFIG_DIR/embed-csp.conf" <<EOF
add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src ${EMBED_CONNECT}; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" always;
EOF

echo "ui-entrypoint: wrote /config.js (apiBase='${API_BASE}' wsBase='${WS_BASE}' jiraBrowseBase='${JIRA_BROWSE_BASE}' embedApiBase='${EMBED_API_BASE}')"
exec nginx -g 'daemon off;'
