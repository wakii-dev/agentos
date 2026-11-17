#!/usr/bin/env bash
# incluster-entrypoint.sh — PID-1 script of the E2E runner image (infra/docker/e2e.Dockerfile,
# spec dev-env-eks T-5 stage 3). Runs `scripts/e2e-local.sh --target eks "$@"` INSIDE the dev
# EKS cluster, unchanged — the lanes see exactly what they see from the Mac, only the moving
# parts that cost 0.5–0.8 s/request and dropped mid-lane are replaced by in-cluster ones:
#
#   kube API      a kubeconfig whose context is `eks-agentos-dev` (the ONE allowed name), user =
#                 this pod's ServiceAccount token, server = kubernetes.default.svc. The cluster
#                 entry is named `in-cluster:cluster/<dev cluster>` so the sandbox guard
#                 (scripts/lib/sandbox-targets.sh) accepts it by the same rule as on the Mac.
#   ingress       socat on 127.0.0.1:$E2E_DIAL_PORT/$E2E_S3_DIAL_PORT → the ingress ClusterIP
#                 (:443/:80) — the very ports the resolvers dial with E2E_DIAL=nginx
#                 (scripts/lib/e2e-target.sh reuses a forward that already answers), so no
#                 client changes its mapping. E2E_DIAL is pinned to nginx here: a pod cannot
#                 resolve the public host (spec e2e-public-dial R-3).
#   accounts      the Secret volume (/e2e-secrets) copied to owner-only files (the resolvers
#                 refuse group-readable files; the Secret volume is root:fsGroup 0440).
#
# Then: run dir + console log → /work/out/run.tgz, exit code → /work/out/rc, and wait (bounded)
# for the launcher (scripts/lib/e2e-incluster.sh) to collect and touch /work/out/collected.
# Exit = the lane loop's exit code (same contract as e2e-local.sh).
set -uo pipefail

REPO=/work
OUT="$REPO/out"
SECRETS_DIR="${E2E_SECRETS_MOUNT:-/e2e-secrets}"
SA=/var/run/secrets/kubernetes.io/serviceaccount
: "${E2E_INGRESS_ADDR:?E2E_INGRESS_ADDR (ingress ClusterIP) is required}"
: "${E2E_KUBE_CLUSTER:?E2E_KUBE_CLUSTER (cluster entry name) is required}"
E2E_DIAL_PORT="${E2E_DIAL_PORT:-9443}"
E2E_S3_DIAL_PORT="${E2E_S3_DIAL_PORT:-9080}"
[ "${E2E_DIAL:-nginx}" = nginx ] \
  || { echo "incluster-entrypoint: E2E_DIAL=${E2E_DIAL} — in-cluster runs dial nginx only (no in-cluster DNS for the public host)" >&2; exit 1; }
export E2E_DIAL=nginx
COLLECT_WAIT="${E2E_COLLECT_WAIT:-900}"

die() { echo "incluster-entrypoint: $*" >&2; exit 1; }   # setup failure => pod Failed
mkdir -p "$OUT" "$HOME/.kube" "$HOME/.e2e" && chmod 700 "$HOME/.kube" "$HOME/.e2e" \
  || die "cannot create $OUT / HOME dirs (uid $(id -u))"

# ── kubeconfig (no secret in it: the token stays in the projected SA file) ──
KUBECONFIG="$HOME/.kube/agentos-eks-dev.yaml"
cat >"$KUBECONFIG" <<EOF
apiVersion: v1
kind: Config
clusters:
- name: ${E2E_KUBE_CLUSTER}
  cluster:
    server: https://kubernetes.default.svc
    certificate-authority: ${SA}/ca.crt
users:
- name: e2e-runner
  user:
    tokenFile: ${SA}/token
contexts:
- name: eks-agentos-dev
  context:
    cluster: ${E2E_KUBE_CLUSTER}
    user: e2e-runner
    namespace: agentos
current-context: eks-agentos-dev
EOF
[ -s "$KUBECONFIG" ] || die "cannot write $KUBECONFIG"
chmod 600 "$KUBECONFIG"
export KUBECONFIG DEV_EKS_KUBECONFIG="$KUBECONFIG"

# ── accounts: owner-only copies (contents never printed) ──
for f in e2e-users.json oidc-client.json; do
  [ -f "$SECRETS_DIR/$f" ] || die "missing $SECRETS_DIR/$f (Secret agentos-e2e-runner)"
  install -m 600 "$SECRETS_DIR/$f" "$HOME/.e2e/$f" || die "cannot copy $f"
done
export E2E_PASSWORD_FILE="$HOME/.e2e/e2e-users.json"
export DEV_EKS_OIDC_CLIENT_FILE="$HOME/.e2e/oidc-client.json"

# ── ingress on the resolvers' dial ports ──
socat "TCP-LISTEN:$E2E_DIAL_PORT,bind=127.0.0.1,fork,reuseaddr" "TCP:$E2E_INGRESS_ADDR:443" &
socat "TCP-LISTEN:$E2E_S3_DIAL_PORT,bind=127.0.0.1,fork,reuseaddr" "TCP:$E2E_INGRESS_ADDR:80" &
export E2E_DIAL_PORT E2E_S3_DIAL_PORT

echo "==> in-cluster E2E runner · $(date '+%F %T') · ingress $E2E_INGRESS_ADDR · args: $*"
# A virtual display for the headed lanes (device2's extension needs a real, non-headless
# Chromium) WITH a window manager: without one X has no minimize/iconify, so device2's
# "job window minimized" check can never pass. Headless lanes ignore both.
xvfb-run -a -s "-screen 0 1920x1080x24" \
  bash -c 'openbox >/dev/null 2>&1 & sleep 1; exec bash "$0" --target eks "$@"' \
  "$REPO/scripts/e2e-local.sh" "$@" 2>&1 | tee "$OUT/console.log"
rc="${PIPESTATUS[0]}"

run_dir="$(ls -1dt "$REPO"/tmp/e2e-local/*/ 2>/dev/null | head -1)"
if [ -n "$run_dir" ]; then
  cp "$OUT/console.log" "$run_dir/console.log"
  tar -C "$REPO/tmp/e2e-local" -czf "$OUT/run.tgz" "$(basename "$run_dir")"
else
  tar -C "$OUT" -czf "$OUT/run.tgz" console.log
fi
echo "$rc" >"$OUT/rc"
echo "==> lanes done (exit $rc) — waiting up to ${COLLECT_WAIT}s for the launcher to collect"
i=0
while [ ! -f "$OUT/collected" ] && [ "$i" -lt "$COLLECT_WAIT" ]; do sleep 5; i=$((i + 5)); done
exit "$rc"
