# shellcheck shell=bash disable=SC2034  # PROD_* constants are read by the sourcing scripts
# scripts/deploy/lib/prod-common.sh — helpers shared by the v3 prod scripts preflight.sh,
# deploy-prod.sh, rollback-prod.sh, smoke-prod.sh (spec docs/specs/prod-readiness.html R-7).
# Sourced AFTER lib/helm-args.sh (release/namespace/chart list come from there — one source).
#
# bash 3.2 + 5, set -u safe. Every kube call goes through kube() → --context "$PROD_KUBE_CONTEXT";
# every helm call that reaches a cluster passes --kube-context "$PROD_KUBE_CONTEXT".
#
# Env:
#   PROD_KUBE_CONTEXT   REQUIRED (no default, never the current context): kubeconfig context of
#                       the prod cluster.
#   PROD_CLUSTER_NAME   default han1a-prod-agentos: the context's cluster name (EKS ARN) or API
#                       server URL must contain it.

PROD_CLUSTER_NAME="${PROD_CLUSTER_NAME:-han1a-prod-agentos}"
# Anything that looks like a non-prod cluster is refused even if it also contains the prod name.
PROD_DEV_CLUSTER_RE='eks-agentos-dev|nonprod|non-prod|agentops|(^|[^a-z])kind-|minikube|docker-desktop|rancher-desktop|(^|[^a-z0-9])dev([^a-z0-9]|$)|staging|(^|[^a-z0-9])uat([^a-z0-9]|$)'
PROD_ESO_TEMPLATE="templates/externalsecret.yaml"
# ConfigMap a pre-install hook envFroms (agentos-api migrate Job → {release}-config). On the
# FIRST install it is a normal manifest Helm creates AFTER pre-install hooks, so the hook pod
# would hang in CreateContainerConfigError until --timeout — it is pre-applied like the ESOs.
PROD_HOOK_CONFIG_TEMPLATE="templates/configmap.yaml"
PROD_ESO_FIELD_MANAGER="agentos-deploy-prod"

# prod_err_trap <script> — name the line and the (unexpanded) command on any error (#2210 pattern
# of scripts/ci/deploy-eks.sh); BASH_COMMAND is source text, so a secret value is never printed.
prod_err_trap() {
  # shellcheck disable=SC2064  # $1 expands now (script name); the rest at trap time
  trap "printf '\\033[1;31m ✗\\033[0m $1:%s exited %s: %s\\n' \"\$LINENO\" \"\$?\" \"\$BASH_COMMAND\" >&2" ERR
}

die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\033[1;34m ▸\033[0m %s\n' "$*"; }

prod_require_context() {
  [ -n "${PROD_KUBE_CONTEXT:-}" ] \
    || die "PROD_KUBE_CONTEXT is required (the prod kubeconfig context; the current context is never used)"
}

kube() { kubectl --context "$PROD_KUBE_CONTEXT" "$@"; }

# prod_tools_check [--crane] — kubectl + helm >= 4 (rollback uses --force-conflicts) [+ crane]
# on PATH. Prints one line per problem and returns 1; silent + 0 when all are there. On
# prod-jump a NON-login shell finds helm v3 and no crane (#2327 H-31): the hint names the fix
# instead of letting a later step fail on an unknown flag.
PROD_TOOLS_HINT="on prod-jump run through a login shell: ssh prod-jump 'bash -lc \"<command>\"'"
prod_tools_check() {
  local rc=0 ver
  command -v kubectl >/dev/null 2>&1 || { echo "kubectl not on PATH ($PROD_TOOLS_HINT)"; rc=1; }
  ver="$(helm version --template '{{.Version}}' 2>/dev/null || true)"
  case "$ver" in
    v[4-9].*|v[1-9][0-9].*) ;;
    *) echo "helm >= 4 required (got '${ver:-none}'; rollback uses --force-conflicts) — $PROD_TOOLS_HINT"; rc=1 ;;
  esac
  if [ "${1:-}" = --crane ] && ! command -v crane >/dev/null 2>&1; then
    echo "crane not on PATH (go-containerregistry v0.22.1) — $PROD_TOOLS_HINT"; rc=1
  fi
  return "$rc"
}

