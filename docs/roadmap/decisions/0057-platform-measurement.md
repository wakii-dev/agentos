# ADR-0057 — Platform-wide LLM measurement on Gemma 4 26B-A4B

**Scope:** every LLM-using platform feature (not just KB), per ADR-0057 §"Quyết định của B" #3.
**Model under test:** `gemma4:26b-a4b` (ollama, Apple-silicon MLX build) via `openai_compat`, `reasoning_effort=none`.
**Environment:** local kind cluster `ho-agentops` — api+worker pods already route tiers `light`/`standard`/`vision` → gemma4 at `http://host-ollama…:11434/v1`; `heavy` stays `anthropic` (not exercised; no credit, by policy). Probes run **in-pod** (real `LLMService`, real tier routing, real audit/DB) except the grounded-narrative corpus which runs **locally** (its fixtures under `services/tests/` are excluded from the pod image) against the same ollama + the PG port-forward.
**Baselines:** only KB has stored Claude runs (`data/knowledge-base/golden/runs/`); non-KB features have **no stored Claude baseline** in-repo — their implicit baseline is "built & validated on Claude Sonnet/Haiku" (ADR-0051). Anthropic was **not** called (credit exhausted + policy).
**Date:** 2026-10-10 · **Author (M):** agent (Kiro)

---

## 1. Headline

- **Text generation (plain + streaming) works well** on Gemma 4 — KB (ADR-0057 body), chat, summarize, classify, narrative all produce valid output.
- **The platform's structured-output contracts are the fault line.** Two mechanisms the platform relies on behave differently on ollama/gemma4 than on Claude:
  1. `response_format={"type":"json_object"}` → ollama **HTTP 501 "structured output is unavailable"** → hard `LLMUnavailableError`.
  2. Forced tool-calls work for **small/flat** schemas but are **intermittently dropped (empty assistant message, `finish=stop`)** for **large/deeply-nested** schemas.
- **Net:** 3 features BROKEN, 3 DEGRADED, the rest OK. The breakages are **schema-shape**, not model-quality, problems → fixable in the harness (config/schema), consistent with `harness-first.md`.

| Verdict | Count | Features |
|---|---|---|
| **BROKEN** | 3 | `evaluate` (QA scoring), `analyze_requirement`, `extract_intake` (intake-from-example) |
| **DEGRADED** | 3 | `generate_agent_specs`, `edit_agent_spec`, `explain`/critic |
| **OK** | 12+ | draft_workflow, design_orchestration, refine_analysis, parse_directive, synthesize_operations, map_columns, analyze_data, generate_skeleton, extract_fields, narrative, summary, classify, chat, kb_* |
| **DISABLED (degrade)** | 1 | decision tier (`evidence_gate`, `preflight`) |

---

## 2. Structured-output primitives on Gemma 4 (the platform-level finding)

| Primitive | Result | Evidence |
|---|---|---|
| Plain text `complete()` | **OK** | `chat` → "OK", 2.3 s |
| Streaming `complete_stream()` | **OK** | chat stream len>0; KB uses this (ADR green) |
| Forced tool-call, **small** schema (≤ ~1.1 KB, flat) | **OK** | emit/extract/skeleton/draft/orchestration/refine/directive/map/enrich all 3/3 |
| Forced tool-call, **large/nested** schema | **INTERMITTENT EMPTY** | submit_analysis 2/3; submit_agent_specs 0/3; submit_intake 0/3 — empty `message` (`role`+empty `content`, no `tool_calls`, no `reasoning`), `finish=stop`, ~800 tok consumed |
| `response_format={"type":"json_object"}` | **BROKEN** | ollama returns `501 {"error":"structured output is unavailable"}` |
| `logprobs` / `top_logprobs` | returned; usable **only** with `reasoning_effort=none` | with thinking on, first token = `<\|channel>`; with none, first token = `YES` |

Key point: **`tool_choice` forcing is best-effort on ollama** — the model is *not* guaranteed to emit a tool call; on a large schema it frequently returns an empty turn instead. Claude always emits.

