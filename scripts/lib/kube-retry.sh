# shellcheck shell=bash
# kubectl with retry on TRANSIENT transport errors — for read-only verbs only (spec dev-env-eks).
#
# Why: from the developer Mac the EKS API endpoint drops a TLS handshake now and then
# (measured 2026-10-30: two install-all runs died on one `kubectl get secret` out of ~15 in a
# row, 12/12 clean right after). Writes are NOT retried here: a write whose response was lost
# may have landed, and stdin (`apply -f -`, `exec -i`) cannot be replayed — those stay
# fail-loud. Anything that is not a transport error (NotFound, Forbidden, …) fails at once.
#
# usage: kube_run <context> <kubectl args…>   (bash 3.2-safe; stderr of the last try is kept)

KUBE_RETRY_ATTEMPTS="${KUBE_RETRY_ATTEMPTS:-4}"
_KUBE_TRANSIENT='TLS handshake timeout|i/o timeout|connection reset by peer|connection refused|Unable to connect to the server|EOF$|net/http: request canceled|http2: client connection lost|context deadline exceeded'

kube_run() {
  local ctx="$1"; shift
  case "${1:-}" in
    get|describe|wait|api-resources|api-versions|version|explain|top|auth|config) ;;
    *) kubectl --context "$ctx" "$@"; return $? ;;
  esac
  local n=1 rc err
  err="$(mktemp "${TMPDIR:-/tmp}/kube-retry.XXXXXX")"
  while :; do
    kubectl --context "$ctx" "$@" 2>"$err" && { cat "$err" >&2; rm -f "$err"; return 0; }
    rc=$?
    if [ "$n" -ge "$KUBE_RETRY_ATTEMPTS" ] || ! grep -Eq "$_KUBE_TRANSIENT" "$err"; then
      cat "$err" >&2; rm -f "$err"; return "$rc"
    fi
    echo "kube_run: transient API error (try $n/$KUBE_RETRY_ATTEMPTS) — retrying: $(tail -1 "$err")" >&2
    sleep $(( n * 2 + RANDOM % 3 ))   # backoff with jitter
    n=$((n + 1))
  done
}

# helm with the same retry — only for `upgrade --install` (converges to the same release state
# on a re-run; a transient failure leaves the release `failed`, which the next upgrade replaces)
# and read-only verbs. usage: helm_run <context> <helm args…>
_HELM_TRANSIENT="$_KUBE_TRANSIENT|Timeout: request did not complete|the server was unable to return a response|another operation \\(install/upgrade/rollback\\) is in progress"

helm_run() {
  local ctx="$1"; shift
  case "${1:-} ${2:-}" in
    "upgrade --install"|status\ *|list\ *|get\ *|history\ *) ;;
    *) helm --kube-context "$ctx" "$@"; return $? ;;
  esac
  local n=1 rc err
  err="$(mktemp "${TMPDIR:-/tmp}/helm-retry.XXXXXX")"
  while :; do
    helm --kube-context "$ctx" "$@" 2>"$err" && { cat "$err" >&2; rm -f "$err"; return 0; }
    rc=$?
    if [ "$n" -ge "$KUBE_RETRY_ATTEMPTS" ] || ! grep -Eq "$_HELM_TRANSIENT" "$err"; then
      cat "$err" >&2; rm -f "$err"; return "$rc"
    fi
    echo "helm_run: transient API error (try $n/$KUBE_RETRY_ATTEMPTS) — retrying: $(tail -1 "$err")" >&2
    sleep $(( n * 5 + RANDOM % 5 ))
    n=$((n + 1))
  done
}
