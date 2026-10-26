# capability-registry-orchestrator — Stage R2 (T-10, T-12, T-13 metrics half)

> Wave 2 slice **R2** · branch `feat/digital-worker-factory` (worktree `tmp/wt-factory`) · Owner KhoiPD@fpt.com · no commit (the orchestrator commits after the gate).
> Harness: **Orchestration** (two-stage router) · **Validation** (deterministic thresholds, bands, mood rules) · **Context** (approved cards as Stage-B option text) · **Observability** (family / KB-fallback / wrong-route metrics, `prompt_hash` in the audit row).

## Files

**New**
| File | What |
|---|---|
| `services/runtime/intent/stage_a.py` | Stage A: `_STATS_SQL` (top-m sims + `avg(embedding)` centroid per label, RBAC predicates inside the statement), `fetch_stats`, `score_labels` (balanced score), `shortlist` (K=7, ≤ 3 per family, KB always present), `family_of`, `candidates` |
| `services/runtime/intent/stage_a_decide.py` | pure deterministic decision `resolve(...) -> Resolution` (route / fallback / clarify + chips / t1), mood helpers `asks_about`, `asks_for_work`, twin handling |
| `services/runtime/intent/stage_b.py` | Stage B over the shortlist: options ≤ 7 + "Không phương án nào phù hợp", approved-card titles (`card_titles`), 3 bands (`band`), `run`, `tier_enabled` |
| `services/tests/test_intent_router_{stage_a,decide,stage_b,golden}.py` + `services/tests/_intent_router_support.py` (2 000-question KB stress corpus, helper only) | tests |
| `services/tests/fixtures/intent_golden/factory_scenario.json` (16 factory workflows, name/description copied verbatim from `workforce_seed/packs{,/drafts}`) · `factory.jsonl` (192 turns, written BLIND by an independent sub-agent that did not read router/templates/other sets; 1 smalltalk text changed by me because it duplicated a golden row, noted in the row) | factory golden |

**Edited (all in my file set)**: `intent/gateway.py` (S2/S3 now Stage A → `resolve` → Stage B; `_run_t1` delegates to `stage_b.run`; clarify cards carry chips; family / KB-fallback metrics; 458 LOC), `intent/config.py` (`intent.t1_clarify_floor`, default 0.40), `intent/metrics.py` (3 counters + `count`), `intent/events.py` (`confirm` with a different label ⇒ `agentos_intent_wrong_route_total{signal="chip_other"}`), `intent/mood.py` (`REQUEST_MARKERS`, `REQUEST_FINALS`, `REQUEST_HEADS`, `INFO_VERBS`, `asks_to_do`, `has_request_marker`; status markers + "… chưa?" end frame), `intent/grounding.py` (`WH_INTERROGATIVES`, `asks_wh`), `ai/eval/intent_golden_run.py` (`--set factory`, `ensure_factory_scenario`, rows carry `options` + `expected_family`), `ai/eval/intent_golden_score.py` (R-12 gates).
**Existing tests adapted** (minimal, outside `test_intent_router_*`): `test_intent_chat_kinds.py`, `test_intent_grounding.py`, `test_kb_chat_intent_routes.py` — their T1 doubles now also set `stage_b.tier_enabled → True` (they stand for a deployed tier), and the three direct `_run_t1` calls use the new signature (`conn, Resolution, allowed, text, settings, tenant_id=`). No assertion loosened.
**Not touched**: `intent/dispatch.py` (B-gate readiness kept), `router.py` (`knn`/`decide` kept — the old T0 harness test still uses them), migrations, permissions, ui-v2.

