#!/usr/bin/env bash
# preflight.sh — AgentOS v3 prod preflight (spec docs/specs/prod-readiness.html R-7 / T-8b).
#
# Checks, in order, and prints a PASS/FAIL checklist (exit 1 when any check fails):
#   context    PROD_KUBE_CONTEXT resolves (kubeconfig only) to $PROD_CLUSTER_NAME and to nothing
#              that looks like dev/nonprod/agentops — checked FIRST, before any API call; a
#              refusal stops here.
#   env        the helm-args.sh env contract (the validation the render and the deploy use).
#   tools      kubectl, helm >= 4 (rollback uses --force-conflicts), crane unless --skip-images
#              (lib/prod-common.sh prod_tools_check: names `bash -lc` on prod-jump, #2327 H-31).
#   api        the API server answers (/readyz, bounded). The prod EKS API endpoint is private:
#              unreachable ⇒ stop here, naming prod-jump as the place to run preflight /
#              deploy-prod / smoke-prod (instead of every later call timing out on its own).
#   namespace  every release namespace (agentos, agentos-external) exists.
#   crd        externalsecrets.external-secrets.io is installed.
#   store      every SecretStore/ClusterSecretStore the rendered ExternalSecrets reference is Ready
#              (names read from the chart render, never guessed).
#   storage    exactly one default StorageClass, not the in-tree gp2 (kubernetes.io/aws-ebs).
#   istio      external gateway pods Running (istio-system, istio=external-gateway — the selector
#              the charts' NetworkPolicy admits in values-prod-eks.yaml).
#   gateway    the Gateway the public route binds to (PUBLIC_ROUTE_GATEWAY_REF, owned by DevOps;
#              the chart renders none in prod) exists and its servers' hosts serve PROD_HOST.
#   images     every image of the rendered manifests exists in the prod ECR: `crane digest`
#              (read-only; needs a crane login to the prod ECR). --skip-images skips it (images reach
#              prod ECR through relay_import.py --images, which verifies every digest).
#   scan       every app image of the run (helm_args_images) has 0 CRITICAL in the prod ECR scan
#              of its DIGEST (describe-image-scan-findings, PROD_AWS_PROFILE optional) — the digest
#              of PROD_IMAGE_DIGESTS (deploy-prod.sh --apply resolves it before preflight), else
#              `crane digest` of IMAGE_TAG: FAIL on any CRITICAL; WARN (does not block) when the
#              digest or the result cannot be read or the status is neither COMPLETE (basic) nor
#              ACTIVE (enhanced) — a gate only blocks on a result it actually read (#2327 H-12).
#
# Usage: scripts/deploy/preflight.sh [--skip-images]
# Env:   PROD_KUBE_CONTEXT (required), PROD_CLUSTER_NAME (default han1a-prod-agentos),
#        the helm-args.sh contract (scripts/deploy/lib/helm-args.sh), PREFLIGHT_SKIP_IMAGES=1,
#        PROD_AWS_PROFILE (optional, the scan read).
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
# shellcheck source=scripts/deploy/lib/prod-common.sh
. "$ROOT/scripts/deploy/lib/prod-common.sh"
prod_err_trap preflight.sh

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }
SKIP_IMAGES="${PREFLIGHT_SKIP_IMAGES:-0}"
for arg in "$@"; do
  case "$arg" in
    --skip-images) SKIP_IMAGES=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

ROWS=""; FAILED=0
check() {  # <name> <PASS|WARN|FAIL> <detail> — WARN is printed, never fails the run
  ROWS="$ROWS$(printf '%-4s  %-10s %s' "$2" "$1" "$3")
"
  case "$2" in PASS|WARN) ;; *) FAILED=1 ;; esac
}
report() {
  printf '\nPREFLIGHT CHECKLIST (context %s)\n' "${PROD_KUBE_CONTEXT:-?}"
  printf '%s' "$ROWS"
  if [ "$FAILED" -ne 0 ]; then echo " ✗ preflight FAILED" >&2; exit 1; fi
  echo " ✓ preflight PASS"
}

# 1. context — a refusal exits here: no API call ever reaches a wrong cluster.
ctx="$(prod_context_guard)" || exit 1
check context PASS "$ctx"

# 2. env contract (local)
# shellcheck disable=SC2086  # the chart list is a word list by design
if errs="$(helm_args_check $HELM_ARGS_CHARTS 2>&1)"; then
  check env PASS "helm-args.sh contract"
else
  check env FAIL "$(printf '%s' "$errs" | tr '\n' ';')"
  report
fi

# 3. tools (local)
if [ "$SKIP_IMAGES" = 1 ]; then tool_args=(); else tool_args=(--crane); fi
if problems="$(prod_tools_check ${tool_args[@]:+"${tool_args[@]}"})"; then
  check tools PASS "kubectl, helm $(helm version --template '{{.Version}}' 2>/dev/null)${tool_args[*]:+, crane}"
