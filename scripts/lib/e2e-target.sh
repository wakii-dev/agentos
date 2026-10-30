# scripts/lib/e2e-target.sh — the ONE place the shell E2E lanes resolve WHERE they run
# (spec dev-env-eks T-5). Python twin: scripts/e2e/e2e_target.py (reads what this exports);
# Playwright: services/ui-v2/e2e/helpers/target.ts. bash 3.2-safe.
#
#   E2E_TARGET=kind (default)  the kind sandbox: https://agentos.test:8443, context
#                              kind-agentos, curl --resolve agentos.test:8443:127.0.0.1 —
#                              exactly what every lane did before this file existed.
#   E2E_TARGET=eks             the dev EKS env: https://$DEV_EKS_HOST (scripts/lib/dev-eks.sh),
#                              context eks-agentos-dev from ~/.kube/agentos-eks-dev.yaml. No
#                              public entry point yet, so every client keeps the PUBLIC URL
#                              and only the socket goes to a local ingress port-forward:
#                              curl --connect-to, Chromium --host-resolver-rules, python dial.
#                              Accounts: E2E_PASSWORD_FILE (default tmp/dev-eks/secrets/
#                              e2e-users.json); tokens from the CI realm (DEV_EKS_OIDC_ISSUER).
#
# After `e2e_target_init`: E2E_HOST E2E_PORT E2E_DIAL_PORT E2E_S3_DIAL_PORT E2E_ORIGIN
# E2E_KCTX (+ eks: KUBECONFIG E2E_PASSWORD_FILE E2E_OIDC_ISSUER E2E_OIDC_CLIENT_FILE
# E2E_HOST_RESOLVER_RULES) are exported; E2E_CURL_MAP is an array for curl.

E2E_TARGET="${E2E_TARGET:-kind}"
E2E_CURL_MAP=()
E2E_PF_PID=""

_e2e_die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

e2e_target_init() {
  local root
  root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  case "$E2E_TARGET" in
    kind)
      E2E_HOST="agentos.test"; E2E_PORT=8443; E2E_DIAL_PORT=8443; E2E_S3_DIAL_PORT=8080
      E2E_ORIGIN="https://agentos.test:8443"
      E2E_KCTX="${KUBE_CONTEXT:-kind-agentos}"
      E2E_CURL_MAP=(--resolve "agentos.test:8443:127.0.0.1")
      ;;
    eks)
      # shellcheck source=dev-eks.sh
      . "$root/scripts/lib/dev-eks.sh"
      dev_eks_check_host
      E2E_HOST="$DEV_EKS_HOST"; E2E_PORT=443
      E2E_DIAL_PORT="${E2E_DIAL_PORT:-9443}"; E2E_S3_DIAL_PORT="${E2E_S3_DIAL_PORT:-9080}"
      # Host ports 80/443 = AgentOps v2 (LIVE), 8080/8443 = the v3 kind sandbox: never ours.
      case " $E2E_DIAL_PORT $E2E_S3_DIAL_PORT " in
        *" 80 "*|*" 443 "*|*" 8080 "*|*" 8443 "*)
          _e2e_die "E2E_DIAL_PORT/E2E_S3_DIAL_PORT must not be 80/443/8080/8443 (v2 + kind own them)" ;;
      esac
      E2E_ORIGIN="https://$E2E_HOST"
      E2E_KCTX="eks-agentos-dev"
      KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
      E2E_PASSWORD_FILE="${E2E_PASSWORD_FILE:-$DEV_EKS_SECRETS_DIR/e2e-users.json}"
      [ -f "$E2E_PASSWORD_FILE" ] || _e2e_die "E2E accounts file missing: $E2E_PASSWORD_FILE (E2E_PASSWORD_FILE)"
      E2E_OIDC_ISSUER="$DEV_EKS_OIDC_ISSUER"
      E2E_OIDC_CLIENT_FILE="$DEV_EKS_OIDC_CLIENT_FILE"
      # s3.<host> on BOTH schemes: :80 (http object URLs) and :443 (https, the Cloudflare
      # edge URL) — the ingress serves s3.<host> on its TLS port too.
      E2E_CURL_MAP=(--connect-to "$E2E_HOST:443:127.0.0.1:$E2E_DIAL_PORT"
                    --connect-to "s3.$E2E_HOST:443:127.0.0.1:$E2E_DIAL_PORT"
                    --connect-to "s3.$E2E_HOST:80:127.0.0.1:$E2E_S3_DIAL_PORT")
      E2E_HOST_RESOLVER_RULES="MAP $E2E_HOST:443 127.0.0.1:$E2E_DIAL_PORT, MAP s3.$E2E_HOST:443 127.0.0.1:$E2E_DIAL_PORT, MAP s3.$E2E_HOST:80 127.0.0.1:$E2E_S3_DIAL_PORT"
      export KUBECONFIG E2E_PASSWORD_FILE E2E_OIDC_ISSUER E2E_OIDC_CLIENT_FILE E2E_HOST_RESOLVER_RULES
      ;;
    *) _e2e_die "E2E_TARGET must be kind or eks, got '$E2E_TARGET'" ;;
  esac
  export E2E_TARGET E2E_HOST E2E_PORT E2E_DIAL_PORT E2E_S3_DIAL_PORT E2E_ORIGIN E2E_KCTX
}

_e2e_tcp_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# e2e_pf_start <log-file> — eks only: the ingress port-forward (443→E2E_DIAL_PORT,
# 80→E2E_S3_DIAL_PORT) on 127.0.0.1. Reuses a forward that already answers. Kill with
# e2e_pf_stop (kubectl itself is $!, not a subshell — see e2e-local.sh start_pg_forward).
e2e_pf_start() {
  [ "$E2E_TARGET" = "eks" ] || return 0
  local i=1
  if _e2e_tcp_open "$E2E_DIAL_PORT"; then return 0; fi
  kubectl --context "$E2E_KCTX" port-forward --address 127.0.0.1 -n ingress-nginx \
    svc/ingress-nginx-controller "$E2E_DIAL_PORT:443" "$E2E_S3_DIAL_PORT:80" >"$1" 2>&1 &
  E2E_PF_PID=$!
  until _e2e_tcp_open "$E2E_DIAL_PORT"; do
    if [ "$i" -gt 30 ] || ! kill -0 "$E2E_PF_PID" 2>/dev/null; then
      printf 'ingress port-forward to %s never came up — %s\n' "$E2E_KCTX" "$1" >&2
      e2e_pf_stop; return 1
    fi
    sleep 1; i=$((i + 1))
  done
}

e2e_pf_stop() {
  [ -n "$E2E_PF_PID" ] || return 0
  kill "$E2E_PF_PID" >/dev/null 2>&1
  wait "$E2E_PF_PID" >/dev/null 2>&1
  E2E_PF_PID=""
}