## Design / autonomous decisions (for spec §Design)
- **AD-R2-1 Score.** `score = 0.5·mean(top-3 sims) + 0.5·cos(q, centroid)` (spec start point kept). Centroid computed **in the query** (`avg(embedding)`, pgvector) instead of a new `intent_label_centroid` table — no migration slot, ≤ 2.4 k rows/tenant, p95 Stage A+decision ≈ 22 ms offline. Table = later optimisation (debt).
- **AD-R2-2 Absolute thresholds stay on the measured quantity.** `tau_route` / `tau_short_circuit` are read on the best label's nearest example (`best`), the balanced score ranks labels and sets the margin (`margin_clarify` 0.02 unchanged). Margin sweep (×1.5/×2/×3) raised accuracy but added 2–9 false runs ⇒ default kept (sweep numbers in this file's run notes, scratch).
- **AD-R2-3 Family by mood, label by Stage A (R-7/R-8).** A REQUEST (`mood.asks_to_do`: work-verb / request-head lead, or a request particle without an information/courtesy verb) demotes question-family labels to chips — the 2 000-row KB cannot out-vote a workflow on shared topic words. A QUESTION about a topic (`asks_about`: the measured `asks_how` set — always wins, safety direction — or a WH word without a request particle) on a task/status best ⇒ KB, never a run.
- **AD-R2-4 Twins.** `workflow:X` / `status:X` share the generated name: the margin is measured against the nearest OTHER capability; on a request the run twin goes first; progress questions are resolved earlier by the status mood marker.
- **AD-R2-5 Tier gating = `llm_decision.enabled()` only.** Tier off ⇒ Stage A decides alone (R-0: no `tier_unavailable` dead end); tier on but failing ⇒ `tier_unavailable` clarify + `agentos_intent_errors_total`. The tenant key `intent.decision_enabled` is T-21 (stage 3), not added.
- **AD-R2-6 KB hand-off.** Question family ⇒ best `kb:<scope>` when it clears `tau_route`, else `kb:default`. The evidence half of R-8 stays at the KB cascade door (`kb_evidence_admit`) — a pre-check here would be a second retrieval per turn (OQ-R2-2).
- **AD-R2-7 Stage B** offers ≤ 7 shortlist labels (KB always) + `none`; bands `≥ t1_min_prob` route · `≥ t1_clarify_floor` clarify top-3 chips · below / `none` ⇒ KB for a question, clarify otherwise. Option lines = approved card `option_title` (drafts never shown), else RBAC titles; `prompt_hash` (card_render) stored in the `t1` payload of `intent_event`. Noul mood readout for effectful picks kept.

## Contracts / shapes
- `Scored(label, score, family, best, centroid, n, source_ref, origin)`; `Resolution(decision ∈ route|fallback|clarify|t1, label, score, margin, shortlist, reason, family, chips)`; `StageBResult(band ∈ route|clarify|low, label, chips, reason, payload)`.
- Gateway clarify outcome: `options[] = [{label, title, p}]` in CHIP order, KB chip last (`reason`: `ambiguous`, `below_tau_task|status|teach`, `mood_teach`, `low_confidence`, `stage_b_none|stage_b_low`, `tier_unavailable`, `near_duplicate`). `t0_top` = the Stage-A shortlist (`label, score=balanced, source_ref`). `t1` payload gains `prompt_hash`.
- Metrics: `agentos_intent_family_total{family}`, `agentos_intent_kb_fallback_total{reason}`, `agentos_intent_wrong_route_total{signal}` (+ `stage_a` in `agentos_intent_seconds`).
- Scorer: report gains `kb_misroute`, `clarify_precision`, `clarify_turns`, `family_accuracy`; `DEFAULT_THRESHOLDS` + `kb_misroute 0.03`, `clarify_precision 0.80`, `family_accuracy 0.97`; expected label `none` (decision `clarify`) is right only when asked. Results rows gain `options`, `expected_family`.

