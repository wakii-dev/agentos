# teach-recorded-workflow-e2e — review patch PA (composer) · agent `teach_pa`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` (worktree `tmp/wt-teach`, base d339ccd).
Nothing committed. No kind use. Golden `cases.json` not opened (offline scoring ran the scorer only, aggregate numbers read).

## 1. Finding → fix → test → status

| ID | Sev | Fix (generic tier) | Red-when-reverted test | Status |
|---|---|---|---|---|
| **N** (final measure) | P1 | `_analysis_grounding._ground_notify`: the recipient policy drops the outside **address** only. The request stands on its evidence (its quote on an instruction line, an allowed address the person wrote, or the prior grounded request). Event `… dropped (the run owner is still notified)`, metric `stage=compose`, no address text. | `pa_grounding::test_outside_address_on_the_request_line_drops_only_that_address`, `…_alone_is_no_evidence…` | ✅ |
| **R** (R6a) | P1 | `_job_analyzer_repair.mark_repaired` marks `repaired: true` on the rule ops whose quote was listed in the gate problems. `_op_grounding._repair_issues` (step 3): the columns of a repaired rule must be written on an instruction line, not only in the sample header. Its operands must be quote literals, `RUN_DATE`, or such a column. A repaired whole-row rule is held. Code `repair_not_grounded`, asked. `regate_rule_ops` never releases such a hold. Provenance: `grounding.ops.repaired` / `repair_held`, the event `analysis_repair: N rule op(s) completed by the repair`, plus `grounding.consensus` (the vote counts, `VOTES_KEY`, with the order-dependent `representative` index removed). | `test_a_repair_that_invents_a_rule_from_sample_columns_is_asked` (analyzer path, k=1), `…completing_columns_the_person_wrote_is_kept`, `…regate_never_releases…`, `…consensus_votes_are_filed…` | ✅ (verified through the analyzer with a fake LLM. Stored analyses carry no raw model answers, so they cannot be re-grounded offline.) |
| **S** (final measure) | P2→fixed | New `_sample_sources.fold_sample_sources`, called from `team_compose`. An input that acquires nothing (an upload or no method; no tool/address) and whose `filename`/`name` names a written header file is that header's **sample**, not a source. Conditions: the person never named that file on an instruction line (`grounding.headers[].instructed`, stamped by `ground_analysis`), and the acquiring sources are enough (≥1, or ≥2 when the analysis has a merge/reconcile). With one acquiring source, the sample's columns and its names (`sample_names` → `stream_aliases`) move onto it. One question per sample (`kind: sample_source`). | `test_a_sample_file_is_folded…`, `test_a_file_the_person_named_or_a_second_side…` | ✅ |
| CMP-1 | P1 | The keyword list `NOTIFY_CHANNEL_MARKERS` is removed. `is_notify_action` folds only an action that **restates the requested notify**: it cannot be executed (no tool/address, not `device_recording`) and its words and the notify quote contain one another. A recorded form submit always stays a write behind its approval. A write with no tool and no form becomes a question (`_mcp_compose.McpPart.questions`, `kind: write_target`), not a refusal and not a message. The approvals it carries stay (`has_writes` counts held writes). | `pa_compose::test_a_recorded_form_submit…` (approval→action edge), `test_a_tool_less_write_is_asked_and_its_approval_kept` | ✅ |
| CMP-2 | P1 | A key-normalisation rule folds into the reconcile only when all its values are `KEY_NORMALIZERS` names. They are written into `params_sketch.key_normalize`, and `team_compose` appends them to `reconcile.params.key_normalize`. Any other key rule is **asked** (`reason: key_rule_unmapped`; the question names what the comparison already does, derived from `_RECONCILE_KEY_NORMALIZE`). It is never kept as wording only, and never becomes a stream step: the scaffold would be `drop_rows False + dedupe`, a silent wrong found during the offline check. | `test_an_executable_key_normalisation_reaches…`, `test_a_key_rule_the_executor_cannot_run_is_asked…` | ✅ |
| CMP-3 | P1 | Name-shape folding is removed: the name template, `_varying_token`, and item values read from names. An iterate-key group needs a **written** address (no empty-URL grouping). A declared group (`recording_group`/bound) with no differing fixed values gets an empty list, and the existing `map_items` question asks for it. Kept: the same written address with the same declared keys. This is data, visible as a param-set proposal. | `test_sources_that_only_look_alike…`, `test_a_declared_group_without_item_values…`; updated r2x/s3m (below) | ✅ (see §4 for the partial disagreement) |
| CMP-4 | P1 | `ground_analysis(prior=)` now keeps what the prior grounded analysis kept, when it is re-emitted unchanged: the notify request, recipients, approval quotes, source/write addresses, period and written headers (`_prior_of`). `prepare_analysis` already passed `prior=snapshot`. | `test_a_refine_without_the_document_keeps…`, `test_a_changed_request_is_judged_on_its_own_words` | ✅ |
| CMP-5 | P1 | `regate_rule_ops` makes the columns an earlier op creates known from that op on, in analysis order (`created_columns`, `CREATE_KEYS` now shared with `_column_ownership`). | `test_a_rule_on_a_derived_column_survives_the_sample_regate` | ✅ |
| CMP-6 | P1 | New `_period_grammar` (`[count] unit direction [nữa]`, "trước khi" excluded, EN `last <unit>`, `hôm qua`). A count or plural word, or two different periods, gives **no default** plus `grounding.period_ambiguous`. The `PERIOD_PHRASES` table is gone. | `test_period_grammar_reads_one_period_or_none` | ✅ |
| CMP-7 | P2 | The channel-word shortcut is removed. Evidence is the quote, or an allowed address the person wrote. | `test_channel_words_elsewhere…`; s3m updated | ✅ |
| CMP-8 | P2 | `_ground_address`: exact host equality (`_HOST_RE` host tokens, never a substring), instruction lines only. It covers both `target_url` and `url`, on sources **and** `system_actions` (recorded writes). | `test_an_address_written_only_in_pasted_data…`, `test_host_match_is_exact…`, `test_a_recorded_write_keeps_only…` | ✅ |
| CMP-9 | P2 | No code change. **AD-PA-1 for the orchestrator to record:** the descriptions of new schema fields (`quote`, `rule`, `applies_to`, `target_url`) are contract text, so they stay one-line and definitional. Instructive prose is out of scope for B's "no prompt tuning" rule. B's sign-off is requested. | — | ⚠️ record/sign-off |
| CMP-10 | P2 | Process: an independent agent writes a new held-out set (≥20, synthetic) before R-2 is claimed. This is outside my files. | — | REQUEST |
| CMP-11 | P2 | Not fixed here. It needs a Portal admin UI for `analyzer.consensus_samples` (FE + admin route, outside my area), a measured cost delta, and a check of `LLMService` thread safety. | — | REQUEST / ledger |
| CMP-12 | P2 | `_text_provenance._csv_block`: adjacent comma rows count as data only when they have one cell count and ≥1 typed cell (a digit or `@`), or when they follow a data line. | `test_prose_lists_are_instructions…` | ✅ |
| CMP-13 | P3 | `quote_in_text`: `…` segments must appear in order, each ≥ `MIN_QUOTE_WORDS`. | `test_quote_segments_are_phrases_found_in_order` | ✅ |
| CMP-14 | P3 | Consensus: an added fact and its anchor come from the holder with the smallest content digest, and so does the notify donor. The docstring claim is now true. | `test_an_added_fact_is_the_same_whatever_the_order…` | ✅ |
| CMP-15 | P3 | `_replace_ref` rewrites only `inputs[].name`, `input_ref` (string or list) and `params.left_ref/right_ref`. Rebuilding the fused skill through `op_to_skill` is not done (ledger P3). | `test_fusion_rewrites_only_input_references` | ✅ partial |
| CMP-16 | P3 | `llm_service.py` sits at 500 LOC. It needs a split; not touched here. | — | ledger |
| CMP-17 | P3 | `actor_email` flows `routes_teams_chat` (`p.email`) → `run_chat_turn` → `TurnState.actor_email` → `prepare_analysis(owner_email=)` → `for_tenant_or_closed(owner_emails=)`. | `test_chat_refine_uses_the_persons_domain_as_a_policy_domain` (the route→worker hop is not asserted, see debt) | ✅ |
| CMP-18 | P3 | `_compose_sources`: placement questions are re-indexed to the analysis' own op index (one numbering base). | `test_rule_questions_number_ops_as_the_analysis_does` | ✅ |
| extra | P2 | Found while re-composing: `_device_map._proposal` defaulted **every** unmarked date to the period start ("Đến ngày" = M-1:SOM in tc01). An unmarked pair now reads as from–to in its declared order. Three or more unmarked dates get no default. | `test_an_end_date_never_defaults_to_the_period_start` | ✅ |

