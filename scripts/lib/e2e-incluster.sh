# scripts/lib/e2e-incluster.sh — run the E2E lanes INSIDE the dev EKS cluster (spec dev-env-eks
# shellcheck shell=bash
# T-5, stage 3). Sourced by scripts/e2e-local.sh (`--target eks --in-cluster`) and by
# scripts/deploy-fast.sh (`--target eks e2e`, the image). bash 3.2-safe.
#
# Why: Mac → EKS through `kubectl port-forward` costs 0.5–0.8 s per request and the tunnel
# drops mid-lane; the same call from a pod is 2–5 ms. The Mac only launches and collects:
#
#   1. RBAC (idempotent): ServiceAccount agentos-e2e-runner + a Role per namespace with exactly
#      the verbs the lanes use (kubectl exec into api/worker/PG/temporal-admintools, logs,
#      `rollout restart|status` of agentos-api, get/list pods) + `get` on the two namespaces.
#   2. Secret agentos-e2e-runner from the two account FILES (kubectl reads them; nothing printed).
#   3. A Job (backoffLimit 0) running the runner image: scripts/e2e/incluster-entrypoint.sh →
#      the SAME `e2e-local.sh --target eks` lane loop, ingress via its ClusterIP.
#   4. Stream the pod log, copy the run dir back to tmp/e2e-local/<run>/, delete the Job.
#      Exit = the in-pod lane loop's exit code (0 all pass · 1 a lane failed · 2 usage);
#      a run that could not be collected exits 1.
#
#   DEV_EKS_E2E_IMAGE_REPO  runner image repository under the dev registry (default
#                           frt/agentos/agentos-e2e — requested from DevOps; until it exists,
#                           frt/agentos/agentos-worker, tags `e2e-…`, see the stage-3 handoff)
#   E2E_INCLUSTER_IMAGE     full image ref to run (default: the last ref pushed by
#                           `deploy-fast.sh --target eks e2e`, recorded in E2E_IMAGE_REF_FILE)
#   E2E_INCLUSTER_DEADLINE  Job activeDeadlineSeconds (default 10800)

DEV_EKS_E2E_IMAGE_REPO="${DEV_EKS_E2E_IMAGE_REPO:-frt/agentos/agentos-e2e}"
E2E_IMAGE_REF_FILE="${E2E_IMAGE_REF_FILE:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tmp/dev-eks/e2e-image.ref}"
E2E_RUNNER_SA="agentos-e2e-runner"
E2E_RUNNER_DEV_CLUSTER="han1a-nonprod-agentos-eks"   # = scripts/lib/sandbox-targets.sh

_eic() { kubectl --context "$E2E_KCTX" "$@"; }
_eic_say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
_eic_err() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; }

# _eic_write <tries> <cmd…> — a WRITE retried on a transient transport error only (the Mac→EKS
# API drops TLS handshakes today). Every write here is idempotent (apply / delete --ignore).
_eic_write() {
  local n="$1" i=1 out; shift
  while :; do
    if out="$("$@" 2>&1)"; then return 0; fi
    case "$out" in
      *"TLS handshake timeout"*|*"i/o timeout"*|*"connection reset"*|*"EOF"*|*"deadline exceeded"*|*"connection refused"*) ;;
      *) printf '%s\n' "$out" >&2; return 1 ;;
    esac
    [ "$i" -ge "$n" ] && { printf '%s\n' "$out" >&2; return 1; }
    sleep $((i * 3)); i=$((i + 1))
  done
}

