# shellcheck shell=bash disable=SC2034  # HELM_ARGS_CHARTS / HELM_CMD are outputs for callers
# scripts/deploy/lib/helm-args.sh — the ONE builder of the helm arguments of every prod chart
# (spec docs/specs/prod-readiness.html R-4/R-5). Sourced by render-helm.sh (`helm template`,
# the G4 gate) AND by the prod deploy (`helm upgrade --install`), so the manifest reviewed is
# the manifest applied: there is no second place that assembles -f/--set for a prod chart.
#
# Layering per chart: values.yaml → values-prod-eks.yaml (same for every prod install) → the
# environment data below, from validated env. Every environment value is REQUIRED: a missing
# or malformed one fails naming the env var, never a guessed default. No secret goes through
# here — credentials come from ExternalSecrets (externalSecrets.useExternalSecrets=true).
#
# Env contract (required unless marked optional; which chart needs which: _ha_required_env):
#   PROD_ECR_PREFIX        <12-digit account>.dkr.ecr.<region>.amazonaws.com/<path> — every
#                          image (app + mirrored agentgateway) lives under it (relay_import.py --images)
#   IMAGE_TAG              app image tag promoted to prod (same tag for every app image)
#   PROD_HOST              public host (Portal, /api, /bff, /edge/connect)
#   AGENTOS_KEYCLOAK_ISSUER / AGENTOS_KEYCLOAK_JWKS_URL   company realm issuer + JWKS
#   PROD_KEYCLOAK_ROPC_CLIENT_ID   client of the Portal password form (direct grants)
#   AGENTOS_TEMPORAL_HOST  host:port of the Temporal frontend
#   AGENTOS_S3_ENDPOINT / AGENTOS_S3_EXTERNAL_URL / AGENTOS_S3_BUCKET / AGENTOS_S3_REGION /
#   AGENTOS_S3_ADDRESSING_STYLE (auto|virtual|path)       FCI S3
#   PROD_DB_HOST / PROD_DB_NAME / PROD_DB_DIRECT_HOST      PG pooled host, DB name, direct host
#   PROD_LLM_BASE_URL      H100 server root (tiers get /v1, the TEI reranker the root)
#   PROD_OTEL_ENDPOINT     optional — OTLP gRPC endpoint http(s)://host:port (apps + mcp-gateway
#                          tracing). Unset ⇒ tracing off: the apps get no exporter endpoint and
#                          the gateway gets no tracing block (prod has no collector yet)
#   PROD_FPTCHAT_ESCALATION_GROUP / PROD_FPTCHAT_ESCALATION_EMAIL   FPT Chat escalation (OQ-4)
#   PROD_LOG_CENTER_INDEX_PREFIX   Log Center index prefix: <prefix>-{api,worker}-{yyyy.MM.dd}
#   PROD_EGRESS_LLM / _OIDC / _S3 / _HTTPS / _MCP   egress allow-lists "CIDR:PORT[,CIDR:PORT…]"
#                          (N7): LLM→api+worker, OIDC→api+worker+bff+mcp-gateway, S3→api+worker,
#                          HTTPS (FPT Chat/Log Center/Jira; Anthropic via DevOps egress)→api+worker,
#                          MCP backends→worker+mcp-gateway. IPv4 CIDRs only, never a /0.
#                          _S3 / _HTTPS / _MCP also take the literal `none`: nothing of that
#                          group is reached by IP (prod: FCI S3 and public HTTPS go through the
#                          mesh egress gateway, whose NetworkPolicy DevOps owns). _LLM and
#                          _OIDC are always CIDRs.
#   PROD_MCP_GATEWAY_VALUES           values file: internal gateway targets + RBAC rules (prod)
#   PROD_MCP_EXTERNAL_GATEWAY_VALUES  values file: render_external_gateway_values.py --env prod
#   PROD_OIDC_JWKS_FILE    realm JWKS JSON (public keys) for the external gateway
#   PUBLIC_ROUTE_GATEWAY_REF  <namespace>/<name> of the Gateway DevOps owns (prod:
#                          istio-system/istio-external-gateway); the public route binds to it
#   TRUST_PROXY_HOPS       optional 0..99 — trusted proxies in front of api + BFF
#   PROD_IMAGE_DIGESTS     optional — "<image>=sha256:<64 hex>[,…]" for every app image of the
#                          run (helm_args_images). Set ⇒ each app image renders as
#                          <prefix>/<image>:<IMAGE_TAG>@<digest>: the kubelet pulls exactly that
#                          digest, the tag stays readable (#2327 H-12). Unset ⇒ pinned by tag
#                          (render gate / --plan); deploy-prod.sh --apply always resolves it
#                          (helm_args_resolve_digests, crane digest) before helm runs.
#   PROD_EGRESS_COWORK_FEED  CIDR:PORT list of the Cowork releases object store (chart
#                          agentos-cowork-updates; no `none`: without it the feed cannot read)
#   PROD_CHARTS            optional — the charts of this run, space/comma separated, each one of
#                          the full list below; deploy order is always the full list's. Unset ⇒
#                          every chart. (Wave 1 leaves the two MCP gateways out.)
#
# API (bash 3.2 + 5, set -u safe; functions return non-zero, never exit):
#   HELM_ARGS_ALL_CHARTS        every prod chart, in deploy order
#   HELM_ARGS_CHARTS            the charts of this run (PROD_CHARTS, else all), in deploy order;
#                               sourcing returns 1 on an unknown name in PROD_CHARTS
#   helm_args_notes             one line per optional input left out (tracing off, `none` egress,
#                               charts not in this run) — printed by render-helm and the plan
#   helm_args_check <chart…>    validate the env those charts need; all errors to stderr
#   helm_args_images [chart…]   app images (repository names under PROD_ECR_PREFIX) those
#                               charts run (default: HELM_ARGS_CHARTS), one per line, deduplicated
#   helm_args_resolve_digests   crane digest of every app image of the run → export
#                               PROD_IMAGE_DIGESTS; returns 1 naming an unreadable image
#   helm_args <chart>           fill the array HELM_ARGS (-n, -f, --set…) for that chart
#   helm_command <template|upgrade> <chart>   fill HELM_CMD = the full argv after `helm`