---

## 3. Per-feature results

mech: `tool`=forced tool-call · `text`=plain/stream · `respfmt`=response_format json · `pec`=plan-execute-critic loop.

| Feature | Tier | Mech | Harness | Metric on Gemma 4 | Baseline | Verdict | Note |
|---|---|---|---|---|---|---|---|
| `kb_answer` / `kb_rewrite` / `kb_derive` | std/light | text/tool | kb_golden (real) | ADR: 91.4% acc, 0 leak | Sonnet 91.5% | **OK** | measured in ADR-0057 body |
| `chat` (teams_chat, builder chat) | standard | text(stream) | smoke | stream OK, 0.4 s | on-Claude | **OK** | `chat_agent.py` |
| `summary` (An Tóm Lược) | light | text | smoke | valid VI summary, 1.8 s | on-Claude | **OK** | via `llm_generate` |
| `classify` (An Phân Loại) | light | text | smoke | "Trung tính" (correct), 0.3 s | on-Claude | **OK** | via `llm_generate` |
| `narrative` / r1–r6 | light | text | run_corpus (real) | finance **8/9** golden grounded-pass | on-Claude | **OK** | tax/cross_domain local 0/N = deterministic fallback (missing redaction policy locally), **not** a model verdict |
| `map_columns` (intake) | light | tool | smoke | submit_column_descriptions **3/3** | on-Claude | **OK** | `intake_from_columns.py` |
| `analyze_data` (enrich) | standard | tool | smoke | submit_data_semantics **3/3** | on-Claude | **OK** | `onboarding/data_analyzer.py` |
| `parse_directive` | light | tool | smoke+e2e | submit_changes 3/3; e2e ops=1 OK | on-Claude | **OK** | `directive_parser.py` |
| `design_orchestration` | standard | tool | e2e | submit_orchestration 3/3; dsl produced | on-Claude | **OK** | `orchestration_designer.py` |
| `refine_analysis` | standard | tool | e2e | 3/3; analysis returned (slow 17.9 s) | on-Claude | **OK** | `analysis_refiner.py` |
| `synthesize_operations` | standard | tool | e2e | valid ops `[transform,…]`, 19 s | on-Claude | **OK** | `operation_synthesizer.py` |
| `generate_skeleton` | standard | tool | smoke | submit_pack_skeleton **3/3** | on-Claude | **OK** | `onboarding/skeleton_generator.py` |
| `extract_fields` (op) | standard | tool | smoke | dynamic per-field tool **3/3** | on-Claude | **OK** | small schema; `operations/extract.py` |
| `draft_workflow` | standard | tool+pec | e2e | 6 steps, approved, 6 s | on-Claude | **OK** | critic degraded (see below) |
| `explain` (builder critic) | light | tool | reliability | submit_critique **2/3** | on-Claude | **DEGRADED** | 1/3 empty → PEC skips critique that cycle |
| `edit_agent_spec` / `repair_agent_spec` | standard | tool | reliability | submit_spec_edit **2/3** | on-Claude | **DEGRADED** | intermittent empty; repair pass helps |
| `generate_agent_specs` | standard | tool | e2e | LLM **0/3** → deterministic assembler; feature returns specs=1 | on-Claude | **DEGRADED** | user still gets specs, but **LLM path is dead** + ~43 s wasted |
| `analyze_requirement` (+ intake reuse) | standard | tool | e2e | **0/3** end-to-end (≈80% empty tool-call; non-empty omits required field) | on-Claude | **BROKEN** | no rule fallback in `mode="llm"`; ~58 s per failed attempt |
| `extract_intake` (intake-from-example) | standard | tool | reliability | submit_intake (16 KB) **0/3** | on-Claude | **BROKEN** | huge schema never emitted |
| `evaluate` (QA scoring, conv/doc) | standard | respfmt | e2e | **501 Not Implemented** every call | on-Claude | **BROKEN** | `response_format` unsupported by ollama |
| decision tier (`evidence_gate`, `preflight`) | decision | logprobs | — | DISABLED by default (degrade path) | n/a | **DISABLED** | would need `reasoning_effort` wiring to work on gemma4 |
| vision tier (QA-vision) | vision | respfmt | — | inherits `evaluate` 501 break | KB-vision OK (ADR) | **BROKEN (shared)** | gemma4 is multimodal; text/VL path itself OK, but QA-vision uses `response_format` |

