#!/usr/bin/env bash
# rollback-prod.sh — AgentOS v3 prod rollback (spec docs/specs/prod-readiness.html R-7 / T-8b).
#
# `helm rollback <release> [revision]` for the chosen releases — default ALL, in REVERSE deploy
# order (HELM_ARGS_CHARTS of lib/helm-args.sh, the one release list; release = chart name).
#
#   !!! DATABASE MIGRATIONS ARE FORWARD-ONLY. A helm rollback reverts images/manifests, NOT the
#   !!! schema (the api migrate Job is a pre-upgrade hook; rollback does not undo it). The previous
#   !!! image must run on the migrated schema; if it cannot, restore the DB with the PITR runbook
#   !!! (docs/devops-deployment/prod-cutover-runbook.html) — never by hand-written down-migrations.
#
# --force-conflicts (Helm 4): deploy-prod.sh server-side-applies the ExternalSecrets with its own
# field manager before helm; rolling them back to the previous spec must win over that owner.
#
# Usage: scripts/deploy/rollback-prod.sh --plan|--apply [--release <name>]… [--revision <N>]
#   --plan       print the commands; NO cluster or helm call.
#   --apply      check the context is the prod cluster, show `helm history`, roll back.
#   --release    repeatable; default every release. --revision needs exactly one --release
#                (default: the previous revision).
# Env: PROD_KUBE_CONTEXT (required), PROD_CLUSTER_NAME, HELM_TIMEOUT (default 10m),
#      PROD_CHARTS (the charts of the deploy being rolled back — same value as deploy-prod.sh;
#      --apply refuses before the first rollback when a chosen release is not installed).
# Then: scripts/deploy/smoke-prod.sh.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
# shellcheck source=scripts/deploy/lib/prod-common.sh
. "$ROOT/scripts/deploy/lib/prod-common.sh"
prod_err_trap rollback-prod.sh

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }
MODE=""; RELEASES=""; REVISION=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --plan) MODE="${MODE:+conflict}${MODE:-plan}"; shift ;;
    --apply) MODE="${MODE:+conflict}${MODE:-apply}"; shift ;;
    --release) [ "$#" -ge 2 ] || die "--release needs a value"; RELEASES="$RELEASES $2"; shift 2 ;;
    --revision) [ "$#" -ge 2 ] || die "--revision needs a value"; REVISION="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done
case "$MODE" in plan|apply) ;; *) echo "pass exactly one of --plan | --apply" >&2; exit 2 ;; esac
HELM_TIMEOUT="${HELM_TIMEOUT:-10m}"
prod_require_context

for r in $RELEASES; do
  case " $HELM_ARGS_CHARTS " in *" $r "*) ;; *) die "unknown release '$r' (one of: $HELM_ARGS_CHARTS)" ;; esac
done
if [ -n "$REVISION" ]; then
  [[ "$REVISION" =~ ^[1-9][0-9]*$ ]] || die "--revision must be a positive integer"
  # shellcheck disable=SC2086
  set -- $RELEASES
  [ "$#" -eq 1 ] || die "--revision needs exactly one --release"
fi

# Reverse deploy order, filtered to the chosen releases.
ORDER=""
for c in $HELM_ARGS_CHARTS; do
  case " ${RELEASES:-$HELM_ARGS_CHARTS} " in *" $c "*) ORDER="$c${ORDER:+ $ORDER}" ;; esac
done

ROLLBACK_CMD=()
rollback_argv() {
  ROLLBACK_CMD=(rollback "$1")
  [ -z "$REVISION" ] || ROLLBACK_CMD+=("$REVISION")
  ROLLBACK_CMD+=(-n "$(prod_release_namespace "$1")" --kube-context "$PROD_KUBE_CONTEXT"
    --wait --timeout "$HELM_TIMEOUT" --force-conflicts)
}
loud_note() {
  cat >&2 <<'NOTE'
!!! DB migrations are forward-only: this rollback reverts images/manifests, NOT the schema.
!!! If the previous image cannot run on the migrated schema, restore with the PITR runbook
!!! (docs/devops-deployment/prod-cutover-runbook.html).
NOTE
}

if [ "$MODE" = plan ]; then
  echo "# rollback-prod plan — context $PROD_KUBE_CONTEXT (no cluster/helm call made)"
  loud_note
  for c in $ORDER; do
    rollback_argv "$c"
    printf 'ROLLBACK %s: helm' "$c"; printf ' %q' "${ROLLBACK_CMD[@]}"; printf '\n'
  done
  echo "THEN: scripts/deploy/smoke-prod.sh"
  exit 0
fi

ctx="$(prod_context_guard)" || exit 1   # first: a refused context runs nothing else
prod_require_tools
say "$ctx"
loud_note
# Every chosen release must exist BEFORE the first rollback: a missing one half-way (a chart the
# deploy left out with PROD_CHARTS) would leave the later releases un-rolled.
missing=""
for c in $ORDER; do
  helm status "$c" -n "$(prod_release_namespace "$c")" --kube-context "$PROD_KUBE_CONTEXT" \
    >/dev/null 2>&1 || missing="$missing${missing:+ }$c"
done
[ -z "$missing" ] || die "not installed: $missing — nothing was rolled back. Set PROD_CHARTS to the charts of the deploy (or pass --release)"
for c in $ORDER; do
  ns="$(prod_release_namespace "$c")"
  say "history $c"
  helm history "$c" -n "$ns" --kube-context "$PROD_KUBE_CONTEXT" --max 5
  rollback_argv "$c"
  say "rollback $c${REVISION:+ to revision $REVISION}"
  helm "${ROLLBACK_CMD[@]}"
done
loud_note
say "rollback done — run scripts/deploy/smoke-prod.sh"
