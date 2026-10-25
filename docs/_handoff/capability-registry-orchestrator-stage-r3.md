# capability-registry-orchestrator — Stage R3 (T-19, T-11 + IR-7, T-20, T-21 key, T-22 clock)

> Worktree `tmp/wt-factory-r3`, branch `feat/digital-worker-factory-r3` @ `6cebfdf2`. Owner KhoiPD@fpt.com. **Nothing committed.** No kind in this slice.
>
> **Harness:**
> - **Context:** slot values are grounded in the turn.
> - **Validation:** schema and grounding checks; the one selection gate.
> - **Governance:** two per-tenant switches, admin UI + audit; ADR signed.
> - **Observability:** slot-fill counter; re-eval gauge.
> - **Orchestration:** Temporal schedule.
>
> **B decision:** khoipd signs ADRs (CTO, BOD representative, 2026-10-25: "khoipd full quyền cả tổ chức, CTO incharge, đại diện BOD ký hết các yêu cầu").

## T-19: ADR

**ADR-0094 is Accepted.** `docs/roadmap/decisions/0094-intent-classification-by-decision-model-not-general-llm.md`. 0094 was the next free number: the highest on any branch or worktree was 0093.

ADR-0063 and ADR-0064 each gained a "Cập nhật (B, 2026-10-25 — ADR-0094)" section:
- **ADR-0063:** the 26B is a baseline only and never a router.
- **ADR-0064:** S3 runs only with the tenant key on; S4 fills slots first.

### R-0 grep result

Command: `grep -nE "LLMService|call_tool|complete_text|complete_with_tool|model_tier|get_llm_tier_config|llm_service|ai\.gateway" intent/{router,stage_a,stage_a_decide,stage_b,decision,gateway,mood,grounding,context}.py`

- **Route path: 0 hits.**
- In all of `intent/`, the only text-tier call is `intent/slot_model.py`. That is the IR-7 exception, and it runs after the label is chosen.

**FINDING (fixed by the default):** on kind, `LLM_MODEL_DECISION` = `google/gemma-4-26B-A4B-it`. This is the same model as `LLM_MODEL_LIGHT` and `LLM_MODEL_STANDARD` (`infra/helm/agentos-{api,worker}/values-local.yaml`). So, with `LLM_DECISION_ENABLED=true`, a general LLM was routing.

It is now off by default per tenant (`intent.decision_enabled`), and the bake-off classes that model as `general_llm`, which is never selectable.

## Files

**New**

| File | Contents |
|---|---|
| `services/runtime/intent/slot_values.py` | Deterministic candidates from the turn: dates, periods, numbers, code tokens, quoted text, `từ A đến B` ranges, vague time mentions. |
| `services/runtime/intent/slots.py` | `SlotSpec`, `spec_from_input`, `spec_from_property`, `fill_deterministic`, `fill`, `tenant_today`. |
| `services/runtime/intent/slot_model.py` | IR-7: `call_tool`, feature `intent.slot_fill`, jsonschema validation, grounding. |
| `services/runtime/intent/reeval_workflow.py` | Sandbox-pure Temporal workflow. |
| `services/runtime/intent/reeval_job.py` | Activity, schedule `job:intent-bakeoff-reeval` (daily), due rule, baseline. |
| `services/runtime/ai/eval/intent_bakeoff.py` | Candidates, scope, summarise, gate, bakeoff. |
| `services/runtime/ai/eval/intent_bakeoff_report.py` | Markdown report + compare. |
| `services/runtime/ai/eval/intent_bakeoff_cli.py` | Sub-commands `run`, `score`, `compare`, `due`, `record-baseline`. |
| `services/tests/fixtures/intent_golden/slots.jsonl` | 72 rows, written blind by an independent sub-agent. |
| `services/tests/test_r3_{slots,slot_model,gateway_slots,bakeoff,reeval}.py` | Tests. |