Mutation check: 29/29 reverts are RED. Script: `scratchpad/pa/mutate.py`, output: `scratchpad/pa/mutate_final.txt`. Files were restored after each revert.

## 2. Tests changed because the old behaviour was the bug
- `test_teach_rec_r6b_recipient_policy.py::test_injected_outside_address…`: an outside address now drops only itself, and the quoted request keeps the owner notify (N).
- `test_teach_rec_s3m_compose.py`: `test_a_message_action…` now covers a restated notify (fold) vs a `device_recording` write (kept, behind an approval) (CMP-1). An unquoted request is dropped (CMP-7). Same-iterate-key without an address stays two maps, and with an address one map (CMP-3).
- `test_teach_rec_r2x_placement.py::test_item_numbered_sources…` is reversed: name tokens no longer fold (CMP-3).
- `test_teach_rec_r5_placement.py`: the key-rule fixtures carry normalizer values (`trim`/`upper`), and an assert checks that `key_normalize` reaches the sketch (CMP-2).
- `test_teach_rec_r2i_wiring.py`: written headers carry `instructed` (S).
- `test_teach_rec_r6i_consensus.py`: the unanimous answer carries `VOTES_KEY` (provenance) and is compared after popping it.
- `test_routes_teams_chat.py`: the `run_chat_turn` double mirrors the new `actor_email` kwarg.