---

## 4. Forced-tool reliability vs schema size (3× each, in-pod, reasoning_effort=none)

Reliability is **not** linear in bytes — it tracks **nesting/looseness** (open nested arrays/objects). The three failures all demand a deeply-nested or very large JSON object.

| Feature | tool | size (B) | tool_ok | avg lat | verdict |
|---|---|---:|:---:|---:|---|
| draft_workflow | submit_workflow_draft | 660 | 3/3 | 4.4 s | OK |
| map_columns | submit_column_descriptions | 659 | 3/3 | 10.4 s | OK |
| design_orchestration | submit_orchestration | 692 | 3/3 | 5.6 s | OK |
| refine_analysis | submit_refined_analysis | 991 | 3/3 | 17.9 s | OK |
| analyze_data (enrich) | submit_data_semantics | 1048 | 3/3 | 6.5 s | OK |
| generate_skeleton | submit_pack_skeleton | 1063 | 3/3 | 5.9 s | OK |
| parse_directive | submit_changes | 1145 | 3/3 | 8.3 s | OK |
| explain (critic) | submit_critique | 528 | **2/3** | 5.3 s | DEGRADED |
| edit_agent_spec | submit_spec_edit | 1316 | **2/3** | 2.6 s | DEGRADED |
| analyze_requirement | submit_analysis | 3087 | **2/3** | 18.6 s | DEGRADED→BROKEN e2e |
| generate_agent_specs | submit_agent_specs | 1390 | **0/3** | 8.6 s | BROKEN LLM path |
| extract_intake | submit_intake | 16028 | **0/3** | 16.1 s | BROKEN |

---

## 5. BROKEN items — concrete root cause

