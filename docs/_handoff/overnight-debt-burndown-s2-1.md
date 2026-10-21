# overnight-debt-burndown — S2-1 done (P2/P3 Fix-now, `services/runtime/ai/**` + `services/runtime/knowledge/**`)

> Agent S2-1 · 2026-10-20 · no commit, no ledger/tracker edits (orchestrator owns those).
> pytest: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos … -n 0` (5433 never used).
> Pre-existing reds were checked on a clean `HEAD` worktree (`git worktree add --detach`), not with `git stash`.

## Result table

| TD | Result | Evidence (test) | Files |
|---|---|---|---|
| TD-0229 | Done | `test_derive_numeric_literal.py` (4) — `right:"0"` composes `num(0)`, not `col["0"]`; not a referenced column; `_vec` skipped for a literal | `ai/_intake_column_refs.py` (`numeric_literal`), `ai/_intake_filter_rules.py` (`_operand_ref`), `ai/_intake_build_transforms.py` (net 0 LOC, ceiling 667 kept) |
| TD-0501 | Done | `test_trial_activity_sandbox.py::test_mode_a_dataset_read_bad_period_is_a_step_error_not_a_crash` | `ai/trial_activity.py` (one ValueError→`error` envelope around every sample branch) |
| TD-0439 | Done | `test_redactor.py::test_short_vietnamese_greeting_is_not_masked_by_the_english_ner` (repro: "Xin chào" → `«NAME_1» chào` before) | `ai/_vn_lexicon.py` (new: relative language gate), `ai/redactor.py` (500→479 LOC) |
| TD-0284 | Done | `test_redactor.py::test_rare_vietnamese_surnames_keep_a_person_hit` | `ai/_vn_lexicon.py` (surname set 43→71; policy-word collisions such as Bảo/Hóa/Tổng/Phí/Không deliberately excluded, documented) |
| TD-0350 | Done | `test_llm_openai_compat_tool_choice.py::test_single_offered_tool_is_forced_with_required_on_both_paths`; 2 existing tests now assert the new contract (single offered tool → `"required"`), 2-tool case keeps the named form | `ai/llm_openai_compat.py`, `ai/llm_openai_compat_stream.py` |
| TD-0349 | Done | `test_llm_service_deadline.py` (3, fake clock) — `timeout` is the whole call's budget; a retry inherits only what is left | `ai/llm_service.py` (499 LOC) |
| TD-0197 | Done | `test_trial_sample_grounding.py::test_missing_upstream_input_names_the_upstream_not_a_sample_upload[skill/table]` | `ai/trial_input_errors.py` (`UpstreamOutputMissing`, code `upstream_output`), `ai/trial_inputs.py`. v2 alias `agent` dropped (T-20 gate; v3 enum is `skill`) |
| TD-0557 | Done | `test_synth_params_ambiguity.py` (refusal `ROLE_COLUMN_SIDE_AMBIGUOUS` + hint). Two existing tests that pinned the guessed `so_tien_left` predicate were re-pointed at a single-sided column (`test_g5_grounding_close`, `test_synth_detect_grounded`) | `ai/_synth_params.py` (498 LOC), `ai/_op_check_refusal.py` |
| TD-0503 | Done | `test_synth_params_ambiguity.py::test_reconcile_key_is_never_the_amount_column_while_an_id_exists` | `ai/_synth_params.py` |
| TD-0187 | Done (3/4) · **needs S2b** for (4) | `test_intake_sheet_binding.py` (3 new: malformed index skipped, dropped pattern logged, label degrade logged) | `ai/_intake_sheet_binding.py`. (4) rename `SheetInfo.index`→`worksheet_index` lives in `services/runtime/excel_sheets.py` — outside S2-1 area |
| TD-0314 | Done | `test_kb_acl_predicates.py` (3) + `test_answer_cache.py` green | new `knowledge/kb_acl_predicates.py`; `knowledge/hybrid.py`, `ai/answer_cache_acl.py` compose the one fragment |
| TD-0330 | Done (unit) · golden pending S3 | `test_kb_fuse_leg_champion.py` (3); `test_kb_ingest_retrieve::test_top_n_caps_results` still green (cap kept: a champion displaces the lowest non-champion) | `knowledge/hybrid.py` |
| TD-0341 | Done (unit) · golden pending S3 | `test_kb_retrieve_both_wordings.py` (3) — rewrite + own wording both searched, best score per chunk, lexical support kept | `ai/kb_answer_stages.py` (`merge_formulation_hits`, 498 LOC) |
| TD-0342 | Done | `test_kb_t1_own_wording.py` (3) | `ai/kb_answer_stages.py` (T1 own-wording match → `done.standalone_question` = the asked wording; the FE keeps the rewrite only when done is null) |
| TD-0332 | Done | `test_kb_frame_policy.py::test_guard_context_shares_the_turn_read`; seam in `test_kb_turn_connection.py` moved `history_for_model`→`list_messages` (same assertions) | `ai/kb_answer.py` |
| TD-0287 | Done | `test_kb_silent_zero_metrics.py::test_a_section_with_zero_proposals_is_counted` | `knowledge/faq_gen.py`, `knowledge/metrics.py` (`agentos_kb_derive_empty_sections_total{proposer}`) |
| TD-0294 | Done (measure part) | `test_kb_silent_zero_metrics.py::test_every_undated_document_is_counted_by_reason` | `knowledge/doc_dates.py` (`MISSING_REASONS`), `knowledge/metrics.py` (`agentos_kb_doc_date_missing_total{reason}`). Marker list NOT extended — per S0, only from measured data |
| TD-0305 | Done | `test_kb_golden.py::test_cost_charges_only_turns_that_reached_a_model_tier` | `ai/eval/kb_golden_run.py` (`MODEL_TIERS={T2}`, `model_turns`; field name `estimated_cost_usd` kept — read by `kb_golden_report` / `kb_release_check_steps`) |
| TD-0365 | Done | `test_guard_policy_jailbreak_framing.py`; **bake-off gemma4:e4b local ollama**: held-out input recall 98.6%→**100%**, false-block 0.0%→0.0%, output unchanged, R-7 PASS; golden 97.1%/0.0% before = after (the one `politics` miss is pre-existing on the old policy). Wording is class-level, not the held-out sentence | `ai/guard/default_policy.json` (seed-owned DB row follows the fixture — `migrations/guard_tables.py::_seed`) |
| TD-0440 | Done | `test_guard_surfaces.py` (+2: intent registered; input-only surfaces proven to make no model call) | `ai/guard/__init__.py` (`SURFACE_INTENT`, `INPUT_ONLY_SURFACES`), `services/tests/test_guard_surfaces.py`. Intent package makes no model call today (grep + AST test), so it is exempt from `check_output`; the test fails loud if that changes |
| TD-0504 | Done | `test_sample_source_binding.py` + all `sample_source_binding` users green (104) | `ai/sample_source_binding.py` |
| TD-0506 | Done | `test_llm_thinking_markers_incremental.py` (300-seed property = one-shot strip; bounded per-delta work; marker count kept). Extra check (not committed): 30 000 random turns, new filter output **identical** to the HEAD filter | `ai/llm_thinking_markers.py` (`_safe_cut`) |
| TD-0272 | Done (doc + guard test) | `test_kb_conversation_owner_key.py` (3, AST: KB routes key ownership by `p.username`, never `p.sub`) | `ai/kb_answer_store.py` docstring. Column rename waits for ADR-0056 (B) |
| TD-0228 | Done (structured path) | `test_op_rule_attribution_produces.py` (3) | `ai/job_analyzer.py` (optional `detailed_operations[].produces`), `ai/_op_rule_attribution.py` (exact match when present, substring fallback). Not measured: how often the model fills `produces`; kind-direct union in `work_chain.source_br_for_op` unchanged |
| TD-0176 | Done (Pass 1) · **needs S2b** | builder suites green (612 passed; 1 red pre-existing, see below) | new `ai/_intake_build_sources.py`; `ai/intake_builder.py` 630→569. Lowering the ceiling in `scripts/.code-health-size-baseline.tsv` (673→569) is outside S2-1 area. Pass 3 not split |
| TD-0177 | Done · **needs S2b** | intake schema/extractor suites green (741; 8 reds pre-existing) | new `ai/_intake_schema_examples.py`; `ai/intake_schema_defs.py` 624→420 (under budget — its baseline line can be deleted, outside area) |
| TD-0309 | Done by S1 (no S2-1 change) | `test_extraction_validation_grounding.py` (already in WT as TD-0193) | `ai/eval/extraction_validation.py` |
| TD-0304 | Partial · needs S3 | sub-causes TD-0330/0341 done (unit), TD-0329 needs S2b | full KB golden through ingress (S3) is the gate; revert 0330/0341 if `excl_qa_sheet` recall drops |
| TD-0329 | needs S2b | — | the near-miss FAQ (and `TAU_FAQ`) lives in `ai/kb_answer_router.py` (excluded file): `find_faq_for_turn` returns only a hit or `None`, so the retry needs the router to expose the near miss |
| TD-0324 | needs S2b + OQ | — | the verifier reason is not on the wire: `services/api/_kb_chat_contract.DONE_FIELDS` must carry a `verify_reason` before the scorer can label `uncited_extra_sentence`. Dropping the sentence is B's call (S0) |
| TD-0571 | needs S2b | — | the skipped-hand-edit list must persist on the draft and be read by the activation gate (`services/api`). Runtime half alone would be dead data, so not started |
| TD-0218 | OQ | — | the canonical agg shape is the MAP `{col: func}` (RC-3) — no slot for `as`; and downstream steps reference the default `sum_<field>` (the teaching example's derive does). B: (a) list shape with `as`, or (b) map value `{func, as}` + rewrite downstream refs |
| TD-0351 | OQ | — | per-tenant user pool: `long_chau` has ONE seeded user (`admin.platform`); fptshop users have different roles ⇒ different KB audience ⇒ different expected verdicts. Needs seeded users with identical KB visibility (realm, outside area) |

## Open Questions for B
- **OQ-S2-1 (TD-0218):** how a `group` agg carries its output name (see row).
- **OQ-S2-2 (TD-0324):** after the rate is measured, may the verifier drop a trailing uncited sentence instead of failing the whole answer?
- **OQ-S2-3 (TD-0351):** seed equal-audience KB users per tenant for the golden runner?
- **OQ-S2-4 (TD-0229, autonomous decision):** a bare number in the structured derive builder is now a literal. A header made only of digits (e.g. pivot year `2024`) must be referenced through the free `col['2024']` expression.

## Pre-existing reds (clean HEAD worktree, not caused here)
- `test_contract_dead_end.py::test_intake_build_refuses_a_dead_end_branch`
- `test_report_output_validation.py` × 2, `test_routes_intake.py::TestSampleColumns` × 6 (422 `MISSING_SOURCE_IDENTITY`)
- ruff `F401` in `knowledge/fact_normalize.py:40` (untouched file)

## Gates run
- `bash scripts/lint-guardrails.sh --staged` on all S2-1 files (staged, checked, unstaged): **PASSED WITH WARNINGS** (6 pre-existing `except Exception` warnings), T-20 clean.
- `ruff check` on all S2-1 files: clean.
- Broad regression: see the final section.

## Broad regression (all 278 test files importing `services.runtime.ai` / `services.runtime.knowledge`, `-n 0`)
`23 failed, 5899 passed, 16 skipped` in 28 min. Every red is accounted for:
- **19 pre-existing on clean HEAD** (worktree): the 9 listed above, plus `test_dataset_store_coverage.py` × 2, `test_intake_fetch_columns.py` × 6, `test_retrieval_eval.py::TestSemanticRecall::test_real_provider_is_not_mock`, `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output`.
- **4 order-dependent, green alone in this tree** (`test_llm_concurrency.py::test_stream_rejects_when_pool_full_before_first_event`, `test_session_gate_no_dispatch_pg.py` × 3): rerun of both files → 22 passed. Flagged for S3 to watch in the full lane; no S2-1 file is on their path except `llm_service.py` (blocking `complete`, not the stream path the concurrency test uses).
- Net-new reds from S2-1: **0**.
