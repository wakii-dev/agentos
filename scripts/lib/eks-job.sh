# shellcheck shell=bash
# scripts/lib/eks-job.sh — the ONE launch/stream/collect path for a one-pod Job on dev EKS
# (GitLab #1580; G5 DRY). Used by scripts/lib/test-eks.sh (backend pytest) and
# scripts/lib/e2e-incluster.sh (E2E lanes). bash 3.2-safe. Needs scripts/lib/eks-builder.sh
# (_ekb_write) — sourced here unless the caller already has it.
#
# The contract with the pod (both entrypoints keep it):
#   /work/out/rc          written LAST by the pod: the exit code of the run
#   /work/out/<name>.tgz  the run's results, written before rc
#   /work/out/collected   touched by the launcher once the tarball is copied; the pod waits
#                         for it (bounded) so the copy never races the container's exit
#
#   eks_job_apply <ctx> <ns> <manifest>                    apply (transport errors retried)
#   eks_job_wait_pod <ctx> <ns> <job> [<max-polls>]        → EKS_JOB_POD, EKS_JOB_PHASE
#   eks_job_follow <ctx> <ns> <pod> <container> [<poll-s>] → EKS_JOB_RC (log streamed meanwhile)
#   eks_job_copy <ctx> <ns> <pod> <container> <remote-tgz> <local-tgz>
#   eks_job_mark_collected <ctx> <ns> <pod> <container>
#   eks_job_delete <ctx> <ns> <job>                        idempotent, never waits

# shellcheck source=./eks-builder.sh
declare -F _ekb_write >/dev/null || . "$(dirname "${BASH_SOURCE[0]}")/eks-builder.sh"

EKS_JOB_POD=""
EKS_JOB_PHASE=""
EKS_JOB_RC=""

_ej_err() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; }
_ej_k() { local ctx="$1" ns="$2"; shift 2; kubectl --context "$ctx" -n "$ns" "$@"; }

eks_job_apply() { _ekb_write "$1" -n "$2" apply -f "$3"; }

# eks_job_wait_pod <ctx> <ns> <job> [<max-polls, 5 s each; default 180>] — the Job's pod past
# Pending. A pod that can never start (image pull, bad config, crash-looping sidecar) fails at
# once with its events instead of burning the whole wait.
eks_job_wait_pod() {
  local ctx="$1" ns="$2" job="$3" max="${4:-180}" i=0 pod="" phase="" why
  while :; do
    pod="$(_ej_k "$ctx" "$ns" get pods -l "job=$job" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)"
    if [ -n "$pod" ]; then
      phase="$(_ej_k "$ctx" "$ns" get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null)"
      [ -n "$phase" ] && [ "$phase" != Pending ] && break
      why="$(_ej_k "$ctx" "$ns" get pod "$pod" -o jsonpath='{.status.initContainerStatuses[*].state.waiting.reason} {.status.containerStatuses[*].state.waiting.reason}' 2>/dev/null)"
      case "$why" in
        *CrashLoopBackOff*|*ImagePullBackOff*|*ErrImagePull*|*CreateContainerConfigError*|*InvalidImageName*)
          _ej_err "pod $pod cannot start ($why):"
          _ej_k "$ctx" "$ns" describe pod "$pod" 2>/dev/null | tail -15 >&2
          return 1 ;;
      esac
    fi
    if [ "$i" -ge "$max" ]; then
      _ej_err "pod of $job not running after $((max * 5)) s"
      [ -n "$pod" ] && _ej_k "$ctx" "$ns" describe pod "$pod" 2>/dev/null | tail -25 >&2
      return 1
    fi
    sleep 5; i=$((i + 1))
  done
  # shellcheck disable=SC2034  # results for the caller
  EKS_JOB_POD="$pod"
  # shellcheck disable=SC2034
  EKS_JOB_PHASE="$phase"
}

# eks_job_follow <ctx> <ns> <pod> <container> [<poll-s>, default 15] — stream the container log
# (best effort, re-attached when the stream drops) BESIDE a poll for /work/out/rc: the log only
# ends with the container, and the container waits for the collect. Sets EKS_JOB_RC.
eks_job_follow() {
  local ctx="$1" ns="$2" pod="$3" ctr="$4" poll="${5:-15}" lp="" rc="" phase gone=0
  EKS_JOB_RC=""
  while :; do
    if [ -z "$lp" ] || ! kill -0 "$lp" 2>/dev/null; then
      # `kubectl` itself in the background, so $! is kubectl (a function's subshell would orphan it)
      kubectl --context "$ctx" -n "$ns" logs -f "$pod" -c "$ctr" ${lp:+--since=20s} 2>/dev/null &
      lp=$!
    fi
    rc="$(_ej_k "$ctx" "$ns" exec "$pod" -c "$ctr" -- cat /work/out/rc 2>/dev/null)" && [ -n "$rc" ] && break
    phase="$(_ej_k "$ctx" "$ns" get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null)"
    case "$phase" in
      Failed|Succeeded) kill "$lp" 2>/dev/null; _ej_err "pod ended ($phase) before writing an exit code"; return 1 ;;
      "") gone=$((gone + 1))   # API flake or pod deleted: give up after ~12 polls of no answer
          [ "$gone" -ge 12 ] && { kill "$lp" 2>/dev/null; _ej_err "pod $pod no longer answers"; return 1; } ;;
      *) gone=0 ;;
    esac
    sleep "$poll"
  done
  sleep 2; kill "$lp" 2>/dev/null; wait "$lp" 2>/dev/null
  # shellcheck disable=SC2034  # result for the caller
  EKS_JOB_RC="$rc"
}

# eks_job_copy <ctx> <ns> <pod> <container> <remote-tgz> <local-tgz> — copy a tarball out of the
# pod over `exec cat` (no tar binary needed on this side of kubectl cp); 4 tries, verified.
eks_job_copy() {
  local ctx="$1" ns="$2" pod="$3" ctr="$4" remote="$5" local_tgz="$6" i
  for i in 1 2 3 4; do
    if _ej_k "$ctx" "$ns" exec "$pod" -c "$ctr" -- cat "$remote" >"$local_tgz" 2>/dev/null \
       && tar -tzf "$local_tgz" >/dev/null 2>&1; then return 0; fi
    [ "$i" -eq 4 ] && { _ej_err "could not copy $remote from $pod"; return 1; }
    sleep $((i * 3))
  done
}

eks_job_mark_collected() { _ej_k "$1" "$2" exec "$3" -c "$4" -- touch /work/out/collected >/dev/null 2>&1; }

eks_job_delete() { _ej_k "$1" "$2" delete job "$3" --ignore-not-found --wait=false >/dev/null 2>&1; }