e2e_incluster_rbac() {
  local ns rules
  # verbs derived from the lanes (grep kubectl in scripts/e2e, scripts/golden2-leave.sh,
  # services/ui-v2/e2e, scripts/e2e-local.sh): exec / logs / get+list pods / rollout of api.
  rules='- {apiGroups: [""], resources: [pods], verbs: [get, list, watch]}
- {apiGroups: [""], resources: [pods/exec], verbs: [create]}
- {apiGroups: [""], resources: [pods/log], verbs: [get]}
- {apiGroups: [apps], resources: [deployments, replicasets], verbs: [get, list, watch]}'
  {
    printf 'apiVersion: v1\nkind: ServiceAccount\nmetadata: {name: %s, namespace: agentos}\n' "$E2E_RUNNER_SA"
    for ns in agentos agentos-infra; do
      printf -- '---\napiVersion: rbac.authorization.k8s.io/v1\nkind: Role\nmetadata: {name: %s, namespace: %s}\nrules:\n%s\n' \
        "$E2E_RUNNER_SA" "$ns" "$rules"
      # device1 restarts the API as a real cycle would (device_e2e_lib.restart_core_api).
      [ "$ns" = agentos ] && printf -- '- {apiGroups: [apps], resources: [deployments], resourceNames: [agentos-api], verbs: [patch]}\n'
      printf -- '---\napiVersion: rbac.authorization.k8s.io/v1\nkind: RoleBinding\nmetadata: {name: %s, namespace: %s}\nroleRef: {apiGroup: rbac.authorization.k8s.io, kind: Role, name: %s}\nsubjects: [{kind: ServiceAccount, name: %s, namespace: agentos}]\n' \
        "$E2E_RUNNER_SA" "$ns" "$E2E_RUNNER_SA" "$E2E_RUNNER_SA"
    done
    printf -- '---\napiVersion: rbac.authorization.k8s.io/v1\nkind: ClusterRole\nmetadata: {name: %s}\nrules:\n- {apiGroups: [""], resources: [namespaces], resourceNames: [agentos, agentos-infra], verbs: [get]}\n' "$E2E_RUNNER_SA"
    printf -- '---\napiVersion: rbac.authorization.k8s.io/v1\nkind: ClusterRoleBinding\nmetadata: {name: %s}\nroleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: %s}\nsubjects: [{kind: ServiceAccount, name: %s, namespace: agentos}]\n' \
      "$E2E_RUNNER_SA" "$E2E_RUNNER_SA" "$E2E_RUNNER_SA"
  } >"$1"
  _eic_write 4 _eic apply -f "$1"
}

e2e_incluster_secret() { # files → Secret, through a pipe (never on argv, never printed)
  [ -f "$E2E_PASSWORD_FILE" ] || { _eic_err "accounts file missing: $E2E_PASSWORD_FILE"; return 1; }
  [ -f "$E2E_OIDC_CLIENT_FILE" ] || { _eic_err "OIDC client file missing: $E2E_OIDC_CLIENT_FILE"; return 1; }
  local tries=1
  until _eic -n agentos create secret generic "$E2E_RUNNER_SA" \
          --from-file=e2e-users.json="$E2E_PASSWORD_FILE" \
          --from-file=oidc-client.json="$E2E_OIDC_CLIENT_FILE" \
          --dry-run=client -o yaml 2>/dev/null | _eic apply -f - >/dev/null 2>&1; do
    [ "$tries" -ge 4 ] && { _eic_err "could not apply Secret $E2E_RUNNER_SA"; return 1; }
    sleep $((tries * 3)); tries=$((tries + 1))
  done
}

e2e_incluster_image() {
  if [ -n "${E2E_INCLUSTER_IMAGE:-}" ]; then echo "$E2E_INCLUSTER_IMAGE"; return 0; fi
  [ -s "$E2E_IMAGE_REF_FILE" ] || {
    _eic_err "no runner image: build it first — scripts/deploy-fast.sh --target eks e2e (or set E2E_INCLUSTER_IMAGE)"
    return 1; }
  head -1 "$E2E_IMAGE_REF_FILE"
}

