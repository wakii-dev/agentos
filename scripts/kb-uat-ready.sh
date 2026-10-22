#!/usr/bin/env bash
# kb-uat-ready.sh — "ready for HR UAT" gate (spec kb-faq-admin-restore R-12 / T-15).
#
#   bash scripts/kb-uat-ready.sh --target kind|ci --commit <merge-sha> [options]
#
# Four checks, each printed as PASS / FAIL / NOT_CHECKABLE. Exit 0 only when ALL
# four PASS. NOT_CHECKABLE is never a pass: "could not measure" fails the gate.
#
#   1 images     api / worker / ui-v2 / bff run an image that CONTAINS --commit
#                (commit read from the image tag or the OCI revision label, then
#                `git merge-base --is-ancestor`; a tag with no commit, e.g. `:dev`
#                on kind, is NOT_CHECKABLE — the build is not traceable).
#   2 status     kb_document status distribution in v3 == v2 over the migrated rows
#                (reuses etl_v2.reconcile.status_distribution; operator exports
#                AGENTOS_DB_URL = v3 and AGENTOS_ETL_SOURCE_DB_URL = v2, read-only).
#   3 release    kb_release_check summary.json in --release-evidence DIR is READY on
#                this target and its faq-golden step PASSED (a skip does not count).
#                Produce it first (measure mode writes chat turns, so it is NOT run
#                from here):  python -m services.runtime.ai.eval.kb_release_check \
#                  --base-url <ingress>/api --faq-golden-run <scored-run> --out DIR
#   4 lane       read-only subset of the Playwright `kb-admin` lane through the
#                target ingress (worklist badges, quarantine tab, gate log, glossary
#                search: tests W4-W1 W4-W2 W4-W3 W4-D1 — they create nothing).
#                `--skip-lane` prints NOT_CHECKABLE.
#
# Read-only toward the target: kubectl get only, SELECT only (both DB sessions
# read_only), no release-check measurement, no writes. Never reads credential
# files: the operator exports DSNs / E2E_PASS / KUBECONFIG.
#
# Exit: 0 all PASS · 1 a check FAILED · 3 no FAIL but something NOT_CHECKABLE ·
#       2 bad arguments.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-$REPO_ROOT/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3 || true)"
HELPER="services.runtime.ai.eval.kb_uat_ready"
SERVICES="api worker ui-v2 bff"
LANE_GREP='W4-(W1|W2|W3|D1) '

usage() {
  cat <<'EOF'
Usage: bash scripts/kb-uat-ready.sh --target kind|ci --commit SHA [options]

Required
  --target kind|ci          kind: context kind-agentos, https://agentos.test:8443
                            ci:   KUBECONFIG exported by the operator, https://ci-agentos.frt.vn
  --commit SHA              merge commit the running images must contain

Options
  --release-evidence DIR    dir holding kb_release_check summary.json (check 3)
  --faq-golden-run DIR      scored FAQ golden run the summary must have graded (check 3)
  --base-url URL            override the target ingress origin (no /api suffix)
  --context NAME            kube context (kind default kind-agentos; ci default = current)
  --namespace NS            app namespace (default agentos)
  --skip-lane               do not run the Playwright subset (check 4 = NOT_CHECKABLE)
  -h, --help                this help

Environment (exported by the operator, never read from files here)
  AGENTOS_DB_URL            v3 DSN (check 2)          AGENTOS_ETL_SOURCE_DB_URL  v2 DSN (check 2)
  KUBECONFIG                CI cluster (check 1, --target ci)
  E2E_PASS / E2E_LEAD_USER  login for the Playwright subset (check 4)
  PYTHON                    interpreter (default .venv/bin/python)

Exit 0 only when all four checks PASS; NOT_CHECKABLE never counts as a pass.
EOF
}

