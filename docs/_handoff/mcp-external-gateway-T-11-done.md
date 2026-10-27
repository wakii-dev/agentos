# mcp-external-gateway — T-11 done (EC-limits, Stage C)

> Owner KhoiPD@fpt.com · 2026-10-25 · branch `feat/mcp-external-gateway` · **not committed** · no kind used.
> Closes T-5 integration request 7 (class buckets, per-recipient pacing, usage-header hints) and adds quotas + the external-zone alerts.

## Harness location (§13.1)
- **Components:**
  - Orchestration: rate limits, quotas, retry hints;
  - Observability: alerts and metrics (R-9, R-10).
- **Template:**
  - the T-5 engine (`vr_engine.py`, the old `TokenBucket`);
  - `infra/observability/rules/*.yaml` (PrometheusRule labels, promtool via docker);
  - `services/tests/test_mcp_external_chart.py` (the `helm template` call).
- **Canonical paths reused:**
  - `VendorEngine._send`, so every limit runs before `Upstream.request`;
  - `ToolFailure("upstream_rate_limited")`;
  - `vendor_profiles.validate_profile` (the schema);
  - chart `.Files` data, the same pattern as `vendor_mock.py`.

## Files
- **New:**
  - `connectors/agentos-mcps-template/servers/vendor-rest/vr_limits.py` (308 LOC);
  - `infra/helm/agentos-mcp-external-gateway/files/prometheus-rules.yaml`;
  - `infra/helm/agentos-mcp-external-gateway/files/prometheus-rules.test.yaml`;
  - `infra/helm/agentos-mcp-external-gateway/templates/prometheusrule.yaml`;
  - `services/tests/test_ext_t11_limits.py`;
  - `services/tests/test_ext_t11_alert_rules.py`.
- **Edited:**
  - `servers/vendor-rest/vr_engine.py` (385 LOC):
    - `TokenBucket` moved to `vr_limits` and re-exported;
    - `self.bucket` → `self.limits`;
    - `_send(tenant=…)` → `limits.admit(...)` before every attempt and `limits.observe(resp)` after;
    - `_wait_s` takes the usage hint;
    - new counter `VENDOR_LIMITED`.
  - `contracts/schemas/vendor-profile.schema.json`, then `make contracts-gen` (3 languages OK).
  - Profiles (data): `meta-pages`, `meta-instagram`, `meta-whatsapp`, `tiktok-shop`, `synthetic/acme-social`. The `_unverified` notes these limits now cover were removed.
  - Spec: T-11 row and **AD-T11-1** only.

## Contracts / shapes
**`rate_limit`** (new keys are optional; the existing ones are unchanged):
- `classes`: `{read|write: {requests_per_s, burst, scope: server|account}}`
- `per_recipient`: `{tools[], arg, min_interval_s}`
- `usage_headers`: `[{header, wait_field, wait_unit: s|min}]` (max 4)
- `quotas`: `[{name, scope: tenant|account, class: read|write|all, limit, window_s}]` (max 8)

**Order of checks inside `admit`:**
1. usage hold (reads only);
2. pacing;
3. class bucket;
4. profile bucket;
5. quota (all-or-nothing).

Each check either waits (at most `max_wait_s`) or refuses with `upstream_rate_limited`. Nothing has been sent at that point.

**Fail-closed cases:**
- recipient argument missing → `invalid_arguments`;
- tenant missing for a tenant quota → `invalid_arguments`.

**Retries:**
- A read retry waits max(Retry-After, usage hint).
- Writes are never delayed by a hint and never retried (unchanged).

**New metrics** (labels in braces):
- `agentos_mcp_external_adapter_vendor_rate_limited_total{vendor,tool}`: every rate-limit answer, counted per attempt;
- `agentos_mcp_external_adapter_limited_total{vendor,tool,limit,outcome=waited|refused}`;
- `agentos_mcp_external_adapter_usage_hints_total{vendor}`.

**Alerts** (`zone=external`):

| Alert | Fires when |
|---|---|
| `ExternalEgressBytesUnusual` | 1 h rate > 3× the 7-day average (`offset 1d`) and > 2 KiB/s, for 15 min |
| `ExternalEgressBytesNoBaseline` | > 20 KiB/s with no data older than a day |
| `ExternalGuardBlockSpike` | 10 min rate > 3× the 1-day average and ≥ 10 blocks |
| `ExternalVendorTokenRefreshFailed` | any `agentos_vendor_oauth_events_total{event=refresh,outcome=failed}` in 1 h |
| `ExternalVendor429Storm` | ≥ 0.2/s and ≥ 25 % of `agentos_mcp_upstream_requests_total` per vendor, for 10 min |

