# kb-v2-port S2 · T-11 — answer path, persona/address, NER redaction (done, not committed)

> Spec `docs/specs/kb-v2-port.html` T-11 (R-8, R-9, R-10). v2 `frt-aix-bo` @ `a51e47ba`. 2026-10-21. Not deployed.
> Harness components: **Validation** (verifier, display gate, citation gate, number grounding, salvage, condition audit), **Security** (NER fail-closed), **Context** (rewrite/anaphora/formulations), **AgentOS** (turn outcome, metrics).

## Method
Every owned file was ported as a **3-way merge**: base = v2 fork `4588cb94` + naming-map codemod, ours = v3 HEAD, theirs = v2 `a51e47ba` + codemod (`git merge-file`). v2-only files were copied, then codemodded. Base+codemod was byte-identical to v3 on the unchanged files. Per B's principle, v2 wins unless a v3 rule forbids it. Those cases are listed below.

## Files
| File | Change |
|---|---|
| **new (v2):** `kb_address`, `kb_anaphora`, `kb_cell_coords`, `kb_citation_compact`, `kb_condition_audit`, `kb_contact`, `kb_display`, `kb_number_grounding`, `kb_rewrite_standalone`, `kb_table_detect`, `kb_table_planner`, `kb_turn_outcome`, `kb_verify_salvage`, `redactor_ner` | Inline Prometheus series ⇒ the T-3 objects `ai.metrics.KB_*`. `kb_turn_outcome` records into `knowledge.metrics_extra`. |
| **merged (v2 delta, clean):** `kb_answer`, `_cache`, `_frames`, `_progressive`, `_prompt`, `_verify`, `kb_conversation_page`, `kb_persona`, `_copy`, `_guard`, `kb_rewrite`, `_cache`, `_switch`, `kb_tone`, `redactor_hr` | — |
| `kb_answer_router.py` | Conflict resolved to v2 (`decide_intent(…, folded=)`). v3's `_INFORMATIONAL` and `\bgi\b` now live in T-13's `kb_intent_guards`. |
| `kb_answer_stages.py` | Retrieval uses v2 `kb_formulations.widen` + FAQ pins. **`merge_formulation_hits` is deleted.** T1 keeps v3 TD-0342 (`own_wording` is computed against `resolved`). The history helpers were split into **new `kb_answer_history.py`** (re-exported). Size went from 504 to 417 lines. |
| `kb_answer_store.py` | Keeps v3's `user_sub` docstring line. `set_feedback` moved to `kb_feedback_store` (v2, T-14). |
| **new `kb_answer_citations.py`** | Citation builders (moved from frames, re-exported) plus the **citation gate** (see below). |
| `redactor.py` / `redactor_ner.py` | v2 split (NER is fail-closed through `conversational_policy`). The v3 delta was kept: `redactor_ner` uses `_vn_lexicon` (TD-0284/0439) instead of v2's duplicate surname list. Import cycle broken with lazy helper imports. The gazetteer import was renamed to `entity_seed_admin_area`. |
| Outside the glob, forced by the port (unowned, clean 3-way merge) | `chat_turn_redaction.py` (applies `conversational_policy`; makes `test_redactor_gazetteer` fail-loud tests green) · `llm_service.py` + `llm_streaming.py` (`temperature` on `complete_stream`, R-8 temp 0) · `redis_keys.py` (rewrite v3 / semantic v4: cache schema bump) · `api/routes_kb_chat.py` (v2 feedback via `kb_feedback_store`; SSE bridge split into **new `api/_kb_chat_sse.py`**, 411 → 330 lines; Intent Gateway `portal_turn` path unchanged). |
| Tests | Ported from v2: `test_kb_{address,anaphora,citation_compact,claim_prune,condition_audit,contact_routing,display,followup_cache,golden90_answer_{formulations,grounding,routing},infra_outcome,next_step_persist,number_grounding,rewrite_standalone,rewrite_swap,table_detect,table_planner,turn_outcome,message_dims}`. Merged: `test_kb_{answer_cache_wiring,answer_cascade,answer_verify,conversation,conversation_paging,intent_routing,persona,progressive,rewrite_gate,routes,tone,transcript_paging}`. **New:** `test_kb_answer_citations.py` (24). Adapted: `test_kb_retrieve_both_wordings` (order `[1,2]`; the carry case is pinned in `test_kb_retrieval_merge`), `test_kb_t1_own_wording` (v2 seams), `test_redactor` (`redactor_ner.run_ner`), `test_kb_infra_outcome` (`metrics_extra`), `test_intent_golden_fixture` (`_INFORMATIONAL` from `kb_intent_guards`). |

