# ADR-0094 — Intent classification by a specialised decision model; a general LLM only as tie-break

**Status:** Accepted
**Date:** 2026-10-25
**Decider:** KhoiPD (B — Builder, CTO). Signed 2026-10-25 under the mandate recorded by B: *"khoipd full quyền cả tổ chức, CTO incharge, đại diện BOD ký hết các yêu cầu"*.
**Approver (A):** KhoiPD (CTO), 2026-10-25 — same mandate.
**BMAD Delegation Level:** L3 for the router that this rule governs (it decides which work a chat turn starts); this ADR itself changes no runtime default except switching Stage B OFF per tenant until the bake-off proves a model (see Decision 4).
**Affected pillars / streams:** Pillar 04 (`services/runtime/intent/`, `services/runtime/ai/llm_decision.py`, `services/runtime/ai/eval/intent_bakeoff*.py`) · Pillar 06 (tenant switch `intent.decision_enabled`, admin panel "Định tuyến ý định").
**Related plan(s):** `docs/specs/capability-registry-orchestrator.html` R-0, R-6, R-6b, R-9, R-11, R-12; tasks T-19, T-20, T-20b, T-21, T-22.

---

## Context

Choosing what a chat turn means is a choice inside a CLOSED set: the capability cards the
person may use (workflows, skills, tools, KB scopes, status, teach, smalltalk, out of
scope). B, 2026-10-24: "dùng LLM là lạc hậu cho việc intent classify". Free text from a
general LLM is slow, costly and hard to calibrate for this job, and it can name a label
that is not on offer.

Already in place (verified in code, 2026-10-25):

- **Stage A:** label-balanced retrieval over approved cards, RBAC inside the SQL, a shortlist of at most 7 plus "none of these". Files: `intent/stage_a.py`, `intent/stage_a_decide.py`.
- **Stage B:** a 1-token readout from logprobs (A..H) over that shortlist, calibrated by temperature. Files: `intent/stage_b.py`, `intent/decision.py`, `ai/llm_decision.py` (ADR-0063).

On kind, though, the `decision` tier points at **Gemma 4 26B-A4B**. That is the same model the `light`/`standard` text tiers serve (`infra/helm/agentos-api/values-local.yaml`), so a general LLM was acting as the router whenever `LLM_DECISION_ENABLED=true`. Stage B was gated only by that platform-wide variable.

## Decision

1. **Intent classification MUST be made by retrieval (Stage A) plus a specialised / small decision model or classifier (Stage B).** A general text-generation LLM MUST NOT classify intent or produce a route on any surface.
   - **BLOCK:** a free-form "what does the user want" prompt that is parsed afterwards; calling a `light`/`standard`/`heavy` tier on the route path (`intent/router.py`, `stage_a*.py`, `stage_b.py`, `decision.py`, `gateway.py` S1–S3); letting a model name a label that is not in the shortlist.
2. **A general LLM MAY be used only as an optional tie-break for the middle band.** It needs a tenant flag (default off) and a metric (`agentos_intent_escalation_total`), and it is allowed only after the bake-off shows it cuts errors in that band. No such tie-break exists today.
3. **Exceptions by design (not routing).** These run only AFTER the label is chosen, and their output is schema-checked:
   - Slot filling IR-7 (`intent/slot_model.py`, tier `light`, tenant switch `intent.slot_model_fill`, default off). Values are checked against the input schema and must appear in the turn. Deterministic filling (`intent/slots.py`) always runs first.
   - The Stage-4 planner (tier `standard`, spec R-13).
4. **Prove first, enable after.** Stage B runs for a tenant only when BOTH conditions hold (`intent/stage_b.decision_enabled`):
   - the platform tier is deployed (`LLM_DECISION_ENABLED`);
   - the new tenant key `intent.decision_enabled` is on. It defaults to off, is set in the admin UI, and every change is audited.

   An admin turns the key on only after a candidate has passed the ONE selection gate of `ai/eval/intent_bakeoff.py`.
   - **Eligible candidates:** specialised/small models only. These are a configured model that no text tier serves (e.g. the guard-size E4B), a Jev-class model, or a fine-tuned classifier.
   - **The gate passes when, on every set:** (a) the R-12 thresholds hold; (b) strict accuracy ≥ retrieval-only + 0.03, and kb_misroute ≤ retrieval-only; (c) strict accuracy is at most 0.01 below the general-LLM baseline; (d) Stage-B p95 < 300 ms.
   - **If none passes:** fine-tune (T-20b). If that also fails, keep retrieval-only + clarify.
   - **The general LLM (26B) is a baseline only. It is never selectable.**