HELM_ARGS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
HELM_ARGS_ALL_CHARTS="agentos-api agentos-worker agentos-bff agentos-edge-gateway agentos-ui-v2 agentos-mcp-gateway agentos-mcp-external-gateway agentos-cowork-updates agentos-public-route"
HELM_ARGS_CHARTS="$HELM_ARGS_ALL_CHARTS"
HELM_ARGS=()
HELM_CMD=()

_HA_IMAGE_ENV="PROD_ECR_PREFIX IMAGE_TAG"
_HA_APP_ENV="PROD_HOST AGENTOS_KEYCLOAK_ISSUER AGENTOS_KEYCLOAK_JWKS_URL AGENTOS_TEMPORAL_HOST
  AGENTOS_S3_ENDPOINT AGENTOS_S3_EXTERNAL_URL AGENTOS_S3_BUCKET AGENTOS_S3_REGION
  AGENTOS_S3_ADDRESSING_STYLE PROD_DB_HOST PROD_DB_NAME PROD_LLM_BASE_URL
  PROD_FPTCHAT_ESCALATION_GROUP PROD_FPTCHAT_ESCALATION_EMAIL PROD_LOG_CENTER_INDEX_PREFIX
  PROD_EGRESS_LLM PROD_EGRESS_OIDC PROD_EGRESS_S3 PROD_EGRESS_HTTPS"