## 3. Gates (real numbers)
- PG `-n 0` (worker `teach_pa`, :5434) on 48 dependent test files, `test_teach_rec_*.py` (incl. the 2 new files with 29 tests) and `test_guard_surfaces.py`: **1511 passed, 0 failed** (219 s). Baseline before the patch on `test_teach_rec_*` + guard: 557 passed.
- ruff: clean on every changed and new file. Two unrelated F401 errors exist elsewhere in `services/runtime/ai` and are not mine.
- Budgets: all ≤ 500. `_op_grounding` 499, `job_analyzer` 498 (2 lines changed, net 0), `chat_worker_tools` 497, `team_compose` 483, `routes_teams_chat` 400/400 (one line edited in place). New files: `_period_grammar` 100, `_sample_sources` 93, tests 235 and 297.
- No env reads. No `tax|hoadon|reconciliation` in new production names.
- **Offline re-compose** of the stored final-measure analyses (`scratchpad/pa/recompose.py`; HEAD in a temporary detached worktree, since removed). HEAD re-compose reproduces the measured numbers exactly.

| run | strict HEAD → PA | lenient HEAD → PA | flips |
|---|---|---|---|
| g1 | 0.6957 → **0.7391** | 0.9091 → **0.9314** | ✅ tc09, tc14, tc22 (S) · ❌ tc02, tc06 (`map_items_not_observable`) |
| g2 | 0.6522 → **0.7391** | 0.8946 → **0.9139** | ✅ tc09, tc14, tc22 · ❌ tc06 (3 maps vs 1) |

