# shellcheck shell=bash
# scripts/lib/dc-eks.sh — one dc run as a Job INSIDE the dev EKS cluster (spec dc-on-eks, GitLab #1983,
# rule G13). Sourced by scripts/dc/run-eks.sh after eks-builder.sh / eks-job.sh. bash 3.2-safe.
# NO LONGER USED (#2568): replaced by the kit's `cluster/` (kit#434); see scripts/dc/run-eks.sh.
#
# One Job per issue in ns $DC_EKS_NS, ONE pod:
#   cred (init)  copies the tokens of the two operator-made Secrets into an in-memory volume as files the
#                tools read (git credential store, glab config, claude token); the Secrets are mounted
#                NOWHERE else.
#   dc           infra/docker/dc.Dockerfile → scripts/dc/incluster-entrypoint.sh; that volume is its
#                ~/.kiro (masked by the kit's check sandbox and unreadable for Claude Code's sandbox).
# The pod runs in its own user namespace with seccomp Unconfined and an unmasked /proc: the only pod
# configuration, of the five measured on this cluster, in which an unprivileged process can build the
# kit's bubblewrap sandbox (no network, own PID + /proc) — kit docs/ci-eks.md §3.
#
#   DC_EKS_NS        namespace (default dc-kit)
#   DC_EKS_CPU       CPU request of the dc container (default 4)
#   DC_EKS_DEADLINE  Job activeDeadlineSeconds (default 5400)
#   DC_EKS_SECRET_GITLAB / DC_EKS_SECRET_CLAUDE  Secret names (default dc-gitlab / dc-claude), keys
#                    GITLAB_TOKEN / CLAUDE_CODE_OAUTH_TOKEN — created by the operator, never by a script
#   DC_EKS_SECRET_KIRO  optional Secret (default dc-kiro), key KIRO_API_KEY: only for the kit's kiro backend
#   DC_KIT_REF       branch of the kit to run (default: the kit's default branch)
DC_EKS_NS="${DC_EKS_NS:-dc-kit}"
DC_EKS_CPU="${DC_EKS_CPU:-4}"
DC_EKS_DEADLINE="${DC_EKS_DEADLINE:-5400}"
DC_EKS_SECRET_GITLAB="${DC_EKS_SECRET_GITLAB:-dc-gitlab}"
DC_EKS_SECRET_CLAUDE="${DC_EKS_SECRET_CLAUDE:-dc-claude}"
DC_EKS_SECRET_KIRO="${DC_EKS_SECRET_KIRO:-dc-kiro}"

_dc_say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
_dc_err() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; }

# dc_eks_job <file> <job> <image> <issue> <repo-url> <kit-url> <target> <git-name> <git-email> <doctor-only 0|1>
dc_eks_job() {
  local file="$1"; shift
  DC_EKS_CPU="$DC_EKS_CPU" DC_EKS_DEADLINE="$DC_EKS_DEADLINE" DC_EKS_SECRET_GITLAB="$DC_EKS_SECRET_GITLAB" \
    DC_EKS_SECRET_CLAUDE="$DC_EKS_SECRET_CLAUDE" DC_EKS_SECRET_KIRO="$DC_EKS_SECRET_KIRO" \
    DC_KIT_REF="${DC_KIT_REF:-}" python3 -I - "$@" >"$file" <<'PYEOF'
import json, os, sys
from urllib.parse import urlsplit
job, image, issue, repo_url, kit_url, target, git_name, git_email, doctor_only = sys.argv[1:]
cpu = int(os.environ["DC_EKS_CPU"])
host = urlsplit(repo_url).hostname
sched = {
    "nodeSelector": {"kubernetes.io/arch": "amd64", "karpenter.sh/nodepool": "eks-agentos"},
    "tolerations": [{"key": "dedicated", "operator": "Equal", "value": "agentos", "effect": "NoSchedule"}],
}
no_priv = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}
# The tokens reach the script as files of a projected volume and leave as files of the in-memory volume;
# they are never an env value, an argument or a log line.
write_cred = (
    "set -eu; umask 077; S=/secrets; C=/cred; mkdir -p \"$C/glab\"; "
    "G=$(tr -d '[:space:]' < $S/GITLAB_TOKEN); [ -n \"$G\" ] || { echo 'cred: GitLab token empty'; exit 1; }; "
    "printf 'https://oauth2:%s@%s\\n' \"$G\" \"$DC_HOST\" > \"$C/git-credentials\"; "
    "printf 'hosts:\\n    %s:\\n        token: %s\\n        api_protocol: https\\n        git_protocol: https\\n"
    "host: %s\\n' \"$DC_HOST\" \"$G\" \"$DC_HOST\" > \"$C/glab/config.yml\"; "
    "tr -d '[:space:]' < $S/CLAUDE_CODE_OAUTH_TOKEN > \"$C/claude-token\"; "
    "[ -s \"$C/claude-token\" ] || { echo 'cred: Claude token empty'; exit 1; }; "
    "chmod 600 \"$C/git-credentials\" \"$C/glab/config.yml\" \"$C/claude-token\"; "
    # the kiro key is optional: without the Secret the file is simply not there
    "if [ -s $S/KIRO_API_KEY ]; then tr -d '[:space:]' < $S/KIRO_API_KEY > \"$C/kiro-api-key\"; "
    "chmod 600 \"$C/kiro-api-key\"; fi; echo cred: written"
)
cred = {
    "name": "cred", "image": image, "imagePullPolicy": "IfNotPresent", "command": ["bash", "-c", write_cred],
    "env": [{"name": "DC_HOST", "value": host}],
    "resources": {"requests": {"cpu": "100m", "memory": "64Mi"}, "limits": {"memory": "256Mi"}},
    "securityContext": no_priv,
    "volumeMounts": [{"name": "secrets", "mountPath": "/secrets", "readOnly": True},
                     {"name": "cred", "mountPath": "/cred"}],
}
dc = {
    "name": "dc", "image": image, "imagePullPolicy": "IfNotPresent",
    "env": [{"name": "DC_ISSUE", "value": issue}, {"name": "DC_REPO_URL", "value": repo_url},
            {"name": "DC_KIT_URL", "value": kit_url}, {"name": "DC_TARGET", "value": target},
            {"name": "DC_GIT_NAME", "value": git_name}, {"name": "DC_GIT_EMAIL", "value": git_email},
            {"name": "DC_EKS_DOCTOR_ONLY", "value": doctor_only},
            {"name": "DC_KIT_REF", "value": os.environ["DC_KIT_REF"]}],
    "resources": {"requests": {"cpu": str(cpu), "memory": "%dGi" % (cpu * 2)},
                  "limits": {"memory": "%dGi" % (cpu * 3 + 2)}},
    # the sandbox needs to create user/pid/net namespaces and mount a fresh /proc (see header)
    "securityContext": {**no_priv, "procMount": "Unmasked"},
    "volumeMounts": [{"name": "out", "mountPath": "/work/out"},
                     {"name": "cred", "mountPath": "/home/tester/.kiro"}],   # glab rewrites its config file
}
pod = {
    **sched, "restartPolicy": "Never", "automountServiceAccountToken": False, "enableServiceLinks": False,
    "hostUsers": False,
    "securityContext": {"runAsUser": 10001, "runAsGroup": 10001, "runAsNonRoot": True, "fsGroup": 10001,
                        "seccompProfile": {"type": "Unconfined"}},
    "initContainers": [cred], "containers": [dc],
    "volumes": [
        {"name": "out", "emptyDir": {}},
        # also the CLI's config dir (it keeps its own state next to the credential file)
        {"name": "cred", "emptyDir": {"medium": "Memory", "sizeLimit": "64Mi"}},
        {"name": "secrets", "projected": {"defaultMode": 0o400, "sources": [
            {"secret": {"name": os.environ["DC_EKS_SECRET_GITLAB"]}},
            {"secret": {"name": os.environ["DC_EKS_SECRET_CLAUDE"]}},
            {"secret": {"name": os.environ["DC_EKS_SECRET_KIRO"], "optional": True}}]}},
    ],
}
labels = {"app": "dc-run", "job": job, "issue": issue}
print(json.dumps({"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": job, "labels": labels},
                  "spec": {"backoffLimit": 0, "ttlSecondsAfterFinished": 3600,
                           "activeDeadlineSeconds": int(os.environ["DC_EKS_DEADLINE"]),
                           "template": {"metadata": {"labels": labels}, "spec": pod}}}))
