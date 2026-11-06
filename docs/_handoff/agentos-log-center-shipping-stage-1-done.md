# agentos-log-center-shipping — Stage 1 done (2026-11-06)

> Spec: `docs/specs/agentos-log-center-shipping.html` (B duyệt phương án A qua chat 06/11) · Issue #1865 ·
> Branch `feat/1865-agentos-log-center-shipping`

## Files changed
- NEW `services/infra/log_center.py` — `configure_logging(service)` (THE logging setup for api + worker:
  same stdout format as before + Log Center when enabled), `install_log_center`, `LogCenterHandler`
  (bounded queue 10 000, daemon shipper thread, NDJSON Bulk op `create`, timeout 5 s, 3 attempts with
  0.5 s × 2^n + jitter, 4xx≠429 not retried), ECS rendering `to_ecs`, redaction `scrub`
  (`tools/secret_patterns.mask_secret_patterns` + platform `Redactor` regex layer, fail-closed ⇒ message withheld).
- `services/api/config_infra.py` — `get_log_center_settings()` (env read in the allowlisted config module).
- `services/infra/metrics.py` — `agentos_log_center_records_total{outcome}` (shipped | dropped_overflow |
  dropped_error | rejected), `agentos_log_center_state{state}` (disabled | misconfigured | active); Gauge no-op shim.
  Transport also records `agentos_external_calls_total{service="log_center",operation="bulk"}` + latency.
- `services/api/app.py`, `services/runtime/worker.py` — `basicConfig(...)` replaced by `configure_logging("api"|"worker")`
  (line counts 500 / 499, within budget).
- NEW `services/tests/test_log_center.py` (14 tests).
- NEW `docs/specs/agentos-log-center-shipping.html`, this handoff.

## Env contract
| Env | Default | Source on CI |
|---|---|---|
| `AGENTOS_LOG_CENTER_ENABLED` | `false` | env.ci |
| `AGENTOS_LOG_CENTER_URL` | empty (required when enabled; http(s), no userinfo; posts to `<url>/_bulk`) | env.ci |
| `AGENTOS_LOG_CENTER_INDEX` | `logs-agentos-<service>-{yyyy.MM.dd}` (also accepts `{0:yyyy.MM.dd}`) | env.ci |
| `AGENTOS_LOG_CENTER_AUTH` | empty (required when enabled) — full `Authorization` header value | Secret `agentos-{api,worker}-secret` |
| `AGENTOS_LOG_CENTER_BATCH_SIZE` | `200` (1–5000) | optional |
| `AGENTOS_LOG_CENTER_FLUSH_SECONDS` | `2.0` (0.1–60) | optional |

Document shape: `@timestamp`, `log.level`, `log.logger`, `message` (redacted, ≤ 8192 chars), `service.name`,
`service.environment`, `host.name`, `trace.id`/`span.id` (active OTel span), `run_id`/`tenant_id` (from `extra=`),
`error.type` (exception type only, no traceback).

## Tests run (local, 2026-11-06)
- `../../.venv/bin/python -m pytest services/tests/test_log_center.py --noconftest -p no:cacheprovider -o addopts=''` → **14 passed**
- `services/tests/test_browser_tls_policy_4a.py` (other user of `infra/metrics.py`) → 114 passed
- `ruff check` on changed files → clean · `scripts/lint-guardrails.sh --staged` → passed (3 pre-existing warnings in app.py)
- `scripts/secret-scan.sh --staged` → CLEAN (1 INFO, whitelisted test path)
- Verified versions: httpx 0.28.1 (`pip index versions httpx` → latest 0.28.1); stdlib only otherwise.

## Not verified
- Chưa kiểm: pytest PG-only trên EKS (`scripts/test-eks.sh`) — tạm miễn G13 (local-overrides), máy này không có EKS; chạy ở chốt chặn trước merge.
- Chưa kiểm: E2E trên CI (T-6) — cần DevOps thêm `AGENTOS_LOG_CENTER_AUTH` vào Secret + env.ci (bản vá soạn sẵn ngoài repo).
- Chưa kiểm: TLS của Log Center có được CA mặc định tin không (OQ-1); lỗi sẽ hiện ở `outcome="dropped_error"`.
- Chưa kiểm: senior review (G8) — chạy trước khi merge MR.
