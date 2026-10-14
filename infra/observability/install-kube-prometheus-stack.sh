#!/usr/bin/env bash
# Install kube-prometheus-stack (minimal: Prometheus + Grafana, NO Alertmanager
# receivers) into ns ho-agentops-obs, then apply the AgentOps SLO monitors, rules,
# and dashboard. Spec docs/specs/enterprise-scale-25k.html R-14 / T-8.
#
# This is INVOKED EXPLICITLY (never auto-run). It installs the Prometheus Operator
# CRDs (ServiceMonitor/PodMonitor/PrometheusRule), so the AgentOps CRs are applied
# AFTER the chart. Idempotent (helm upgrade --install + kubectl apply).
#
# Usage:  bash infra/observability/install-kube-prometheus-stack.sh
# Env:    OBS_NAMESPACE (ho-agentops-obs) OBS_RELEASE (kube-prometheus-stack)
#         OBS_CHART_VERSION (92.3.0) OBS_TIMEOUT (600s)
set -euo pipefail

NS="${OBS_NAMESPACE:-ho-agentops-obs}"
RELEASE="${OBS_RELEASE:-kube-prometheus-stack}"
CHART_VERSION="${OBS_CHART_VERSION:-92.3.0}"
TIMEOUT="${OBS_TIMEOUT:-600s}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for bin in helm kubectl; do
  command -v "$bin" >/dev/null 2>&1 || { echo "ERROR: $bin not found on PATH" >&2; exit 1; }
done

echo "==> helm repo prometheus-community"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null

echo "==> namespace $NS"
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -

echo "==> helm upgrade --install $RELEASE (kube-prometheus-stack $CHART_VERSION)"
helm upgrade --install "$RELEASE" prometheus-community/kube-prometheus-stack \
  --namespace "$NS" \
  --version "$CHART_VERSION" \
  -f "$HERE/values-kube-prometheus-stack.yaml" \
  --wait --timeout "$TIMEOUT"

echo "==> apply AgentOps ServiceMonitors / PodMonitors + SLO rules"
kubectl apply -f "$HERE/servicemonitors/"
kubectl apply -f "$HERE/rules/"

echo "==> load the AgentOps SLO Grafana dashboard (sidecar picks up the labelled ConfigMap)"
kubectl -n "$NS" create configmap agentops-slo-dashboard \
  --from-file=slo-overview.json="$HERE/dashboards/slo-overview.json" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" label configmap agentops-slo-dashboard grafana_dashboard=1 --overwrite

cat <<EOF

Done. Access:
  Grafana:    kubectl -n $NS port-forward svc/${RELEASE}-grafana 3000:80   # admin / admin (kind only)
  Prometheus: kubectl -n $NS port-forward svc/${RELEASE}-prometheus 9090:9090
  Alerts:     Prometheus UI → /alerts  (Alertmanager is disabled by design)

Verify scrape targets are UP:  Prometheus UI → Status → Targets
  expect: podMonitor/ho-agentops/agentops-api, .../agentops-worker  (vLLM when GPU-deployed)
EOF
