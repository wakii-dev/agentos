# shellcheck shell=bash
# scripts/lib/eks-builder.sh — image builds INSIDE the dev EKS cluster (spec dev-env-eks T-10,
# GitLab #1568; rule G13: no image is built by a daemon on the developer machine).
#
# Sourced by scripts/lib/dev-eks.sh (so by deploy-fast.sh / install-all.sh --target eks and
# scripts/test-eks.sh). The machine runs only the docker CLI + buildx plugin as CLIENTS; the
# BuildKit daemon is a rootless pod in ns $EKS_BUILDER_NS reached through the kube API
# (buildx `kubernetes` driver, one long exec stream per build). bash 3.2-safe.
#
#   EKS_BUILDER_NAME        buildx instance + StatefulSet name (default agentos-eks)
#   EKS_BUILDER_NS          namespace of the builder (default agentos-build)
#   EKS_BUILDKIT_IMAGE      rootless BuildKit image (default moby/buildkit:v0.34.1-rootless)
#   EKS_BUILDER_CACHE_SIZE  gp2 PVC holding the BuildKit cache (default 80Gi)
#   EKS_BUILDER_CPU_REQUEST CPU the builder pod RESERVES (default 1; no CPU limit, so a build
#                           still bursts onto the node's idle cores). Measured 2026-10-30
#                           (GitLab #1582): ~0 CPU idle, 0.2–3.7 CPU while building — the former
#                           3-CPU request held 3 cores of the app pool around the clock.
#   EKS_BUILDER_USE_EXISTING=1  only USE the builder install-all already created (no ns/claim/Job
#                           writes) — for least-privilege callers such as the CI deployer
#   EKS_BASE_REGISTRY       BASE_REGISTRY build arg of the Dockerfiles (default
#                           docker.io/library: harbor.frt.vn is not reachable from the VPC)
#
# Registry auth: eks_docker_config writes a throwaway DOCKER_CONFIG (0700 dir, 0600 file) that
# holds ONLY the ECR auth (the token goes aws → pipe → python → file: never argv, env or log)
# plus the buildx plugin dir; BUILDX_CONFIG stays on ~/.docker/buildx so the builder instance
# persists across runs. buildx forwards the auth to the in-cluster BuildKit per session.
# Unreachable builder ⇒ fail loud; there is NO fallback to a local daemon.

EKS_BUILDER_NAME="${EKS_BUILDER_NAME:-agentos-eks}"
EKS_BUILDER_NS="${EKS_BUILDER_NS:-agentos-build}"
EKS_BUILDKIT_IMAGE="${EKS_BUILDKIT_IMAGE:-moby/buildkit:v0.34.1-rootless}"
EKS_BUILDER_CACHE_SIZE="${EKS_BUILDER_CACHE_SIZE:-80Gi}"
EKS_BUILDER_CPU_REQUEST="${EKS_BUILDER_CPU_REQUEST:-1}"
EKS_BASE_REGISTRY="${EKS_BASE_REGISTRY:-docker.io/library}"
EKS_BUILDER_USE_EXISTING="${EKS_BUILDER_USE_EXISTING:-0}"
EKS_BUILDER_UID=1000              # the rootless image's user (owner of the cache volume)
EKS_DOCKER_CONFIG=""
export BUILDX_CONFIG="${BUILDX_CONFIG:-$HOME/.docker/buildx}"

_ekb_die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }
_ekb_say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }

# _ekb_write <ctx> <kubectl args…> — an idempotent WRITE (apply/annotate/delete
# --ignore-not-found) retried on a transport error only; anything else fails at once.
_ekb_write() {
  local ctx="$1" i=1 out; shift
  while :; do
    if out="$(kubectl --context "$ctx" "$@" 2>&1)"; then return 0; fi
    case "$out" in
      *"TLS handshake timeout"*|*"i/o timeout"*|*"connection reset"*|*EOF*|*"deadline exceeded"*|*"connection refused"*) ;;
      *) printf '%s\n' "$out" >&2; return 1 ;;
    esac
    [ "$i" -ge 4 ] && { printf '%s\n' "$out" >&2; return 1; }
    sleep $((i * 3)); i=$((i + 1))
  done
}

# The StatefulSet buildx creates is <name>0 and its claim buildkitd-<name>0-0. The claim is
# created HERE first (buildx cannot set a storage class and gp2 is not the default class).
eks_builder_pvc_name() { echo "buildkitd-${EKS_BUILDER_NAME}0-0"; }