**Edited, in my set**
- `intent/config.py`: `KEY_DECISION_ENABLED`, `KEY_SLOT_MODEL_FILL`, and the `IntentSettings` fields.
- `intent/stage_b.py`: `decision_enabled(settings)`.
- `intent/gateway.py` (461 LOC): S2 uses `decision_enabled`; S4 calls `slots.fill`.
- `intent/plan.py`: `TargetSchema.fields`, read from workflow inputs, tool schemas and skill-type configs.
- `intent/metrics.py`: `INTENT_SLOT_FILL`, `INTENT_REEVAL_DUE`.
- `intent_admin_settings.py`, `routes_admin_intent_settings.py` (`StrictBool`), `IntentSettingsPanel.tsx` (copy + bool), `adminIntentSettingsApi.ts`, `IntentSettings.test.tsx`.
- `worker.py` (496 LOC, schedule only).
- User guides, VN and EN (intent settings section).
- ADRs 0063, 0064 and 0094.

**Edited outside my set** (minimal; please accept or re-own)
- `ai/llm_feature_tier.py`: `"intent.slot_fill": "light"`. Without it, `call_tool` would route the feature to `standard`.
- `ai/chat_cards.py::confirm_from_plan`: rows filled from the chat get the label suffix `AUTO_FILLED_SUFFIX`. This is the confirm-card wiring.
- Tests adapted, no assertion loosened:
  - `test_card_language_admin.py`: the row set now has 4 keys.
  - `test_worker_workflows_sandbox.py`: new group `REEVAL_WORKFLOWS`.
  - `test_intent_grounding.py`, `test_intent_chat_kinds.py`, `test_kb_chat_intent_routes.py`: the "deployed tier" double now also switches `DEFAULT_DECISION_ENABLED` on, so these tests keep exercising Stage B.

## Contracts / shapes
- **`SlotSpec`**: `{name, type, required, pattern, choices (values|enum), fmt (format), max_length, description}`. `kind` is one of `date | pattern | enum | number | text | none`.
  - Month: `type=month`, `format=month`, or a pattern that accepts `YYYY-MM`.
- **`SlotFill`**: `{params, sources{name: caller|text|model}, ambiguous, refused}`.
  - `context_refs()` returns `{"slot_sources": …, "slot_ambiguous"?: […], "slot_refused"?: […]}`, which ends up in `JobPlan.context_refs`.
  - `plan_hash` stays over params only.
- **Confirm card:** row `label` = `<definition label> (em hiểu từ câu chat — anh chị kiểm lại)` when the source is `text` or `model`. `value` is unchanged.
- **Admin rows:** `intent.decision_enabled` and `intent.slot_model_fill` are `kind=bool`, default `false`, `env_key=""`. `PUT /admin/intent-settings` accepts `value: bool`.
- **Bake-off report (`bakeoff.json`):**
  - `{started, modes, candidates[{name, role, tier, model, mode, unavailable}], results{set: {candidate: summary}}, gate{selected, passed, checks}}`.
  - `summary` = the scorer's R-12 numbers plus `stage_b_p50_ms`, `stage_b_p95_ms`, `stage_b_share`, `tokens{calls, tokens_in, tokens_out, cost_usd}`.
- **Exit codes:** `run`/`score`: 0 = selected, 3 = none. `compare`: 4 = regression. `due`: 5 = due.
- **Re-eval baseline:** tenant setting `intent.bakeoff.baseline` = `{"labels", "at", "selected"}`. Gauge: `agentos_intent_reeval_due{tenant, reason∈no_baseline|labels_grew|age}`.

## Design / autonomous decisions
- **AD-R3-1. Slot text is the redacted turn.** The deterministic pass and IR-7 both read the identity-masked text. A sentinel `«…»` is never a value; that input is asked.
- **AD-R3-2. Precision over recall.**
  - One slot needs exactly one candidate of its type.
  - Ambiguity cases: a precise time next to a vague one (`tháng 8 và tháng 9/2026`, `hôm qua với tuần trước`); one value that two slots could take; a single date slot with a range.
  - A month without a year is asked.
  - A capitalised mid-sentence `Mai` is read as a name.
  - Codes are never re-cased.
  - Two date slots plus an explicit `từ A đến B` with A ≤ B are filled in schema order.
