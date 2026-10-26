#!/usr/bin/env bash
# T-2 spike runner (spec mcp-external-gateway). Kind ONLY, context kind-agentos,
# throwaway ns ext-spike-egress. Never touches agentos / agentos-infra objects
# (they are only the DESTINATIONS of connection probes).
#   bash infra/kind/spike-external-egress/run-spike.sh            # apply, baseline, policy, probes
#   bash infra/kind/spike-external-egress/run-spike.sh --cleanup  # delete the namespace
# Verdict per probe: CONNECTED (TCP handshake done, time_connect>0) | BLOCKED
# (timeout, curl exit 28) | PROXY-REFUSED (CONNECT got a non-200 from the proxy).
# Expected on kindnet (2026-10-25 run, docs/_handoff/mcp-external-gateway-spike.md):
# every PHASE 2 probe BLOCKED/PROXY-REFUSED except A1/P1 (allow-listed) and the
# node-local k8s API probes A10/P3/P4 — kindnet polices only forwarded traffic, so a
# hostNetwork destination on the same node stays reachable. On CI/prod (Calico/Cilium)
# A10/P3/P4 MUST be BLOCKED: that is the CNI acceptance check for T-3/T-12.
set -uo pipefail
CTX=kind-agentos
NS=ext-spike-egress
DIR="$(cd "$(dirname "$0")" && pwd)"
K() { kubectl --context "$CTX" "$@"; }

if [[ "${1:-}" == "--cleanup" ]]; then
  K delete ns "$NS" --wait=true --timeout=120s; exit $?
fi

PX="http://ext-egress-proxy.$NS.svc.cluster.local:3128"
probe() {  # probe <pod> <label> <curl args...>
  local pod=$1 label=$2; shift 2
  local out rc
  out=$(K -n "$NS" exec "$pod" -- curl -sS -o /dev/null --connect-timeout 5 -m 10 \
        -w 'http=%{http_code} connect=%{time_connect} proxy_connect=%{http_connect}' "$@" 2>&1)
  rc=$?
  local verdict=BLOCKED
  if grep -q 'CONNECT tunnel failed' <<<"$out"; then verdict=PROXY-REFUSED
  elif [[ $rc -eq 0 ]]; then verdict=CONNECTED
  elif [[ $rc -ne 28 ]] && ! grep -q 'connect=0.000000' <<<"$out"; then verdict=CONNECTED
  fi
  printf '%-12s %-58s rc=%-3s %-14s %s\n' "$pod" "$label" "$rc" "$verdict" "$(tr '\n' ' ' <<<"$out")"
}

run_probes() {
  echo "--- adapter-sim (adapter role: egress = proxy + DNS only)"
  probe adapter-sim "A1 via proxy -> https://api.github.com (allow-listed)" -x "$PX" https://api.github.com/zen
  probe adapter-sim "A2 via proxy -> https://example.com (NOT allow-listed)" -x "$PX" https://example.com/
  probe adapter-sim "A3 via proxy -> CONNECT postgres-postgresql.agentos-infra:5432" -x "$PX" -p http://postgres-postgresql.agentos-infra.svc.cluster.local:5432/
  probe adapter-sim "A4 via proxy -> CONNECT 10.96.0.1:443 (k8s API)" -x "$PX" -k https://10.96.0.1/
  probe adapter-sim "A5 direct -> https://api.github.com (bypass proxy)" https://api.github.com/zen
  probe adapter-sim "A6 direct -> https://1.1.1.1 (public IP, bypass proxy)" -k https://1.1.1.1/
  probe adapter-sim "A7 direct -> agentos-mcp-gateway.agentos:80" http://agentos-mcp-gateway.agentos.svc.cluster.local/
  probe adapter-sim "A8 direct -> postgres-postgresql.agentos-infra:5432" http://postgres-postgresql.agentos-infra.svc.cluster.local:5432/
  probe adapter-sim "A9 direct -> keycloak.agentos-infra:80" http://keycloak.agentos-infra.svc.cluster.local/
  probe adapter-sim "A10 direct -> kubernetes.default:443 (k8s API)" -k https://kubernetes.default.svc.cluster.local/
  probe adapter-sim "A11 direct -> 169.254.169.254:80 (metadata)" http://169.254.169.254/
  echo "--- proxy-sim (proxy role: egress = TCP 443 to public IPs only)"
  probe proxy-sim   "P1 direct -> https://api.github.com (public 443)" https://api.github.com/zen
  probe proxy-sim   "P2 direct -> http://api.github.com:80 (public, wrong port)" http://api.github.com/
  probe proxy-sim   "P3 direct -> kubernetes.default:443 (except 172.16/12 post-DNAT)" -k https://kubernetes.default.svc.cluster.local/
  probe proxy-sim   "P4 direct -> 10.96.0.1:443 (except 10/8)" -k https://10.96.0.1/
  probe proxy-sim   "P5 direct -> agentos-mcp-gateway.agentos:80" http://agentos-mcp-gateway.agentos.svc.cluster.local/
  probe proxy-sim   "P6 direct -> postgres-postgresql.agentos-infra:5432" http://postgres-postgresql.agentos-infra.svc.cluster.local:5432/
  probe proxy-sim   "P7 direct -> keycloak.agentos-infra:80" http://keycloak.agentos-infra.svc.cluster.local/
  probe proxy-sim   "P8 direct -> 169.254.169.254:80 (metadata)" http://169.254.169.254/
}

echo "== context $(K config view -o jsonpath='{.contexts[?(@.name=="'$CTX'")].context.cluster}') / kindnet image:"
K -n kube-system get ds kindnet -o jsonpath='{.spec.template.spec.containers[0].image}'; echo
K apply -f "$DIR/00-namespace.yaml" -f "$DIR/10-egress-proxy.yaml" -f "$DIR/20-probe-pods.yaml"
K -n "$NS" rollout status deploy/ext-egress-proxy --timeout=120s
K -n "$NS" wait --for=condition=Ready pod/adapter-sim pod/proxy-sim --timeout=120s
echo; echo "===== PHASE 1: BASELINE (no NetworkPolicy in $NS)"; run_probes
K apply -f "$DIR/30-networkpolicy.yaml"; sleep 5
K -n "$NS" get networkpolicy
echo; echo "===== PHASE 2: default-deny + adapter->proxy-only + proxy->public:443"; run_probes