The PrometheusRule is rendered only when `monitoring.coreos.com/v1/PrometheusRule` is served.

## Tests (run for real)
- `test_ext_t11_limits.py` 27 + `test_ext_t11_alert_rules.py` 7 = **34 passed** (PG :5434, `-n 0`).
- **9/9 mutations went red:**
  - class bucket off;
  - pacing off;
  - hint holding writes;
  - hint ignored on retry;
  - quota off;
  - bucket without reservation;
  - write retried on 429;
  - `observe` off;
  - quota not counted.
- **Regression:**
  - `test_ext_t*.py` + `test_mcp_mock_{catalog,contract}`: 707 passed, 2 failed. Both failures are in `test_ext_t10_infra_wiring.py`, which is EC-hub's work in progress (worker values, Keycloak script). I touched none of those files.
  - `test_mcp_external_chart.py::test_guard_refuses[server_without_target]` is red even with my template removed. `guard.yaml` and `values-local.yaml` were changed at 13:18–13:20 by another agent. Not caused by T-11.
  - The live adapter suite `servers/vendor-rest/tests` (scratch venv, mcp 2.3.0, httpx2 2.16.0) passed 12, including `conformance --strict`.
- **promtool 3.15.1:**
  - `check rules`: SUCCESS, 5 rules;
  - `test rules`: SUCCESS. Every alert has a firing case and a quiet neighbour.
- **Gates:**
  - ruff (line length 100) clean;
  - `secret-scan.sh`: CLEAN (INFO=4);
  - no vendor name in `vr_limits.py` / `vr_engine.py`;
  - no v2 names.

## Verified versions
- Prometheus/promtool **v3.15.1**: latest stable per the GitHub releases API (2026-10-21); `promtool --version` in `prom/prometheus:v3.15.1`. It runs through docker, so nothing is installed on the host. The test uses `promtool` from PATH first.
- Meta `X-Business-Use-Case-Usage`: JSON `{<business-id>: [{type, call_count, total_cputime, total_time, estimated_time_to_regain_access}]}`, where the wait is in **minutes**. Source: developers.facebook.com graph-api rate-limiting, fetched 2026-10-25.
- Adapter pins unchanged: mcp 2.3.0, httpx2 2.16.0.

## Decisions
See AD-T11-1. In short:
- every limit is data;
- usage hints apply to reads only;
- buckets reserve their slot;
- the baseline excludes the last day;
- no policy quotas were invented for real vendors.

## Integration requests
1. **T-10 (hub):**
   - emit `agentos_mcp_external_egress_bytes_total{vendor,tool,tenant}` (spec R-10). Until then the two egress alerts cannot fire; `PENDING_PRODUCERS` in `test_ext_t11_alert_rules.py` lists it, so remove it there when it lands;
   - always send `X-AgentOS-Tenant`, because tenant quotas fail closed without it.
2. **NetworkPolicy owner (EC-hub) / T-3:**
   - Prometheus (`agentos-obs`) must scrape the adapter's `/<key>/metrics` on :8000 in `agentos-external`. The zone is default-deny, so this needs a PodMonitor plus an ingress rule from `agentos-obs`. Without it, `ExternalVendor429Storm` has no data.
   - Worker and api metrics (guard blocks, OAuth refresh) are already scraped by `infra/observability/servicemonitors`.
3. **T-3 (`scripts/render_external_gateway_values.py`):** a per-target `localRateLimit` (spec T-11 row) is **not done**, because the file is outside my list. A target could be derived from the profile, e.g. `maxTokens = rate_limit.burst` and `tokensPerFill = requests_per_s`. The adapter already enforces the profile limits, so this is defence in depth only.
4. **Orchestrator:**
   - I symlinked `scripts/contracts/{node_modules,.venv}` to the main checkout's pinned toolchain so `make contracts-gen` could run. Both are git-excluded.
   - The main checkout's `scripts/contracts/.venv/.venv` is a stray self-symlink that predates this work.
5. **Ledger candidates:**
   - limiter state lives in memory per replica; scaling the adapter beyond 1 replica needs shared state (Redis);
   - `meta-whatsapp` usage headers were not added, because T-1 lists no hint for WhatsApp.