_ha_required_env() {
  case "$1" in
    agentos-api) echo "$_HA_IMAGE_ENV $_HA_APP_ENV PROD_KEYCLOAK_ROPC_CLIENT_ID PROD_DB_DIRECT_HOST" ;;
    agentos-worker) echo "$_HA_IMAGE_ENV $_HA_APP_ENV PROD_EGRESS_MCP" ;;
    agentos-bff) echo "$_HA_IMAGE_ENV PROD_HOST AGENTOS_KEYCLOAK_ISSUER PROD_EGRESS_OIDC" ;;
    agentos-edge-gateway|agentos-ui-v2) echo "$_HA_IMAGE_ENV" ;;
    agentos-mcp-gateway) echo "PROD_ECR_PREFIX AGENTOS_KEYCLOAK_ISSUER AGENTOS_KEYCLOAK_JWKS_URL PROD_MCP_GATEWAY_VALUES PROD_EGRESS_OIDC PROD_EGRESS_MCP" ;;
    agentos-mcp-external-gateway) echo "$_HA_IMAGE_ENV AGENTOS_KEYCLOAK_ISSUER PROD_OIDC_JWKS_FILE PROD_MCP_EXTERNAL_GATEWAY_VALUES" ;;
    agentos-cowork-updates) echo "PROD_ECR_PREFIX PROD_EGRESS_COWORK_FEED" ;;
    agentos-public-route) echo "PROD_HOST PUBLIC_ROUTE_GATEWAY_REF" ;;
    *) return 1 ;;
  esac
}

_HA_URL_RE='^https?://[^[:space:]/?#]+(/[^[:space:]?#]*)?$'
_HA_HOSTPORT_URL_RE='^https?://[A-Za-z0-9.-]+:[0-9]{1,5}/?$'
_HA_HOST_RE='^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$'
_HA_HOSTPORT_RE='^[A-Za-z0-9.-]+:[0-9]{1,5}$'
_HA_ECR_RE='^[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$'
_HA_TAG_RE='^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$'
_HA_NAME_RE='^[A-Za-z0-9][A-Za-z0-9._-]*$'
_HA_CIDR_RE='^([0-9]{1,3}\.){3}[0-9]{1,3}/([0-9]|[12][0-9]|3[0-2])$'
_HA_PORT_RE='^[0-9]{1,5}$'
# Egress groups that may be the literal `none` (see the env contract).
_HA_EGRESS_NONE_OK=" PROD_EGRESS_S3 PROD_EGRESS_HTTPS PROD_EGRESS_MCP "
_HA_DIGEST_RE='^sha256:[0-9a-f]{64}$'

# _ha_chart_images <chart> — the app images (repository names under PROD_ECR_PREFIX) a chart
# runs, i.e. the ones helm_args gives IMAGE_TAG. Mirrored registries (agentgateway) are not ours.
_ha_chart_images() {
  case "$1" in
    agentos-api|agentos-worker|agentos-bff|agentos-edge-gateway|agentos-ui-v2) echo "$1" ;;
    agentos-mcp-external-gateway) echo agentos-mcp-vendor-rest ;;
  esac
}

helm_args_images() {
  local c i seen=" "
  [ "$#" -gt 0 ] || set -- $HELM_ARGS_CHARTS
  for c in "$@"; do
    for i in $(_ha_chart_images "$c"); do
      case "$seen" in *" $i "*) continue ;; esac
      seen="$seen$i "; echo "$i"
    done
  done
}

# _ha_digest_of <image> — its digest from PROD_IMAGE_DIGESTS ("" when absent).
_ha_digest_of() {
  local item
  for item in $(printf '%s' "${PROD_IMAGE_DIGESTS:-}" | tr ',' ' '); do
    [ "${item%%=*}" != "$1" ] || { printf '%s' "${item#*=}"; return 0; }
  done
}

# _ha_image_tag <image> — the value helm_args sets as image.tag: IMAGE_TAG, + @digest when pinned.
_ha_image_tag() {
  local d
  d="$(_ha_digest_of "$1")"
  printf '%s%s' "$IMAGE_TAG" "${d:+@$d}"
}

# _ha_check_digests <chart…> — PROD_IMAGE_DIGESTS (when set) is well formed and pins every app
# image of those charts. A half-pinned run would pull some images by a mutable tag.
_ha_check_digests() {
  [ -n "${PROD_IMAGE_DIGESTS:-}" ] || return 0
  local item rc=0 img known
  known=" $(for c in $HELM_ARGS_ALL_CHARTS; do _ha_chart_images "$c"; done | tr '\n' ' ') "
  for item in $(printf '%s' "$PROD_IMAGE_DIGESTS" | tr ',' ' '); do
    case "$known" in *" ${item%%=*} "*) ;; *)
      echo "PROD_IMAGE_DIGESTS: '${item%%=*}' is not an app image (one of:$known)" >&2; rc=1; continue ;; esac
    [[ "${item#*=}" =~ $_HA_DIGEST_RE ]] || {
      echo "PROD_IMAGE_DIGESTS: '$item' is not <image>=sha256:<64 hex>" >&2; rc=1; }
  done
  for img in $(helm_args_images "$@"); do
    [ -n "$(_ha_digest_of "$img")" ] || { echo "PROD_IMAGE_DIGESTS: no digest for $img" >&2; rc=1; }
  done
  return "$rc"
}

