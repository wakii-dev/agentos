# shellcheck shell=bash
# scripts/lib/e2e-target.sh — the ONE place the shell E2E lanes resolve WHERE they run
# (spec dev-env-eks T-5) and HOW they reach it (spec e2e-public-dial). Python twin:
# scripts/e2e/e2e_target.py (reads what this exports); Playwright:
# services/ui-v2/e2e/helpers/target.ts. bash 3.2-safe.
#
#   E2E_TARGET=eks (the default; the kind sandbox was removed 2026-10-30, GitLab #1579)
#     the dev EKS env: https://$DEV_EKS_HOST (scripts/lib/dev-eks.sh), context eks-agentos-dev
#     from ~/.kube/agentos-eks-dev.yaml. Accounts: E2E_PASSWORD_FILE (default
#     tmp/dev-eks/secrets/e2e-users.json); tokens from the CI realm (DEV_EKS_OIDC_ISSUER).
#
#   E2E_TARGET=preprod (explicit only, GitLab #2292) — the prod cluster before go-live:
#     https://$E2E_PREPROD_HOST (default oshin.frt.vn), realm E2E_PREPROD_OIDC_ISSUER (default
#     ain-prod). Refused unless E2E_CONFIRM_TARGET equals that host. Public dial only, no kube
#     access: KUBECONFIG=/dev/null, E2E_KCTX=preprod-no-kube-context (names no context).
#     Accounts + BFF client default to
#     tmp/prod-agentos/secrets/{e2e-users-prod.json,oidc-bff-client.json}.
#
#   E2E_DIAL — how the socket reaches that host (all three twins read this ONE variable):
#     public (default)  the public URL through Cloudflare, as a user's browser goes: no
#                       port-forward, E2E_CURL_MAP has no --connect-to, no host-resolver rules,
#                       TLS verified (the edge serves a publicly trusted certificate).
#     nginx             the old path, kept as the rollback window until ingress-nginx is
#                       removed (spec prod-istio-routing T-9): URLs keep the public name, the
#                       socket goes to a local port-forward of svc/ingress-nginx-controller
#                       (curl --connect-to, Chromium --host-resolver-rules, python dial), TLS not
#                       verified. In-cluster (--in-cluster) always dials nginx: the dial ports
#                       are socat relays to the ingress ClusterIP (the public host has no
#                       in-cluster DNS — spec e2e-public-dial R-3).
#
# After `e2e_target_init`: E2E_DIAL E2E_HOST E2E_PORT E2E_DIAL_PORT E2E_S3_DIAL_PORT E2E_ORIGIN
# E2E_KCTX KUBECONFIG E2E_PASSWORD_FILE E2E_OIDC_ISSUER E2E_OIDC_CLIENT_FILE
# E2E_HOST_RESOLVER_RULES are exported; E2E_CURL_MAP is an array of curl args (EMPTY on public:
# expand it as ${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"} — bash 3.2 + set -u).
# E2E_DIAL_PORT/E2E_S3_DIAL_PORT are the LOCAL forward ports in both modes, so a client that
# still hard-codes 127.0.0.1 fails loud (connection refused) on public instead of reaching
# whatever else listens on this machine.

E2E_TARGET="${E2E_TARGET:-eks}"
E2E_DIAL="${E2E_DIAL:-public}"
E2E_CURL_MAP=()
E2E_PF_PID=""

_e2e_die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