## Citation guarantee (B 2026-10-21, H100 at 93 % cited)
- `kb_answer_frames.emit_done` is the one `done` door for T1, T2 and the cache.
- On an `answered` verdict it keeps only well-formed citations: an int `document_id` plus an int `chunk_id` or `faq_id`.
- If none remain, the turn is **held**: `verify_failed_frame` with reason `no_valid_citation`. The verified text is replaced by `REFUSAL_VERIFY_FAILED`, the turn is counted in the tier metric and filed in `kb_unanswered`.
- `kb_answer_cache.cache_write` also refuses to cache an uncited answer.
- Tests: 24 green. Red when reverted: with the `emit_done` gate removed, 20 fail; with the cache gate removed, 1 fails.

## v3-rule exceptions to "v2 wins"
1. **Leave next step.** v2 `hr_leave_tools` is not ported (leave card out of scope; the Intent Gateway owns `workflow:`/`action:` labels, ADR-0064). `next_step` is always `None` and is **not on the v3 wire**: `DONE_FIELDS` is unchanged, so the FE needs no change. The `kb_message.next_step` column, writer and transcript read stay so migrated v2 rows keep working. The four v2 leave tests were rewritten to assert gateway ownership (`test_kb_answer_verify` ×2, `test_kb_next_step_persist` ×2).
2. **Redactor lexicon.** v3 `_vn_lexicon` is kept, because it is one list and also catches unaccented Vietnamese.
3. **T1 own-wording (TD-0342).** v3 behaviour is kept on top of v2 T1.

## Gate (PG 5434, `-n 0`)
- `test_kb*.py`, `test_redactor*`, `test_guard_surfaces`, `test_intent*`, `test_answer_cache*`, `test_llm_stream*`, `test_cache`, `test_gateway*`: **4508 passed, 19 failed, 1 skipped**. Re-run after T-12 landed: `test_kb_pack_seed` is green (2 fewer). The remaining failures:
  - `test_kb_display` ×6 and `test_kb_number_grounding` ×6 wait on **T-18** (`eval/kb_golden_dialog{,_rules}` `lead_in_kind`, `frame_kind`, `DialogTurn.tier`; `kb_golden_score.figure_check`/`tool_grounded`).
  - `test_kb_scope_resolver` ×4 belong to **T-13**: the v3 test does not yet know `kb_clarify`'s escape option `2**53-1` (the v2 delta of this test was assigned to T-13).
- `test_guard_surfaces` is green; `kb_answer` is still the registered `kb_chat` surface.
- ruff is clean on all owned and touched files. `lint-guardrails.sh` exits 0 (BLOCK=0). Every owned file is within budget. `secret-scan.sh` on the touched files: CLEAN.
- **Not run:** golden/E2E (S4).

## For others / debt (orchestrator files these)
- **T-17:** none. The done wire is unchanged (`next_step` is not added).
- **T-18:** see the 12 reds above.
- **T-13:** the 4 reds in `test_kb_scope_resolver` above.
- **P3:** these files sit at or near budget and should be split on next growth: `kb_answer_frames` (458), `kb_tone` (500), `kb_answer_verify` (500), `kb_answer_store` (499), `kb_rewrite` (499), `kb_answer` (498).
- **P3:** `kb_answer_stages` re-imports the history helpers mid-file (`# noqa: E402`) to keep the monkeypatch seams.
