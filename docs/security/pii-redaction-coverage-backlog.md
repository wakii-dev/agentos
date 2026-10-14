# Backlog — PII redaction coverage gaps (LLM call paths)

> Logged 2026-06-02. Source: code audit of the redactor + every LLM call site.
> Policy reference: identity (name / MST / CCCD / invoice) → token `«TYPE_N»`;
> monetary amounts kept REAL once de-identified; per-feature policy. See memory
> `project_claude_pii_policy` + `docs/plans/ai-agentic-llm-integration-plan.html`.

## What exists (works)
- `services/runtime/ai/redactor.py` — regex + tokenization engine (`«TYPE_N»`),
  optional Presidio NER layer, `PolicyRegistry` per `(domain, feature)`,
  `preserve_deidentified_amounts` keeps amounts real. Finance **R1–R6** registered.
- Applied before LLM in `routes_ai.py`: `r1_nl_to_dsl`, `r2_sample`.
- Tests in `services/tests/test_redactor.py` confirm mask-identity + preserve-amounts.

## Gaps (prioritized)

| # | Gap | File:line (verify before fixing) | Risk | Priority |
|---|-----|----------------------------------|------|----------|
| G1 | **narratives redact result discarded** — `Redactor().redact(fact_pack, policy)` called but output thrown away; prompt sends `json.dumps(fact_pack)` (original). Redaction is a no-op here. | `services/runtime/ai/narratives.py:266` (+ prompt ~272) | Identity in fact_pack reaches LLM despite "redaction applied" | **P1** |
| G2 | **directive_parser: no redaction** — directive text + full `current_graph` (agent names, configs, descriptions) sent raw. (The /teams chat-edit flow.) | `services/runtime/ai/directive_parser.py` (`_llm_parse`, user prompt ~393) | Org/customer names in directives + graph config → LLM | **P1** |
| G3 | **team_composer: no redaction** — `analysis` (derived from the uploaded requirement, may carry entity names) serialized straight into the prompt. | `services/runtime/ai/team_composer.py:177` | Names from requirement propagate to team-proposal prompt | **P2** |
| G4 | ~~**job_analyzer: redaction skipped by design**~~ **ADDRESSED 2026-06-02** (hardened 2026-06-02 review) — now honours `settings.redaction_enabled/strict`. Default: still skips the user-uploaded doc but RECORDS the reason (`user_uploaded_doc_with_ui_disclaimer`). Strict mode: applies the analyzer identity policy to the requirement text BEFORE the LLM (`reason=strict_mode_identity_redaction`, `token_map_id` recorded), and now **fails CLOSED**: if the redactor returns a non-string OR `assert_no_leak` detects a masked-identity value still present, it raises `RedactionStrictError` → `analyze_requirement` returns `error=REDACTION_FAILED` (the prior `else text` fallback that could silently send raw PII was removed). Disabled: skips with `reason=redaction_disabled_globally`. Mock keyword detection still runs on the ORIGINAL text so domain detection is unaffected. | `services/runtime/ai/job_analyzer.py` (Step 1 + `defended_prompt(..., llm_text)`) | Deliberate skip is now explicit + overridable fail-closed; strict mode never downgrades to a raw send. | **DONE** |
| G5 | **`unredact()` never called** in any response path — token maps created then dropped (`_token_map`). If an upstream path DID tokenize, LLM output keeps `«TYPE_N»` tokens un-restored. | `redactor.py:214` (unredact only used in tests) | User-facing output could show raw tokens once G1–G3 are fixed | **P2** (do with G1) |
| G6 | ~~**TokenMap not tenant-scoped**~~ **ADDRESSED 2026-06-02** — `TokenMap` now carries a `tenant_id` (`Redactor.redact(..., tenant_id="")` threads it; default `""` keeps single-tenant callers unchanged). New `TokenMapStore` is a tenant-namespaced registry: every lookup is keyed by `(tenant_id, map_id)`, so tenant A can never fetch — and therefore never unredact through — tenant B's map, even with a guessed map id. Expired maps pruned on access (30-min TTL preserved). Persistence (Redis/DB) still future work. | `redactor.py` (`TokenMap`, `TokenMapStore`) | Cross-tenant multi-turn restore isolated via store. Durable persistence deferred. | **DONE** (persistence deferred) |
| G7 | ~~**No global redaction on/off / strictness flag**~~ **ADDRESSED 2026-06-02** — added `redaction_enabled: bool = True` + `redaction_strict: bool = False` to `Settings`, plus dynamic accessors `redaction_enabled()` / `redaction_strict()` (env `AGENTOPS_REDACTION_ENABLED` / `AGENTOPS_REDACTION_STRICT`). Wired into job_analyzer (G4); fail-closed strict default forces identity redaction on the documented-skip path. | `config.py` (`Settings` + accessors) | Master kill-switch + fail-closed strict mode available. | **DONE** |

## Suggested order when picked up
1. **G1** (narratives no-op) — smallest, highest leverage: assign the redacted output + send it.
2. **G2 + G3** — wire `Redactor().redact(...)` into directive_parser + team_composer with a `teams`/`finance` policy; thread the token map so **G5** (unredact the LLM response) closes too.
3. **G4** — product/security decision: confirm the upload disclaimer is shown on `/teams/new` and acceptable; otherwise redact the requirement text too.
4. **G6/G7** — infra hardening: tenant-scoped token store + a fail-closed `AGENTOPS_REDACTION_*` flag in `Settings`.

## Notes
- The `/teams` (AI team-creation) flow is the main uncovered surface — it uploads
  real requirement docs and sends analysis/directive/graph to Claude largely
  un-redacted (G2–G4). This is the highest-exposure area given current dev focus.
- This is a **security decision** (what to mask vs send, disclaimer sufficiency) —
  needs product/security sign-off, not just an engineering fix.
