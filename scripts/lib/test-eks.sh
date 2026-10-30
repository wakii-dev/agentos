# shellcheck shell=bash
# scripts/lib/test-eks.sh — the backend pytest suite as a Job INSIDE the dev EKS cluster
# (spec dev-env-eks T-10, GitLab #1568, rule G13). Sourced by scripts/test-eks.sh. bash 3.2-safe.
#
# One Job per run in ns $TEST_EKS_NS, ONE pod with two containers:
#   pg      native sidecar (init container, restartPolicy Always): the SAME pgvector image as
#           the env's PG (frt/agentos/postgresql-pgvector:<values/postgres.values.eks.yaml tag>),
#           emptyDir data, fsync off, superuser `postgres` with a per-run random password
#   pytest  infra/docker/test.Dockerfile → scripts/test-eks/incluster-entrypoint.sh <args>;
#           PGPASSWORD from the per-run Secret (secretKeyRef) — never in argv, env literal or log
# The Mac streams the log, copies results.tgz back to tmp/test-eks/<run>/, deletes Job + Secret.
#
#   TEST_EKS_NS             namespace (default agentos-test)
#   TEST_EKS_CPU            pytest CPU request = default xdist -n (default 8)
#   TEST_EKS_DEADLINE       Job activeDeadlineSeconds (default 7200)
#   DEV_EKS_TEST_IMAGE_REPO image repository (default frt/agentos/agentos-test — requested from
#                           DevOps; until it exists e.g. frt/agentos/agentos-worker, tags `test-…`)

TEST_EKS_NS="${TEST_EKS_NS:-agentos-test}"
TEST_EKS_CPU="${TEST_EKS_CPU:-8}"
TEST_EKS_DEADLINE="${TEST_EKS_DEADLINE:-7200}"
DEV_EKS_TEST_IMAGE_REPO="${DEV_EKS_TEST_IMAGE_REPO:-frt/agentos/agentos-test}"

_te_say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
_te_err() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; }

# test_eks_pg_tag <repo-root> → the env PG image tag (single source: the EKS PG overlay).
test_eks_pg_tag() {
  awk '/^image:/{f=1; next} f && /^[^ ]/{f=0} f && $1=="tag:"{print $2; exit}' \
    "$1/infra/helm/bootstrap/values/postgres.values.eks.yaml"
}

# test_eks_sync_context <repo-root> <dest> — mirror the git-visible tree (tracked + untracked
# not ignored; deleted files skipped) into <dest>: copy changed files, drop stale ones. Same
# path every run ⇒ BuildKit's incremental context sync only ships what changed.
test_eks_sync_context() {
  local root="$1" dest="$2"
  mkdir -p "$dest"
  git -C "$root" ls-files -z -c -o --exclude-standard | python3 -I -c '
import os, shutil, sys
root, dest = sys.argv[1], sys.argv[2]
want = set()
for rel in sys.stdin.buffer.read().decode().split("\0"):
    if not rel or rel.startswith("qa-lab/"):
        continue
    src = os.path.join(root, rel)
    if not os.path.isfile(src) or os.path.islink(src):
        continue
    want.add(rel)
    dst = os.path.join(dest, rel)
    st = os.stat(src)
    try:
        dt = os.stat(dst)
        if dt.st_size == st.st_size and int(dt.st_mtime) == int(st.st_mtime):
            continue
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
for base, dirs, files in os.walk(dest, topdown=False):
    for f in files:
        rel = os.path.relpath(os.path.join(base, f), dest)
        if rel not in want:
            os.remove(os.path.join(base, f))
    if base != dest and not os.listdir(base):
        os.rmdir(base)
print(len(want))' "$root" "$dest"
}

# test_eks_default_args <cpu> <args…> → the pytest argv (one per line): a path is added when
# none is given (services), -n <cpu> unless -n/--numprocesses is given, and -ra always.
test_eks_default_args() {
  local cpu="$1" a has_path=0 has_n=0 skip=0; shift
  for a in "$@"; do
    if [ "$skip" -eq 1 ]; then skip=0; continue; fi
    case "$a" in
      -n|--numprocesses) has_n=1; skip=1 ;;
      -n*|--numprocesses=*) has_n=1 ;;
      -k|-m|-p|-o|--deselect|--ignore|--maxfail|--timeout|--rootdir|-c) skip=1 ;;
      -*) ;;
      *) has_path=1 ;;
    esac
  done
  for a in "$@"; do printf '%s\n' "$a"; done
  [ "$has_path" -eq 1 ] || echo services
  [ "$has_n" -eq 1 ] || printf -- '-n\n%s\n' "$cpu"
  echo -ra
}

