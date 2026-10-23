# ADR-0092 — Structured output on openai_compat is a per-tier capability (`json_schema` | `none`)

**Status:** Accepted
**Date:** 2026-10-23
**Decider:** B (Builder) — KhoiPD@fpt.com (spec `teach-compose-v2` OQ-2, resolved; approved spec 2026-10-22)
**Affected pillars / streams:** Tool + Validation (LLM gateway `services/runtime/ai/llm_service.py`, `llm_structured_fallback.py`), config (`services/api/config_llm.py`), teach v2 extraction (`process_ir/extract.py`)
**Related plan(s):** `docs/specs/teach-compose-v2.html` OQ-2 · `docs/_handoff/teach-compose-v2-stage-3-rc1.md` R1 · `docs/_handoff/teach-compose-v2-gw1.md` · rules §4.3 · TD-0310 · ADR-0057
**Amends:** rules §4.3 "never send `response_format` to openai_compat" (TD-0310, origin: ollama HTTP 501)

---

## Context

TD-0310 made the gateway strip `response_format` for every `openai_compat` tier because ollama answers it with
HTTP 501, and recover JSON from a forced tool call instead. On the company H100 vLLM (`google/gemma-4-26B-A4B-it`)
a forced tool call is NOT grammar-constrained: rc1 measured Rule IR answers with invented keys and nested
garbage (`{"drop_rows":{"drop_rows":…}}`) on every variant (tool_choice required/named, `oneOf→anyOf`,
`structured_outputs` in extra_body) — rule coverage 4/161. The same endpoint DOES enforce a schema sent as the
standard `response_format: {"type":"json_schema","json_schema":{"name","strict","schema"}}` (guided decoding,
verified 2026-10-23 by the coordinator and gw1).

Probe (gw1, synthetic prompts, fixture `services/tests/fixtures/llm_json_schema_recorded/`): a Rule IR request with
`response_format` alone is constrained but the model does not know the shape — it reaches a required key it did not
plan for (`measures[].as`), the grammar forbids `}`, and it pads whitespace until `max_tokens`
(`finish_reason=length`). Neither `structured_outputs.disable_any_whitespace` nor `whitespace_pattern` is honoured
per request on this server. With the schema ALSO in the prompt the answer is correct and valid (0.5 s, 79 tokens).

## Decision

- **Capability = per-tier config** `LLM_STRUCTURED_OUTPUT_<TIER>` ∈ {`none` (default), `json_schema`}, resolved in
  `config_llm.get_llm_tier_config` (`structured_output`); any other value raises. `response_format` stays a
  gateway-owned key (`_EXTRA_BODY_RESERVED`).
- **Caller opt-in**: `LLMService.complete_with_tool(..., json_schema_output=True)`. Only when the call's tier is
  `openai_compat` + `json_schema` and exactly one tool is offered does the gateway
  (`llm_structured_fallback.complete_json_schema`) send the tool's schema as `response_format` (grammar copy
  `_grammar_schema` — grammar-unsupported keywords stripped; a non-recursive schema `$ref`-inlined like tool
  `parameters`; a **recursive** schema keeps its local `$defs`, since inlining cuts the recursion after one level and
  leaves nested nodes unconstrained — amended 2026-10-23, teach-compose-v2 xi, xgrammar enforces recursive `$defs`;
  `strict: true`; name sanitised to `[A-Za-z0-9_-]{1,64}`), with no tools, and append the inlined (`$ref`-free)
  schema to the prompt.
- **Validation stays in the harness**: the content is parsed by the shared lenient parser and validated against the
  schema that was sent. `unparseable` / `truncated` / `schema_mismatch` ⇒ `tool_input=None`, counted and logged with
  problem paths only — no silent fallback to the tool path. The caller's own validator (extract: full contract
  schema + one repair turn + question) still runs.
- `wire_response_format` lets only a `json_schema` format reach a capable tier; everything else is stripped exactly
  as before (scoring's `json_object` is not switched on).
- **Scope**: teach v2 extraction opts in. KB, guard, intake, scoring and every other `complete_with_tool` caller keep
  the forced-tool + TD-0310 path, even on a capable tier.
- Metric `agentos_llm_structured_output_total{feature,mode=json_schema|tool,outcome}` (outcomes: ok · recovered ·
  failed · unparseable · truncated · schema_mismatch); `agentos_llm_structured_output_fallback_total` unchanged.

## Consequences

- Kind overlays (`infra/helm/agentos-{api,worker}/values-local.yaml`) set `json_schema` for light/standard/vision/heavy
  (H100). **CI/prod need the same keys in DevOps `env.ci`** (api + worker) — tracked as a TD row (handoff
  `teach-compose-v2-gw1.md`); until then CI behaves as `none` (unchanged).
- Prompt tokens grow by the schema size on opted-in calls (Rule IR ≈ 27 kB wire schema ≈ 7.7k tokens) — the tool path
  already carried the same schema in `tools`.
- A future feature that wants schema enforcement opts in per call; a new endpoint declares its capability per tier.
- Not done: per-request whitespace control (server-side `--structured-outputs-config` only) — the schema-in-prompt
  rule makes it unnecessary on the measured cases.
