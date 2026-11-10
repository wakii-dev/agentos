# ADR-0102 — KB chat run recap is ON by default per tenant, gated on the self-hosted model

**Status:** Proposed
**Date:** 2026-11-10
**Decider:** B (spec `kb-chat-run-recap` approved 2026-11-10)
**Affected pillars / streams:** Pillar 04 (BE platform — `services/runtime/ai/`) · Pillar 03 (FE/UX — KB chat)
**Related plan(s):** `docs/specs/kb-chat-run-recap.html` (R-4, R-6, R-9; AD-3) · GitLab #1979

---

## Context

A run started from KB chat reports its end with one code-written message (`intent = run_result`,
`services/runtime/ai/kb_run_message.py`). On a failure the person sees a generic sentence and does
not learn which step broke, why, or what to do next. Spec `kb-chat-run-recap` adds one more
assistant message (`intent = run_recap`): a short LLM summary of the run, built only from a
deterministic fact pack (`run_recap_facts.build`), with the next action chosen by the model from a
closed set and written by code.

The platform already has one LLM sentence about a run: the run-summary narrative
(`services/runtime/ai/run_summary_narrative.py`, spec `teach-recorded-workflow-e2e` R-14). Its
decision AD-S2H-6 keeps it **off by default per tenant** (`TENANT_KEY =
"run_summary.narrative_enabled"`, only `true`/`1`/`yes`/`on` turns it on), because "sending run facts
to a model is a per-tenant decision". When AD-S2H-6 was taken, that sentence could reach the light
tier under whatever provider the environment resolved, including the code default `anthropic` when
the tier env is missing (P5.1).

B decided on 2026-11-10 that the KB chat recap is on for every tenant. That reverses the default of
AD-S2H-6 for a feature of the same kind, so the reasons and the conditions are recorded here.

## Decision

- The KB chat run recap MUST be **ON by default** for every tenant. The tenant key
  `kb_chat.run_recap_enabled` in `tenant_config` turns it off with `false` / `0` / `no` / `off`
  (case-insensitive); an absent key or any other value means on (`run_recap.enabled`).
- The recap MAY call a model only when ALL of these hold; if any one does not, no model call is made
  and the `run_result` message stays as it is today:
  1. **Self-hosted only.** The light tier resolves to provider `openai_compat`
     (`run_recap.self_hosted()`, via `config_llm.get_llm_tier_config("light")`). Any other provider,
     including the code default `anthropic` when the tier env is missing, is skipped and counted as
     `agentos_run_recap_total{outcome="skipped_external_provider"}`. There is no failover to an
     external provider.
  2. **Redact before the model.** The fact pack goes through `ai/redactor.py` first; a redaction
     fault means no model call.
  3. **Guard in and out, fail-closed.** `guard.check_input` before the call and `guard.check_output`
     after it on surface `run_recap`; a guard error or block means no recap.
  4. **Deterministic verifier holds unverified text.** `run_recap.verify` rejects a recap with a
     number not in the fact pack, a URL or identifier code (`[A-Z]{2,}[-_]?\d+`) not present
     verbatim in the step outputs, a `kb_tone` hard issue, more than 600 characters, or a leftover
     redaction token. A rejected recap is held: nothing is written and no model text is logged.
  5. **Action sentences are code-owned.** The model only picks `action` from
     `run_recap_facts.allowed_actions` (`none`, `open_run`, and for failures `retry_later`,
     `contact_owner`; `recheck` only when the run offers it). The sentence and the run link come
     from `kb_persona.RECAP_ACTION_COPY` and `run_summary.portal_run_link`.
- Cancelled runs and rejected approvals get no recap (spec AD-4).
- This ADR does NOT change AD-S2H-6. `run_summary.narrative_enabled` stays default off. Turning that
  narrative on by default needs its own decision.

### Why this differs from AD-S2H-6

AD-S2H-6 protects one thing: run facts reaching a model the tenant did not choose. The recap removes
that path in code rather than leaving it to a per-tenant opt-in:

| Concern behind AD-S2H-6 | How the recap handles it |
|---|---|
| Facts could go to an external provider if the tier env is missing | Condition 1: the recap refuses any provider other than `openai_compat`; the model runs inside the company (ADR-0057) |
| PII in step outputs reaches the model | Condition 2: redaction is fail-closed, and the fact pack is capped (6 KB; 200 characters per string; secret-looking keys masked; URLs and IPs in errors replaced) |
| The model invents a number, a ticket code or a contact | Conditions 4 and 5: the verifier checks every number, code and URL against the facts; the next action comes from a closed set and its sentence is written by code |
| Harmful or off-policy text in chat | Condition 3: guard on both sides, fail-closed |