# helm_args_resolve_digests — `crane digest <prefix>/<image>:<IMAGE_TAG>` for every app image of
# the run (read-only registry call), then export PROD_IMAGE_DIGESTS. The digest is read ONCE and
# then used by every helm call of the run, so the images cannot change between charts.
helm_args_resolve_digests() {
  local img d out=""
  _ha_check_one PROD_ECR_PREFIX && _ha_check_one IMAGE_TAG || return 1
  command -v "${HELM_ARGS_CRANE:-crane}" >/dev/null 2>&1 \
    || { echo "crane not on PATH — cannot pin the images by digest" >&2; return 1; }
  for img in $(helm_args_images); do
    d="$("${HELM_ARGS_CRANE:-crane}" digest "$PROD_ECR_PREFIX/$img:$IMAGE_TAG" 2>/dev/null || true)"
    [[ "$d" =~ $_HA_DIGEST_RE ]] \
      || { echo "cannot read the digest of $PROD_ECR_PREFIX/$img:$IMAGE_TAG (crane auth login?)" >&2; return 1; }
    out="$out${out:+,}$img=$d"
  done
  export PROD_IMAGE_DIGESTS="$out"
}

# _ha_log_center_charts <chart…> — those of the charts whose prod overlay turns Log Center on.
_ha_log_center_charts() {
  local c out=""
  for c in "$@"; do
    grep -Eq '^[[:space:]]+AGENTOS_LOG_CENTER_ENABLED:[[:space:]]*"?true"?[[:space:]]*$' \
      "$HELM_ARGS_ROOT/infra/helm/$c/values-prod-eks.yaml" 2>/dev/null && out="$out${out:+ }$c"
  done
  echo "$out"
}

# _ha_select_charts — narrow HELM_ARGS_CHARTS to PROD_CHARTS (deploy order kept). Returns 1,
# naming the entry, on a chart that is not in HELM_ARGS_ALL_CHARTS or on an empty selection.
_ha_select_charts() {
  [ -n "${PROD_CHARTS:-}" ] || return 0
  local want=" " c out="" rc=0 restore_glob=1
  case "$-" in *f*) restore_glob=0 ;; esac
  set -f                                   # entries are names, never globs
  for c in $(printf '%s' "$PROD_CHARTS" | tr ',\n\t' '   '); do
    case " $HELM_ARGS_ALL_CHARTS " in
      *" $c "*) want="$want$c " ;;
      *) echo "PROD_CHARTS: unknown chart '$c' (one of: $HELM_ARGS_ALL_CHARTS)" >&2; rc=1 ;;
    esac
  done
  [ "$restore_glob" -eq 0 ] || set +f
  [ "$rc" -eq 0 ] || return 1
  for c in $HELM_ARGS_ALL_CHARTS; do
    case "$want" in *" $c "*) out="$out${out:+ }$c" ;; esac
  done
  [ -n "$out" ] || { echo "PROD_CHARTS selects no chart" >&2; return 1; }
  HELM_ARGS_CHARTS="$out"
}
# shellcheck disable=SC2317  # the exit runs only when the lib is executed instead of sourced
_ha_select_charts || return 1 2>/dev/null || exit 1

