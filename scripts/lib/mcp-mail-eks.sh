# shellcheck shell=bash
# mcp-mail on dev EKS (spec mail-worker T-4): build the image in the cluster, create its three
# Secrets in ns agentos-mcps, apply infra/eks/mcp-mail.yaml. Sourced by install-all.sh step 10d
# after scripts/lib/dev-eks.sh (needs kube_run, ecr_repo, ecr_tag_exists, eks_build_push, say,
# die). Secret values are never printed.
#
# Inputs (outside the repo):
#   tmp/dev-eks/secrets/mcp-mail-tool-keys.env  TOOL_KEY_MAIL, TOOL_KEY_MAIL_DISPATCH,
#                                               TOOL_KEY_MAIL_REPLIES (shared with Aegis)
#   Secret agentos/mcp-mail-graph               tenant_id, client_id, client_secret, mailbox,
#                                               refresh_token (copied once; the pod then owns
#                                               agentos-mcps/mcp-mail-graph and rotates it)
#   tmp/dev-eks/secrets/raw/minio_root          MinIO root password (as the app charts use)
# No key file ⇒ mcp-mail is skipped with a warning; a key file or Graph Secret that is
# incomplete ⇒ stop.

MCP_MAIL_NS="agentos-mcps"
MCP_MAIL_GRAPH_KEYS="tenant_id client_id client_secret mailbox refresh_token"

# _mcp_mail_secret <ctx> <name> <key=file>... → create/replace a generic Secret from files.
_mcp_mail_secret() {
  local ctx="$1" name="$2"; shift 2
  local args=() kv
  for kv in "$@"; do args+=("--from-file=$kv"); done
  kube_run "$ctx" create secret generic "$name" -n "$MCP_MAIL_NS" "${args[@]}" \
    --dry-run=client -o yaml | kube_run "$ctx" apply -f - >/dev/null
}

# dev_eks_mcp_mail <ctx> <repo-root> <tag> <pod-scheduling-json>
dev_eks_mcp_mail() {
  local ctx="$1" root="$2" tag="$3" sched="$4"
  local keys="$root/tmp/dev-eks/secrets/mcp-mail-tool-keys.env"
  local minio="$root/tmp/dev-eks/secrets/raw/minio_root"
  if [ ! -s "$keys" ]; then
    say "mcp-mail: skipped ($keys missing; see infra/eks/mcp-mail.yaml)"
    return 0
  fi
  [ -s "$minio" ] || die "mcp-mail: $minio missing (run install-all.sh from this checkout)"
  local tmpd k v
  tmpd="$(umask 077; mktemp -d)"
  trap 'rm -rf "$tmpd"' RETURN
  # Bearer keys: file KEY=value lines → one file per route.
  for k in TOOL_KEY_MAIL:send TOOL_KEY_MAIL_DISPATCH:dispatch TOOL_KEY_MAIL_REPLIES:replies; do
    v="$(sed -n "s/^${k%%:*}=//p" "$keys" | tail -1)"
    [ -n "$v" ] || die "mcp-mail: ${k%%:*} missing in $keys"
    ( umask 077; printf '%s' "$v" > "$tmpd/${k##*:}" )
  done
  _mcp_mail_secret "$ctx" mcp-mail-keys \
    "send=$tmpd/send" "dispatch=$tmpd/dispatch" "replies=$tmpd/replies"
  # MinIO: the root user the app charts use (install-all.sh writes AGENTOS_S3_ACCESS_KEY the same).
  ( umask 077; printf 'minioadmin' > "$tmpd/access_key"; tr -d '\n' < "$minio" > "$tmpd/secret_key" )
  _mcp_mail_secret "$ctx" mcp-mail-store "access_key=$tmpd/access_key" "secret_key=$tmpd/secret_key"
  # Graph: copy once. An existing agentos-mcps copy is the pod's own (rotated token): never overwrite.
  if ! kube_run "$ctx" get secret mcp-mail-graph -n "$MCP_MAIL_NS" -o name >/dev/null 2>&1; then
    local graph_args=()
    for k in $MCP_MAIL_GRAPH_KEYS; do
      kube_run "$ctx" get secret mcp-mail-graph -n agentos -o "jsonpath={.data.$k}" \
        | base64 -d > "$tmpd/g_$k" 2>/dev/null || true
      [ -s "$tmpd/g_$k" ] || die "mcp-mail: Secret agentos/mcp-mail-graph has no $k"
      graph_args+=("$k=$tmpd/g_$k")
    done
    _mcp_mail_secret "$ctx" mcp-mail-graph "${graph_args[@]}"
    say "mcp-mail: copied Secret agentos/mcp-mail-graph → $MCP_MAIL_NS"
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