# prod_require_tools [--crane] — prod_tools_check or die (first thing of every --apply).
prod_require_tools() {
  local problems
  problems="$(prod_tools_check "$@")" || die "$(printf '%s' "$problems" | tr '\n' ';')"
}

# prod_ecr_scan_counts <image> <digest> — "<scan status>\t<CRITICAL count>" of
# <PROD_ECR_PREFIX>/<image>@<digest> (read-only describe-image-scan-findings; PROD_AWS_PROFILE
# optional). By DIGEST, the one deploy-prod pins, so a tag re-pushed between the scan and the
# rollout cannot swap the image (#2327 H-12). Status is COMPLETE (basic scanning) or ACTIVE
# (enhanced scanning keeps re-scanning) — both carry findings. Returns 1 with the reason on
# stderr when the result cannot be read (no permission, never scanned, no aws CLI).
prod_ecr_scan_counts() {
  local host="${PROD_ECR_PREFIX%%/*}" path="${PROD_ECR_PREFIX#*/}" region out
  region="$(printf '%s' "$host" | sed -nE 's/^[0-9]{12}\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com$/\1/p')"
  [ -n "$region" ] || { echo "PROD_ECR_PREFIX has no ECR region" >&2; return 1; }
  [ -n "${2:-}" ] || { echo "no resolved digest for $1" >&2; return 1; }
  command -v aws >/dev/null 2>&1 || { echo "aws CLI not on PATH" >&2; return 1; }
  out="$(aws ecr describe-image-scan-findings ${PROD_AWS_PROFILE:+--profile "$PROD_AWS_PROFILE"} \
    --region "$region" --repository-name "$path/$1" --image-id "imageDigest=$2" \
    --query '[imageScanStatus.status, imageScanFindings.findingSeverityCounts.CRITICAL]' \
    --output text 2>&1)" || { printf '%s\n' "$out" | head -n 1 >&2; return 1; }
  printf '%s' "$out" | head -n 1
}

# prod_ecr_critical_findings <image> <digest> — one line per CRITICAL finding of that image
# ("<CVE id> <package> <version>", enhanced scanning; basic scanning gives the CVE id only), so a
# blocked release names what to fix instead of a bare count (#2844). Read-only, best effort: prints
# nothing and returns 1 when the findings cannot be read (the caller still fails on the count).
prod_ecr_critical_findings() {
  local host="${PROD_ECR_PREFIX%%/*}" path="${PROD_ECR_PREFIX#*/}" region
  region="$(printf '%s' "$host" | sed -nE 's/^[0-9]{12}\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com$/\1/p')"
  [ -n "$region" ] && [ -n "${2:-}" ] || return 1
  aws ecr describe-image-scan-findings ${PROD_AWS_PROFILE:+--profile "$PROD_AWS_PROFILE"} \
    --region "$region" --repository-name "$path/$1" --image-id "imageDigest=$2" \
    --query 'imageScanFindings.[enhancedFindings[?severity==`CRITICAL`].[packageVulnerabilityDetails.vulnerabilityId, packageVulnerabilityDetails.vulnerablePackages[0].name, packageVulnerabilityDetails.vulnerablePackages[0].version], findings[?severity==`CRITICAL`].[name]]' \
    --output text 2>/dev/null | grep -v '^None$' | sort -u
}