# eks_builder_driver_opts → the two --driver-opt values (one per line). Scheduling = the
# app pool (nodepool eks-agentos, taint dedicated=agentos), like EKS_POD_SCHEDULING.
eks_builder_driver_opts() {
  echo "namespace=$EKS_BUILDER_NS,rootless=true,image=$EKS_BUILDKIT_IMAGE,requests.cpu=$EKS_BUILDER_CPU_REQUEST,requests.memory=6Gi,limits.memory=12Gi,persistent-volume-claim.requests.storage=$EKS_BUILDER_CACHE_SIZE,timeout=300s"
  echo '"nodeselector=karpenter.sh/nodepool=eks-agentos,kubernetes.io/arch=amd64","tolerations=key=dedicated,operator=Equal,value=agentos,effect=NoSchedule"'
}

# eks_builder_matches <`docker buildx inspect` output> → 0 when that instance points at THIS
# kubeconfig and carries every driver option eks_builder_driver_opts asks for (buildx prints
# them as key="value"), so a changed request/image/limit recreates the builder.
eks_builder_matches() {
  local have="$1" opt
  case "$have" in *"kubeconfig=$(printf '%s' "$KUBECONFIG" | sed 's#/#%2F#g')"*) ;; *) return 1 ;; esac
  for opt in $(eks_builder_driver_opts | sed -n 1p | tr ',' ' '); do
    case "$have" in *"${opt%%=*}=\"${opt#*=}\""*) ;; *) return 1 ;; esac
  done
  return 0
}

# eks_builder_manifests <file> — namespace + cache claim (gp2).
eks_builder_manifests() {
  cat >"$1" <<YAML
apiVersion: v1
kind: Namespace
metadata:
  name: $EKS_BUILDER_NS
  labels: {app.kubernetes.io/part-of: agentos}
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: $(eks_builder_pvc_name)
  namespace: $EKS_BUILDER_NS
  labels: {app.kubernetes.io/part-of: agentos}
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: gp2
  resources: {requests: {storage: $EKS_BUILDER_CACHE_SIZE}}
YAML
}

# eks_builder_owner_job <file> — one-shot Job giving the fresh claim to the rootless user
# (buildx sets no fsGroup; without it buildkitd cannot lock its root dir). Only CHOWN/FOWNER.
eks_builder_owner_job() {
  cat >"$1" <<YAML
apiVersion: batch/v1
kind: Job
metadata: {name: buildkitd-volume-owner, namespace: $EKS_BUILDER_NS}
spec:
  backoffLimit: 2
  ttlSecondsAfterFinished: 600
  template:
    spec:
      restartPolicy: Never
      nodeSelector: {karpenter.sh/nodepool: eks-agentos}
      tolerations: [{key: dedicated, operator: Equal, value: agentos, effect: NoSchedule}]
      containers:
        - name: chown
          image: $EKS_BUILDKIT_IMAGE
          command: [sh, -c, "chown $EKS_BUILDER_UID:$EKS_BUILDER_UID /data && chmod 700 /data"]
          securityContext:
            runAsUser: 0
            allowPrivilegeEscalation: false
            capabilities: {drop: [ALL], add: [CHOWN, FOWNER]}
          volumeMounts: [{name: cache, mountPath: /data}]
      volumes: [{name: cache, persistentVolumeClaim: {claimName: $(eks_builder_pvc_name)}}]
YAML
}