## Measurements (offline, decision tier OFF, guard skip, `multilingual-e5-base` offline, fresh DBs; before = HEAD/R1 gateway+mood+grounding loaded in the same runner)
**A. chat_routes through the REAL `gateway_turn`** (n=70)
| family | n | before strict | after strict | notes |
|---|---|---|---|---|
| workflow | 18 | 1.000 | **1.000** | R1's 0.444 was the bare T0 harness (`knn`+`decide`, no name grounding); Stage A + `resolve` alone (same harness) = **1.000** |
| kb | 25 | 0.200 | **0.880** | ≥ pre-backfill 0.400 ✅ |
| status | 16 | 0.875 | 0.938 | |
| teach | 11 | 1.000 | 1.000 | |
| all | 70 | 0.686 | **0.943** | false_run 0 → **0** |

**B. intent golden through the runner → `intent_golden_score`** (exit ≠ 0 on every set, as expected with the tier off)
| set | strict | wrong_route (effectful) | kb_misroute | clarify_precision | family_acc | clarify_rate | p95 |
|---|---|---|---|---|---|---|---|
| golden 330 | 0.7515 → **0.7606** | 0.033 (0.0057) → 0.073 (**0.000**) | 0.023 → 0.034 | 0.859 → 0.800 | 0.982 → 0.967 | 0.288 → 0.239 | 0.019 → 0.021 s |
| heldout 135 | 0.7111 → **0.7259** | 0.007 (0) → 0.089 (0) | 0.000 → 0.028 | 0.868 → 0.400 | 0.978 → 0.970 | 0.348 → 0.252 | 0.020 → 0.022 s |
| factory 192 | 0.3073 → **0.5677** | 0.063 (0) → 0.063 (0) | 0 → 0 | 0.785 → **0.916** | 0.714 → **0.932** | 0.714 → 0.458 | 0.020 → 0.022 s |
Miss groups after (golden): `clarify:ambiguous` 49 (mostly skill/action near-ties the tier would arbitrate), `wrong_label` 8, `fallback_below_tau` 7 (smalltalk/out_of_scope short-circuit guard), `effectful_read_as_question` 6 ("check … xem có lỗi gì ko": the measured `asks_how` set wins by design), `kb_scope_near_miss` 3. The higher non-effectful `wrong_route` is ~20 smalltalk/out_of_scope meta-turns ("cho em hỏi chút được ko ạ", weather) now answered by the KB cascade instead of a tier-off clarify; heldout clarify_precision drops because `skill:fetch` ranks 4th in its family (chips are top-3 of the family). **Effectful wrong routes are 0 on all three sets.**

**C. R-7 invariance (+2 000 synthetic KB questions, `kb_stress_questions`)**: chat golden workflow turns — 0 decisions changed (test). Analysis harness (same Stage A + `resolve`, numpy): golden task accuracy 0.733 → 0.722, factory 0.321 → 0.309 (≈ 2 and 1 work turns move) — **not fully invariant yet** (OQ-R2-1). Raw max-sim (R1 router) on the same data: factory task 0.062, golden 0.773 (counting T1 escalations as misses).

## Tests (real output, PG :5434 inside the mutex)
- New: `test_intent_router_stage_a.py` 11 · `_decide.py` 16 · `_stage_b.py` 11 · `_golden.py` 10 (incl. 2 production-embedder tests, ran — not skipped) → **`48 passed in 22.34s`**.
- All intent + neighbours (`test_intent_*`, `test_kb_chat_intent_routes`, `test_kb_clarify_intent`, `test_kb_intent_routing`, `test_tb_perm_intent_door`, `test_dwf_lib_intent_origins`, `test_capability_card_render`, `test_capability_cards`) → **`499 passed, 1 warning in 67.35s`**.
- ruff clean on every changed `.py`; `secret-scan.sh` on all R2 files → `BLOCK=0 WARN=0 INFO=0 CLEAN`; no `os.getenv` in new modules; sizes ≤ budget (largest prod 458 gateway, tests ≤ 255).