- **AD-R3-3. IR-7 runs behind a tenant switch, default off.** The light tier on kind/CI is the external marketplace (TD-0306). It never runs for dates or ambiguous slots, and every value must appear in the turn. This gives "0 silent fills" by construction.
- **AD-R3-4. Stage B needs the tier AND `intent.decision_enabled`.** The key defaults to off (spec R-11). **Behaviour change:** on kind, routing is now Stage A + clarify until an admin sets the key.
- **AD-R3-5. Bake-off seam.** Same pattern as `intent_golden_run._skip_guard`: process-local rebinding of `intent_config.load` (decision switch and card mode) and of `llm_decision.tier_config` (the candidate's endpoint), restored on exit. Production code has no new eval branch.
- **AD-R3-6. Candidate role comes from config, not names.**
  - A model that also serves a text tier is `general_llm`.
  - A model id with a spec-listed Jev marker is `jev_class`.
  - Anything else configured is `decision_small`.
  - No Jev tier configured ⇒ the candidate is reported unavailable (OQ-7).
- **AD-R3-7. The T-22 clock only flags.** The bake-off needs a scratch DB and real models, so the worker does not run it. The schedule flags "due"; D runs the command.

## Tests (real output, PG :5434 inside the mutex)
- `test_r3_*.py`: **`53 passed in 9.35s`**.
- Intent, capability and chat neighbours (`test_intent_*`, `test_kb_chat_intent_routes`, `test_kb_clarify_intent`, `test_kb_intent_routing`, `test_card_language_admin`, `test_worker_workflows_sandbox`, `test_capability_*`, `test_chat_*`, `test_mcp_chat_tool`, `test_tb_perm_intent_door`):
  - First run: `1 failed, 781 passed`. The failure was `test_intent_grounding::…near_duplicates_becomes_a_clarify`: it needs Stage B, and its double now also sets the tenant key.
  - Re-run of the 3 adapted files: **`72 passed, 1 warning in 19.28s`**.
- FE: `IntentSettings.test.tsx` **6 passed**; eslint and `tsc --noEmit` clean.
- ruff is clean on every changed `.py`. `secret-scan.sh` on all changed and new files: `BLOCK=0 WARN=0 INFO=0 CLEAN`.

**Slot golden** (blind, 72 rows, deterministic pass): filled 68/69 expected values, **accuracy on filled values 1.000, silent fills 0**. The gate is ≥ 0.95 and 0.

- Before the vague-time rule: 0.986 with 1 silent fill (s-0055 `tháng 8 và tháng 9/2026`). That is one failure group, fixed once, at the generic tier.
- The remaining miss, s-0044, is a range with only a `tu_ngay` slot. It is asked by design (AD-R3-2).

## Red-on-revert (scripted: revert → run → restore)
| Revert | Test | Result |
|---|---|---|
| vague-time ambiguity off | test_the_slot_golden_meets_the_r9_gate | 1 failed |
| one value / two slots rule off | test_one_value_two_slots_could_take_is_ambiguous | 1 failed |
| bare "mai" name guard off | test_a_date_slot_is_never_guessed | 1 failed, 6 passed (needed an extra lowercase case; the capitalisation guard alone had kept it green) |
| model value grounding off | test_values_are_schema_checked_and_grounded | 1 failed |
| ambiguous slots sent to the model | test_only_empty_text_slots_reach_the_model… | 1 failed |
| gateway S4 ignores slot fill | test_the_gateway_fills_typed_inputs_from_the_turn | 1 failed |
| confirm card flag off | test_the_confirm_card_flags_a_value_read_from_the_chat | 1 failed |
| tenant switch ignored | test_stage_b_needs_the_tier_and_the_tenant_switch | 1 failed |
| gate: general-baseline check off | test_the_gate_refuses_each_failed_condition | 1 failed |
| general LLM classed as small | test_candidates_and_roles_come_from_the_tier_config | 1 failed |
| compare: selection check off | test_an_offline_run_writes_the_report_and_compare_flags_regressions | 1 failed |
| reeval: label growth off | test_the_due_rule | 1 failed |
| worker does not arm reeval | test_the_worker_arms_the_schedule_and_registers_the_job | 1 failed |
| admin: decision switch not listed | test_defaults_are_listed_with_their_shape | 1 failed |

All restored; no `.bak` left.

FE: reverting the `boolean` branch of `wireValue` gives `1 failed | 5 passed`; after restoring, 6 passed.

## Bake-off: offline report + kind command
**Offline, from existing real runs.** I fed E2E-2's tier-on runs (`tmp/wt-factory/tmp/intent-golden/e2e2/*`) to `score` as `decision@decision=general_llm`. Output: `tmp/intent-bakeoff/offline-e2e2/bakeoff.{json,md}`.

- It reproduces E2E-2 exactly: golden 0.9333, heldout 0.8667, factory 0.7969.
- Stage-B p95: 100 / 110 / 102 ms. ECE: 0.36 / 0.45 / 0.11.
- `selected: none`, exit 3. The general LLM is not eligible, and there is no small candidate yet.

The offline doubles run lives in `test_r3_bakeoff.py` (gate, report files, compare exit 4, and `score` from run dirs).

**Command for the orchestrator's kind run.** Run it in the api pod, with `AGENTOS_DB_URL` pointing at a SCRATCH DB (as in E2E-2: `agentos_intent_eval`, migrated twice, dropped after):
```
python -m services.runtime.ai.eval.intent_bakeoff run --sets golden,heldout,factory \
    --modes vi,en,bilingual --tiers decision,guard --out /tmp/intent-bakeoff/run1
python -m services.runtime.ai.eval.intent_bakeoff compare <previous>/bakeoff.json /tmp/intent-bakeoff/run1/bakeoff.json
# on the REAL tenant DB, after B accepts the result:
python -m services.runtime.ai.eval.intent_bakeoff record-baseline --tenant <t> --report /tmp/intent-bakeoff/run1/bakeoff.json
python -m services.runtime.ai.eval.intent_bakeoff due --tenant <t>
```
- `decision@guard` = the E4B, if the guard endpoint returns logprobs. A failed preflight marks the candidate unavailable.
- Enable a tenant only if `gate.selected` is set: admin panel "Định tuyến ý định" → "Dùng mô hình quyết định để chọn việc". The overlay or `env.ci` must point `LLM_*_DECISION` at the selected model (D/B).

## Scope
- **T-19 ✅** ADR Accepted; R-0 grep clean on the route path.
- **T-11 ✅** Offline:
  - Deterministic filling + IR-7 (switch); schema-validated; ambiguous ⇒ ask.
  - Wired into S4 and the confirm card.
  - Slot golden ≥ 0.95 / 0 silent.
  - ❌ Not E2E on kind.
  - ❌ `slot_accuracy` is not yet in `intent_golden_score.DEFAULT_THRESHOLDS`: that file is not mine, and it needs slot expectations in the router golden.
- **T-20 🟡** Harness, gate, report, compare, and the offline run are ✅. ❌ The real kind/H100 run (orchestrator), which decides whether to enable.
- **T-21 🟡** Tenant key + admin UI + audit + gating are ✅. ❌ Enabling (depends on the bake-off), overlay/`env.ci`, the tie-break.
- **T-22 🟡** Schedule, due rule, baseline, compare exit 4 are ✅. ❌ Seen running on kind.

## Integration requests / open questions
- **IR-R3-1 (golden runner owner).**
  - `intent_golden_run` prints `t1_enabled` from `llm_decision.enabled()` only. Add `--decision on|off`, setting `intent.decision_enabled` for the scenario tenant (or reuse `intent_bakeoff.candidate_scope`).
  - Until then, a kind golden run is **tier-off**.
  - The `make e2e-local-quick` chat_routes lane passed with the tier on in E2E-2. Re-check that it still passes, or set the key for the e2e tenant.
- **IR-R3-2 (spec owner).**
  - Mark T-19 ✅ and T-11 ✅ (offline). T-20, T-21 and T-22 become 🟡.
  - Copy AD-R3-1…7 into §Design.
  - Record ADR-0094 in §References.
- **OQ-R3-1 (B).** Default for `intent.slot_model_fill`. It is off, because the light tier on kind/CI is an external marketplace (TD-0306). Turn it on only once vLLM self-host is in place?
- **OQ-R3-2 (B).** A range with a single "từ ngày" slot (s-0044): fill the start date by slot-name semantics, or keep asking (current)?

## New debt (for the ledger)
- **P2:** No router-golden `slot_accuracy` gate in `intent_golden_score`; the slot golden is a separate offline test. Owner: golden scorer.
- **P2:** The T-22 clock flags but does not run the bake-off. A scratch-DB job runner on kind is needed for full automation.
- **P3:** The slot golden is precision-oriented. Weekdays and "tuần trước" are not resolvable by design; this is the recall headroom.
- **P3:** `gateway.py` is 461/500 LOC; the next change should split S3 or S4 out.

## Versions
- jsonschema 4.26.0 (`pip index versions` → 4.26.0, installed 4.26.0).
- temporalio, prometheus_client, psycopg: unchanged.
- Context7 not used (no new dependency).
