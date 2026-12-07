#!/usr/bin/env bash
# deploy-prod.sh — AgentOS v3 prod deploy (spec docs/specs/prod-readiness.html R-7 / T-8b).
#
# Steps (in this order; the first failure stops the run):
#   1 preflight   scripts/deploy/preflight.sh (context = prod cluster, ns, CRD, store, storage,
#                 istio, images, ECR scan). Images reach the prod ECR BEFORE this script, by the
#                 relay (scripts/data/relay_import.py --images on the prod jump, spec
#                 prod-data-relay) — prod never reads the dev ECR; preflight checks them.
#                 Before it, the image pin (#2327 H-12): unless PROD_IMAGE_DIGESTS is given,
#                 `crane digest` of every app image at IMAGE_TAG (lib/helm-args.sh
#                 helm_args_resolve_digests), read ONCE; preflight scans those digests and every
#                 helm call below renders <image>:<tag>@<digest>, so a re-pushed tag cannot
#                 change what runs.
#   2 eso-apply   for every chart with templates/externalsecret.yaml: render it with the SAME
#                 argv as the helm upgrade (lib/helm-args.sh helm_command template + --show-only),
#                 stamp the Helm ownership label/annotations (app.kubernetes.io/managed-by=Helm,
#                 meta.helm.sh/release-name=<release>, meta.helm.sh/release-namespace=<ns>) with
#                 `kubectl label/annotate --local` (no API call), then server-side apply. Helm
#                 adopts them on the first install, so the migrate pre-install hook already sees
#                 {release}-secret. All charts first: api reads the bff/edge Secrets (optional).
#                 Every apply names the release namespace (-n): a manifest without
#                 metadata.namespace must not fall into the kube context's namespace.
#                 --force-conflicts: this render is exactly what helm applies next, so it must
#                 win over helm's own field ownership from the previous release.
#                 Same for the ConfigMap a pre-install hook envFroms (lib/prod-common.sh
#                 prod_hook_config_charts: agentos-api {release}-config for the migrate Job) —
#                 on a FIRST install Helm creates it only AFTER pre-install hooks, so without
#                 this the hook pod waits in CreateContainerConfigError until --timeout. On an
#                 upgrade the hook also runs with the NEW config instead of the previous one.
#                 Then CONVERGE each applied object (lib/converge_patch.py, #2723): a JSON patch
#                 sets every content field (ExternalSecret spec, ConfigMap data) to the render.
#                 Server-side apply keeps a map key that helm still co-owns, so a key a deploy
#                 DROPS would stay (and an ExternalSecret template naming a value nothing reads
#                 any more never syncs — step 3 would block before helm could clean it up).
#   3 eso-wait    every applied ExternalSecret Ready=True (SecretSynced) within ESO_WAIT_TIMEOUT;
#                 on timeout the not-Ready ones are listed with their reason, their Ready
#                 message and their last Warning events (names and errors, never a value).
#   4 helm        `helm upgrade --install` per chart in HELM_ARGS_CHARTS order (api first: its
#                 migrate hook), argv = helm_command upgrade + --kube-context --server-side=true
#                 --force-conflicts (helm takes over the fields step 2 applied) --wait --timeout.
#   5 smoke       scripts/deploy/smoke-prod.sh
#
# No --atomic / --rollback-on-failure, deliberately: (a) the api migrate Job is a pre-upgrade
# hook and migrations are forward-only — an automatic rollback would put the previous image on
# the migrated schema without a human decision; (b) a failed FIRST install with atomic is an
# uninstall, which deletes the adopted ExternalSecrets and (ownerReference) their Secrets, which
# other releases read; (c) the failed migrate Job is kept for debugging (hook-delete-policy) and
# must not be swept away by a rollback. On failure the run stops, names the release and prints
# the rollback-prod.sh command for the operator to decide.
#
# Usage: scripts/deploy/deploy-prod.sh --plan | --apply
#   --plan   print every step and the exact helm/kubectl argv; NO cluster, registry or helm call.
#   --apply  run it. kubectl/helm output is logged under RUN_DIR (never a secret value: Secrets
#            are created by ESO in-cluster, nothing here reads them).
# Env: PROD_KUBE_CONTEXT (required), PROD_CLUSTER_NAME, the helm-args.sh contract,
#      HELM_TIMEOUT (default 10m), ESO_WAIT_TIMEOUT seconds (default 300),
#      RUN_DIR (default $TMPDIR/agentos-deploy-prod-<UTC timestamp>).
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
# shellcheck source=scripts/deploy/lib/prod-common.sh
. "$ROOT/scripts/deploy/lib/prod-common.sh"
prod_err_trap deploy-prod.sh

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }
MODE=""
for arg in "$@"; do
  case "$arg" in
    --plan) MODE="${MODE:+conflict}${MODE:-plan}" ;;
    --apply) MODE="${MODE:+conflict}${MODE:-apply}" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done