## Red-on-revert (scripted: revert → run → restore, each restored)
| Revert | Test | Result |
|---|---|---|
| request-mood demotion off | `test_a_request_is_not_out_voted_by_question_labels` | 1 failed |
| twin not skipped in `_rival` | `test_the_run_status_twin_is_not_a_rival` | 1 failed |
| work turn below tau ⇒ KB | `test_a_work_turn_below_tau_is_asked_never_sent_to_the_kb` | 1 failed |
| per-family cap removed | `test_one_family_cannot_fill_the_shortlist` | 1 failed |
| balanced score ⇒ raw max | `test_one_lucky_neighbour_cannot_carry_a_label` | 1 failed |
| RBAC predicates out of `_STATS_SQL` | `test_rbac_is_inside_the_statement` | 1 failed |
| Stage B "none" ⇒ KB on a work turn | `test_none_of_these_on_a_work_turn_is_asked_not_sent_to_the_kb` | 1 failed |
| `kb_misroute` gate removed | `test_the_new_gates_fail_the_run` | 1 failed |
| invariance test vs (no demotion + raw max) | `test_two_thousand_kb_examples_…` | **passed** — regression guard only, docstring says so |

## Scope
- **T-10 ✅ offline**: Stage A (top-m + centroid, family cap, KB + none options), Stage B via existing `decision` tier (renderer = card titles, logprob bands), 3 bands, KB only for questions, chips, tier-off deterministic fallback, metrics + audit. ❌ invariance not exact on golden/factory (C). ❌ real-model run via ingress = orchestrator stage gate.
- **T-12 ✅ partly**: factory set (blind writer) + scenario + runner `--set factory` + R-12 gates (exit ≠ 0). ❌ held-out for the factory set written independently (later step); ❌ `slot_accuracy` (T-11).
- **T-13 ✅ metrics half** (family / KB fallback / wrong-route + `chip_other` signal). ❌ curate screen (Portal) and the curate queue for confirmed chips (not in my file set).
- **T-11 ❌ not started** (slot filling; not in this slice's TASK).

## Integration requests
- **IR-R2-1 (B-gate / dispatch owner)**: none required — `dispatch.py` untouched.
- **IR-R2-2 (C-portal)**: clarify card already renders `options[]`; chips are now ordered best-first with KB last — no FE change needed; curate screen per R1 "Card-review UI needs".
- **IR-R2-3 (spec owner)**: copy AD-R2-1…7 into §Design "Autonomous Decisions"; T-10 note: centroid table not created.

## Open questions / new debt
- **OQ-R2-1 (B)**: R-7 strict invariance (0 changes) is not met on golden (≈2/176) and factory (≈1/81) with the tier off. Options: label-distribution normalisation of the centroid term, a per-label z-score, or accept and let Stage B arbitrate. Not tuned further (two-rounds rule).
- **OQ-R2-2 (B)**: R-8 "KB only with evidence" — keep the evidence gate at the cascade (today) or add a pre-retrieval in the router (2nd retrieval per turn)?
- **OQ-R2-3 (B)**: smalltalk/out_of_scope meta-turns ("cho em hỏi chút được không") — KB cascade (now) or a clarify? They dominate the non-effectful `wrong_route`.
- Debt P2: factory pack workflows all share the description "Tenant theo template: …" — `refresh_workflow_examples` turns that sentence into an identical example for every workflow (pack data, A-lib / factory owners).
- Debt P2: `intent_golden_run.seed_corpus` embeds with `kind="passage"` while the gateway embeds queries with `kind="query"` — the R-14 golden mixes prefixes (measured noise in golden/heldout numbers).
- Debt P3: centroid computed per turn in SQL; move to a derived `intent_label_centroid` table if p95 Stage A grows (spec Design).
- Debt P3: mood marker sets (`REQUEST_*`, `INFO_VERBS`, `WH_INTERROGATIVES`) are hand-curated classes; fold them into the T-20 bake-off error analysis.
- Note: `gateway.py` is 458 LOC (budget 500) — next change there should split S3 out.

## Versions
No new dependency. pgvector `avg(vector)` used (present in the test PG image; CI version unverified, as in the spec G3 table). Context7: n/a.