# helm_args_notes — what this run leaves out on purpose, one line each (empty when nothing).
helm_args_notes() {
  local c var
  for c in $HELM_ARGS_ALL_CHARTS; do
    case " $HELM_ARGS_CHARTS " in *" $c "*) ;; *) echo "NOTE chart $c is not in this run (PROD_CHARTS)" ;; esac
  done
  [ -n "${PROD_OTEL_ENDPOINT:-}" ] || echo "NOTE PROD_OTEL_ENDPOINT unset — tracing off (nothing is exported)"
  [ -n "${PROD_IMAGE_DIGESTS:-}" ] || [ -z "$(helm_args_images)" ] \
    || echo "NOTE PROD_IMAGE_DIGESTS unset — images pinned by tag here; deploy-prod.sh --apply pins them by digest"
  for var in $_HA_EGRESS_NONE_OK; do
    [ "${!var:-}" != none ] || echo "NOTE $var=none — no CIDR rule for this group (reached through the mesh egress gateway, or not used yet)"
  done
}

# _ha_egress_json <ENV…> → JSON list [{"cidr":…,"port":…}] of the union (deduplicated);
# returns 1 (message on stderr) on a malformed entry or a /0.
_ha_egress_json() {
  local var item cidr port seen=" " out="" rc=0 count
  for var in "$@"; do
    case "$_HA_EGRESS_NONE_OK" in *" $var "*) [ "${!var:-}" != none ] || continue ;; esac
    count=0
    for item in $(printf '%s' "${!var:-}" | tr ',' ' '); do
      count=$((count + 1))
      cidr="${item%:*}"; port="${item##*:}"
      if [ "$cidr" = "$item" ] || ! [[ "$cidr" =~ $_HA_CIDR_RE ]] || ! [[ "$port" =~ $_HA_PORT_RE ]] \
        || [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
        echo "$var: '$item' is not CIDR:PORT (IPv4 CIDR, port 1..65535)" >&2; rc=1; continue
      fi
      case "$cidr" in */0) echo "$var: '$item' opens egress to everything — list exact CIDRs (N7)" >&2; rc=1; continue ;; esac
      case "$seen" in *" $cidr:$port "*) continue ;; esac
      seen="$seen$cidr:$port "
      out="$out${out:+,}{\"cidr\":\"$cidr\",\"port\":$port}"
    done
    [ "$count" -gt 0 ] || { echo "$var: no CIDR:PORT entry in '${!var:-}'" >&2; rc=1; }
  done
  [ "$rc" -eq 0 ] || return 1
  printf '[%s]' "$out"
}

# _ha_check_one <ENV> → 0 when set and well-formed, else message on stderr + 1.
_ha_check_one() {
  local name="$1" v="${!1:-}" re=""
  if [ -z "$v" ]; then
    case "$name" in PROD_OTEL_ENDPOINT) return 0 ;; esac   # optional: unset ⇒ tracing off
    echo "Missing required env: $name" >&2; return 1
  fi
  case "$name" in
    PROD_ECR_PREFIX) re="$_HA_ECR_RE" ;;
    IMAGE_TAG) re="$_HA_TAG_RE" ;;
    PROD_HOST) re="$_HA_HOST_RE" ;;
    AGENTOS_TEMPORAL_HOST) re="$_HA_HOSTPORT_RE" ;;
    PROD_OTEL_ENDPOINT) re="$_HA_HOSTPORT_URL_RE" ;;
    AGENTOS_KEYCLOAK_ISSUER|AGENTOS_KEYCLOAK_JWKS_URL|AGENTOS_S3_ENDPOINT|AGENTOS_S3_EXTERNAL_URL|PROD_LLM_BASE_URL)
      re="$_HA_URL_RE" ;;
    PUBLIC_ROUTE_GATEWAY_REF) re='^[a-z0-9-]+/[a-z0-9.-]+$' ;;
    AGENTOS_S3_BUCKET) re='^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$' ;;
    AGENTOS_S3_REGION) re='^[a-z0-9][a-z0-9-]*$' ;;
    AGENTOS_S3_ADDRESSING_STYLE) re='^(auto|virtual|path)$' ;;
    PROD_DB_HOST|PROD_DB_DIRECT_HOST) re="$_HA_HOST_RE" ;;
    PROD_DB_NAME|PROD_KEYCLOAK_ROPC_CLIENT_ID|PROD_LOG_CENTER_INDEX_PREFIX|PROD_FPTCHAT_ESCALATION_GROUP)
      re="$_HA_NAME_RE" ;;
    PROD_FPTCHAT_ESCALATION_EMAIL) re='^[^[:space:]@]+@[^[:space:]@]+\.[A-Za-z]+$' ;;
    PROD_EGRESS_*) _ha_egress_json "$name" >/dev/null; return ;;
    PROD_MCP_GATEWAY_VALUES|PROD_MCP_EXTERNAL_GATEWAY_VALUES|PROD_OIDC_JWKS_FILE)
      [ -f "$v" ] || { echo "$name: file not found: $v" >&2; return 1; }
      return 0 ;;
  esac
  if [ -n "$re" ] && ! [[ "$v" =~ $re ]]; then
    echo "$name is malformed: '$v'" >&2; return 1
  fi
}

