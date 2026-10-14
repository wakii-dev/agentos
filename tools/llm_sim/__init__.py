"""LLM simulator — a tiny OpenAI-compatible server for PLATFORM perf testing.

This exists so the enterprise-scale perf plan (``docs/specs/enterprise-scale-25k.html``
S1–S5 / F1–F5) can drive the AgentOps platform tiers (API pods, SSE bus, Redis,
PgBouncer/PG, admission/backpressure, HPA) at the design CCU (1,250) and stress CCU
(2,500) WITHOUT a GPU: a laptop ollama serves a few tokens/sec, far below the load the
*platform* must absorb. The simulator answers the OpenAI ``/v1/chat/completions`` wire
(stream + non-stream) with CONFIGURABLE latency (TTFT distribution, tokens/sec,
max concurrent sequences with queueing, error rate), so the thing under test is the
harness around the model, not the model (rules.md §0).

PERF ONLY — never for functional E2E. Its KB answers are deterministic verbatim
echoes of the provided context (citation-valid so the real verifier passes), NOT a
real model: correctness/golden runs always use the real self-hosted model
(rules.md §5.1, §7.1). Wired only via the ``values-perf.yaml`` overlay.

Modules:
  * :mod:`tools.llm_sim.config`     — ``SimConfig`` from ``SIM_*`` env (pure).
  * :mod:`tools.llm_sim.responder`  — classify a request + synthesise the reply
                                       (citation-valid KB / guard allow / rewrite
                                       echo / generic). Pure, stdlib only.
  * :mod:`tools.llm_sim.latency`    — TTFT/token-rate sampling + a concurrency
                                       admission gate (queue beyond ``max_concurrency``).
  * :mod:`tools.llm_sim.app`        — FastAPI app wiring the OpenAI wire + ``/metrics``.
"""
