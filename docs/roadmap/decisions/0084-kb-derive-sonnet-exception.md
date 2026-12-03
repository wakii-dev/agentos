# ADR-0084 — Allow Anthropic Sonnet for FAQ generation only, per tenant

**Status:** Accepted — Anthropic exception **withdrawn on prod 2026-11-25** (B: "đổi lại dùng Gemma hết, tắt Claude đi"). The `faq` tier stays as the per-tenant opt-in route, but now resolves to self-hosted Gemma 4 26B-A4B; `anthropicApiKey: false` in both prod overlays.
**Date:** 2026-10-22
**Decider:** B (Builder) of spec `kb-faq-admin-restore` — decision relayed by the coordinator, quoted verbatim below
**Affected pillars / streams:** Pillar 04 (BE platform: LLM routing, KB derive) · Pillar 05 (DevOps: worker secret)
**Related:** ADR-0057 (self-hosted open-weight models) · rules `.kiro/steering/rules.md` §4.1 · spec `docs/specs/kb-faq-admin-restore.html` (T-11 golden variants, V5)

---

## Context

The FAQ golden (spec kb-faq-admin-restore, T-11) compares v3 FAQ generation with the v2 FAQ that were generated on Claude Sonnet. On kind with the H100 tiers (Gemma 4 26B-A4B), `v2_coverage` is about 0.37, against a gate of 0.90. Changing the prompt variant and the section context moved it very little (stage-2 handoffs). The remaining unmeasured variable is the model itself.

ADR-0057 and rules §4.1 say that platform features do not use LLMs outside the company. That rule protects HR text and removes the dependency on an external provider's credit and uptime.

B decided on 2026-10-22, verbatim:

> "Thử đi, nếu do model có thể set luôn faq thì sonnet cũng ko sao, tốn tý lúc gen faq thôi"

In short: try it; if the model is the cause, FAQ can use Sonnet permanently; it only costs a little at FAQ generation time.

## Decision

FAQ generation (LLM feature `kb_derive`, which covers `faq_gen` and the `faq_revise` re-ask) MAY run on Anthropic Sonnet. The exception is scoped as follows:

- **Scope.** The exception covers the feature `kb_derive` only.
  - Every other feature MUST keep the ADR-0057 tiers: chat, guard, decision, paraphrase, classify, condition audit, scoring, and so on.
  - The shared `light` tier MUST NOT change.
- **Mechanism (config, not code).**
  - A dedicated LLM tier `faq` resolves only from `LLM_PROVIDER_FAQ`, `LLM_MODEL_FAQ` (and `LLM_BASE_URL_FAQ` for openai_compat). The code has no default model, provider or base URL for it (`config_llm._LLM_EXPLICIT_TIERS`).
  - The data map `llm_feature_tier.FEATURE_OPT_IN_TIER = {"kb_derive": ("faq", "kb.faq.faq_tier_tenants")}` is the only route into that tier.
  - The route applies per TENANT. A tenant uses it only when it is listed in the admin KB setting `kb.faq.faq_tier_tenants`. The setting is stored in the DB, audited as `admin.kb_setting.set`, and edited in the "Kho văn bản" panel.
  - The default is an empty list, so every tenant uses H100.
- **No failover.**
  - If the `faq` tier is misconfigured, the call MUST fail loudly with `LLMTierNotConfiguredError`, and the derive MUST record the error for each section. The call MUST NOT fall back to H100, and H100 MUST NOT fall back to Anthropic.
  - The admin save is refused (HTTP 422) while the tier is not configured on the deploy.
- **Data boundary.** For listed tenants, the HR policy section text leaves the company and goes to Anthropic. It goes there ONLY AFTER PII redaction.
  - The call path is `faq_gen._llm_section` → `ai/gateway.call_tool`, which runs `Redactor.redact` with the `capture_spec_policy` (mask identity) and fails closed: a redaction error propagates and no call is made.
  - A redaction sentinel that is not restored drops the section.
  - The gateway does this for every provider. It is not specific to this route.
- **Audit and cost.** Every call writes an `ai_invocations` row with `provider`, `model`, tokens and `cost_usd`.
  - The `provider` column was always NULL before this change. `LLMService` now stamps it, which fixes the gap for every feature.
  - `llm_cost` prices `claude-sonnet-4-6` at the Sonnet rates ($3 per 1M input tokens, $15 per 1M output tokens).