# helm_args_check <chart…> — validate the union of the env these charts need (each var once).
helm_args_check() {
  local chart names="" name rc=0
  for chart in "$@"; do
    names="$names $(_ha_required_env "$chart")" || { echo "helm-args: unknown chart $chart" >&2; return 1; }
  done
  local seen=" "
  for name in $names; do
    case "$seen" in *" $name "*) continue ;; esac
    seen="$seen$name "
    _ha_check_one "$name" || rc=1
  done
  _ha_check_one PROD_OTEL_ENDPOINT || rc=1
  _ha_check_digests "$@" || rc=1
  # #2320: `none` = no CIDR rule for the HTTPS group, so the NetworkPolicy drops the Log Center
  # ingest of a chart that ships logs there — every log line would vanish without an error.
  local lc
  lc="$(_ha_log_center_charts "$@")"
  if [ "${PROD_EGRESS_HTTPS:-}" = none ] && [ -n "$lc" ]; then
    echo "PROD_EGRESS_HTTPS=none but Log Center is on for: $lc (values-prod-eks.yaml AGENTOS_LOG_CENTER_ENABLED) — the NetworkPolicy would drop every log line; list the Log Center CIDR:443" >&2
    rc=1
  fi
  if [ -n "${TRUST_PROXY_HOPS:-}" ] && ! [[ "$TRUST_PROXY_HOPS" =~ ^[0-9]{1,2}$ ]]; then
    echo "TRUST_PROXY_HOPS must be an integer 0..99" >&2; rc=1
  fi
  return "$rc"
}

_ha_ns() { case "$1" in agentos-mcp-external-gateway) echo agentos-external ;; *) echo agentos ;; esac; }
helm_args_chart_dir() { printf '%s/infra/helm/%s' "$HELM_ARGS_ROOT" "$1"; }