TARGET="" COMMIT="" EVIDENCE="" FAQ_RUN="" BASE_URL="" KCTX="" NS="agentos" SKIP_LANE=0
for arg in "$@"; do case "$arg" in -h|--help) usage; exit 0 ;; esac; done
while [ $# -gt 0 ]; do
  case "$1" in
    --target) TARGET="${2:-}"; shift 2 ;;
    --commit) COMMIT="${2:-}"; shift 2 ;;
    --release-evidence) EVIDENCE="${2:-}"; shift 2 ;;
    --faq-golden-run) FAQ_RUN="${2:-}"; shift 2 ;;
    --base-url) BASE_URL="${2:-}"; shift 2 ;;
    --context) KCTX="${2:-}"; shift 2 ;;
    --namespace) NS="${2:-}"; shift 2 ;;
    --skip-lane) SKIP_LANE=1; shift ;;
    *) echo "unknown argument: $1 (see --help)" >&2; exit 2 ;;
  esac
done

case "$TARGET" in
  kind) KCTX="${KCTX:-kind-agentos}"; BASE_URL="${BASE_URL:-https://agentos.test:8443}" ;;
  ci)
    BASE_URL="${BASE_URL:-https://ci-agentos.frt.vn}"
    if [ -z "${KUBECONFIG:-}" ]; then
      echo "--target ci needs KUBECONFIG exported by the operator" >&2; exit 2
    fi ;;
  *) echo "--target must be kind or ci (see --help)" >&2; exit 2 ;;
esac
[ -n "$COMMIT" ] || { echo "--commit SHA is required (see --help)" >&2; exit 2; }
BASE_URL="${BASE_URL%/}"
HOST="$(printf '%s' "$BASE_URL" | sed -E 's#^[a-z]+://##; s#[:/].*$##')"
# v2 runs on this machine too: never touch anything named *agentops* (CLAUDE.md).
case "$KCTX$NS$HOST" in *agentops*) echo "refusing an *agentops* (v2) target" >&2; exit 2 ;; esac
[ -n "$PY" ] && [ -x "$PY" ] || { echo "python not found (set PYTHON to the repo venv)" >&2; exit 2; }

KUBECTL=(kubectl)
[ -n "$KCTX" ] && KUBECTL+=(--context "$KCTX")
KUBECTL+=(-n "$NS")

RESULTS=()   # "STATUS<TAB>check<TAB>detail"
record() { RESULTS+=("$1	$2	$3"); printf '%-13s %-22s %s\n' "$1" "$2" "$3"; }
status_of() { case "$1" in 0) echo PASS ;; 1) echo FAIL ;; *) echo NOT_CHECKABLE ;; esac; }

echo "kb-uat-ready · target=$TARGET host=$HOST ns=$NS context=${KCTX:-<current>} commit=$COMMIT"
echo

# ── 1. images contain the merge commit ──────────────────────────────────────
check_images() {
  local lines="" svc image rev ready
  if ! command -v kubectl >/dev/null 2>&1; then
    record NOT_CHECKABLE images "kubectl not installed"; return
  fi
  for svc in $SERVICES; do
    local dep="agentos-$svc" spec
    if ! spec="$("${KUBECTL[@]}" get deploy "$dep" -o jsonpath='{.spec.template.spec.containers[0].image}{"\t"}{.spec.replicas}{"\t"}{.status.updatedReplicas}{"\t"}{.status.readyReplicas}' 2>/dev/null)"; then
      lines+="$svc			1"$'\n'; continue
    fi
    image="$(printf '%s' "$spec" | cut -f1)"
    local want upd rdy; want="$(printf '%s' "$spec" | cut -f2)"
    upd="$(printf '%s' "$spec" | cut -f3)"; rdy="$(printf '%s' "$spec" | cut -f4)"
    ready=1; { [ "${upd:-0}" = "${want:-0}" ] && [ "${rdy:-0}" = "${want:-0}" ]; } || ready=0
    rev=""
    # The revision label is only readable where the image is local (kind builds).
    if [ "$TARGET" = kind ] && command -v docker >/dev/null 2>&1; then
      rev="$(docker image inspect "$image" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' 2>/dev/null || true)"
      [ "$rev" = "<no value>" ] && rev=""
    fi
    lines+="$svc	$image	$rev	$ready"$'\n'
  done
  local out code=0
  out="$(printf '%s' "$lines" | (cd "$REPO_ROOT" && "$PY" -m "$HELPER" images --commit "$COMMIT" --repo "$REPO_ROOT"))" || code=$?
  [ -n "$out" ] && printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$code" -eq 2 ]; then record NOT_CHECKABLE images "--commit $COMMIT unknown to local git (git fetch origin)"; return; fi
  record "$(status_of "$code")" images "$(printf '%s' "$SERVICES" | wc -w | tr -d ' ') deployments graded (details above)"
}

