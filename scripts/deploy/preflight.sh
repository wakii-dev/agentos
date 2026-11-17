#!/usr/bin/env bash
# preflight.sh — AgentOS v3 prod preflight (spec docs/specs/prod-readiness.html R-7 / T-8b).
#
# Checks, in order, and prints a PASS/FAIL checklist (exit 1 when any check fails):
#   context    PROD_KUBE_CONTEXT resolves (kubeconfig only) to $PROD_CLUSTER_NAME and to nothing
#              that looks like dev/nonprod/agentops — checked FIRST, before any API call; a
#              refusal stops here.
#   env        the helm-args.sh env contract (the validation the render and the deploy use).
#   tools      kubectl, helm >= 4 (rollback uses --force-conflicts), crane unless --skip-images.
#   namespace  every release namespace (agentos, agentos-external) exists.
#   crd        externalsecrets.external-secrets.io is installed.
#   store      every SecretStore/ClusterSecretStore the rendered ExternalSecrets reference is Ready
#              (names read from the chart render, never guessed).
#   storage    exactly one default StorageClass, not the in-tree gp2 (kubernetes.io/aws-ebs).
#   istio      external gateway pods Running (istio-system, istio=external-gateway — the selector
#              the charts' NetworkPolicy admits in values-prod-eks.yaml).
#   images     every image of the rendered manifests exists in the prod ECR: `crane digest`
#              (read-only; needs a crane login to the prod ECR). --skip-images skips it — the
#              deploy does when PROMOTE=1, since promote-images.sh --apply verifies every digest.
#
# Usage: scripts/deploy/preflight.sh [--skip-images]
# Env:   PROD_KUBE_CONTEXT (required), PROD_CLUSTER_NAME (default han1a-prod-agentos),
#        the helm-args.sh contract (scripts/deploy/lib/helm-args.sh), PREFLIGHT_SKIP_IMAGES=1.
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
check() {  # <name> <PASS|FAIL> <detail>
  ROWS="$ROWS$(printf '%-4s  %-10s %s' "$2" "$1" "$3")
"
  [ "$2" = PASS ] || FAILED=1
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
command -v kubectl >/dev/null 2>&1 || { check tools FAIL "kubectl not on PATH"; report; }
helm_ver="$(helm version --template '{{.Version}}' 2>/dev/null || true)"
case "$helm_ver" in
  v[4-9].*|v[1-9][0-9].*) check tools PASS "helm $helm_ver" ;;
  *) check tools FAIL "helm >= 4 required (got '${helm_ver:-none}'): rollback uses --force-conflicts" ;;
esac
if [ "$SKIP_IMAGES" != 1 ] && ! command -v crane >/dev/null 2>&1; then
  check tools FAIL "crane not on PATH (go-containerregistry v0.22.1) — or pass --skip-images"
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/agentos-preflight.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# 4. namespaces
for ns in $(prod_namespaces); do
  if kube get namespace "$ns" -o name >/dev/null 2>&1; then
    check namespace PASS "$ns"
  else
    check namespace FAIL "$ns missing — create: kubectl --context $PROD_KUBE_CONTEXT create namespace $ns"
  fi
done

# 5. ESO CRD
if kube get crd externalsecrets.external-secrets.io -o name >/dev/null 2>&1; then
  check crd PASS "externalsecrets.external-secrets.io"
else
  check crd FAIL "externalsecrets.external-secrets.io missing — install External Secrets Operator"
fi

# 6. secret stores referenced by the rendered ExternalSecrets (render is local helm template)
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

# 7. default StorageClass, not in-tree gp2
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

# 8. istio external gateway
gw="$(kube get pods -n istio-system -l istio=external-gateway \
  --field-selector=status.phase=Running -o name 2>/dev/null | grep -c . || true)"
if [ "${gw:-0}" -gt 0 ]; then check istio PASS "$gw external-gateway pod(s) Running"
else check istio FAIL "no Running pod istio=external-gateway in istio-system"; fi

# 9. images in prod ECR (read-only)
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
    else check images FAIL "$img not readable in prod ECR (promote-images.sh --apply / crane auth login)"; fi
  done
fi

report