e2e_target_init() {
  local root
  root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  case "$E2E_TARGET" in
    eks)
      # shellcheck source=dev-eks.sh
      . "$root/scripts/lib/dev-eks.sh"
      dev_eks_check_host
      E2E_HOST="$DEV_EKS_HOST"; E2E_PORT=443
      E2E_DIAL_PORT="${E2E_DIAL_PORT:-9443}"; E2E_S3_DIAL_PORT="${E2E_S3_DIAL_PORT:-9080}"
      # Host ports 80/443 = AgentOps v2 (LIVE); 8080/8443 stay reserved too (other local tools).
      case " $E2E_DIAL_PORT $E2E_S3_DIAL_PORT " in
        *" 80 "*|*" 443 "*|*" 8080 "*|*" 8443 "*)
          _e2e_die "E2E_DIAL_PORT/E2E_S3_DIAL_PORT must not be 80/443/8080/8443 (reserved on this machine)" ;;
      esac
      E2E_ORIGIN="https://$E2E_HOST"
      E2E_KCTX="eks-agentos-dev"
      KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
      E2E_PASSWORD_FILE="${E2E_PASSWORD_FILE:-$DEV_EKS_SECRETS_DIR/e2e-users.json}"
      [ -f "$E2E_PASSWORD_FILE" ] || _e2e_die "E2E accounts file missing: $E2E_PASSWORD_FILE (E2E_PASSWORD_FILE)"
      E2E_OIDC_ISSUER="$DEV_EKS_OIDC_ISSUER"
      E2E_OIDC_CLIENT_FILE="$DEV_EKS_OIDC_CLIENT_FILE"
      case "$E2E_DIAL" in
        public)
          E2E_CURL_MAP=(); E2E_HOST_RESOLVER_RULES="" ;;
        nginx)
          # s3.<host> on BOTH schemes: :80 (http object URLs) and :443 (https, the Cloudflare
          # edge URL) — the ingress serves s3.<host> on its TLS port too. -k: the forwarded
          # ingress is not the edge, its certificate is not checked (as before this mode).
          # shellcheck disable=SC2034  # read by the sourcing script (curl args)
          E2E_CURL_MAP=(-k --connect-to "$E2E_HOST:443:127.0.0.1:$E2E_DIAL_PORT"
                        --connect-to "s3.$E2E_HOST:443:127.0.0.1:$E2E_DIAL_PORT"
                        --connect-to "s3.$E2E_HOST:80:127.0.0.1:$E2E_S3_DIAL_PORT")
          E2E_HOST_RESOLVER_RULES="MAP $E2E_HOST:443 127.0.0.1:$E2E_DIAL_PORT, MAP s3.$E2E_HOST:443 127.0.0.1:$E2E_DIAL_PORT, MAP s3.$E2E_HOST:80 127.0.0.1:$E2E_S3_DIAL_PORT" ;;
        *) _e2e_die "E2E_DIAL must be public or nginx, got '$E2E_DIAL'" ;;
      esac
      export KUBECONFIG E2E_PASSWORD_FILE E2E_OIDC_ISSUER E2E_OIDC_CLIENT_FILE E2E_HOST_RESOLVER_RULES
      ;;
    preprod)
      # The prod cluster before go-live (B 2026-11-19, GitLab #2292). NEVER a default: it needs
      # E2E_TARGET=preprod AND E2E_CONFIRM_TARGET equal to the host it resolves to. Public dial
      # only. No kube context from the runner (prod's API is private, read-only checks run on
      # the jump): KUBECONFIG=/dev/null, so a lane step that calls kubectl fails loud.
      E2E_HOST="${E2E_PREPROD_HOST:-oshin.frt.vn}"; E2E_PORT=443
      [ "${E2E_CONFIRM_TARGET:-}" = "$E2E_HOST" ] \
        || _e2e_die "E2E_TARGET=preprod is the prod cluster: set E2E_CONFIRM_TARGET=$E2E_HOST to confirm"
      [ "$E2E_DIAL" = public ] || _e2e_die "E2E_TARGET=preprod dials public only, got E2E_DIAL='$E2E_DIAL'"
      E2E_DIAL_PORT="${E2E_DIAL_PORT:-9443}"; E2E_S3_DIAL_PORT="${E2E_S3_DIAL_PORT:-9080}"
      E2E_ORIGIN="https://$E2E_HOST"
      # A name no kubeconfig has (twin of e2e_target.NO_KUBE_KCTX): `kubectl --context $E2E_KCTX`
      # fails "context does not exist"; an empty --context would fall back to a current-context.
      E2E_KCTX="preprod-no-kube-context"
      KUBECONFIG=/dev/null
      E2E_PASSWORD_FILE="${E2E_PASSWORD_FILE:-$root/tmp/prod-agentos/secrets/e2e-users-prod.json}"
      [ -f "$E2E_PASSWORD_FILE" ] || _e2e_die "E2E accounts file missing: $E2E_PASSWORD_FILE (E2E_PASSWORD_FILE)"
      E2E_OIDC_ISSUER="${E2E_PREPROD_OIDC_ISSUER:-https://keycloak.frt.vn/realms/ain-prod}"
      E2E_OIDC_CLIENT_FILE="${E2E_OIDC_CLIENT_FILE:-$root/tmp/prod-agentos/secrets/oidc-bff-client.json}"
      # shellcheck disable=SC2034  # read by the sourcing script (curl args)
      E2E_CURL_MAP=(); E2E_HOST_RESOLVER_RULES=""
      export KUBECONFIG E2E_PASSWORD_FILE E2E_OIDC_ISSUER E2E_OIDC_CLIENT_FILE E2E_HOST_RESOLVER_RULES \
        E2E_CONFIRM_TARGET
      ;;
    *) _e2e_die "E2E_TARGET must be eks or preprod (the kind target was removed, GitLab #1579), got '$E2E_TARGET'" ;;
  esac
  export E2E_TARGET E2E_DIAL E2E_HOST E2E_PORT E2E_DIAL_PORT E2E_S3_DIAL_PORT E2E_ORIGIN E2E_KCTX
}

# e2e_has_kube → 0 when the target is reachable by kubectl from this runner (eks), 1 on preprod.
e2e_has_kube() { [ "$E2E_TARGET" != preprod ]; }

_e2e_tcp_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# e2e_pf_start <log-file> — E2E_DIAL=nginx only: the ingress port-forward (443→E2E_DIAL_PORT,
# 80→E2E_S3_DIAL_PORT) on 127.0.0.1. Reuses a forward that already answers. Kill with
# e2e_pf_stop (kubectl itself is $!, not a subshell — see e2e-local.sh start_pg_forward).
# E2E_DIAL=public: nothing to open (no-op, success).
e2e_pf_start() {
  local i=1
  [ "$E2E_DIAL" = nginx ] || return 0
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