else
  check tools FAIL "$(printf '%s' "$problems" | tr '\n' ';')"
  command -v kubectl >/dev/null 2>&1 || report
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/agentos-preflight.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# 4. API server reachable — the first API call, bounded. /readyz is readable by any
# authenticated identity (system:public-info-viewer). A network-level failure means this host
# is outside the prod VPC; any other error (auth, RBAC) is printed as is.
PREFLIGHT_API_TIMEOUT=10s
if kube get --raw /readyz --request-timeout="$PREFLIGHT_API_TIMEOUT" >/dev/null 2>"$WORK/api.err"; then
  check api PASS "API server answers /readyz"
else
  api_err="$(cat "$WORK/api.err")"
  case "$api_err" in
    *"Unable to connect"*|*"dial tcp"*|*"i/o timeout"*|*"no such host"*|*"deadline exceeded"*|\
    *"Client.Timeout"*|*"TLS handshake timeout"*|*"connection refused"*|*"network is unreachable"*)
      check api FAIL "API server unreachable within $PREFLIGHT_API_TIMEOUT — the prod EKS API is private: run preflight / deploy-prod / smoke-prod on prod-jump ($(printf '%s' "$api_err" | head -n 1))" ;;
    *) check api FAIL "API server error: $(printf '%s' "$api_err" | tr '\n' ' ')" ;;
  esac
  report
fi

# 5. namespaces
for ns in $(prod_namespaces); do
  if kube get namespace "$ns" -o name >/dev/null 2>&1; then
    check namespace PASS "$ns"
  else
    check namespace FAIL "$ns missing — create: kubectl --context $PROD_KUBE_CONTEXT create namespace $ns"
  fi
done

# 6. ESO CRD
if kube get crd externalsecrets.external-secrets.io -o name >/dev/null 2>&1; then
  check crd PASS "externalsecrets.external-secrets.io"
else
  check crd FAIL "externalsecrets.external-secrets.io missing — install External Secrets Operator"
fi

# 7. secret stores referenced by the rendered ExternalSecrets (render is local helm template)
eso_files=""
for c in $(prod_eso_charts); do
  if prod_render_eso "$c" "$WORK/$c.eso.yaml" 2>"$WORK/$c.eso.err"; then
    eso_files="$eso_files $WORK/$c.eso.yaml"
  else
    check store FAIL "$c: ExternalSecret render failed: $(tr '\n' ' ' < "$WORK/$c.eso.err")"
  fi
done
if [ -n "$eso_files" ]; then
  # shellcheck disable=SC2086
  prod_store_refs $eso_files > "$WORK/stores"
  [ -s "$WORK/stores" ] || check store FAIL "no secretStoreRef in the rendered ExternalSecrets"
  while read -r kind name ns; do
    [ -n "$kind" ] || continue
    case "$kind" in
      ClusterSecretStore) ready="$(kube get clustersecretstore "$name" \
        -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || true)" ;;
      SecretStore) ready="$(kube get secretstore "$name" -n "$ns" \
        -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || true)" ;;
      *) ready="unknown kind" ;;
    esac
    if [ "$ready" = True ]; then check store PASS "$kind/$name Ready"
    else check store FAIL "$kind/$name not Ready (${ready:-absent})"; fi
  done < "$WORK/stores"
fi

# 8. default StorageClass, not in-tree gp2
sc="$(kube get storageclass -o jsonpath='{range .items[*]}{.metadata.annotations.storageclass\.kubernetes\.io/is-default-class}{"\t"}{.metadata.name}{"\t"}{.provisioner}{"\n"}{end}' 2>/dev/null || true)"
default_sc="$(printf '%s\n' "$sc" | awk -F'\t' '$1 == "true" { print $2 " " $3 }')"
case "$(printf '%s' "$default_sc" | grep -c . || true)" in
  0) check storage FAIL "no default StorageClass (want gp3 on ebs.csi.aws.com)" ;;
  1) case "$default_sc" in
       "gp2 "*|*" kubernetes.io/aws-ebs") check storage FAIL "default StorageClass is in-tree gp2: $default_sc" ;;
       *) check storage PASS "default $default_sc" ;;
     esac ;;
  *) check storage FAIL "more than one default StorageClass: $(printf '%s' "$default_sc" | tr '\n' ';')" ;;
esac

# 9. istio external gateway
gw="$(kube get pods -n istio-system -l istio=external-gateway \
  --field-selector=status.phase=Running -o name 2>/dev/null | grep -c . || true)"
if [ "${gw:-0}" -gt 0 ]; then check istio PASS "$gw external-gateway pod(s) Running"
else check istio FAIL "no Running pod istio=external-gateway in istio-system"; fi