PYEOF
}

# dc_eks_secrets_ready <ctx> — both Secrets exist with their key (values are not read).
dc_eks_secrets_ready() {
  local ctx="$1" pair name key
  for pair in "$DC_EKS_SECRET_GITLAB:GITLAB_TOKEN" "$DC_EKS_SECRET_CLAUDE:CLAUDE_CODE_OAUTH_TOKEN"; do
    name="${pair%%:*}"; key="${pair##*:}"
    kubectl --context "$ctx" -n "$DC_EKS_NS" get secret "$name" -o "jsonpath={.data.$key}" 2>/dev/null | grep -q . \
      || { _dc_err "Secret $name (key $key) missing in ns $DC_EKS_NS — the operator creates it (scripts/dc/README.md)"; return 1; }
  done
}

# dc_eks_launch <ctx> <job> <image> <out> <job args of dc_eks_job after image…> — apply, stream, collect, delete.
dc_eks_launch() {
  local ctx="$1" job="$2" image="$3" out="$4" ns="$DC_EKS_NS"; shift 4
  mkdir -p "$out"
  dc_eks_job "$out/job.json" "$job" "$image" "$@" || return 1
  # shellcheck disable=SC2064  # expand now: the trap must clean THIS run
  trap "eks_job_delete '$ctx' '$ns' '$job'; eks_docker_config_cleanup" EXIT INT TERM
  eks_job_apply "$ctx" "$ns" "$out/job.json" || return 1
  _dc_say "job $job · ns $ns · $DC_EKS_CPU CPU"
  _dc_cred_log() { kubectl --context "$ctx" -n "$ns" logs -l "job=$job" -c cred --tail=20 >&2 2>/dev/null; }
  eks_job_wait_pod "$ctx" "$ns" "$job" 180 || { _dc_cred_log; return 1; }
  _dc_say "pod $EKS_JOB_POD $EKS_JOB_PHASE — streaming (the copied results are authoritative)"
  eks_job_follow "$ctx" "$ns" "$EKS_JOB_POD" dc 20 || { _dc_cred_log; return 1; }
  eks_job_copy "$ctx" "$ns" "$EKS_JOB_POD" dc /work/out/results.tgz "$out/results.tgz" || return 1
  tar -xzf "$out/results.tgz" -C "$out" && rm -f "$out/results.tgz"
  eks_job_mark_collected "$ctx" "$ns" "$EKS_JOB_POD" dc
  eks_job_delete "$ctx" "$ns" "$job"
  trap - EXIT INT TERM
  eks_docker_config_cleanup
  case "$EKS_JOB_RC" in ''|*[!0-9]*) return 1 ;; esac
  return "$EKS_JOB_RC"
}
