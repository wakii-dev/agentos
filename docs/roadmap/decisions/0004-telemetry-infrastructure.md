# ADR-0004 — Telemetry infrastructure: OpenTelemetry SDK → OTLP Collector → Tempo / Loki / Mimir / Grafana

**Status:** Accepted (auto-locked)
**Auto-lock rationale:** Single decision-maker (vendor.01@frt.vn) + audit-based: backend services already initialize the OpenTelemetry SDK (`services/api/app.py:35-67` defines `_init_otel()` which boots a `TracerProvider` with `OTLPSpanExporter`; FastAPI auto-instrumented at `app.py:137-144`) and ship to the cluster collector `otel-opentelemetry-collector.ho-agentops-infra:4317`. The full stack (Tempo + Loki + Mimir + Grafana on Ceph S3) is specified in `docs/devops-deployment/observability-stack.md:1-1174`. The Python deps (`opentelemetry-sdk>=1.27`, `opentelemetry-exporter-otlp>=1.27`, `opentelemetry-instrumentation-fastapi>=0.48b0`) are pinned in `services/requirements.txt:15-17`. This ADR codifies the chosen stack and the emit pattern.
**PM revisit deadline:** 2026-06-19 (30 days from 2026-05-20)
**Date:** 2026-05-20
**Decider:** vendor.01@frt.vn
**Affected pillars / streams:** Pillar 04 (BE — Production Hardening, Phase 4D Agent Observability) · Pillar 03 (FE — S13 E9 web telemetry) · Pillar 05 (DevOps — Observability Stack)
**Related plan(s):** `docs/plans/roadmap-reset-master-plan.html` §4 row D-004 · `docs/devops-deployment/observability-stack.md` · `docs/devops-deployment/observability-standard.md`

---

## Context

Three streams (S13 E9 web telemetry, Production Hardening, Phase 4D Agent Observability) all needed to land emit code, but without a locked SDK + backend choice each stream risked picking a different exporter / log format / vendor. The DevOps deep-refresh (SHA `8f794e5` and follow-up `e230821`) already chose Tempo / Loki / Mimir / Grafana on self-hosted Ceph S3 for prod backend; the BE code has been emitting OTLP since the API was scaffolded.

**Audit evidence:**

- `services/requirements.txt:15-17` — `opentelemetry-sdk>=1.27`, `opentelemetry-exporter-otlp>=1.27`, `opentelemetry-instrumentation-fastapi>=0.48b0`.
- `services/api/app.py:35-67` — `_init_otel()` boots `TracerProvider(resource=Resource.create({"service.name": ...}))`, attaches `BatchSpanProcessor(OTLPSpanExporter(endpoint=$OTEL_EXPORTER_OTLP_ENDPOINT or "http://otel-opentelemetry-collector.ho-agentops-infra:4317", insecure=True))`; invoked at import time (line 67).
- `services/api/app.py:137-144` — `FastAPIInstrumentor.instrument_app(app)` auto-instrumentation; skipped with INFO log if package not installed.
- `services/runtime/observability.py:8-13` — `get_tracer(name)` resolves `opentelemetry.trace.get_tracer(name)` with no-op fallback when SDK is absent.
- `services/runtime/observability.py:16-25` — `span(name, **attributes)` context-manager wrapper around the tracer (tracer name `"ho-agentops"`), no-ops when SDK absent (test environments).
- `docs/devops-deployment/observability-stack.md:17-83` — Production stack: OTel Collector (Deployment) receives OTLP gRPC/HTTP (4317/4318), fans out to Tempo (traces) / Loki (logs) / Mimir (metrics), each backed by Ceph S3 RGW buckets (`agentops-tempo-prod`, `agentops-loki-prod`, `agentops-mimir-prod`). Grafana with Keycloak SSO is the single query UI.
- `docs/devops-deployment/observability-standard.md:18-254` — Spans named `ho-agentops` tracer, attribute namespace, log injection of `trace_id` / `span_id`, FastAPI + requests auto-instrumentation.
- `services/ui/src/lib/telemetry.ts:3,37` — Web telemetry stub: OTel JS packages (`@opentelemetry/sdk-trace-web`) NOT YET in `package.json`. Code path is wired but exporter is a no-op pending package install (tracked as S13 E9 / R6).