# eks_builder_ensure <kube-context> — idempotent: namespace, cache claim (owned by the
# rootless uid), buildx instance pointing at THIS kubeconfig, booted. Fails loud.
eks_builder_ensure() {
  local ctx="$1" work owner have
  [ -n "${KUBECONFIG:-}" ] || _ekb_die "eks_builder_ensure: KUBECONFIG must name the dev-EKS kubeconfig"
  docker buildx version >/dev/null 2>&1 || _ekb_die "docker buildx (CLI plugin) not available — no daemon is needed, only the client"
  if [ "$EKS_BUILDER_USE_EXISTING" = 1 ]; then
    kube_run "$ctx" get statefulset "${EKS_BUILDER_NAME}0" -n "$EKS_BUILDER_NS" >/dev/null 2>&1 \
      || _ekb_die "EKS_BUILDER_USE_EXISTING=1 but statefulset ${EKS_BUILDER_NAME}0 is missing in ns $EKS_BUILDER_NS — run install-all.sh --target eks once"
  else
    work="$(mktemp -d)"
    eks_builder_manifests "$work/base.yaml"
    _ekb_write "$ctx" apply -f "$work/base.yaml" || { rm -rf "$work"; _ekb_die "cannot apply ns/claim of the builder"; }
    owner="$(kube_run "$ctx" get pvc "$(eks_builder_pvc_name)" -n "$EKS_BUILDER_NS" \
      -o jsonpath='{.metadata.annotations.agentos\.frt\.vn/buildkit-owner}' 2>/dev/null)"
    if [ "$owner" != "$EKS_BUILDER_UID" ]; then
      _ekb_say "builder cache claim: first use — handing it to uid $EKS_BUILDER_UID"
      eks_builder_owner_job "$work/owner.yaml"
      _ekb_write "$ctx" delete job buildkitd-volume-owner -n "$EKS_BUILDER_NS" --ignore-not-found
      _ekb_write "$ctx" apply -f "$work/owner.yaml" || { rm -rf "$work"; _ekb_die "cannot start the cache-owner Job"; }
      kube_run "$ctx" wait --for=condition=complete job/buildkitd-volume-owner -n "$EKS_BUILDER_NS" --timeout=600s >/dev/null \
        || { rm -rf "$work"; _ekb_die "cache-owner Job did not complete (kubectl --context $ctx describe job buildkitd-volume-owner -n $EKS_BUILDER_NS)"; }
      _ekb_write "$ctx" annotate pvc "$(eks_builder_pvc_name)" -n "$EKS_BUILDER_NS" --overwrite \
        "agentos.frt.vn/buildkit-owner=$EKS_BUILDER_UID"
      _ekb_write "$ctx" delete job buildkitd-volume-owner -n "$EKS_BUILDER_NS" --ignore-not-found --wait=false
    fi
    rm -rf "$work"
  fi
  # The instance records the kubeconfig path + its driver options: a stale one (other
  # kubeconfig, BuildKit version, requests…) is recreated — `buildx rm` deletes the StatefulSet,
  # the cache claim survives (StatefulSet claims are kept). A least-privilege caller
  # (EKS_BUILDER_USE_EXISTING=1, the CI deployer) never needs this: bootstrapping a fresh local
  # instance against an EXISTING StatefulSet only reads it, whatever its spec.
  have="$(docker buildx inspect "$EKS_BUILDER_NAME" 2>/dev/null)" || have=""
  if ! eks_builder_matches "$have"; then
    [ -n "$have" ] && { _ekb_say "builder $EKS_BUILDER_NAME is stale — recreating"; docker buildx rm "$EKS_BUILDER_NAME" >/dev/null 2>&1; }
    local o1 o2
    o1="$(eks_builder_driver_opts | sed -n 1p)"; o2="$(eks_builder_driver_opts | sed -n 2p)"
    docker buildx create --name "$EKS_BUILDER_NAME" --driver kubernetes --platform linux/amd64 \
      --driver-opt "$o1" --driver-opt "$o2" >/dev/null \
      || _ekb_die "docker buildx create (kubernetes driver) failed"
  fi
  docker buildx inspect --bootstrap "$EKS_BUILDER_NAME" >/dev/null 2>&1 || {
    kube_run "$ctx" get pods -n "$EKS_BUILDER_NS" >&2
    _ekb_die "in-cluster builder $EKS_BUILDER_NAME (ns $EKS_BUILDER_NS) is not reachable — no local fallback (G13)"; }
}

# _ekb_plugin_dir → a directory holding the docker-buildx CLI plugin.
_ekb_plugin_dir() {
  local d
  for d in "${DOCKER_CLI_PLUGIN_DIR:-}" "$HOME/.docker/cli-plugins" /usr/local/lib/docker/cli-plugins \
           /opt/homebrew/lib/docker/cli-plugins /usr/local/libexec/docker/cli-plugins /usr/libexec/docker/cli-plugins /usr/lib/docker/cli-plugins \
           /Applications/Docker.app/Contents/Resources/cli-plugins; do
    [ -n "$d" ] && [ -x "$d/docker-buildx" ] && { echo "$d"; return 0; }
  done
  return 1
}