# test_eks_job <file> <job> <image> <pg-image> <cpu> <deadline> <pytest args…> — Job JSON.
test_eks_job() {
  local file="$1"; shift
  python3 -I - "$@" >"$file" <<'PYEOF'
import json, sys
job, image, pg_image, cpu, deadline, *args = sys.argv[1:]
cpu_n = int(cpu)
secret = {"secretKeyRef": {"name": job, "key": "password"}}
sched = {
    "nodeSelector": {"kubernetes.io/arch": "amd64", "karpenter.sh/nodepool": "eks-agentos"},
    "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "agentos",
                     "effect": "NoSchedule"}],
}
no_priv = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]},
           "seccompProfile": {"type": "RuntimeDefault"}}
pg = {
    "name": "pg", "image": pg_image, "imagePullPolicy": "IfNotPresent",
    "restartPolicy": "Always",   # native sidecar: up before pytest, stopped after it
    "env": [{"name": "POSTGRESQL_PASSWORD", "valueFrom": secret},
            {"name": "POSTGRESQL_DATABASE", "value": "agentos_test"},
            {"name": "POSTGRESQL_MAX_CONNECTIONS", "value": "500"},
            {"name": "POSTGRESQL_FSYNC", "value": "off"}],
    "startupProbe": {"exec": {"command": ["pg_isready", "-h", "127.0.0.1", "-U", "postgres"]},
                     "periodSeconds": 2, "failureThreshold": 90},
    "resources": {"requests": {"cpu": "1", "memory": "2Gi"}, "limits": {"memory": "6Gi"}},
    # = the env's Bitnami PG pod: uid/gid 1001, read-only root, writable dirs on an emptyDir
    "securityContext": {**no_priv, "runAsUser": 1001, "runAsGroup": 1001,
                        "readOnlyRootFilesystem": True},
    "volumeMounts": [{"name": "pgdata", "mountPath": "/bitnami/postgresql"},
                     {"name": "pgdirs", "mountPath": "/tmp", "subPath": "tmp-dir"},
                     {"name": "pgdirs", "mountPath": "/opt/bitnami/postgresql/conf",
                      "subPath": "app-conf-dir"},
                     {"name": "pgdirs", "mountPath": "/opt/bitnami/postgresql/tmp",
                      "subPath": "app-tmp-dir"},
                     {"name": "dshm", "mountPath": "/dev/shm"}],
}
tester = {
    "name": "pytest", "image": image, "imagePullPolicy": "IfNotPresent", "args": args,
    "env": [{"name": "PGPASSWORD", "valueFrom": secret}],
    "resources": {"requests": {"cpu": str(cpu_n), "memory": "%dGi" % (cpu_n * 3 // 2 + 2)},
                  "limits": {"memory": "%dGi" % (cpu_n * 3 + 4)}},
    "securityContext": no_priv,
    "volumeMounts": [{"name": "out", "mountPath": "/work/out"},
                     {"name": "dshm", "mountPath": "/dev/shm"}],
}
pod = {
    **sched, "restartPolicy": "Never", "automountServiceAccountToken": False,
    "enableServiceLinks": False,
    "securityContext": {"runAsUser": 10001, "runAsGroup": 10001, "runAsNonRoot": True,
                        "fsGroup": 1001},
    "initContainers": [pg], "containers": [tester],
    "volumes": [{"name": "pgdata", "emptyDir": {}}, {"name": "pgdirs", "emptyDir": {}},
                {"name": "out", "emptyDir": {}},
                {"name": "dshm", "emptyDir": {"medium": "Memory", "sizeLimit": "1Gi"}}],
}
labels = {"app": "agentos-test", "job": job}
print(json.dumps({"apiVersion": "batch/v1", "kind": "Job",
                  "metadata": {"name": job, "labels": labels},
                  "spec": {"backoffLimit": 0, "ttlSecondsAfterFinished": 3600,
                           "activeDeadlineSeconds": int(deadline),
                           "template": {"metadata": {"labels": labels}, "spec": pod}}}))
PYEOF
}

# test_eks_secret <ctx> <job> — a fresh random PG password as Secret <job> (file → kubectl;
# never echoed, never on argv). The Secret is owned by nothing else and deleted with the run.
test_eks_secret() {
  local ctx="$1" job="$2" d rc
  d="$(mktemp -d)"; chmod 700 "$d"
  ( umask 077; python3 -I -c 'import secrets, sys; open(sys.argv[1], "w").write(secrets.token_hex(24))' "$d/password" )
  kubectl --context "$ctx" -n "$TEST_EKS_NS" create secret generic "$job" --from-file=password="$d/password" \
    --dry-run=client -o yaml | _ekb_write "$ctx" -n "$TEST_EKS_NS" apply -f -
  rc=$?
  rm -rf "$d"
  return "$rc"
}

_te_k() { kubectl --context "$TEST_EKS_KCTX" -n "$TEST_EKS_NS" "$@"; }
_te_pod() { _te_k get pods -l "job=$1" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null; }

# test_eks_cleanup <job> — delete Job (+ pod) and its Secret; idempotent.
test_eks_cleanup() {
  _te_k delete job "$1" --ignore-not-found --wait=false >/dev/null 2>&1
  _te_k delete secret "$1" --ignore-not-found >/dev/null 2>&1
}

# test_eks_launch <job> <image> <pg-image> <out-dir> <pytest args…> → pytest's exit code
# (1 when the run could not be collected).
test_eks_launch() {
  local job="$1" image="$2" pg_image="$3" out="$4" pod="" phase rc="" i lp="" gone=0; shift 4
  mkdir -p "$out"
  printf 'apiVersion: v1\nkind: Namespace\nmetadata:\n  name: %s\n  labels: {app.kubernetes.io/part-of: agentos}\n' \
    "$TEST_EKS_NS" | _ekb_write "$TEST_EKS_KCTX" apply -f - || return 1
  test_eks_secret "$TEST_EKS_KCTX" "$job" || { _te_err "could not create Secret $job"; return 1; }
  # shellcheck disable=SC2064  # expand $job now: the trap must clean THIS run
  trap "test_eks_cleanup '$job'; eks_docker_config_cleanup" EXIT INT TERM
  test_eks_job "$out/job.json" "$job" "$image" "$pg_image" "$TEST_EKS_CPU" "$TEST_EKS_DEADLINE" "$@" || return 1
  _ekb_write "$TEST_EKS_KCTX" -n "$TEST_EKS_NS" apply -f "$out/job.json" || return 1
  _te_say "job $job · ns $TEST_EKS_NS · ${TEST_EKS_CPU} CPU · pytest $*"
  i=0
  while :; do
    pod="$(_te_pod "$job")"
    if [ -n "$pod" ]; then
      phase="$(_te_k get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null)"
      [ -n "$phase" ] && [ "$phase" != Pending ] && break
      case "$(_te_k get pod "$pod" -o jsonpath='{.status.initContainerStatuses[*].state.waiting.reason} {.status.containerStatuses[*].state.waiting.reason}' 2>/dev/null)" in
        *CrashLoopBackOff*|*ImagePullBackOff*|*ErrImagePull*|*CreateContainerConfigError*|*InvalidImageName*)
          _te_err "pod $pod cannot start:"; _te_k describe pod "$pod" 2>/dev/null | tail -15 >&2
          _te_k logs "$pod" -c pg --tail=20 >&2 2>/dev/null; return 1 ;;
      esac
    fi
    [ "$i" -ge 180 ] && { _te_err "pod of $job not running after 15 min"; _te_k describe pod "$pod" 2>/dev/null | tail -25 >&2; return 1; }
    sleep 5; i=$((i + 1))
  done
  _te_say "pod $pod $phase — streaming pytest (the copied results are authoritative)"
  while :; do
    if [ -z "$lp" ] || ! kill -0 "$lp" 2>/dev/null; then
      kubectl --context "$TEST_EKS_KCTX" -n "$TEST_EKS_NS" logs -f "$pod" -c pytest \
        ${lp:+--since=20s} 2>/dev/null &
      lp=$!
    fi
    rc="$(_te_k exec "$pod" -c pytest -- cat /work/out/rc 2>/dev/null)" && [ -n "$rc" ] && break
    phase="$(_te_k get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null)"
    case "$phase" in
      Failed|Succeeded) kill "$lp" 2>/dev/null; _te_err "pod ended ($phase) before writing an exit code"; return 1 ;;
      "") gone=$((gone + 1)); [ "$gone" -ge 12 ] && { kill "$lp" 2>/dev/null; _te_err "pod $pod no longer answers"; return 1; } ;;
      *) gone=0 ;;
    esac
    sleep 15
  done
  sleep 2; kill "$lp" 2>/dev/null; wait "$lp" 2>/dev/null
  for i in 1 2 3 4; do
    if _te_k exec "$pod" -c pytest -- cat /work/out/results.tgz >"$out/results.tgz" 2>/dev/null \
       && tar -tzf "$out/results.tgz" >/dev/null 2>&1; then break; fi
    [ "$i" -eq 4 ] && { _te_err "could not copy the results from $pod"; return 1; }
    sleep $((i * 3))
  done
  tar -xzf "$out/results.tgz" -C "$out" && rm -f "$out/results.tgz"
  _te_k exec "$pod" -c pytest -- touch /work/out/collected >/dev/null 2>&1
  test_eks_cleanup "$job"
  trap - EXIT INT TERM
  eks_docker_config_cleanup
  case "$rc" in ''|*[!0-9]*) return 1 ;; esac
  return "$rc"
}
