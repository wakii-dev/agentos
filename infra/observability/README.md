# AgentOps observability — SLO monitoring (enterprise-scale-25k R-14 / T-8)

Minimal **kube-prometheus-stack** (Prometheus + Grafana, **no Alertmanager
receivers**) plus the AgentOps **ServiceMonitors/PodMonitors**, **SLO recording
rules**, **multi-window burn-rate alerts**, and a **Grafana dashboard** for the 6
SLOs (spec `docs/specs/enterprise-scale-25k.html` R-1…R-6).

> This is **prepared, not installed**. Run the install script explicitly on a kind
> cluster. vLLM scraping is GPU-gated (TD-0306) and takes effect when vLLM deploys.

## Layout

```
infra/observability/
├── install-kube-prometheus-stack.sh      # explicit installer (ns ho-agentops-obs)
├── values-kube-prometheus-stack.yaml      # minimal values: prom+grafana, AM off
├── servicemonitors/
│   ├── agentops-api.yaml                   # PodMonitor → api :8000 /metrics
│   ├── agentops-worker.yaml                # PodMonitor → worker :9100 /metrics
│   └── vllm.yaml                           # ServiceMonitor → vLLM composer+guard
├── rules/
│   ├── slo-recording-rules.yaml            # SLIs (availability/TTFT/full) + p95
│   └── slo-burn-rate-alerts.yaml           # multi-window multi-burn-rate alerts
└── dashboards/
    └── slo-overview.json                   # Grafana dashboard (per-tenant SLOs + platform)
```

## Install (kind)

```bash
bash infra/observability/install-kube-prometheus-stack.sh      # ~pins chart 92.3.0
# Grafana:    kubectl -n ho-agentops-obs port-forward svc/kube-prometheus-stack-grafana 3000:80   # admin/admin
# Prometheus: kubectl -n ho-agentops-obs port-forward svc/kube-prometheus-stack-prometheus 9090:9090
```

The stack's Prometheus is configured (`*SelectorNilUsesHelmValues: false`,
`*NamespaceSelector: {}`) to discover the AgentOps monitors/rules in **any**
namespace; the CRs also carry `release: kube-prometheus-stack` so discovery works
either way.

## SLOs → signals

| SLO | Requirement | Source metric (API, SSE boundary) | Rule / panel |
|-----|-------------|------------------------------------|--------------|
| R-1 | TTFT p95 (cache/FAQ ≤1s, T2 ≤2s) | `agentops_kb_first_frame_seconds{tenant,tier}` | `slo:kb_ttft:*`, `tenant:kb_ttft_seconds:p95_5m` |
| R-2 | full answer p95 (FAQ ≤3s, T2 ≤8s) | `agentops_kb_turn_seconds{tenant,tier}` | `slo:kb_full:*`, `tenant:kb_turn_seconds:p95_5m` |
| R-3 | availability ≥99.9% | `agentops_kb_turn_errors_total` + `_turn_seconds_count` | `slo:kb_availability:*` |
| R-4 | error rate <0.5% | same | `KbErrorRateHigh` |
| R-5 | tenant fairness | per-tenant p95 recording rules | dashboard panels 4/5 (legend by tenant) |
| R-6 | backpressure "busy" <1% | `agentops_llm_concurrency_rejected_total` | `slo:kb_backpressure:*`, `KbBackpressureBusyHigh` |

Burn-rate alerts follow the Google SRE Workbook multi-window pattern: a **fast-burn
page** (5m AND 1h windows at 14.4× budget) and a **slow-burn ticket** (30m AND 6h at
6×). Alertmanager is disabled; alerts are evaluated by Prometheus and visible in its
`/alerts` UI and Grafana Alerting.

## Cross-component metric dependencies (parallel Stage-1 agents)

Two dashboard panels reference series produced by **other** Stage-1 agents and show
**No Data** until those land. The names below are the **expected** spellings — if the
owning agent names them differently, update the panel expr (one line each):

| Panel | Expected metric | Owner |
|-------|-----------------|-------|
| Admission queue (R-13) | `agentops_admission_queue_depth`, `agentops_admission_wait_seconds_bucket` | E1-bp / T-7 |
| Redis errors (R-11/R-17) | `agentops_redis_errors_total{op}` | E1-redis / T-15 |

Everything else references metrics that already exist on the API `/metrics` registry
(`agentops_kb_*`, `agentops_llm_*`, `agentops_db_pool_*`).

## vLLM scraping caveat

vLLM serves `/metrics` on the **same port** as inference, and its NetworkPolicy only
admits api/worker. To let Prometheus scrape it, deploy the vLLM chart with
`networkPolicy.monitoring.enabled=true` and `networkPolicy.monitoring.namespace=ho-agentops-obs`.

## Validate without installing

```bash
# Chart values render:
helm template kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --version 92.3.0 -f values-kube-prometheus-stack.yaml >/dev/null && echo OK
# Rules (promtool via docker — PrometheusRule .spec extracted to a plain rules file):
python - <<'PY' > /tmp/rules.yaml
import yaml,sys
for f in ["rules/slo-recording-rules.yaml","rules/slo-burn-rate-alerts.yaml"]:
    doc=yaml.safe_load(open(f)); print(yaml.safe_dump({"groups":doc["spec"]["groups"]}))
PY
docker run --rm -v /tmp/rules.yaml:/r.yaml prom/prometheus promtool check rules /r.yaml
```