The ❌ cases are the CMP-3 removals the reviewer named (item values read from names; maps without an address folded). They now ask for the list, or stay separate until the person binds the recordings and accepts the `map_fold` card. N, R and CMP-6/7/8 act at **analysis** time, so this offline run cannot measure them. A live golden run is needed (orchestrator).

## 4. Decisions / disagreements
- **AD-PA-2 (N vs injection):** a quoted request on an instruction line that names only an outside address now composes an **owner-only** notify. This is the brief's rule ("never the notify request/owner"). No outside address is proposed, stored or sent. Golden tc22 may count the owner notify as unwanted in a live run. That is a policy choice for B, not a leak.
- **AD-PA-3 (CMP-3, partial disagreement):** I kept "same **written** address + same declared keys" as a compose-time fold. The address must be written by the person (now exact-host grounded) and the keys are declared data, and the result shows as a param-set proposal the person saves. Name templates, name-derived item values and empty-address iterate groups are removed.
- **AD-PA-4 (S):** the sample rule reads only structure: the acquisition method, whether the file name is on an instruction line, and whether there is a fan-in. Analyses stored before this patch carry no `instructed` flag and are treated as not instructed.
- **AD-PA-5 (CMP-2):** an unmappable key rule is asked, not made a stream step. The generic transform scaffold (`drop_rows False + dedupe`) would run something else; see debt.

## 5. Debt for the ledger (orchestrator writes; ids from TD-0900)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | A rule op with no executable params is synthesized as `drop_rows expr:False + dedupe` (`synthesize_op_params("transform")`). A step does something not asked (seen on tc12 stream steps). | The op gate should hold rule ops whose params cannot be synthesized, or the synth should fail loud. |
| P2 | ai/teach | CMP-11: `analyzer.consensus_samples` has no admin UI. Cost delta not measured. `LLMService` thread safety not verified. | Admin UI with audit; measure tokens/latency; one instance per sample. |
| P2 | process | CMP-10: the golden is no longer held out. | An independent agent writes a ≥20-case synthetic held-out set and reports strict on it. |
| P3 | ai | CMP-15: fused skills are built after `op_to_skill` (a second construction path). | Rebuild the fused skill through `op_to_skill` (multi-op). |
| P3 | ai | CMP-16: `llm_service.py` is at 500 LOC with packed lines. | Split the module. |
| P3 | test | CMP-17: the route→worker `actor_email` hop has no assertion (only `prepare_analysis` is tested). | Record the kwarg in the `test_routes_teams_chat` double and assert it. |

## 6. Requests to other owners
- **Orchestrator:** record AD-PA-1…5 in the spec §Design. Run the live golden plus the `teach_recorded*` lanes (N/R/S/CMP-6/7/8 are analysis-time). Commission the held-out set (CMP-10).
- **FE owner (I2):** `rule_questions` has new kinds `write_target`, `sample_source` and reason `key_rule_unmapped`. All carry `question` text, the same shape as `map_items`. Check that the draft panel renders unknown kinds generically.

## 7. Files
Changed: `services/runtime/ai/{_analysis_consensus,_analysis_grounding,_chain_normal_form,_column_ownership,_compose_sources,_device_map,_job_analyzer_repair,_mcp_compose,_op_grounding,_text_provenance,chat_requirement_change,chat_worker,chat_worker_contract,chat_worker_tools,job_analyzer,team_compose}.py`, `services/api/routes_teams_chat.py`.
New: `services/runtime/ai/_period_grammar.py`, `services/runtime/ai/_sample_sources.py`, `services/tests/test_teach_rec_pa_grounding.py`, `services/tests/test_teach_rec_pa_compose.py`.
Tests updated: listed in §2. (`services/runtime/ai/spec_inputs.py` was modified by another agent, not by me.)