5. **Degrade:** tier off or key off ⇒ Stage A + clarify decides alone. Tier on but failing ⇒ `tier_unavailable` clarify + metric. Never a silent fall back to the KB.
6. **Re-evaluate on a clock (T-22):**
   - **Triggers:** a ≥ 20 % growth in labels, 92 days since the last bake-off, or a model/embedding change.
   - **Schedule:** the Temporal schedule `job:intent-bakeoff-reeval` sets `agentos_intent_reeval_due{tenant,reason}`. The bake-off and `intent_bakeoff compare` are then re-run, and the compare exits non-zero on a regression.

## Consequences

### Positive
- Every intent decision is closed-set, typed and calibratable. The model that makes it is chosen by a reproducible Vietnamese measurement, not by assumption.
- The general model on the `decision` tier stops routing by default. On kind, every tenant runs Stage A + clarify until an admin switches the key on with bake-off evidence.

### Negative
- Turning the key off for every tenant changes the kind golden numbers that were measured with the tier on (E2E-2: golden strict 0.9333 tier on vs 0.9091 tier off). A run that wants Stage B must now set `intent.decision_enabled` for the scenario tenant, or measure through the bake-off, which sets it per candidate.
- One more admin switch to operate.

### Neutral
- The Jev-class candidates (Quyet-1.0, torchcast-decision, Winnow) stay `unverified`. They are reported as unavailable until a tier is configured with one (OQ-7: licence + endpoint).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Keep the general LLM (26B) as the Stage-B router | R-0 / B 2026-10-24. It is a generative model doing a closed choice, and it is the baseline the specialised model must not lose to. |
| A2 | Free-form LLM routing ("decide the intent") + parse | Unbounded labels, no calibration, slow. BLOCK. |
| A3 | Gate Stage B only on `LLM_DECISION_ENABLED` (status quo) | One platform-wide variable cannot carry per-tenant evidence or an audit trail, and every tenant flips at once. |
| A4 | LLM fills all slots | It would guess dates and codes. Deterministic code reads dates/periods/codes; IR-7 only proposes grounded text/enum/number values, behind a switch. |

## Implementation Tasks

### Backend
- `services/runtime/intent/config.py` — `KEY_DECISION_ENABLED`, `KEY_SLOT_MODEL_FILL`, `IntentSettings.decision_enabled` / `slot_model_fill` (default off).
- `services/runtime/intent/stage_b.py::decision_enabled`; `services/runtime/intent/gateway.py` S2 uses it, and S4 calls `intent/slots.fill`.
- `services/runtime/intent/slots.py`, `slot_values.py`, `slot_model.py` — T-11 / IR-7.
- `services/runtime/intent_admin_settings.py` + `services/api/routes_admin_intent_settings.py` — the two switches are listed, typed and audited.
- `services/runtime/ai/eval/intent_bakeoff.py`, `intent_bakeoff_report.py`, `intent_bakeoff_cli.py` — T-20 harness, gate, compare.
- `services/runtime/intent/reeval_job.py`, `reeval_workflow.py`, `services/runtime/worker.py` — T-22 schedule.

### Frontend
- `services/ui-v2/src/components/admin/IntentSettingsPanel.tsx` — rows for the two switches.

### Tests
- `services/tests/test_r3_*.py` (slots, slot model, gateway wiring + switch, bake-off gate/compare, re-eval clock); `services/ui-v2/src/components/admin/IntentSettings.test.tsx`.

## References

- Spec `docs/specs/capability-registry-orchestrator.html` (R-0, R-11, §Chọn model "Cổng chọn", T-19…T-22).
- ADR-0063 (decision tier readout) and ADR-0064 (intent gateway) — both carry a 2026-10-25 update that points here.
- ADR-0057 (self-hosted models), ADR-0092 (structured output per tier).
- Handoff `docs/_handoff/capability-registry-orchestrator-stage-r3.md`.