- **Model id.** The model is `claude-sonnet-4-6`, and it is set only in the deploy values.
  - This is the Sonnet id the repo already knows (`config_llm._LLM_ANTHROPIC_MODEL`, `llm_cost`), and the claude-api reference (cached 2026-10-06) still lists it at $3/$15.
  - The newer Sonnet 5.5 is NOT a drop-in replacement: it rejects the forced `tool_choice: {type: "tool"}` that `LLMService.complete_with_tool` sends, with HTTP 400.
  - **Prod (B 2026-11-19, #2306): `claude-opus-5-5`, which also rejects forced tool use and sampling params.** The tier declares `LLM_TOOL_CHOICE_FAQ=auto`: the gateway sends `tool_choice: auto` plus a line naming the tool, without `strict` (the FAQ schema's `minItems`/`maxItems` and missing `additionalProperties: false` would 400), and without `temperature`. A reply without the tool goes through the shared recovery (`llm_structured_fallback`); a refusal, a cut at `max_tokens`, or a terminal miss raises `StructuredOutputMissingError` for that section, with no fallback to another model. Effort stays at the model default (`medium`). `llm_cost` prices it at $4 / $20 per 1M tokens.
- **`reasoning_effort`.** `kb.faq.reasoning_effort` is a per-call `extra_body` for openai_compat only, and it is never sent to Anthropic: the gateway override hooks `_invoke_openai_compat` only. Setting `LLM_EXTRA_BODY_FAQ` while the provider is `anthropic` is refused as a misconfiguration.

## Consequences

### Positive
- V5 can measure Sonnet against the 0.90 gate on the same golden, without a code change. Switching back is a single setting change.
- A model choice that is only "temporary" stays visible: the listed tenants show in the admin panel, and every change appears in the audit log and in `ai_invocations.provider`.
- `ai_invocations.provider` is now filled for every LLM call.

### Negative
- HR policy text of the listed tenants leaves the company, although only after redaction. This is a deliberate, B-approved exception to ADR-0057 §Decision and rules §4.1.
- FAQ generation for those tenants depends on Anthropic's availability and on API credit. When either is missing, sections fail loudly, the FAQs of those sections are not generated, and the derive report lists the errors.
- **CI dependency (not our action).** DevOps must put an Anthropic key into Vault (`kv/agentos/llm`, property `anthropic_api_key`, which the worker ExternalSecret already maps to `ANTHROPIC_API_KEY`). DevOps must also add `LLM_PROVIDER_FAQ` and `LLM_MODEL_FAQ` to the worker and api `env.ci`. Until then, the CI admin save stays refused.

### Neutral
- **Cost per regeneration (ESTIMATE until V5 measures it).** The golden has about 140 LLM sections across 20 documents.
  - One call is about 2.5k input tokens (prompt A plus tool schema about 1.3k, section plus context about 1.2k; the section cap is 6,000 characters) and about 0.6k output tokens.
  - That gives 140 × (2.5k × $3 + 0.6k × $15) / 1M ≈ **$2.3** per full 20-document regeneration. The worst case is every section at the cap with `max_tokens` 4096: about $10.
  - `faq_revise` re-asks add at most one more call per refused FAQ.
  - V5 must replace these figures with the `ai_invocations.cost_usd` sum for the run.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Set `LLM_PROVIDER_LIGHT=anthropic` | `light` is shared with chat and other features. That would send every light call outside the company. |
| A2 | Accept `"faq"` in `llm.feature_tier.kb_derive` (`tenant_config`, `config_tunables`) | That key has no admin UI or audit, and its reader swallows errors and returns the default. A wrong read would silently run the wrong model. |
| A3 | Make the KB settings store per-tenant | That means a new scope for the whole registry, plus route and FE changes. A tenant list inside one platform setting gives per-tenant control at no extra surface. |
| A4 | Keep tuning the prompt and context on H100 | It was measured in stage 2 and barely moved coverage (rules §0: model strength is a measured variable here, not "perfect the prompt"). |
| A5 | Fall back to Anthropic automatically when H100 fails | Forbidden by ADR-0057 and rules §4.1. |

## Rollback

Set `kb.faq.faq_tier_tenants` back to empty in Admin → Settings → "Kho văn bản" (or `PUT /admin/kb-settings/kb.faq.faq_tier_tenants {"value": ""}`).
- No redeploy is needed. The change is audited.
- New derivations use H100 again. FAQs already generated stay as they are, under the normal approval chain.
- To remove the route entirely, also drop `LLM_*_FAQ` from the overlay or `env.ci`.

## Implementation Tasks

### Backend
- `services/api/config_llm.py`: `_LLM_EXPLICIT_TIERS`, `LLMTierNotConfiguredError`, `_explicit_tier_config`.
- `services/runtime/ai/llm_feature_tier.py`: `FEATURE_OPT_IN_TIER`, `opt_in_tier`.
- `services/runtime/ai/llm_service.py`: `faq` added to `_VALID_TIERS`; the opt-in is checked first in `_feature_tier_for`, and it fails loudly; `provider` is stamped into the audit metadata.
- `services/runtime/kb_settings_store.py`: the setting `kb.faq.faq_tier_tenants`, the `tenant_list()` parser, and a cross-field refusal while the tier is unconfigured.

### Infra
- `infra/helm/agentos-{worker,api}/values-local.yaml`: `LLM_PROVIDER_FAQ=anthropic`, `LLM_MODEL_FAQ=claude-sonnet-4-6`. The key comes from the gitignored `secret.yaml`.

### Tests
- `services/tests/test_kb_derive_faq_tier.py`.

### Documentation
- Rules §4.1: a one-line pointer to this ADR.
- User guide (VN/EN): the paragraph on the new setting.

## References

- ADR-0057 `docs/roadmap/decisions/0057-kb-self-hosted-open-weight-model.md`
- Handoffs `docs/_handoff/kb-faq-admin-restore-stage-2-faq.md`, `-stage-2-golden.md`, `-stage-3-sonnet.md`
- Claude API model table (claude-api skill, cached 2026-10-06): `claude-sonnet-4-6` costs $3 per 1M input tokens and $15 per 1M output tokens; Sonnet 5.5 rejects forced `tool_choice`.