# prod_context_guard — refuse unless PROD_KUBE_CONTEXT resolves to the prod cluster. Reads the
# local kubeconfig only (config view --minify); no API call happens before this passes.
prod_context_guard() {
  local info cluster server
  prod_require_context
  if printf '%s' "$PROD_CLUSTER_NAME" | grep -Eiq "$PROD_DEV_CLUSTER_RE"; then
    die "PROD_CLUSTER_NAME '$PROD_CLUSTER_NAME' looks like a non-prod cluster"
  fi
  info="$(kubectl config view --minify --context "$PROD_KUBE_CONTEXT" \
    -o jsonpath='{.contexts[0].context.cluster}{"\t"}{.clusters[0].cluster.server}' 2>/dev/null)" \
    || die "kube context '$PROD_KUBE_CONTEXT' not found in the kubeconfig"
  cluster="${info%%$'\t'*}"; server="${info#*$'\t'}"
  [ -n "$cluster$server" ] || die "kube context '$PROD_KUBE_CONTEXT' resolves to no cluster"
  if printf '%s\n%s\n%s\n' "$PROD_KUBE_CONTEXT" "$cluster" "$server" | grep -Eiq "$PROD_DEV_CLUSTER_RE"; then
    die "REFUSED: context '$PROD_KUBE_CONTEXT' → cluster '$cluster' ($server) looks like a non-prod cluster"
  fi
  case "$cluster $server" in
    *"$PROD_CLUSTER_NAME"*) ;;
    *) die "REFUSED: context '$PROD_KUBE_CONTEXT' → cluster '$cluster' ($server) is not $PROD_CLUSTER_NAME" ;;
  esac
  printf 'context %s → %s\n' "$PROD_KUBE_CONTEXT" "$cluster"
}

# prod_release_namespace <chart> — the release namespace helm-args.sh puts after -n.
prod_release_namespace() { _ha_ns "$1"; }

# prod_namespaces — unique release namespaces, in deploy order.
prod_namespaces() {
  local c ns out=" "
  for c in $HELM_ARGS_CHARTS; do
    ns="$(prod_release_namespace "$c")"
    case "$out" in *" $ns "*) ;; *) out="$out$ns " ;; esac
  done
  echo $out
}

# prod_eso_charts — charts that ship an ExternalSecret template, in deploy order.
prod_eso_charts() {
  local c out=""
  for c in $HELM_ARGS_CHARTS; do
    [ -f "$(helm_args_chart_dir "$c")/$PROD_ESO_TEMPLATE" ] && out="$out${out:+ }$c"
  done
  echo "$out"
}

# prod_hook_config_charts — charts with a pre-install hook that envFroms a ConfigMap AND a
# PROD_HOOK_CONFIG_TEMPLATE, in deploy order (detected from the chart, not a hand list).
prod_hook_config_charts() {
  local c f out=""
  for c in $HELM_ARGS_CHARTS; do
    [ -f "$(helm_args_chart_dir "$c")/$PROD_HOOK_CONFIG_TEMPLATE" ] || continue
    for f in "$(helm_args_chart_dir "$c")"/templates/*.yaml; do
      if grep -Eq '"helm\.sh/hook":.*pre-install' "$f" && grep -q 'configMapRef' "$f"; then
        out="$out${out:+ }$c"; break
      fi
    done
  done
  echo "$out"
}

# prod_render_eso <chart> <outfile> — `helm template` (local, the helm-args.sh argv) limited to
# the ExternalSecret template. Fails loud when the template renders nothing.
prod_render_eso() {
  helm_command template "$1" || return 1
  helm "${HELM_CMD[@]}" --show-only "$PROD_ESO_TEMPLATE" > "$2"
}

# prod_store_refs <rendered.yaml…> — unique "<kind> <name> <namespace-of-the-ExternalSecret>".
prod_store_refs() {
  awk '
    /^---/ { ns = "" }
    /^  namespace:/ { ns = $2 }
    /^ *secretStoreRef:/ { match($0, /^ */); ind = RLENGTH; inref = 1; k = ""; n = ""; next }
    inref {
      match($0, /^ */)
      if (RLENGTH <= ind || $0 ~ /^ *$/) { inref = 0; print k, n, ns }
      else if ($1 == "kind:") k = $2
      else if ($1 == "name:") n = $2
    }
    END { if (inref) print k, n, ns }
  ' "$@" | tr -d "\"'" | sort -u
}