## Decision

The platform MUST use **OpenTelemetry** as the only telemetry SDK across all services (Python + JS):

- **Backend (Python)** — `opentelemetry-sdk`, `opentelemetry-exporter-otlp` (gRPC), `opentelemetry-instrumentation-fastapi`, `opentelemetry-instrumentation-requests`, `opentelemetry-instrumentation-httpx`. Tracer name `ho-agentops`. Resource attribute `service.name` set per process (`ho-agentops-api`, `ho-agentops-runtime`, `ho-agentops-worker`, …).
- **Frontend (JS)** — `@opentelemetry/api`, `@opentelemetry/sdk-trace-web`, `@opentelemetry/exporter-trace-otlp-http`, `@opentelemetry/instrumentation-fetch`, `@opentelemetry/instrumentation-document-load`. Export over OTLP HTTP to `${OTLP_HTTP_ENDPOINT}/v1/traces` (collector ingress).
- **Emit pattern:**
  - **Structured logs:** JSON one-line, MUST include `trace_id` + `span_id` when emitted inside a span (use `opentelemetry.instrumentation.logging` log injection or manual `format.LoggerFactory` configured in `services/api/__init__.py`). Stdout → Loki via Grafana Alloy.
  - **Metrics:** OTLP exporter to collector → Mimir. Counter/histogram namespace prefix `agentops.<domain>.<noun>` (e.g. `agentops.approvals.short_reason_note`).
  - **Traces:** Mandatory in prod (`OTEL_TRACES_SAMPLER=parentbased_traceidratio`, ratio 0.1 default), optional in dev (`OTEL_SDK_DISABLED=true` allowed for local Helm dev cluster running without observability).
- **Backend stack (already chosen, codified here):** Tempo for traces, Loki for logs, Mimir for metrics, all on Ceph S3. Grafana (Keycloak SSO) is the only query UI; raw Prometheus / Jaeger UIs are NOT exposed.
- **Collector endpoint:** OTLP gRPC `otel-opentelemetry-collector.ho-agentops-infra:4317` (cluster-internal). Apps MUST default to this and override via `OTEL_EXPORTER_OTLP_ENDPOINT` only for external testing.
- **Version pinning:** W2.1 BE convention will lock exact versions via Context7 (per CLAUDE.md §2.1 + §5.2 — Tech Freshness). Until then, use the floor versions in `requirements.txt`.

## Consequences

### Positive
- One SDK across the stack — no Datadog/NewRelic agent installs, no per-language vendor SDK.
- Self-hosted = no per-event vendor cost; Ceph S3 backend already provisioned for other workloads.
- `trace_id` / `span_id` in logs gives 1-click trace→log pivot in Grafana.
- Portability: if a tenant prefers Datadog ingestion, OTLP forwarding is a collector config change, not a code change.

### Negative
- Operating the observability stack (Tempo / Loki / Mimir) is non-trivial — see `observability-stack.md` runbooks.
- FE OTel SDK adds ~30 KB to the bundle when enabled; mitigate via dynamic import + opt-in flag (S13 E9 task).
- Sampling at 10% prod default means rare flows may not have traces; raise to 100% during incident windows.