# helm_args <chart> — fill HELM_ARGS. Validates first; returns 1 (nothing filled) on error.
helm_args() {
  local chart="$1" dir egress llm s c issuer jwks
  HELM_ARGS=()
  helm_args_check "$chart" || return 1
  dir="$(helm_args_chart_dir "$chart")"
  HELM_ARGS=(-n "$(_ha_ns "$chart")" -f "$dir/values.yaml" -f "$dir/values-prod-eks.yaml")
  issuer="${AGENTOS_KEYCLOAK_ISSUER:-}"; issuer="${issuer%/}"
  jwks="${AGENTOS_KEYCLOAK_JWKS_URL:-}"
  llm="${PROD_LLM_BASE_URL:-}"; llm="${llm%/}"
  case "$chart" in
    agentos-api|agentos-worker|agentos-bff|agentos-edge-gateway|agentos-ui-v2)
      HELM_ARGS+=(--set-string "image.repository=$PROD_ECR_PREFIX/${chart}"
        --set-string "image.tag=$(_ha_image_tag "$chart")") ;;
  esac
  case "$chart" in
    agentos-api|agentos-worker)
      HELM_ARGS+=(
        --set-string "externalSecrets.db.host=$PROD_DB_HOST"
        --set-string "externalSecrets.db.name=$PROD_DB_NAME"
        --set-string "env.AGENTOS_PORTAL_PUBLIC_URL=https://$PROD_HOST"
        --set-string "env.AGENTOS_EDGE_GATEWAY_URL=wss://$PROD_HOST/edge/connect"
        --set-string "env.AGENTOS_KEYCLOAK_ISSUER=$issuer"
        --set-string "env.AGENTOS_KEYCLOAK_INTERNAL_URL=$issuer"
        --set-string "env.AGENTOS_KEYCLOAK_JWKS_URL=$jwks"
        --set-string "env.AGENTOS_TEMPORAL_HOST=$AGENTOS_TEMPORAL_HOST"
        --set-string "env.AGENTOS_S3_ENDPOINT=$AGENTOS_S3_ENDPOINT"
        --set-string "env.AGENTOS_S3_EXTERNAL_URL=$AGENTOS_S3_EXTERNAL_URL"
        --set-string "env.AGENTOS_S3_BUCKET=$AGENTOS_S3_BUCKET"
        --set-string "env.AGENTOS_S3_REGION=$AGENTOS_S3_REGION"
        --set-string "env.AGENTOS_S3_ADDRESSING_STYLE=$AGENTOS_S3_ADDRESSING_STYLE"
        --set-string "env.AGENTOS_RERANK_BASE_URL=$llm"
        --set-string "env.AGENTOS_FPTCHAT_ESCALATION_GROUP=$PROD_FPTCHAT_ESCALATION_GROUP"
        --set-string "env.AGENTOS_FPTCHAT_ESCALATION_EMAIL=$PROD_FPTCHAT_ESCALATION_EMAIL"
        --set-string "env.AGENTOS_LOG_CENTER_INDEX=$PROD_LOG_CENTER_INDEX_PREFIX-${chart#agentos-}-{yyyy.MM.dd}")
      for s in LIGHT STANDARD VISION GUARD HEAVY DECISION FAQ; do
        HELM_ARGS+=(--set-string "env.LLM_BASE_URL_$s=$llm/v1")
      done
      [ -z "${PROD_OTEL_ENDPOINT:-}" ] \
        || HELM_ARGS+=(--set-string "env.OTEL_EXPORTER_OTLP_ENDPOINT=$PROD_OTEL_ENDPOINT") ;;
  esac
  case "$chart" in
    agentos-api)
      egress="$(_ha_egress_json PROD_EGRESS_LLM PROD_EGRESS_OIDC PROD_EGRESS_S3 PROD_EGRESS_HTTPS)" || return 1
      HELM_ARGS+=(
        --set-string "externalSecrets.db.directHost=$PROD_DB_DIRECT_HOST"
        --set-string "env.AGENTOS_CORS_ALLOWED_ORIGINS=https://$PROD_HOST"
        --set-string "env.AGENTOS_KEYCLOAK_ROPC_CLIENT_ID=$PROD_KEYCLOAK_ROPC_CLIENT_ID"
        --set-json "networkPolicy.egressCidrs=$egress")
      [ -z "${TRUST_PROXY_HOPS:-}" ] \
        || HELM_ARGS+=(--set-string "env.AGENTOS_TRUST_PROXY_HOPS=$TRUST_PROXY_HOPS") ;;
    agentos-worker)
      egress="$(_ha_egress_json PROD_EGRESS_LLM PROD_EGRESS_OIDC PROD_EGRESS_S3 PROD_EGRESS_HTTPS PROD_EGRESS_MCP)" || return 1
      HELM_ARGS+=(
        --set-string "browserWorker.image.repository=$PROD_ECR_PREFIX/agentos-worker"
        --set-string "browserWorker.image.tag=$(_ha_image_tag agentos-worker)"
        --set-json "networkPolicy.egressCidrs=$egress") ;;
    agentos-bff)
      egress="$(_ha_egress_json PROD_EGRESS_OIDC)" || return 1
      HELM_ARGS+=(
        --set-string "env.AGENTOS_BFF_OIDC_ISSUER=$issuer"
        --set-string "env.AGENTOS_BFF_OIDC_INTERNAL_ISSUER=$issuer"
        --set-string "env.AGENTOS_BFF_OIDC_REDIRECT_URI=https://$PROD_HOST/bff/auth/callback"
        --set-string "env.AGENTOS_BFF_OIDC_POST_LOGOUT_URI=https://$PROD_HOST/login"
        --set-string "env.AGENTOS_BFF_ALLOWED_ORIGINS=https://$PROD_HOST"
        --set-json "networkPolicy.egressCidrs=$egress")
      [ -z "${TRUST_PROXY_HOPS:-}" ] \
        || HELM_ARGS+=(--set-string "env.AGENTOS_BFF_TRUST_PROXY_HOPS=$TRUST_PROXY_HOPS") ;;
    agentos-mcp-gateway|agentos-mcp-external-gateway)
      # agentgateway-standalone takes the image as registry + repository (mirror of
      # cr.agentgateway.dev/agentgateway, carried by the relay bundle: relay_import.py).
      HELM_ARGS+=(
        --set-string "agentgateway-standalone.image.registry=${PROD_ECR_PREFIX%%/*}"
        --set-string "agentgateway-standalone.image.repository=${PROD_ECR_PREFIX#*/}/agentgateway"
        --set-string "agentgateway-standalone.config.mcp.policies.jwtAuth.issuer=$issuer")
      if [ "$chart" = agentos-mcp-gateway ]; then
        egress="$(_ha_egress_json PROD_EGRESS_OIDC PROD_EGRESS_MCP)" || return 1
        HELM_ARGS+=(-f "$PROD_MCP_GATEWAY_VALUES"
          --set-string "agentgateway-standalone.config.mcp.policies.jwtAuth.jwks.url=$jwks"
          --set-json "networkPolicy.egressCidrs=$egress")
        if [ -n "${PROD_OTEL_ENDPOINT:-}" ]; then
          c="${PROD_OTEL_ENDPOINT#*://}"; c="${c%/}"
          HELM_ARGS+=(--set-json "agentgateway-standalone.config.frontendPolicies.tracing={\"host\":\"$c\",\"protocol\":\"grpc\",\"randomSampling\":true}")
        fi
      else
        HELM_ARGS+=(-f "$PROD_MCP_EXTERNAL_GATEWAY_VALUES"
          --set-string "image.agentgateway.repository=$PROD_ECR_PREFIX/agentgateway"
          --set-string "adapter.image.repository=$PROD_ECR_PREFIX/agentos-mcp-vendor-rest"
          --set-string "adapter.image.tag=$(_ha_image_tag agentos-mcp-vendor-rest)"
          --set-file "gatewayJwks=$PROD_OIDC_JWKS_FILE")
      fi ;;
    agentos-cowork-updates)
      # Mirrored upstream image (prod-build.sh); tag + digest stay the chart's pin.
      egress="$(_ha_egress_json PROD_EGRESS_COWORK_FEED)" || return 1
      HELM_ARGS+=(--set-string "image.repository=$PROD_ECR_PREFIX/nginx-unprivileged"
        --set-json "networkPolicy.egressCidrs=$egress") ;;
    agentos-public-route)
      # /cowork/updates is routed only in a run that also deploys the feed (one switch: PROD_CHARTS).
      case " $HELM_ARGS_CHARTS " in *" agentos-cowork-updates "*)
        HELM_ARGS+=(--set "backends.coworkUpdates.enabled=true" --set-string "backends.coworkUpdates.service=cowork-updates"
          --set "backends.coworkUpdates.port=80") ;;
      esac
      # gateway.create=false is the overlay's (values-prod-eks.yaml): DevOps owns the Gateway.
      HELM_ARGS+=(--set-string "host=$PROD_HOST" --set-string "gateway.ref=$PUBLIC_ROUTE_GATEWAY_REF") ;;
  esac
}

# helm_command <template|upgrade> <chart> — fill HELM_CMD with the argv after `helm`.
# The two verbs differ ONLY in the verb tokens; release = chart name, args = helm_args.
helm_command() {
  local verb="$1" chart="$2"
  HELM_CMD=()
  helm_args "$chart" || return 1
  case "$verb" in
    template) HELM_CMD=(template "$chart" "$(helm_args_chart_dir "$chart")" "${HELM_ARGS[@]}") ;;
    upgrade) HELM_CMD=(upgrade --install "$chart" "$(helm_args_chart_dir "$chart")" "${HELM_ARGS[@]}") ;;
    *) echo "helm_command: verb must be template|upgrade (got $verb)" >&2; return 1 ;;
  esac
}
