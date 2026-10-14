# S2-loadtest — before-code plan (§13.1)

**Harness component:** Orchestration / AgentOps (observability of concurrency behaviour). Measurement tool only — no change to serving/runtime paths.

**Files to create (only these):**
- `services/runtime/ai/eval/kb_load_test.py` — CLI + question loading + closed-loop runner + stats + prometheus parse + saturation.
- `services/runtime/ai/eval/kb_load_test_report.py` — self-contained HTML (reuses `kb_golden_report._page`/`_fmt`); split out to keep each file ≤500 LOC.
- `services/tests/test_kb_load_test.py` — pure tests (no network).

**Read as templates (done):** `kb_golden_run.py` (reuse `KbChatClient`, `parse_sse_lines`, `collect_turn`, `tls_verify_for`, `DEFAULT_BASE`, `DEFAULT_PASSWORD`), `kb_golden_report.py` (reuse `_page`/`_fmt` styling), `kb_golden_score.py` (percentile method), `kb_golden_probes.py` (`TENANT_USERS`), `llm_concurrency.py` (metric names), `test_kb_golden.py` (test style).

**Canonical paths reused (no second path opened):** login+SSE via `KbChatClient.token()` + `parse_sse_lines`/`collect_turn`; HTTP via `httpx` (same as kb_golden_run); TLS via `tls_verify_for`; styling via `kb_golden_report._page`. Only new glue = `timed_ask` adds a time-to-first-frame stopwatch (which `KbChatClient.ask` lacks).

**Boundary contracts (both sides read):**
- SSE `done` frame → `verdict`, `tier`, `reply`, `citations` (confirmed in kb_golden_score). Read via `collect_turn`.
- `/metrics` text → `agentops_llm_inflight_calls` (gauge), `agentops_llm_concurrency_rejected_total{feature}` (counter, summed), `agentops_llm_concurrency_limit` (gauge). Verified by generating exposition locally (counter keeps the `_total` suffix exactly).
- `POST {base}/kb/chat` `{message}` + Bearer; `POST {base}/auth/login` `{username,password}`→`{access_token|token}`.
- `/healthz` async `{status:ok}`, reachable at `{base}/healthz` (ingress strips `/api`; §5.8 documents `curl .../api/healthz`).

**No hallucination:** only httpx + stdlib (asyncio/argparse/json/time/dataclasses/collections/math). No new dependency ⇒ Context7 N/A (documented).

**Minimal scope:** R-16 (p50/p95/throughput vs concurrency, saturation point) + TD-0313 starvation signals (healthz latency, inflight/rejected). NOT building R-12 tenant-fairness orchestration or the R-17 decision table (Stage 3 / GPU). Do NOT run the load test (Stage 3 runs it).