case "$MODE" in plan|apply) ;; *) echo "pass exactly one of --plan | --apply" >&2; exit 2 ;; esac

HELM_TIMEOUT="${HELM_TIMEOUT:-10m}"
ESO_WAIT_TIMEOUT="${ESO_WAIT_TIMEOUT:-300}"
[[ "$ESO_WAIT_TIMEOUT" =~ ^[0-9]+$ ]] || die "ESO_WAIT_TIMEOUT must be seconds"
RUN_DIR="${RUN_DIR:-${TMPDIR:-/tmp}/agentos-deploy-prod-$(date -u +%Y%m%dT%H%M%SZ)}"

prod_require_context
# shellcheck disable=SC2086  # the chart list is a word list by design
helm_args_check $HELM_ARGS_CHARTS || die "env contract invalid (see above) — nothing was run"
ESO_CHARTS="$(prod_eso_charts)"
HOOK_CONFIG_CHARTS="$(prod_hook_config_charts)"

q() { printf ' %q' "$@"; }                 # shell-quoted argv for the plan
ns_of() { prod_release_namespace "$1"; }
upgrade_argv() {                           # fills HELM_CMD with the full upgrade argv
  helm_command upgrade "$1" || return 1
  # --server-side=true --force-conflicts: step 2 applied the ExternalSecrets with its own field
  # manager and the API server filled in the CRD defaults (remoteRef.conversionStrategy …), so
  # helm's apply of the same render differs on .spec.data and conflicts unless it may take the
  # fields over (first prod install 2026-11-18). Helm is the owner from here on.
  HELM_CMD+=(--kube-context "$PROD_KUBE_CONTEXT" --server-side=true --force-conflicts
    --wait --timeout "$HELM_TIMEOUT")
}
prereq_render_argv() {                     # <chart> <template>
  helm_command template "$1" || return 1
  HELM_CMD+=(--show-only "$2")
}
owner_label_argv() { echo "label --local -f - app.kubernetes.io/managed-by=Helm -o json"; }
owner_annotate_argv() {
  echo "annotate --local -f - meta.helm.sh/release-name=$1 meta.helm.sh/release-namespace=$(ns_of "$1") -o json"
}