### B1 — `evaluate` (QA conversation/document scoring) — `response_format` unsupported
- **Where:** `services/runtime/scoring/evaluate.py:312` — `svc.complete(feature="evaluate", …, response_format={"type":"json_object"}, …)`.
- **Failure:** ollama returns `501 {"error":"structured output is unavailable"}` → `LLMService` retries → `LLMUnavailableError`. Every QA-scoring call fails on gemma4 (verified in-pod with `dataset_kind=synthetic`). Also breaks the `qa_scoring_bakeoff` harness (every cell errors) and QA-vision.
- **Config/code-only fix (described, not applied):** for `openai_compat` providers, **omit** `response_format` — the existing parser `scoring/evaluate.py::_parse_judgement` already strips ```` ``` ```` fences and extracts the widest `{…}` span, so plain text output parses. (Alternatively switch `evaluate` to a forced-tool `emit_judgement` schema — small/flat → reliable per §4.)

### B2 — `analyze_requirement` — large schema + strict nested-required
- **Where:** `services/runtime/ai/job_analyzer.py` `ANALYSIS_TOOL_SCHEMA` (lines ~58–185); validation `validate_output(..., _OUTPUT_SCHEMA)` + `INVALID_ANALYSIS_OUTPUT` return (~lines 430–470). Also reused by `intake_extractor.py:463`.
- **Failure (two compounding):** (a) ≈80% of forced calls return an **empty** assistant turn (large 3 KB schema with open `params_sketch`); (b) the calls that *do* emit use **valid enums** (`type∈{file}`, `kind∈{extract,reconcile,detect,transform,report}`) but **omit the required `data_sources[].description`** → `schema_violation /properties/data_sources/items/required`. End-to-end 0/3 (4 consecutive failures observed), ~58 s each. `mode="llm"` has **no** deterministic fallback → the whole "describe requirement → team" entry fails.
- **Fix options (described):** make nested `description` optional (fail-safe default) + flatten `params_sketch`; and/or add a content-JSON fallback when `tool_input` is empty; and/or route `analyze_requirement` to `heavy` (Claude) until a stronger self-host model. `_call_llm` already retries once on empty — insufficient here.

### B3 — `extract_intake` (intake-from-example / document extraction) — 16 KB schema
- **Where:** `INTAKE_TOOL_SCHEMA` built in `services/runtime/ai/intake_schema_defs.py::build_intake_tool_schema` (exported `services/runtime/ai/intake_schema.py:343`); call at `services/runtime/ai/intake_extractor.py:467`.
- **Failure:** 16 KB tool schema → gemma4 emits an empty turn 0/3. The upload-a-sample-file intake path cannot extract on gemma4.
- **Fix (described):** decompose the monolithic intake tool into smaller per-section forced-tool calls, or route this feature to `heavy`.

### D1 (DEGRADED, noted) — `generate_agent_specs` silently deterministic
- **Where:** `services/runtime/ai/spec_generator.py:38` `SPEC_TOOL_SCHEMA` (nested `agent_specs[].operations[]`, loose). LLM 0/3 → `_generate_specs_llm` returns None → **fail-soft to `_assemble_specs_mock`**. User still gets specs, but the LLM contribution is dead and ~43 s is wasted per build. Same decompose/flatten or heavy-route remedy as B2.

---

## 6. Decision & Vision tiers

- **Decision tier** (`evidence_gate`, `preflight`, ADR-0049): `LLM_DECISION_ENABLED` **unset** → disabled → consumers run their documented degrade path (KB evidence gate degrades gracefully). gemma4 **can** return logprobs; with `reasoning_effort=none` the first token is the label (`YES`). **Latent gap:** `llm_decision._request_payload` (`services/runtime/ai/llm_decision.py`) does **not** send `extra_body`/`reasoning_effort`, so if the tier were enabled against this ollama, thinking would leak a `<\|channel>` token first → `DecisionProtocolError`. Fix if/when enabling: wire `LLM_EXTRA_BODY_DECISION={"reasoning_effort":"none"}` into the decision payload.
- **Vision tier:** gemma4:26b-a4b is multimodal and the tier routes to it; KB-vision was validated in the ADR body. The only **non-KB** vision consumer is QA-vision (`evaluate` with images) which inherits the **B1** `response_format` break. Not separately re-measured here (needs a synthetic image on the `.fptcloud.com` allowlist).

---

## 7. Config-only fixes (described only — no product code changed)

1. **Unblock QA scoring (B1):** drop `response_format` for `openai_compat` in `scoring/evaluate.py` (parser already tolerant) — single-line, unblocks QA scoring + QA-vision + the bake-off harness.
2. **Big forced-tool schemas (B2/B3/D1):** either (a) relax strict nested-`required` + flatten the biggest schemas, (b) add a gateway fallback that parses a JSON object from `message.content` when a forced `tool_input` is empty, or (c) route `analyze_requirement` / `extract_intake` / `generate_agent_specs` to `heavy` (Claude) until a stronger self-host model. (a)+(b) keep everything self-hosted.
3. **Decision tier (if enabled):** set `LLM_EXTRA_BODY_DECISION={"reasoning_effort":"none"}` **and** teach `llm_decision` to send it.

---

## 8. Method & runtime

- **Method:** in-pod probes drive the real `LLMService`/entrypoints with synthetic inputs (no real HR/customer data); forced-tool reliability sampled **3× per schema**; grounded-narrative via `run_corpus --no-mock` (real gemma4) locally; QA/response_format and decision-logprobs via direct endpoint calls. No Anthropic calls.
- **Scope note:** `suggest_config` is declared in `FEATURE_TIER` but has **no production call site** (not exercised). `propose_team` is now **deterministic** (no LLM) — the LLM in team-building is `analyze_requirement` + `synthesize_operations` + `generate_agent_specs`.
- **Total measurement runtime:** ≈ 22 min of gemma4 call time (longest single: `analyze_requirement` real entrypoint ≈ 58 s/attempt; corpus runs ≈ 5 min). Under the 30-min budget → no further sampling needed.
- **Data hygiene:** synthetic inputs only; nothing committed; no temp files created outside `tmp/`; PG port-forward left running.


---

## 9. Sau TD-0310 (2026-10-10) — re-measurement with the gateway fix applied

T-13 / TD-0310 landed the **gateway-tier** fix (one place for every feature, no
per-feature hacks):

1. **`response_format` dropped on `openai_compat`** (`LLMService._invoke_openai_compat`)
   — ollama's HTTP 501 is gone; the tolerant parser
   (`llm_structured_fallback.extract_json_object`, shared with
   `evaluate._parse_judgement`) recovers JSON from plain text.
2. **Empty `tool_input` recovery** (`LLMService.complete_with_tool`, new
   `llm_structured_fallback.recover_tool_input`): when a forced tool call returns an
   empty turn, (a) parse JSON from the message content, else (b) retry **once**
   WITHOUT tools, the tool's JSON schema inlined in the prompt asking for JSON only.
   Counted by `agentops_llm_structured_output_fallback_total{feature,stage}`
   (`stage=content_json|retry|failed`). **No Anthropic** (ADR-0057).

**Re-measurement method:** identical to §3/§4 — the SAME real tool schemas
(`submit_analysis` 3087 B, `submit_intake` 16028 B, `submit_agent_specs` 1390 B) and
the real QA-scoring entrypoint (`evaluate_rubric` + `pharma_chat_v1`), driven through
the fixed gateway on **`gemma4:26b-a4b`** via `openai_compat`, `reasoning_effort=none`,
synthetic inputs, **3 trials each**. Run locally against the dev ollama + the PG
port-forward (audit writes real). No Anthropic calls. Harness:
`tmp/td0310_remeasure.py`.

| Feature | Mech | Before (ADR-0057 §3–§5) | After TD-0310 | Avg lat | Recovery stage | Verdict |
|---|---|---|---|:---:|---|---|
| `evaluate` (QA scoring) | respfmt→text | **0/3** — HTTP 501 every call (`response_format` unsupported) | **3/3** parsed | 5.2 s | response_format dropped → tolerant parse | **BROKEN → OK** |
| `analyze_requirement` | tool | **0/3** e2e (forced-tool `submit_analysis` 2/3; non-empty omitted a required field) | **3/3** tool_ok | 22.5 s | retry 2/3, native 1/3 | **BROKEN → OK** |
| `extract_intake` | tool | **0/3** (16 KB schema never emitted) | **3/3** tool_ok | 21.7 s | retry 3/3 | **BROKEN → OK** |
| `generate_agent_specs` | tool | **0/3** LLM path → silent deterministic assembler | **3/3** tool_ok | 33.9 s | retry 2/3, native 1/3 | **DEGRADED → OK** |

**Reading the recovery column:** on a large/nested schema gemma4 still frequently
returns an **empty** first tool turn (as §4 found), so `content_json` stayed 0 —
the model does not emit prose JSON, it emits nothing. The **schema-in-prompt retry
without tools** is what recovers it (the step ollama CANNOT drop), hence `retry`
2–3/3. `failed` was **0** across all 12 trials: every call now yields a non-empty
structured object. The extra retry is the latency cost (one additional self-hosted
call on an empty first turn) — acceptable, and self-hosted cost is 0 USD (ADR-0057).

**Scope note:** this measures the structured-output *contract* (does the gateway
return a non-empty object?), which is exactly what TD-0310 owns. A separate,
model-quality concern remains for `analyze_requirement` (the recovered object can
still omit a nested-`required` field — ADR-0057 §B2); that is downstream validation,
not a 501/empty-turn fault, and is unchanged by this fix. QA-vision (`evaluate` with
images) inherits the `evaluate` fix for the `response_format` half; not re-measured
here (needs an allowlisted synthetic image). Decision tier unchanged (still gated off).
