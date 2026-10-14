# llm-sim — OpenAI-compatible LLM simulator (PLATFORM perf testing only)

> ⚠️ **Perf only. Never for functional E2E.** This process is **not a model** — its KB
> answers are deterministic verbatim echoes of the provided context (citation-valid so
> the real verifier passes). Correctness, golden runs and Playwright always use the real
> self-hosted model (rules.md §5.1, §7.1). It is wired **only** via the
> `values-perf.yaml` overlay and is reachable **only** in-cluster (ClusterIP, never
> through the ingress). It is **unauthenticated by design** — the same trust model as the
> ollama/vLLM endpoints it stands in for.

## Why

The enterprise-scale perf plan (`docs/specs/enterprise-scale-25k.html`, S1–S5 / F1–F5)
must drive the **platform** tiers — API pods, SSE bus (Redis pub/sub), rate-limit/quota,
admission/backpressure, PgBouncer/PG, Redis — at the **design CCU (1,250)** and **stress
CCU (2,500)**. A laptop ollama serves a few tokens/sec, far below that. The simulator
answers the OpenAI `/v1/chat/completions` wire with **configurable** latency and
concurrency, so the thing under test is the harness around the model, not the model
(rules.md §0).

## Wire

`POST /v1/chat/completions` — stream (`stream: true`) + non-stream, matching exactly
what the gateway parses (`llm_openai_compat` + `llm_openai_compat_stream`): streamed
`data: {chunk}` lines with `choices[0].delta.content`, a terminal `finish_reason`, a
final `usage` chunk, then `data: [DONE]`; non-stream `choices[0].message.content` +
`usage`. Also `GET /v1/models`, `GET /healthz`, `GET /metrics` (Prometheus).

It detects the three real call shapes from the prompt (no `feature` field on the wire):

| Shape | Detected by | Reply |
|-------|-------------|-------|
| KB composer (`kb_answer`) | `<kb_context>` / `<kb_chunk id="N">` in the user prompt | verbatim excerpt of the top chunk, every sentence tagged `[c:N]` → **citation-valid** |
| Guard (`guard.input/output`) | policy system prompt / `<cau_tra_loi>` / `Tin nhắn người dùng:` | `{"label":"allow","category":"none"}`, tiny latency |
| Rewrite (`kb_rewrite`) | `<follow_up>` block | echoes the follow-up verbatim |
| anything else | — | short generic reply |

## Config (all `SIM_*` env — see `config.py`)

| Env | Default | Meaning |
|-----|---------|---------|
| `SIM_MODEL` | `gemma4-26b-a4b-sim` | model id echoed back |
| `SIM_TTFT_MS` | `300` | time-to-first-token centre (ms) |
| `SIM_TTFT_JITTER_MS` | `120` | TTFT spread (ms) |
| `SIM_TTFT_DIST` | `lognormal` | `fixed` \| `uniform` \| `lognormal` |
| `SIM_TOKENS_PER_SEC` | `60` | decode rate per sequence |
| `SIM_MAX_CONCURRENCY` | `32` | concurrent sequence slots (queue beyond) |
| `SIM_MAX_QUEUE` | `0` | waiters allowed beyond the slots before 503 (0 = unbounded) |
| `SIM_ERROR_RATE` | `0.0` | fraction of calls answered HTTP 500 (F1) |
| `SIM_GUARD_TTFT_MS` | `15` | tiny fixed latency for guard calls |
| `SIM_SLOW_MODE` | `0` | multiply TTFT + divide token rate by `SIM_SLOW_FACTOR` (F1) |
| `SIM_SLOW_FACTOR` | `20` | slow-mode factor |
| `SIM_SEED` | — | optional RNG seed (reproducible latency) |

## Run

```bash
# local
docker build -f tools/llm_sim/Dockerfile -t llm-sim:dev .
docker run --rm -p 8000:8000 -e SIM_TOKENS_PER_SEC=120 llm-sim:dev
# in kind
kind load docker-image llm-sim:dev --name ho-agentops
kubectl apply -f infra/kind/llm-sim.yaml
```

Failure injection (runbook `docs/runbook/perf-test.md`): `kubectl set env
deploy/llm-sim -n ho-agentops SIM_SLOW_MODE=1` (slow) / `kubectl scale deploy/llm-sim
-n ho-agentops --replicas=0` (down).