# 10. the Gateway the public route binds to. Istio server host = [<namespace>/]<dnsName>: the
# namespace part must admit the route's namespace ("*" or that namespace; "." and any other
# namespace do not), the dnsName is PROD_HOST, "*" or a "*.<suffix>" PROD_HOST ends with.
gateway_serves_host() {  # <route-namespace> <host> <server host…>
  local ns="$1" host="$2" h pfx
  shift 2
  for h in "$@"; do
    case "$h" in
      */*) pfx="${h%%/*}"; h="${h#*/}"
           [ "$pfx" = "*" ] || [ "$pfx" = "$ns" ] || continue ;;
    esac
    case "$h" in
      "*"|"$host") return 0 ;;
      "*."*) case "$host" in *".${h#\*.}") return 0 ;; esac ;;
    esac
  done
  return 1
}
gw_ref="$PUBLIC_ROUTE_GATEWAY_REF"
route_ns="$(prod_release_namespace agentos-public-route)"
if kube get gateway.networking.istio.io "${gw_ref#*/}" -n "${gw_ref%%/*}" \
  -o jsonpath='{.spec.servers[*].hosts[*]}' >"$WORK/gateway.hosts" 2>"$WORK/gateway.err"; then
  gw_hosts="$(cat "$WORK/gateway.hosts")"
  set -f  # server hosts may be "*" — never glob them
  # shellcheck disable=SC2086  # the jsonpath output is a space-separated host list
  if gateway_serves_host "$route_ns" "$PROD_HOST" $gw_hosts; then
    check gateway PASS "Gateway $gw_ref serves $PROD_HOST"
  else
    check gateway FAIL "Gateway $gw_ref does not serve $PROD_HOST for namespace $route_ns (hosts: ${gw_hosts:-none}) — ask DevOps to add the host"
  fi
  set +f
elif grep -q NotFound "$WORK/gateway.err"; then
  check gateway FAIL "Gateway $gw_ref not found (PUBLIC_ROUTE_GATEWAY_REF) — the public route has nothing to bind to"
else
  check gateway FAIL "cannot read Gateway $gw_ref: $(tr '\n' ' ' < "$WORK/gateway.err")"
fi

# 11. images in prod ECR (read-only)
if [ "$SKIP_IMAGES" = 1 ]; then
  check images PASS "skipped (--skip-images)"
elif command -v crane >/dev/null 2>&1; then
  : > "$WORK/all.yaml"
  for c in $HELM_ARGS_CHARTS; do
    helm_command template "$c"
    helm "${HELM_CMD[@]}" >> "$WORK/all.yaml"
  done
  for img in $(sed -nE 's/^[[:space:]-]*image:[[:space:]]*"?([^"[:space:]]+)"?.*$/\1/p' "$WORK/all.yaml" | sort -u); do
    if d="$(crane digest "$img" 2>/dev/null)" && [ -n "$d" ]; then check images PASS "$img"
    else check images FAIL "$img not readable in prod ECR (relay_import.py --images / crane auth login)"; fi
  done
fi


# 12. CRITICAL findings of the ECR scan (read-only). Blocks only on a result it read.
for img in $(helm_args_images); do
  digest="$(_ha_digest_of "$img")"
  if [ -z "$digest" ] && [ "$SKIP_IMAGES" != 1 ] && command -v crane >/dev/null 2>&1; then
    digest="$(crane digest "$PROD_ECR_PREFIX/$img:$IMAGE_TAG" 2>/dev/null || true)"
  fi
  if scan="$(prod_ecr_scan_counts "$img" "$digest" 2>"$WORK/scan.err")"; then
    status="${scan%%$'\t'*}"; crit="${scan#*$'\t'}"
    case "$crit" in None|"") crit=0 ;; esac
    if [ "$status" != COMPLETE ] && [ "$status" != ACTIVE ]; then
      check scan WARN "$img:$IMAGE_TAG scan status ${status:-unknown} — not gated"
    elif ! [[ "$crit" =~ ^[0-9]+$ ]]; then
      check scan WARN "$img:$IMAGE_TAG unreadable CRITICAL count '$crit' — not gated"
    elif [ "$crit" -gt 0 ]; then
      prod_ecr_critical_findings "$img" "$digest" | sed 's/^/    CRITICAL /' >&2 || true
      check scan FAIL "$img:$IMAGE_TAG@$digest has $crit CRITICAL finding(s) in the ECR scan"
    else
      check scan PASS "$img:$IMAGE_TAG@$digest 0 CRITICAL ($status)"
    fi
  else
    check scan WARN "$img:$IMAGE_TAG scan not readable ($(tr '\n' ' ' < "$WORK/scan.err")) — not gated"
  fi
done

report