# e2e_incluster_job <file> <job> <image> <ingress-ip> <args…> — the Job manifest (JSON).
e2e_incluster_job() {
  local file="$1" job="$2" image="$3" ip="$4"; shift 4
  "$PY" - "$job" "$image" "$ip" "$@" >"$file" <<'PYEOF'
import json, os, sys
job, image, ip, *args = sys.argv[1:]
host = os.environ["E2E_HOST"]
env = {k: os.environ[k] for k in ("DEV_EKS_HOST", "DEV_EKS_OIDC_ISSUER") if os.environ.get(k)}
env.update(E2E_INGRESS_ADDR=ip, E2E_KUBE_CLUSTER="in-cluster:cluster/" + os.environ["DEV_CLUSTER"],
           E2E_DIAL_PORT="9443", E2E_S3_DIAL_PORT="9080")
pod = {
    "serviceAccountName": os.environ["SA"], "restartPolicy": "Never",
    # the app pods' own pool (infra/helm/agentos-*/values-dev-eks.yaml): every other node is
    # tainted dedicated=system|edge|egress
    "nodeSelector": {"kubernetes.io/arch": "amd64", "karpenter.sh/nodepool": "eks-agentos"},
    "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "agentos",
                     "effect": "NoSchedule"}],
    "hostAliases": [{"ip": ip, "hostnames": [host, "s3." + host]}],
    "securityContext": {"runAsUser": 10001, "runAsGroup": 10001, "fsGroup": 10001, "runAsNonRoot": True},
    "containers": [{
        "name": "runner", "image": image, "imagePullPolicy": "IfNotPresent", "args": args,
        "env": [{"name": k, "value": v} for k, v in sorted(env.items())],
        "resources": {"requests": {"cpu": "1", "memory": "3Gi"}, "limits": {"memory": "6Gi"}},
        "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
        "volumeMounts": [{"name": "accounts", "mountPath": "/e2e-secrets", "readOnly": True},
                         {"name": "dshm", "mountPath": "/dev/shm"}],
    }],
    "volumes": [{"name": "accounts", "secret": {"secretName": os.environ["SA"], "defaultMode": 0o400}},
                {"name": "dshm", "emptyDir": {"medium": "Memory", "sizeLimit": "1Gi"}}],
}
print(json.dumps({"apiVersion": "batch/v1", "kind": "Job",
                  "metadata": {"name": job, "namespace": "agentos", "labels": {"app": "agentos-e2e"}},
                  "spec": {"backoffLimit": 0, "ttlSecondsAfterFinished": 3600,
                           "activeDeadlineSeconds": int(os.environ["DEADLINE"]),
                           "template": {"metadata": {"labels": {"app": "agentos-e2e", "job": job}},
                                        "spec": pod}}}))
PYEOF
}

_eic_pod() { _eic -n agentos get pods -l "job=$1" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null; }
_eic_phase() { _eic -n agentos get pod "$1" -o jsonpath='{.status.phase}' 2>/dev/null; }

