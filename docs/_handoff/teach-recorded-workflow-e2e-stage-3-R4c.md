# teach-recorded-workflow-e2e — golden round 4 · R4c (model variance at the harness tier)

Agent: teach_r4c · Date: 2026-10-22 · No deploy / no golden run (orchestrator measures).

## Finding (root cause, by layer)
- **Failure:** same requirement → different extra sources / approvals / report steps run to run (R3 "Model variance" tc05/tc09/tc14).
- **Root:** the analysis call was NOT deterministic. `job_analyzer._call_llm` → `LLMService.complete_with_tool`, and
  `complete_with_tool` had **no `temperature` parameter**, so `complete(temperature=None)` sent no temperature and the
  endpoint applied its own default. vLLM applies the model's `generation_config.json` by default (Context7,
  /websites/vllm_ai_en_stable: "applies generation_config.json … default values of certain sampling parameters") —
  Gemma ≈ temperature 1.0 / top_p 0.95 → sampled output. The docstring/comment "retry once with temperature=0" was
  false: the retry sent the identical (sampled) request.
- **Why not caught:** no test pinned sampling params of the analysis request; the comment claimed otherwise.

## Fix (generic tier, existing mechanism)
- No per-feature sampling config exists in the gateway; the existing mechanism is the `temperature` kwarg of the single
  door `LLMService.complete` (used at temperature 0 by guard, scoring, recover_tool_input stage-2, kb judge).
  `complete_with_tool` simply did not forward it.
- `services/runtime/ai/llm_service.py` (claimed): `complete_with_tool(..., temperature: float | None = None)` forwarded to
  `complete`. Default None ⇒ every other caller unchanged. LOC stays 499 (budget 500).
- `services/runtime/ai/job_analyzer.py`: documented module constant `ANALYSIS_TEMPERATURE = 0.0` (structured extraction
  → greedy); passed on both `_call_llm` calls, so the first call, the empty-retry and the ONE validation repair all run
  at 0. Misleading comment fixed. Prompts untouched. Model/tier remains config (§4.1).
- **Seed:** not added. With temperature 0 decoding is greedy and seed has no effect; no seed mechanism exists in the
  gateway (would only be possible per-tier via `LLM_EXTRA_BODY_<TIER>`, which is not per-feature). Residual
  non-determinism under greedy (vLLM batch-composition / floating-point nondeterminism) is small but nonzero — the
  grounding/validation layers remain the backstop.

## Tests (PG :5434, -n 0)
- New `services/tests/test_teach_rec_r4c_sampling.py` (4 tests): constant == 0; analyze_requirement sends
  temperature 0.0 on first call + empty-retry + repair; complete_with_tool forwards temperature (None default kept);
  openai_compat invoke receives temperature 0.0.
- Red-when-reverted verified: removing the job_analyzer kwarg → 1 fail; removing the gateway forward → 2 fail.
- Neighbour suites: job_analyzer(+repair,+redaction), llm_service, llm_structured_fallback, ai_gateway,
  intake_extractor, directive_parser, orchestration_designer, analysis_refiner_gateway, teach_rec_r2y/r3,
  injection_defense, analysis_confidence + new → **246 passed**. ruff clean.

## Other variance sources (reported, not changed — outside my files)
1. Validation-driven repair (`_job_analyzer_repair.repair_prompt`) is a second, different prompt — deterministic
   given the first output, now also at temperature 0. Fine.
2. `recover_tool_input` stage-2 (openai_compat empty tool turn) already uses temperature 0 but a DIFFERENT prompt
   (schema inlined, no tools) — a run that lands in recovery vs one that does not can differ. Deterministic per input
   now that stage-1 is greedy.
3. Gateway transport retries resend the identical request — no variance.
4. Other structured-extraction features still call `complete_with_tool` without temperature (endpoint default):
   `intake_extractor._one_call` (feature analyze_requirement; its docstring also wrongly claims "retried once at
   temperature 0"), `ai/gateway.py` (redacted tool calls: refiners etc.), `directive_parser`, `orchestration_designer`,
   `intake_from_columns`. → **Debt (P2)**: pass `temperature=0` for structured-extraction features, or move it into a
   per-feature sampling default beside `llm_feature_tier.FEATURE_TIER` so every extraction feature inherits it.

## Files changed
- services/runtime/ai/llm_service.py (+temperature forward, net 0 lines)
- services/runtime/ai/job_analyzer.py (ANALYSIS_TEMPERATURE + use)
- services/tests/test_teach_rec_r4c_sampling.py (new)

## Context7
- vLLM docs (/websites/vllm_ai_en_stable, stable): generation_config defaults apply when request omits sampling params;
  temperature 0 = greedy. Version: stable docs, server version on H100 `unverified` here.