### Neutral
- We accept the cost of writing collector configs (already shipped in `infra/helm/`-equivalent — see `observability-stack.md` §3).
- Grafana is the single pane; alerting also lives in Grafana (not Alertmanager-only), reducing tool sprawl.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Vendor APM (Datadog / NewRelic) | Self-hosted k8s + need portability across tenant deployments (FRT corporate vs FPT Shop vs Long Châu may have separate budgets). Vendor SDK lock-in unacceptable. |
| A2 | Elastic / ELK stack | Operational complexity comparable to Loki, but log-centric and weak on tracing. Tempo+Loki+Mimir = uniform OTLP ingestion. |
| A3 | Jaeger (traces) + Prometheus (metrics) + Fluentd (logs) — separate ingestion paths | Three exporters per service vs one OTLP. Already had to choose OTLP for SDK; same exporter for all three signals = fewer moving parts. |
| A4 | Skip distributed tracing, logs only | Multi-agent workflows + Temporal need cross-service traces (run_id → activity span → outbound HTTP). Logs alone make this impossible. |

## Implementation Tasks

### Backend (`services/api/`, `services/runtime/`, `services/worker*`)
- `services/api/app.py:35-67` — `_init_otel()` already initializes tracer. Add `Resource` attributes for `service.version`, `deployment.environment`. Verify `OTEL_TRACES_SAMPLER` env var respected.
- `services/api/app.py:137-144` — Auto-instrumentation present. Add `opentelemetry-instrumentation-logging` for log injection of `trace_id` / `span_id`. Update `services/requirements.txt:15-17` to add this package.
- `services/runtime/observability.py:1-26` — Helper `span()` already no-op-safe. Add `metric()` and `log_event()` helpers with same pattern (no-op fallback when SDK absent).
- `services/runtime/__init__.py` — Initialize tracer for runtime worker the same way `app.py` does. Currently only API initializes — runtime may be running un-traced.
- All `services/worker*` entrypoints — Mirror the init pattern; resource `service.name` = `ho-agentops-worker-<role>`.

### Frontend (`services/ui/src/`)
- `services/ui/src/lib/telemetry.ts:1-50` — Replace no-op stub with `@opentelemetry/sdk-trace-web` + OTLP HTTP exporter. Initialize behind feature flag `telemetry.enabled` (default off in dev, on in prod).
- `services/ui/package.json` — Add `@opentelemetry/api`, `@opentelemetry/sdk-trace-web`, `@opentelemetry/exporter-trace-otlp-http`, `@opentelemetry/instrumentation-fetch`, `@opentelemetry/instrumentation-document-load`. **Version pinned in W2.1 BE convention via Context7.**
- `services/ui/src/main.tsx` — Initialize telemetry before React mount; dynamic-import the SDK to keep main bundle slim.

### Infra (`infra/helm/`, collector config)
- `docs/devops-deployment/observability-stack.md:88-243` — Collector config (receivers/processors/exporters) is documented; ensure committed to `infra/helm/otel-collector/values.yaml` (verify in W4.x deploy stream).
- Helm charts for Tempo / Loki / Mimir / Grafana — verify all reference Ceph S3 buckets per `observability-stack.md` §4/§5/§6.

### Documentation
- `docs/conventions/backend-architecture.md` (W2.1 audit-based draft) — Add "Telemetry" section pointing to this ADR + `observability-standard.md`.
- `docs/devops-deployment/observability-standard.md:18-85` — Already covers the convention; add cross-link to this ADR.

### Tests
- `services/tests/test_observability.py` (new, W2.x) — Verify tracer initializes with correct service name, no-op fallback works when SDK env vars unset, log injection includes `trace_id` when in span.

## References

- Plan: `docs/plans/roadmap-reset-master-plan.html` §4 row D-004
- DevOps: `docs/devops-deployment/observability-stack.md` (full stack design), `observability-standard.md` (emit convention)
- Code evidence: `services/api/app.py:35-67` (`_init_otel()`), `services/api/app.py:137-144` (FastAPI auto-instrumentation), `services/requirements.txt:15-17`, `services/runtime/observability.py:1-26`, `services/ui/src/lib/telemetry.ts:1-46`
- OpenTelemetry spec: <https://opentelemetry.io/docs/specs/otel/>
- Related ADRs: ADR-0005 (SSE) — SSE handlers MUST emit spans the same way.