# ---- --plan: text only ---------------------------------------------------------------------
if [ "$MODE" = plan ]; then
  echo "# deploy-prod plan — context $PROD_KUBE_CONTEXT, tag $IMAGE_TAG (no cluster/registry/helm call made)"
  helm_args_notes
  echo "STEP 1 preflight"
  if [ -n "${PROD_IMAGE_DIGESTS:-}" ]; then
    echo "  pin: PROD_IMAGE_DIGESTS as given ($PROD_IMAGE_DIGESTS)"
  else
    for img in $(helm_args_images); do
      echo "  pin: crane digest $PROD_ECR_PREFIX/$img:$IMAGE_TAG → PROD_IMAGE_DIGESTS ($img=<digest>)"
    done
  fi
  echo "  run: scripts/deploy/preflight.sh"
  echo "STEP 2 eso-apply"
  plan_prereq() {                          # <label> <chart> <template> <file stem>
    prereq_render_argv "$2" "$3"
    echo "  $1 $2"
    echo "    render:$(q helm "${HELM_CMD[@]}") > $RUN_DIR/eso/$4.yaml"
    echo "    owner: kubectl --context $PROD_KUBE_CONTEXT $(owner_label_argv) | kubectl --context $PROD_KUBE_CONTEXT $(owner_annotate_argv "$2") > $RUN_DIR/eso/$4.json"
    echo "    apply: kubectl --context $PROD_KUBE_CONTEXT apply -n $(ns_of "$2") --server-side --force-conflicts --field-manager=$PROD_ESO_FIELD_MANAGER -f $RUN_DIR/eso/$4.json"
    echo "    converge: kubectl --context $PROD_KUBE_CONTEXT patch <each object> -n $(ns_of "$2") --type=json --patch-file $RUN_DIR/eso/$4.<n>.patch.json  # content = the render"
  }
  for c in $ESO_CHARTS; do plan_prereq ESO "$c" "$PROD_ESO_TEMPLATE" "$c"; done
  for c in $HOOK_CONFIG_CHARTS; do plan_prereq HOOK-CONFIG "$c" "$PROD_HOOK_CONFIG_TEMPLATE" "$c.config"; done
  echo "STEP 3 eso-wait"
  echo "  every ExternalSecret of: $ESO_CHARTS → Ready=True within ${ESO_WAIT_TIMEOUT}s"
  echo "STEP 4 helm-upgrade"
  for c in $HELM_ARGS_CHARTS; do
    upgrade_argv "$c"
    echo "  HELM $c:$(q "${HELM_CMD[@]}")"
  done
  echo "STEP 5 smoke"
  echo "  run: scripts/deploy/smoke-prod.sh"
  exit 0
fi

# ---- --apply -------------------------------------------------------------------------------
prod_context_guard >/dev/null || exit 1   # first: a refused context runs nothing else
prod_require_tools --crane
command -v python3 >/dev/null 2>&1 || die "python3 not on PATH (step 2 converge, smoke probes; stdlib only)"
mkdir -p "$RUN_DIR/eso"
say "run dir: $RUN_DIR"
helm_args_notes | tee "$RUN_DIR/notes.log"

say "STEP 1 preflight"
# Pin first, so preflight scans the very digests every helm call below renders (#2327 H-12).
if [ -z "${PROD_IMAGE_DIGESTS:-}" ]; then
  helm_args_resolve_digests || die "image pin failed — nothing was applied"
fi
# shellcheck disable=SC2086  # the chart list is a word list by design
helm_args_check $HELM_ARGS_CHARTS || die "image pin incomplete (see above) — nothing was applied"
say "images pinned: $PROD_IMAGE_DIGESTS" | tee "$RUN_DIR/image-pin.log"
"$ROOT/scripts/deploy/preflight.sh" 2>&1 | tee "$RUN_DIR/preflight.log"

say "STEP 2 eso-apply"
stamp_prereq() {                           # <chart> <template> <file stem>
  prereq_render_argv "$1" "$2"
  helm "${HELM_CMD[@]}" > "$RUN_DIR/eso/$3.yaml"
  # shellcheck disable=SC2046  # argv words from the helpers above, no user input
  kube $(owner_label_argv) < "$RUN_DIR/eso/$3.yaml" \
    | kube $(owner_annotate_argv "$1") > "$RUN_DIR/eso/$3.json"
  [ -s "$RUN_DIR/eso/$3.json" ] || die "$1: nothing rendered from $2"
}
# render + stamp ALL before applying any (a render error applies nothing)
for c in $ESO_CHARTS; do stamp_prereq "$c" "$PROD_ESO_TEMPLATE" "$c"; done
for c in $HOOK_CONFIG_CHARTS; do stamp_prereq "$c" "$PROD_HOOK_CONFIG_TEMPLATE" "$c.config"; done
ESO_EXPECTED="$(for c in $ESO_CHARTS; do cat "$RUN_DIR/eso/$c.json"; done \
  | grep -c '"kind": "ExternalSecret"' || true)"