With those in place the per-tenant opt-in protects nothing extra, and an opt-in would leave the
failure case, which is where people most need the recap, empty for most tenants. A tenant that
still does not want its run outputs read by any model can turn the key off.

## Consequences

### Positive
- Every tenant that runs work from KB chat gets "what failed and what to do next" without an admin
  step.
- The safety conditions are in code and tested (`services/tests/test_run_recap.py`), not in a
  per-tenant setting someone has to remember.
- Quality is a release gate: golden + held-out (`services/runtime/ai/eval/run_recap_golden.py`,
  verified rate ≥ 0.85, action match ≥ 0.90, 0 leaks, 0 tone hard issues).

### Negative
- Two LLM features about runs now have opposite defaults (`run_summary.narrative_enabled` off,
  `kb_chat.run_recap_enabled` on). An admin has to know both keys.
- Each ended KB chat run costs one light-tier call plus two guard calls on the H100. The cost is
  0 USD per call (`llm_cost.SELF_HOSTED_PROVIDER`), but it uses GPU capacity; tokens are recorded in
  `ai_invocations` under feature `run.recap`.
- An environment that forgets the light-tier env silently gets no recaps. This is visible only as
  `skipped_external_provider` on the metric, not as an error.

### Neutral
- No migration and no new endpoint; the recap is a normal `kb_message` row read through
  `GET /kb/conversations/{id}`.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep the AD-S2H-6 default: off, tenant opts in | B asked for the recap for everyone; the reason for opt-in (external provider) is closed by condition 1, and opt-in would leave most failure runs without the explanation |
| A2 | On by default with no provider check | When the tier env is missing, the code default `anthropic` would send run outputs outside the company with no one deciding it (G6, P5.1) |
| A3 | Code-only recap (no model): list failed step and raw error | Raw errors are technical and often English; they do not say what to do next. Kept as today's `run_result` message, which is still shown when the recap is held |
| A4 | Let the model write the next-action sentence | That sentence is where invention is most likely (a contact person, a button that does not exist), and it cannot be checked deterministically. A closed set can |

## Residual risk

- **Redaction misses.** A PII shape the redactor does not know reaches the self-hosted model. That
  model is inside the company boundary, and the recap text is still checked by the verifier and the
  output guard before anyone sees it.
- **Grounded but misleading text.** The verifier checks numbers, codes, URLs and tone, not meaning.
  A recap can use only true facts and still stress the wrong one. The golden `must_mention` column
  and the held-out set measure this, but they do not block it per message.
- **Prompt injection in tool output.** A step output can carry instructions. The model may follow
  them, but it can only produce text that passes the verifier, using codes and links that are
  already in the outputs, and an action from the closed set.
- **Default drift.** If the light tier is later pointed at an external provider on purpose, the recap
  stops (condition 1) instead of following it. Changing that needs a new ADR.

## Implementation Tasks

### Backend (`services/runtime/`)
- `services/runtime/ai/run_recap_facts.py` (new) — fact pack, `allowed_actions`
- `services/runtime/ai/run_recap.py` (new) — `TENANT_KEY`, `enabled`, `self_hosted`, `verify`, `compose`, `post`
- `services/runtime/ai/guard/__init__.py` — surface `run_recap`
- `services/runtime/ai/kb_run_message.py`, `services/api/_kb_chat_follow.py` — trigger after `run_result`

### Frontend (`services/ui-v2/src/`)
- `components/kb/ChatBubble.tsx` — label "Tóm tắt tự động" / "Auto summary"

### Tests
- `services/tests/test_run_recap.py` — the three key states, provider `anthropic` ⇒ 0 calls, verifier branches
- `services/tests/test_run_recap_golden_runner.py` — eval gate (CI, no network)

### Documentation
- `docs/guide/user-guide.html` (VN) + `docs/guide/agentops-user-guide.html` (EN) — the recap and how a tenant turns it off

## References

- Spec: `docs/specs/kb-chat-run-recap.html` (R-4, R-6, R-9, AD-3, AD-4)
- Prior decision: `docs/specs/teach-recorded-workflow-e2e.html` AD-S2H-6; `services/runtime/ai/run_summary_narrative.py` (`TENANT_KEY`)
- Related ADRs: ADR-0051 (provider routing by data policy), ADR-0057 (self-hosted open-weight model), ADR-0084 (scoped Anthropic exception for FAQ only)
- Rules: G6, G7, P5.1, P5.5–P5.7