# ── 2. kb_document status distribution == v2 ────────────────────────────────
check_status() {
  local out code=0
  out="$(cd "$REPO_ROOT" && "$PY" -m "$HELPER" distribution 2>&1)" || code=$?
  record "$(status_of "$code")" status-distribution "$(printf '%s' "$out" | tail -1 | sed -E 's/^[A-Z_]+ +status-distribution +//')"
}

# ── 3. kb_release_check READY incl. faq-golden ──────────────────────────────
check_release() {
  if [ -z "$EVIDENCE" ]; then
    record NOT_CHECKABLE release-check "no --release-evidence DIR (run kb_release_check --base-url $BASE_URL/api --faq-golden-run <run> --out DIR first)"
    return
  fi
  local args=(release --summary "$EVIDENCE/summary.json" --expect-host "$HOST") out code=0
  [ -n "$FAQ_RUN" ] && args+=(--faq-golden-run "$FAQ_RUN")
  out="$(cd "$REPO_ROOT" && "$PY" -m "$HELPER" "${args[@]}" 2>&1)" || code=$?
  record "$(status_of "$code")" release-check "$(printf '%s' "$out" | tail -1 | sed -E 's/^[A-Z_]+ +release-check +//')"
}

# ── 4. read-only kb-admin Playwright subset through the ingress ─────────────
check_lane() {
  local ui="$REPO_ROOT/services/ui-v2"
  if [ "$SKIP_LANE" -eq 1 ]; then record NOT_CHECKABLE kb-admin-readonly "--skip-lane given"; return; fi
  if [ ! -x "$ui/node_modules/.bin/playwright" ]; then
    record NOT_CHECKABLE kb-admin-readonly "playwright not installed in services/ui-v2 (npm ci)"; return
  fi
  local log; log="$(mktemp -t kb-uat-ready-lane.XXXXXX)"
  local code=0
  (cd "$ui" && PLAYWRIGHT_BASE_URL="$BASE_URL" ./node_modules/.bin/playwright test \
      --project=kb-admin --grep "$LANE_GREP" --reporter=line) >"$log" 2>&1 || code=$?
  local summary; summary="$(grep -E '[0-9]+ (passed|failed|skipped|flaky)' "$log" | tr '\n' ' ' || true)"
  if [ "$code" -eq 0 ] && grep -qE '[0-9]+ passed' "$log" && ! grep -qE '[0-9]+ (failed|skipped)' "$log"; then
    record PASS kb-admin-readonly "${summary:-passed} (log $log)"
  else
    record FAIL kb-admin-readonly "exit $code · ${summary:-no result} (log $log)"
  fi
}

check_images
check_status
check_release
check_lane

echo
fails=0 gaps=0
for row in "${RESULTS[@]}"; do
  case "${row%%	*}" in FAIL) fails=$((fails + 1)) ;; NOT_CHECKABLE) gaps=$((gaps + 1)) ;; esac
done
if [ "$fails" -gt 0 ]; then
  echo "NOT READY for UAT — $fails FAIL, $gaps NOT_CHECKABLE (of ${#RESULTS[@]})"; exit 1
elif [ "$gaps" -gt 0 ]; then
  echo "NOT READY for UAT — $gaps check(s) NOT_CHECKABLE (never a pass)"; exit 3
fi
echo "READY for UAT — all ${#RESULTS[@]} checks PASS"