[ "$ESO_EXPECTED" -gt 0 ] || die "no ExternalSecret rendered at all"
# -n <release namespace>, always: a rendered manifest without metadata.namespace (the chart's
# ConfigMap) would otherwise land in the kube context's namespace, where the hook never sees it.
apply_prereq() {                           # <chart> <file stem>
  kube apply -n "$(ns_of "$1")" --server-side --force-conflicts \
    --field-manager="$PROD_ESO_FIELD_MANAGER" -f "$RUN_DIR/eso/$2.json" 2>&1 | tee -a "$RUN_DIR/eso-apply.log"
}
# Content = the render, exactly: the apply above cannot remove a map key helm co-owns (#2723).
converge_prereq() {                        # <chart> <file stem>
  python3 -I "$ROOT/scripts/deploy/lib/converge_patch.py" "$RUN_DIR/eso/$2.json" "$RUN_DIR/eso" \
    > "$RUN_DIR/eso/$2.converge" || die "$1: cannot build the converge patch for $2.json"
  local res name patch
  while IFS=$'\t' read -r res name patch; do
    kube patch "$res" "$name" -n "$(ns_of "$1")" --type=json --patch-file "$patch" 2>&1 \
      | tee -a "$RUN_DIR/eso-apply.log"
  done < "$RUN_DIR/eso/$2.converge"
}
for c in $ESO_CHARTS; do apply_prereq "$c" "$c"; converge_prereq "$c" "$c"; done
for c in $HOOK_CONFIG_CHARTS; do apply_prereq "$c" "$c.config"; converge_prereq "$c" "$c.config"; done

eso_explain() {                            # <namespace> <name>: why it is not Ready (best effort)
  local res="externalsecret.external-secrets.io"
  echo "--- $1/$2"
  kube get "$res" "$2" -n "$1" \
    -o 'jsonpath={.status.conditions[?(@.type=="Ready")].message}{"\n"}' 2>&1 || true
  kube get events -n "$1" --no-headers \
    --field-selector "involvedObject.kind=ExternalSecret,involvedObject.name=$2,type=Warning" \
    -o 'custom-columns=LAST:.lastTimestamp,REASON:.reason,MESSAGE:.message' 2>&1 | tail -n 5 || true
}

say "STEP 3 eso-wait (${ESO_WAIT_TIMEOUT}s)"
deadline=$(( $(date +%s) + ESO_WAIT_TIMEOUT ))
while :; do
  : > "$RUN_DIR/eso-status"
  for c in $ESO_CHARTS; do
    kube get -f "$RUN_DIR/eso/$c.json" -n "$(ns_of "$c")" --no-headers \
      -o 'custom-columns=NS:.metadata.namespace,NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,REASON:.status.conditions[?(@.type=="Ready")].reason' \
      >> "$RUN_DIR/eso-status" 2>>"$RUN_DIR/eso-wait.log" || true
  done
  not_ready="$(awk '$3 != "True"' "$RUN_DIR/eso-status")"
  seen="$(grep -c . "$RUN_DIR/eso-status" || true)"
  if [ "$seen" -eq "$ESO_EXPECTED" ] && [ -z "$not_ready" ]; then
    say "all $ESO_EXPECTED ExternalSecrets Ready"
    break
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "ExternalSecrets not Ready after ${ESO_WAIT_TIMEOUT}s ($seen of $ESO_EXPECTED readable; NAMESPACE NAME READY REASON):" >&2
    printf '%s\n' "${not_ready:-<none listed — see $RUN_DIR/eso-wait.log>}" >&2
    printf '%s\n' "$not_ready" | while read -r ns name _; do
      [ -z "$name" ] || eso_explain "$ns" "$name"
    done 2>&1 | tee -a "$RUN_DIR/eso-wait.log" >&2
    die "eso-wait failed — nothing was helm-upgraded"
  fi
  sleep 5
done

say "STEP 4 helm-upgrade"
for c in $HELM_ARGS_CHARTS; do
  upgrade_argv "$c"
  say "helm upgrade $c"
  if ! helm "${HELM_CMD[@]}" 2>&1 | tee "$RUN_DIR/helm-$c.log"; then
    echo "helm upgrade $c FAILED (log $RUN_DIR/helm-$c.log). Releases before it are upgraded;" >&2
    echo "later ones untouched. No automatic rollback (migrations are forward-only). Decide, then:" >&2
    echo "  scripts/deploy/rollback-prod.sh --plan --release $c" >&2
    exit 1
  fi
done

say "STEP 5 smoke"
"$ROOT/scripts/deploy/smoke-prod.sh" 2>&1 | tee "$RUN_DIR/smoke.log"
say "deploy-prod done (logs: $RUN_DIR)"