# eks_docker_config <registry-host> — export DOCKER_CONFIG = a fresh 0700 dir whose
# config.json holds only this registry's auth (12 h ECR token) + the buildx plugin dir.
# Callers remove it with eks_docker_config_cleanup (EXIT trap).
eks_docker_config() {
  local reg="$1" plug dir
  plug="$(_ekb_plugin_dir)" || _ekb_die "docker-buildx plugin not found (set DOCKER_CLI_PLUGIN_DIR)"
  # Leftovers of killed runs: the token inside expires after 12 h — drop dirs older than that.
  # Best-effort: on a shared /tmp (CI shell runner) a dir we cannot remove makes find exit 1,
  # which under set -e killed the deploy with no message (#2227); never fail on cleanup.
  find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'agentos-docker-config.*' -type d -mmin +720 \
    -exec rm -rf {} + 2>/dev/null || true
  dir="$(mktemp -d "${TMPDIR:-/tmp}/agentos-docker-config.XXXXXX")" || _ekb_die "mktemp failed"
  chmod 700 "$dir"
  if [ -n "${DEV_EKS_REGISTRY_AUTH_FILE:-}" ]; then   # auth handed in (CI): copy only this registry's entry
    python3 -I - "$reg" "$plug" "$DEV_EKS_REGISTRY_AUTH_FILE" "$dir/config.json" <<'PY' \
      || { rm -rf "$dir"; _ekb_die "registry auth file has no entry for $reg"; }
import json, os, sys
reg, plug, src, out = sys.argv[1:5]
auth = json.load(open(src)).get("auths", {}).get(reg)
if not auth:
    sys.exit(1)
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as fh:
    json.dump({"auths": {reg: auth}, "cliPluginsExtraDirs": [plug]}, fh)
PY
    EKS_DOCKER_CONFIG="$dir"; export DOCKER_CONFIG="$dir"; return 0
  fi
  aws ecr get-login-password --profile "$DEV_EKS_AWS_PROFILE" --region "$DEV_EKS_AWS_REGION" 2>/dev/null \
    | python3 -I -c '
import base64, json, os, sys
reg, plug, out = sys.argv[1:4]
token = sys.stdin.read().strip()
if not token:
    sys.exit("empty ECR token")
cfg = {"auths": {reg: {"auth": base64.b64encode(("AWS:" + token).encode()).decode()}},
       "cliPluginsExtraDirs": [plug]}
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as fh:
    json.dump(cfg, fh)' "$reg" "$plug" "$dir/config.json" \
    || { rm -rf "$dir"; _ekb_die "ECR login failed (aws ecr get-login-password, profile $DEV_EKS_AWS_PROFILE)"; }
  EKS_DOCKER_CONFIG="$dir"
  export DOCKER_CONFIG="$dir"
}

eks_docker_config_cleanup() {
  [ -n "$EKS_DOCKER_CONFIG" ] && rm -rf "$EKS_DOCKER_CONFIG"
  EKS_DOCKER_CONFIG=""
}

# eks_build_push <dockerfile> <context> <image-ref> <log> [extra buildx args…] — the ONE
# in-cluster build+push (linux/amd64). BASE_REGISTRY points the harbor bases elsewhere.
# The build rides ONE exec stream through the kube API, which the Mac→EKS path drops now and
# then (measured 2026-10-30: "error reading from server: EOF" after a 15 s session-health stall).
# Such a TRANSPORT failure is retried (EKS_BUILD_ATTEMPTS, default 3; BuildKit keeps the layers
# and the synced context, so a retry resumes); any other failure stops at once.
EKS_BUILD_ATTEMPTS="${EKS_BUILD_ATTEMPTS:-3}"
_EKB_TRANSIENT='code = Unavailable|error reading from server: EOF|closed pipe|connection reset|TLS handshake timeout|i/o timeout|failed to dial|context deadline exceeded'
eks_build_push() {
  local df="$1" ctx="$2" ref="$3" log="$4" n=1; shift 4
  [ -n "$EKS_DOCKER_CONFIG" ] || _ekb_die "eks_build_push: registry auth not set up (ecr_login)"
  : >"$log"
  while :; do
    docker buildx build --builder "$EKS_BUILDER_NAME" --platform linux/amd64 --push \
      --provenance=false --sbom=false \
      --build-arg "BASE_REGISTRY=$EKS_BASE_REGISTRY" -t "$ref" -f "$df" "$@" "$ctx" \
      --progress=plain >>"$log" 2>&1 && return 0
    if [ "$n" -ge "$EKS_BUILD_ATTEMPTS" ] || ! tail -5 "$log" | grep -Eq "$_EKB_TRANSIENT"; then
      return 1
    fi
    printf '\n### eks_build_push: transport dropped (attempt %s/%s) — retrying\n' "$n" "$EKS_BUILD_ATTEMPTS" >>"$log"
    sleep $(( n * 5 + RANDOM % 5 ))
    n=$((n + 1))
  done
}
