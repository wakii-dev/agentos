# shellcheck shell=bash
# mcp-mail on dev EKS (spec mail-worker T-4): build the image in the cluster, check its
# Secrets in ns agentos-mcps, apply infra/eks/mcp-mail.yaml. Sourced by install-all.sh step 10d
# after scripts/lib/dev-eks.sh (needs kube_run, ecr_repo, ecr_tag_exists, eks_build_push, say,
# die). Secret values are never printed.
#
# Inputs:
#   Secret agentos-mcps/mcp-mail-secret  synced by its ExternalSecret from AWS Secrets Manager
#                                        (/agentos/nonprod/mcp-mail, #2838); must hold every
#                                        key in MCP_MAIL_SECRET_KEYS, else stop.
#   tmp/dev-eks/secrets/raw/minio_root   MinIO root password (as the app charts use)
# mcp-mail-graph holds only the refresh token the pod rotates: seeded once from
# M365_OSHIN_REFRESH_TOKEN when absent, never overwritten (OQ-13).

MCP_MAIL_NS="agentos-mcps"
MCP_MAIL_SECRET_KEYS="TOOL_KEY_MAIL TOOL_KEY_MAIL_DISPATCH TOOL_KEY_MAIL_REPLIES OSHIN_MAIL \
OSHIN_MAIL_TENANT_ID OSHIN_MAIL_CLIENT_ID OSHIN_MAIL_SECRET_VALUE M365_OSHIN_REFRESH_TOKEN"

# _mcp_mail_secret <ctx> <name> <key=file>... → create/replace a generic Secret from files.
_mcp_mail_secret() {
  local ctx="$1" name="$2"; shift 2
  local args=() kv
  for kv in "$@"; do args+=("--from-file=$kv"); done
  kube_run "$ctx" create secret generic "$name" -n "$MCP_MAIL_NS" "${args[@]}" \
    --dry-run=client -o yaml | kube_run "$ctx" apply -f - >/dev/null
}

# _mcp_mail_key <ctx> <key> → the decoded value of one key of mcp-mail-secret (to stdout).
_mcp_mail_key() {
  kube_run "$1" get secret mcp-mail-secret -n "$MCP_MAIL_NS" -o "jsonpath={.data.$2}" | base64 -d
}

# dev_eks_mcp_mail <ctx> <repo-root> <tag> <pod-scheduling-json>
dev_eks_mcp_mail() {
  local ctx="$1" root="$2" tag="$3" sched="$4"
  local minio="$root/tmp/dev-eks/secrets/raw/minio_root"
  [ -s "$minio" ] || die "mcp-mail: $minio missing (run install-all.sh from this checkout)"
  kube_run "$ctx" get secret mcp-mail-secret -n "$MCP_MAIL_NS" -o name >/dev/null 2>&1 \
    || die "mcp-mail: Secret $MCP_MAIL_NS/mcp-mail-secret missing (its ExternalSecret syncs it from AWS Secrets Manager /agentos/nonprod/mcp-mail)"
  local tmpd k
  tmpd="$(umask 077; mktemp -d)"
  trap 'rm -rf "$tmpd"' RETURN
  for k in $MCP_MAIL_SECRET_KEYS; do
    ( umask 077; _mcp_mail_key "$ctx" "$k" > "$tmpd/k" 2>/dev/null || true )
    [ -s "$tmpd/k" ] || die "mcp-mail: Secret $MCP_MAIL_NS/mcp-mail-secret has no $k"
  done
  # MinIO: the root user the app charts use (install-all.sh writes AGENTOS_S3_ACCESS_KEY the same).
  ( umask 077; printf 'minioadmin' > "$tmpd/access_key"; tr -d '\n' < "$minio" > "$tmpd/secret_key" )
  _mcp_mail_secret "$ctx" mcp-mail-store "access_key=$tmpd/access_key" "secret_key=$tmpd/secret_key"
  # Refresh token: seed once. An existing mcp-mail-graph holds the pod's rotated token: never overwrite.
  if ! kube_run "$ctx" get secret mcp-mail-graph -n "$MCP_MAIL_NS" -o name >/dev/null 2>&1; then
    ( umask 077; _mcp_mail_key "$ctx" M365_OSHIN_REFRESH_TOKEN | tr -d '\n' > "$tmpd/refresh_token" )
    _mcp_mail_secret "$ctx" mcp-mail-graph "refresh_token=$tmpd/refresh_token"
    say "mcp-mail: seeded $MCP_MAIL_NS/mcp-mail-graph from mcp-mail-secret"
  fi
  # Image: the ECR repo of the worker, tag mcp-mail-<tag> (as mcp-ict-log-center; no repo of its own).
  local img
  img="$(ecr_repo agentos-worker):mcp-mail-$tag"
  ecr_tag_exists agentos-worker "mcp-mail-$tag" || eks_build_push \
    "$root/connectors/agentos-mcps-template/servers/mail/Dockerfile" "$root" "$img" \
    "$root/tmp/dev-eks/build-mcp-mail.log" \
    || die "mcp-mail build/push failed (tmp/dev-eks/build-mcp-mail.log)"
  sed -e "s#image: mcp-mail:dev#image: $img#" "$root/infra/eks/mcp-mail.yaml" \
    | kube_run "$ctx" apply -f - >/dev/null
  kube_run "$ctx" patch deployment/mcp-mail -n "$MCP_MAIL_NS" --type merge \
    -p "{\"spec\":{\"template\":{\"spec\":$sched}}}" >/dev/null
  kube_run "$ctx" rollout status deployment/mcp-mail -n "$MCP_MAIL_NS" --timeout=180s \
    || die "mcp-mail did not become ready (kubectl --context $ctx logs -n $MCP_MAIL_NS deploy/mcp-mail)"
  say "mcp-mail: ready in $MCP_MAIL_NS ($img)"
}