# e2e_incluster_launch <e2e-local args…> → exit code of the in-pod lane loop
e2e_incluster_launch() {
  local image ip job pod="" work rc="" phase i run_name local_dir
  image="$(e2e_incluster_image)" || return 1
  ip="$(_eic -n ingress-nginx get svc ingress-nginx-controller -o jsonpath='{.spec.clusterIP}' 2>/dev/null)"
  [ -n "$ip" ] || { _eic_err "ingress-nginx-controller ClusterIP not readable on $E2E_KCTX"; return 1; }
  job="agentos-e2e-$(date +%Y%m%d-%H%M%S)"
  work="$REPO_ROOT/tmp/e2e-local/.incluster-$job"
  mkdir -p "$work"
  _eic_say "in-cluster E2E · job $job · image ${image##*/} · ingress $ip · args: $*"
  e2e_incluster_rbac "$work/rbac.yaml" || return 1
  e2e_incluster_secret || return 1
  DEV_EKS_HOST="$DEV_EKS_HOST" DEV_EKS_OIDC_ISSUER="$DEV_EKS_OIDC_ISSUER" \
    SA="$E2E_RUNNER_SA" DEV_CLUSTER="$E2E_RUNNER_DEV_CLUSTER" DEADLINE="${E2E_INCLUSTER_DEADLINE:-10800}" \
    e2e_incluster_job "$work/job.json" "$job" "$image" "$ip" "$@" || return 1
  _eic_write 4 _eic apply -f "$work/job.json" || return 1
  # shellcheck disable=SC2064  # expand $job now: the trap must delete THIS job
  trap "_eic -n agentos delete job '$job' --ignore-not-found --wait=false >/dev/null 2>&1" EXIT INT TERM

  i=0
  until [ -n "$pod" ] && phase="$(_eic_phase "$pod")" && [ -n "$phase" ] && [ "$phase" != Pending ]; do
    pod="$(_eic_pod "$job")"
    [ "$i" -ge 120 ] && { _eic_err "pod of $job not running after 10 min"; _eic -n agentos describe pod "$pod" | tail -20 >&2; return 1; }
    sleep 5; i=$((i + 1))
  done
  _eic_say "pod $pod $phase — streaming its log (best effort; the copied run dir is authoritative)"
  # The log stream runs BESIDE the poll (it only ends when the container does, and the
  # container waits for this collect): re-attached when it drops; done = /work/out/rc exists.
  # `kubectl` directly so $! is kubectl itself (killing a function's subshell orphans it).
  local lp="" since=() gone=0
  while :; do
    if [ -z "$lp" ] || ! kill -0 "$lp" 2>/dev/null; then
      kubectl --context "$E2E_KCTX" -n agentos logs -f "$pod" ${since[@]:+"${since[@]}"} 2>/dev/null &
      lp=$!; since=(--since=15s)
    fi
    rc="$(_eic -n agentos exec "$pod" -- cat /work/out/rc 2>/dev/null)" && [ -n "$rc" ] && break
    phase="$(_eic_phase "$pod")"
    case "$phase" in
      Failed|Succeeded) kill "$lp" 2>/dev/null; _eic_err "pod ended ($phase) before writing an exit code"; return 1 ;;
      "") gone=$((gone + 1))   # API flake or pod deleted: give up after ~1 min of no answer
          [ "$gone" -ge 12 ] && { kill "$lp" 2>/dev/null; _eic_err "pod $pod no longer answers"; return 1; } ;;
      *) gone=0 ;;
    esac
    sleep 10
  done
  sleep 2; kill "$lp" 2>/dev/null; wait "$lp" 2>/dev/null

  for i in 1 2 3 4; do
    if _eic -n agentos exec "$pod" -- cat /work/out/run.tgz >"$work/run.tgz" 2>/dev/null \
       && tar -tzf "$work/run.tgz" >/dev/null 2>&1; then break; fi
    [ "$i" -eq 4 ] && { _eic_err "could not copy the run dir from $pod"; return 1; }
    sleep $((i * 3))
  done
  run_name="$(tar -tzf "$work/run.tgz" | head -1 | cut -d/ -f1)"
  tar -xzf "$work/run.tgz" -C "$REPO_ROOT/tmp/e2e-local"
  _eic -n agentos exec "$pod" -- touch /work/out/collected >/dev/null 2>&1
  local_dir="$REPO_ROOT/tmp/e2e-local/$run_name"
  mv "$work/job.json" "$local_dir/incluster-job.json" 2>/dev/null
  rm -rf "$work"
  _eic_say "run dir copied → ${local_dir#"$REPO_ROOT"/} (lane logs + console.log); job $job deleted"
  _eic -n agentos delete job "$job" --ignore-not-found --wait=false >/dev/null 2>&1
  trap - EXIT INT TERM
  case "$rc" in ''|*[!0-9]*) return 1 ;; esac
  return "$rc"
}
