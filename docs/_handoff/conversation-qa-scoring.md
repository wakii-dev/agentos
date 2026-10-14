# Conversation QA Scoring — Execution Prompt

> Auto-generated from plan: `docs/plans/conversation-qa-scoring.html`
> Stages: 3 | Deliverables: D1–D9 (D2+D4 already DONE) | Variant A (Kiro CLI + subagent)

## TASK
Build a GENERIC, config-driven Conversation/Document QA scoring capability (rule/input/output/model all config; LLM provider-agnostic). First use case = pharmacist chat scoring (as CONFIG + fixture, NOT hardcode).

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT (≤5 lines)
- Plan: `docs/plans/conversation-qa-scoring.html`. Score model + 4 config surfaces are defined there.
- DONE already (Stage 1 core): `services/runtime/scoring/{rubric.py (D2), aggregate.py (D4), __init__.py}` + 8 unit tests (`/tmp/rtest/test_scoring_aggregate.py`) all pass. LLM judges per-step; CODE does the arithmetic (POC proved LLM mis-computes totals).
- Local LLM: ollama at `http://localhost:11434` (OpenAI-compat `/v1`), model `qwen3:30b-a3b-instruct-2507-q4_K_M`. `llm_service.py` is currently Anthropic-ONLY.
- Real cases: `docs/requirements/ecom/case thực tế.xlsx`. POC scorer: `score_run.py` (repo root — fold into eval harness, then delete).

## CONSTRAINTS (from steering)
- Generic, NO per-case hardcode (architecture-conformance §1): pharmacist logic lives ONLY in rubric config/fixtures. Reuse existing ops (`fetch`, `llm_generate`, `aggregate`/`transform`, `report`) + archetypes (`evaluator`, `mapping`) via composer `op_to_agent`.
- Config in `services/api/config.py` Settings (no scattered `os.getenv`). Postgres-only. Files ≤500 LOC.
- Model = config: tier {provider, base_url, model}; local=ollama, deploy=vLLM via helm ConfigMap (no code change).
- Test harness is PG-only (conftest needs `AGENTOPS_TEST_PG_URL`); pure-logic tests can run standalone via `PYTHONPATH=<repo> .venv/bin/python -m pytest <file>`.

## EXECUTION — 3-STAGE CHAIN
> Orchestrator prompt. Run each stage via `subagent` (blocking). Verify exit gate before next. Write handoff file per stage.

---

### Stage 1 (remaining core): Provider-agnostic LLM + evaluate op
**Sub-agents**: 1
- Agent (backend): **D1** make `llm_service` provider-agnostic + **D3** `evaluate_rubric`.
  - D1: extend `services/runtime/ai/llm_service.py` + `config.py` so each tier is `{provider: anthropic|openai_compat, base_url, model}`. `openai_compat` calls the OpenAI-compatible `/v1/chat/completions` (works for ollama + vLLM) via httpx; keep anthropic path. `get_llm_model`/tier map returns the tier dict; `LLMService.complete()` dispatches by provider. Preserve retry/breaker/metrics/cost/audit. Structured-JSON output supported (response_format / json mode for openai_compat; tool for anthropic).
  - D3: `services/runtime/scoring/evaluate.py` — `evaluate_rubric(text, rubric: RubricConfig, *, tier, intent=None) -> {intent, per_step:{id:{score,evidence}}, communication_deduction, critical_pct, critical_reason}`. Prompt/schema BUILT FROM the RubricConfig (generic, no pharma hardcode). LLM judges ONLY; robust JSON parse (tolerant). Then callable feeds `aggregate()`.

**Context7 (W1)**: verify current httpx + ollama/vLLM OpenAI-compat API shape + anthropic SDK usage. Record versions in SDD.
**SDD (W2)**: `docs/design/conversation-qa-scoring.html` — Context, Requirements, Design (provider dispatch, evaluate prompt-from-rubric), File Changes, Verification.
**Key files**: `services/runtime/ai/llm_service.py`, `services/api/config.py`, `services/runtime/scoring/*`.
**Exit gate** (verify ALL):
- [ ] `python -m py_compile` clean on changed files.
- [ ] Unit: provider dispatch (mock httpx) chooses openai_compat vs anthropic by tier config; evaluate_rubric parses a sample JSON → dict feeding aggregate.
- [ ] E2E local: `evaluate_rubric` on 1 real case via ollama qwen → per-step JSON → `aggregate` → correct deterministic total. Run standalone (PYTHONPATH).
- [ ] Move the 8 scoring tests into repo `services/tests/` (keep standalone-runnable).
- [ ] Scope: D1, D3 = code + test + wired.
**Handoff**: `docs/_handoff/qa-scoring-stage-1-done.md` (files changed, tier-config shape, evaluate_rubric signature, how to run local E2E).

---

### Stage 2: Pipeline & team
**Reads**: `docs/_handoff/qa-scoring-stage-1-done.md`
**Assumes done**: provider-agnostic LLM + evaluate_rubric + aggregate.
**Sub-agents**: 2 parallel
- Agent 1 (backend-data): **D5** fetch connector (pg/s3/xlsx) + sampling(census/random/stratified) mapping Input-config → conversations; **D6** report op (per-conversation + aggregates by supporter/team_leader/intent) → sink Postgres table `qa_scores` (idempotent migration) + CSV.
- Agent 2 (composer): **D7** wire personas `fetch → llm_generate[classify] → evaluate_rubric[judge] → aggregate → report` via `op_to_agent`/`compose_team_from_analysis`; register a scoring capability (config-driven). No per-case builder.
**Context7 (W1)**: verify any new dep. **SDD (W2)**: append sections.
**Key files**: `services/runtime/operations/`, `services/runtime/ai/_agent_factory.py`/`team_compose.py`, `services/runtime/scoring/`, migrations.
**Exit gate**:
- [ ] E2E on **local kind**: run scoring pipeline over ≥5 real cases → rows in `qa_scores` with correct deterministic totals; report aggregates by supporter.
- [ ] Provider swap works: flip model tier config qwen→(anthropic mock) without code change.
- [ ] All tests pass. Scope: D5,D6,D7 = code+test+wired (E2E, not just unit).
**Handoff**: `docs/_handoff/qa-scoring-stage-2-done.md`.

