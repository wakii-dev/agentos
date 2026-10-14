# enterprise-scale-25k — Stage 1 handoff: E1-perf (LLM sim + k6 perf harness)

> Agent E1-perf. Files written are my row only (+ `services/tests/test_llm_sim.py`).
> Separate per-agent file (8 agents run in parallel → no shared-file write conflict);
> orchestrator folds into `enterprise-scale-25k-stage-1-done.md`.

## Files changed/added
- `tools/__init__.py`, `tools/llm_sim/{__init__,config,responder,latency,app}.py`,
  `tools/llm_sim/{Dockerfile,requirements.txt,README.md}` — the simulator.
- `services/tests/test_llm_sim.py` — 26 tests (incl. the real-verifier contract).
- `infra/kind/llm-sim.yaml` — Deployment + Service (ns `ho-agentops`, perf-only).
- `infra/helm/agentops-{api,worker}/values-perf.yaml` — LLM tiers → sim overlay.
- `perf/k6/{s1-ramp,s2-steady-peak,s3-spike,s4-soak,s5-fairness,f5-login-storm}.js`
  + `perf/k6/lib/{config,kb}.js`.
- `docs/runbook/perf-test.md` — setup, S1–S5 commands + gates, F1–F5 injection, reports.

## Contracts (for Stage 2 E2-int / E2-perf)
- **Sim wire** = OpenAI `/v1/chat/completions` (stream + non-stream), parsed byte-identically
  by `llm_openai_compat` + `llm_openai_compat_stream` (verified by `test_app_*_wire`).
  Also `/v1/models`, `/healthz`, `/metrics` (`llm_sim_*`). ClusterIP `llm-sim.ho-agentops.
  svc.cluster.local:8000`. **Unauthenticated by design** (in-cluster only, like ollama/vLLM).
- **Request detection** (no `feature` on the wire): `<kb_chunk>` → citation-valid KB echo;
  guard policy prompt / `<cau_tra_loi>` → `{"label":"allow","category":"none"}`;
  `<follow_up>` → verbatim echo; else generic. Proven against the REAL
  `kb_answer_verify.verify_answer` / `parse_guard_verdict` / `validate_rewrite`.
- **Config knobs** (`SIM_*` env, see `tools/llm_sim/config.py` / README): `TTFT_MS`,
  `TTFT_JITTER_MS`, `TTFT_DIST`, `TOKENS_PER_SEC`, `MAX_CONCURRENCY`, `MAX_QUEUE`,
  `ERROR_RATE`, `GUARD_TTFT_MS`, `SLOW_MODE`/`SLOW_FACTOR`, `SEED`. kind defaults in
  `infra/kind/llm-sim.yaml` (TTFT 400ms, 80 tok/s, 128 slots) make the PLATFORM the knee.
- **Overlay apply**: `helm upgrade … -f values.yaml -f values-perf.yaml -f secret.yaml`
  (rendered `LLM_BASE_URL_STANDARD/LIGHT/VISION/GUARD` → sim; verified via `helm template`).

## Arrival-rate derivation (OQ-1 design CCU 1,250 / stress 2,500)
`λ = CCU / (W_turn + Z)`, W_turn≈1.3s, Z≈50s ⇒ **DESIGN ≈ 24 turns/s**, **STRESS ≈ 49**.
`perf/k6/lib/config.js` `DESIGN_RATE=24`, `STRESS_RATE=49`, `SOAK_RATE=2` (all env-overridable).

## Scenarios → SLO gate
S1 ramp (knee finder, no abort) · S2 steady `constant-arrival-rate 24/s 30m` thresholds
R-2 `p95<8000` / R-4 `err<0.5%` / R-6 `5xx<0.1% + busy<1%` · S3 spike 3×/2m (0 503) ·
S4 soak 30m local (`-e DURATION=4h` full) · S5 fairness A-burst vs B-steady (B p95 ≤20%,
run `-e ONLY_B=1` first for baseline) · F5 login-storm (Keycloak, R-16).
TTFT (R-1) is NOT k6-observable (native http buffers) → measured by the closed-loop
`kb_load_test.py` lane. Two-layer split documented in the runbook + `perf/k6/lib/kb.js`.

## Verification done (evidence)
- `test_llm_sim.py`: **26 passed** (PG-aware harness). Load-bearing:
  `test_kb_answer_passes_real_verifier` (sim KB answer → real `verify_answer().ok`), stream
  + non-stream wire, guard allow, rewrite accept, config/latency/admission.
- `k6 inspect` **OK** on all 6 scripts (S2: `constant-arrival-rate 24/1s 30m` + 4 SLO
  thresholds; S5: 2 scenarios + per-tenant thresholds).
- `docker build -f tools/llm_sim/Dockerfile -t llm-sim:dev .` **built** (277MB) +
  container smoke (healthz, non-stream KB `[c:812]`, stream guard, /metrics) + `kind load` OK.
- `helm template` renders sim endpoint for api+worker; `lint-guardrails --staged` PASS;
  `secret-scan` CLEAN; `kubectl apply --dry-run` OK.

## NOT done (by design — Stage 2)
- Running S1–S5/F1–F5 (needs full platform deployed with sim wired + ingress) → E2-perf.
- Admission "busy" copy marker in `kb.js` is tolerant (`KB_BUSY_MARKER`, default "bận");
  E1-bp owns the exact persona string — reconcile when backpressure lands.
- The default k6 `KB_QUESTIONS` are generic policy questions; tune to the live KB (or rely
  on the `kb_load_test.py` golden-file lane) so retrieval hits the composer path.
