# kb-learning-loop — stage 1, agent `rerank` (T-5 backend: R-6, R-7)

> Spec `docs/specs/kb-learning-loop.html` · B approved 2026-10-29 · no commit made.

## Location (§13.1)

- Harness components: Observability (#6), plus the Context tier's retrieval wire
  (rerank adapter).
- Canonical path reused:
  - The HTTP wire still goes through `tools.http_gateway.fetch` via
    `rerank_adapters.post_model_json`. No new client.
  - The route is mounted in the existing `routes_kb_quality.router`, which
    `routes_kb_faq_lifecycle` already includes. `app.py` is untouched.
- Template followed: `knowledge/embedding.py` and `rerank.py` (provider + fail-loud) for
  health; `routes_kb_quality.py` for the route; `test_kb_rerank.py::_Gateway` for the HTTP
  double.

## Files changed

| File | Change |
|---|---|
| `services/runtime/knowledge/rerank_adapters.py` (351 LOC) | R-7. `TeiRerankProvider` sends `model` only when one is configured, so an empty value sends nothing (TEI single-model servers). New `check_rerank_base_url()` raises `RerankConfigError` when the base URL path ends in `/rerank`; it is called in `http_rerank_provider` and never rewrites the URL. This follows the documented contract in `config_tunables.get_rerank_base_url`: "The adapter appends `/rerank`". |
| `services/runtime/knowledge/rerank.py` (453) | `_degrade(..., fault=, provider=)` records config, endpoint and shape faults in `component_health`. A successful rerank records ok. The `empty` and `redaction` reasons are about the turn's input, not the component, so they are not recorded. |
| `services/runtime/knowledge/component_health.py` (NEW, 286) | Process-local state for `rerank` and `embedding`: `note_ok`, `note_fault`, `note_status`, `classify_fault`, `probe_rerank`, `probe_embedding`, `snapshot(refresh=)`, plus `reset()` for tests. Probe TTL is 60 s. Probes use fixed literals only. The state never stores a URL or host. |
| `services/runtime/ai/metrics.py` (244) | New metrics with `# owner: knowledge/component_health`: `agentos_kb_component_healthy{component}` (Gauge), `agentos_kb_component_probe_total{component,outcome}`, `agentos_kb_component_probe_seconds{component}`. `knowledge/metrics.py` (498) is untouched. |
| `services/api/routes_kb_quality.py` (179) | `GET /kb/quality/health?refresh=bool`, `kb.admin`. The snapshot runs in `asyncio.to_thread` (the repo pattern, `_chat_dispatch.py`) because a probe blocks on the network. |
| `services/tests/test_kb_rerank_tei_model.py` (NEW, 24 tests) | Covers the wire, the base-URL rule, turn→health, probe/snapshot/TTL, and the route. |
| `docs/devops-deployment/kb-rerank-env-ci.md` (NEW) | `env.ci` keys for api and worker, plus how to verify. |

## Health API shape (for the UI stage, Dashboard AI)

`GET /api/kb/quality/health` (optional `?refresh=true`), permission `kb.admin`:

```json
{
  "status": "ok | degraded | off | unknown",
  "ttl_s": 60.0,
  "components": [
    {
      "component": "rerank | embedding",
      "status": "ok | degraded | misconfigured | off | unknown",
      "reason": "ok | config | shape | dimension | http_<4xx> | timeout | connection | status | blocked | body | error | backend_off | not_probed_local | not_observed | probe_error",
      "http_status": 404,
      "backend": "tei",
      "model": "BAAI/bge-reranker-v2-m3",
      "source": "turn | probe | \"\"",
      "checked_at": "2026-10-29T09:00:00+00:00",
      "last_ok_at": null,
      "consecutive_failures": 3
    }
  ]
}
```

The UI should map the fields like this:

- **Top-level `status`:**
  - `degraded` means at least one component is `degraded` or `misconfigured`. Show it red.
  - `ok` means at least one component is ok and none is failing.
  - `off` means every component is off.
  - `unknown` means nothing has been observed yet.
- **`misconfigured`:** a deploy fault. Tell the user to check the configuration.
- **`degraded`:** a transient fault. Tell the user the endpoint is temporarily
  unreachable or slow.

Suggested Vietnamese copy by `reason`:

| `reason` | Copy |
|---|---|
| `config` | "Cấu hình máy chủ xếp hạng sai (thiếu URL hoặc URL có /rerank)" |
| `http_404` | "Sai đường dẫn hoặc model" |
| `http_400` | "Thiếu model" |
| `http_422` | "Sai kiểu máy chủ (tei/vllm)" |

Polling every 60 s or more is enough. Use `refresh=true` only for a "Kiểm tra lại" button.

## R-6 / R-7 status

| Item | Status | Evidence |
|---|---|---|
| R-7: TEI sends `model` when configured | ✅ | `TestTeiSendsTheConfiguredModel` (red on revert) |
| R-7: base URL with `/rerank` fails loud | ✅ | `TestTheBaseUrlRule` (red on revert); the CI shape probe shows `misconfigured/config` |
| R-7: first-use / startup check | ✅ (partial) | A config fault is caught when the provider is built. A wire probe runs on the first health read, and on each read when the last observation is older than 60 s. Every real turn also updates the state. There is no lifespan hook, because `app.py` belongs to another agent. If B wants a probe at boot, add one line to `_lifespan`: `await asyncio.to_thread(component_health.snapshot)`. |
| R-6: rerank and embedding health on API + gauge | ✅ backend | The Dashboard AI UI is stage 3. |
| R-6: LLM tiers | ❌ not built | No health registry exists for LLM tiers (grepped `ai/metrics.py`, `infra/metrics.py`, `knowledge/metrics.py`). Per the brief it was not added. This is an Open Question for B. |
| R-6: embedding failures seen on turns | ❌ | Only the probe covers embedding. The turn-path hook would belong in `knowledge/metrics.measure_embedding`, which is at 498/500 LOC, or in `retrieve.py`, and neither file is mine. Proposed follow-up: call `component_health.note_fault("embedding", …)` in `measure_embedding` after splitting `knowledge/metrics.py`. |
| DevOps note | ✅ | `docs/devops-deployment/kb-rerank-env-ci.md` |

## Must be done by the orchestrator (shared files, not mine)

1. **Contract.** `contracts/openapi/agentos-core.yaml` needs `GET /kb/quality/health`
   next to `/kb/quality/facets`, then run `make contracts-gen`. Without it,
   `test_kb_openapi_route_coverage::test_every_registered_kb_route_is_in_the_contract`
   lists one more missing route. That test is already in the red baseline. Another
   agent is editing this yaml in this stage, so I did not touch it. Suggested entry:
   ```yaml
   /kb/quality/health:
     get:
       tags: [kb-admin]
       summary: KB model-endpoint health (reranker, embedding) — kb-learning-loop R-6
       description: Requires `kb.admin`. Process-local state of the serving pod; a stale component is probed with one fixed call (TTL 60 s); `refresh=true` forces it.
       parameters:
         - {name: refresh, in: query, required: false, schema: {type: boolean, default: false}}
       responses:
         '200': {description: Health snapshot, content: {application/json: {schema: {type: object, required: [status, ttl_s, components], properties: {status: {type: string, enum: [ok, degraded, off, unknown]}, ttl_s: {type: number}, components: {type: array, items: {type: object}}}}}}}
         '403': {description: Missing kb.admin}
   ```
2. **DevOps.** Send them `docs/devops-deployment/kb-rerank-env-ci.md`. The CI env keeps
   failing until `env.ci` is changed. After deploy, the old `/rerank` URL turns into a
   loud `misconfigured/config` state instead of a 404 on every turn.
3. **Open risk, not checked against the live gateway.** The TEI payload also sends
   `raw_scores`, `truncate` and `truncation_direction`. The orchestrator's probe did not
   say whether the H100 gateway accepts these extra keys. After the `env.ci` change,
   `GET /kb/quality/health?refresh=true` on CI answers it: `ok`, or
   `misconfigured/http_422`.

## Tests

- New: `test_kb_rerank_tei_model.py`, 24 passed.
- Existing rerank suites: 115 passed (`test_kb_rerank*`, `test_kb_hybrid_rerank`).
- Red on revert: the three fixes were neutralised in place, and 11 of the 24 tests failed.
- Exit gate (`pytest test_kb_*rerank* test_kb_*.py -n 4`, shared tree with the other
  stage-1 agents in flight): 6119 passed, 5 failed.
  - `test_kb_openapi_route_coverage` ×2: baseline.
  - `test_kb_settings_readers::test_rerank_budget_and_passage_cap_use_the_store`: this was
    mine. A provider without `model_id` made `note_ok` raise. Fixed with `getattr`; the
    test now passes.
  - `test_kb_retire_status::test_every_reader…`: passes when rerun.
  - `test_kb_faq_lifecycle_invariant::TestOneClock::test_the_liveness_decision_reads_the_database_clock`:
    still red. It is FAQ lifecycle sync, which my files do not touch.
    `activities/kb_lifecycle.py` and `kb_lifecycle_daily_workflow.py` are modified by
    another agent. The orchestrator should check it against the reconcile agent.
- No new dependencies; Context7 not needed. The thread offload uses stdlib `asyncio.to_thread`.