---

### Stage 3: Calibrate + deploy + Senior Review + Security Scan (final)
**Reads**: `docs/_handoff/qa-scoring-stage-2-done.md`
**Sub-agents**: 2 + 1 senior reviewer
- Agent 1: **D8** bake-off/golden harness (formalize `score_run.py` into `services/runtime/ai/eval/`): model×case → scores; compare vs human golden when provided; delete `score_run.py`. Golden dataset itself deferred (test-phase) — harness must accept it later.
- Agent 2: **D9** helm ConfigMap for model tier endpoints (local ollama → prod vLLM) in `infra/helm/`; deploy local kind via `./scripts/deploy-fast.sh`; E2E-through-ingress smoke.
- **Senior reviewer** (highest model): review ALL new/changed files vs plan deliverables; correctness, generic-conformance (no per-case hardcode), boundary shape (RubricConfig↔evaluate↔aggregate↔report↔qa_scores table↔any UI/type), Context7 tech-freshness, scope completeness. Patch findings [P0]–[P3], loop until 0 P0–P1.
**Security Scan (W5)**: scan full diff (all stages) for secrets/PII/credentials (the cases contain customer PII — ensure NO real conversation data or keys committed; fixtures must be synthetic or gitignored).
**Exit gate**:
- [ ] Deployed on local kind; E2E scoring works through the stack.
- [ ] Provider config swap verified (ollama↔vLLM endpoint via ConfigMap).
- [ ] Senior review: 0 P0–P1; scope 100% vs plan.
- [ ] Security scan: CLEAN (no real PII/secrets in diff; case xlsx stays out of git).
- [ ] SDD complete; `score_run.py` removed.
**Handoff**: `docs/_handoff/qa-scoring-stage-3-done.md` + MR to `ci`.

## ORCHESTRATOR INSTRUCTIONS (Variant A)
1. Re-read the plan (W6). 2. Run Stage 1 via `subagent` (blocking, kiro_default); its prompt MUST include "use Context7 to verify deps before coding". 3. Verify exit gate (run tests/compile) + scope check (W3). 4. PASS → write handoff → Stage 2. FAIL → fix in-context, re-verify, don't skip. 5. Loop to Stage 3. 6. Stage 3 includes senior review (W4) + security scan (W5) before MR. 7. Final: verify ALL plan exit criteria; commit only after security scan CLEAN.

## ERROR RECOVERY
- Sub-agent partial → read output, re-run stage with narrowed scope.
- Test harness PG gate → run pure-logic tests standalone (PYTHONPATH); E2E on kind.
- ollama slow/down → check `curl localhost:11434/api/tags`; qwen model present.
- Context7 down → proceed with known versions, flag "unverified" in SDD.

## FINAL EXIT CRITERIA (source of truth = plan §8)
- [ ] Generic capability: rule/input/output/model all config; pharma = config+fixture only.
- [ ] Deterministic scoring correct (incl. điểm-liệt 100%→0).
- [ ] Provider-agnostic LLM: qwen(local)↔vLLM↔anthropic via config, no code change.
- [ ] E2E on local kind: cases → qa_scores + report.
- [ ] SDD at `docs/design/conversation-qa-scoring.html`; Context7 freshness OK.
- [ ] Senior review APPROVED (0 P0–P1); Security scan CLEAN (no PII/secrets).
- [ ] MR to `ci`.

---

### Stage 4: Vision (multimodal scoring) — FULL SCOPE add-on
> Extends the SAME feature branch (ships in MR !324). Config-driven; no core-arch change.
**Deliverables**
- V1 — Image extraction: parse `{"type":"image","file_url"|"url":"<https>"}` blobs from a conversation → ordered list of image URLs (helper in scoring/, unit-tested). FRT S3 bucket `fci-chatbot-frt-public` is PUBLIC (HTTP 200 image/jpg verified) → pass URL directly; cap N images/size.
- V2 — Multimodal LLM: extend `llm_openai_compat` + `llm_service.complete(images=[urls])` to build OpenAI-compat vision content `[{type:text},{type:image_url,image_url:{url}}]` (ollama qwen2.5vl + vLLM VL); anthropic image blocks too. Text path unchanged when images=None.
- V3 — Vision routing in evaluate_rubric: add a `vision` tier config (local default openai_compat ollama `qwen2.5vl:7b`; prod→vLLM VL / gemma4-VL). When a conversation has images → route the judge call to the vision tier WITH the image urls; else text tier. Config-only model swap (qwen-vl ↔ gemma4-vl).
- V4 — Benchmark: bake-off harness runs text-tier vs vision-tier on IMAGE cases from `case thực tế.xlsx`; report score delta + latency. Show vision reads a prescription/product photo the text model misses.
**Exit gate**: unit (image extraction, multimodal message build via mocked httpx); E2E LOCAL on ≥2 real image cases via ollama qwen2.5vl (model pulled to this machine) → judge references image content; benchmark text-vs-vision delta shown; config-swap proof (vision tier env). py_compile+ruff clean; files ≤500 LOC.
**Handoff**: append qa-scoring-stage-4-done.md.
