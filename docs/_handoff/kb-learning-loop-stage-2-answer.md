# kb-learning-loop — stage 2 · answer (T-8: R-10 + R-11) done

> Spec: `docs/specs/kb-learning-loop.html` (T-8) · Owner: KhoiPD@fpt.com · 2026-10-29
> Harness component: 3 Validation (verifier/salvage, partial contract) + 1 Context (prompt
> contract definition) + 5 Governance-adjacent ask-back (R-11). Decisions recorded in the
> spec §Design "Autonomous Decisions" (R-10 · câu dẫn / số trong bảng / hợp đồng một phần /
> tách file; R-11 · câu mơ hồ).

## What changed

| File | Change |
|---|---|
| `ai/kb_verify_text.py` | NEW — marker grammar + line/sentence split, moved verbatim from the verifier (re-exported there). |
| `ai/kb_verify_leadin.py` | NEW — colon lead-in rule moved verbatim + **R-10 `inherits_citation`**: a short, non-negating sentence that points forward (line-final before a list item/table row, or "như sau/sau đây/dưới đây") borrows the marker of the unit it introduces; its figures must be the item count or live in THAT unit's cited chunks. `introduces_block` (shape for the salvage), `negates` (shared negation vocabulary). |
| `ai/kb_verify_table.py` | NEW — re-reads ONLY figures check 3 rejected: equal to one cell of a table (Markdown pipe or workbook row block) in a chunk the sentence cites; wraps (`<br>`) and ≥2-group comma/space grouping canonicalised; the sentence must name the row (a label unique to that row / the workbook row heading) and, when the row has several figures, the column header. |
| `ai/kb_verify_conditions.py` | NEW — the condition vocabulary moved verbatim from the salvage (re-exported; `kb_condition_audit` reads the same objects). |
| `ai/kb_answer_verify.py` | Uses the three modules; `content_sentences` asks `leadin.inherits_citation` for an uncited sentence; check 3 passes its residual through `table.still_ungrounded`. 500 → 429 lines. No rule loosened. |
| `ai/kb_verify_salvage.py` | `ClaimNode.lead_in`; rule (c) no longer vetoes dropping a non-condition lead-in whose only dependents are plain items of its block (`_orphans_nothing`). Conditions/deictics still veto. 500 → 465. |
| `ai/kb_answer_partial.py` | NEW — partial contract: `[[THIEU: …]]` parse, `body_of` (removed before verification; mid-stream `[[…` held), `valid_gap` (no digit/marker/sentinel/negation, ≤12 words, every content word from the question). |
| `ai/kb_answer_progressive.py` | Verifies/streams `body_of(raw)`; final `split`; a gap with no content sentence ⇒ `composer_no_answer`; appends `kb_persona.partial_gap_line` after verification (preview == `done.reply`). 409 lines. |
| `ai/kb_answer_prompt.py` | ONE rule added to `BASE_RULES` (`GAP_MARKER_FORMAT`, built from the parser's tag). |
| `ai/kb_persona.py` | `PARTIAL_GAP_REPLY` / `partial_gap_line` (copy only; tone-lint clean). |
| `ai/kb_clarify.py` | `_qualified_topics` (the `topics` conditions, factored), **R-11 `vague_topics`**: same options as `topics`, only when the question has 1–2 topic words AND the two best documents tie within `SCORE_RATIO`. Counts `agentos_kb_clarify_total{kind="vague"}`. 474 lines. |
| `ai/kb_answer_evidence.py` | Branch point: when the branch neither narrows nor asks, `vague_topics` may ask (same `resolve_contact` call — the contact-routing pin stays 3). Trace: `note_clarify("vague", …)`, stop `branch/needs_clarify`. 218 lines. |
| tests | `test_kb_verify_leadin.py` (25), `test_kb_answer_partial.py` (pure + 5 PG cascade), `test_kb_clarify_vague.py` (7 pure + 2 PG cascade). |

## Contracts touched

- Composer ↔ code: the gap marker `[[THIEU: <phrase>]]` (prompt ↔ `kb_answer_partial.GAP_RE`, pinned by `test_the_prompt_states_the_marker_the_parser_reads`).
- `done` frame shape unchanged: a partial answer is `verdict=answered`; its reply ends with the gap line. R-11 uses the existing `needs_clarify` frame + `clarify_options`.
- Trace: new `clarify.kind = "vague"` value (ASCII identifier, passes `to_dict`).

## Exit gate evidence

- New tests: 49 + 3 added later, all green; with related suites (verify/formats/claim_prune/
  subject/clarify/clarify_intent/branch/branch_family/table_verify/progressive/persona/display/
  contact_routing/turn_trace) **731 passed**.
- `pytest services/tests/test_kb_*.py services/tests/test_faq_clean.py -n 4` (PG :5434):
  **6278 passed, 6 failed, 5 skipped**. Allowed: `openapi_route_coverage` ×2, `TestOneClock`.
  Three others, none in a T-8 file and none importing one:
  `test_kb_golden_sanitise::test_residual_identifier_fails_closed` (AttributeError in
  `eval/kb_golden_sanitise.py:317` — redactor stage-2 work), `test_kb_retrieval_bench::
  test_every_gold_needle_is_in_its_document_after_the_parse_step` (new R-8 case
  `r_r8_leadin_list`) and `test_kb_ingest_retrieve::…handler_ignores_identity_in_input`
  (empty `section_path`) — both retrieval/chunker stage-2 work in progress. Not proven by
  revert (concurrent agents' files), attributed by file ownership.
- `test_kb_golden_synth.py` + `test_kb_retrieval_bench.py`: 39 passed, 1 failed (the bench
  needle above).
- ruff clean; budgets: verify 429, salvage 465, progressive 409, clarify 474, persona 445.

Red-on-revert (each fix reverted in place,
its test run, file restored): inherit, table, orphans, row/column rule, valid_gap,
vague wiring, vague tie, body_of, bare-gap — all red when reverted.

## Open / for the orchestrator

- **No real offence text exists** for the 14 group-E questions (RCA §E: diag did not run the
  verifier); the shapes above are the two historical patterns. Measure on the replay (T-10)
  through `kb_turn_outcome.park_verification` (outcome `pruned` vs `refused_*`).
- **Salvage switch**: `AGENTOS_KB_CLAIM_PRUNE` is still default OFF; the lead-in drop only
  DECIDES when it is on (shadow-measured otherwise). The inheritance rule is in the verifier
  and is active either way.
- **Partial answers are not yet a content-gap signal** (R-5): the answered turn writes no
  `kb_unanswered` row. Wiring needs `kb_answer_cache.ComposeOutcome` / `kb_answer_frames`
  (not T-8 files) — suggest a `partial` flag on the outcome for T-2/T-9.
- **Row/column check on figures check 3 already accepts** is NOT applied (would tighten
  answers that pass today); needs a golden measurement first.
- **"Hỗ trợ"-type questions** (no topic word ≥3 letters) still refuse: the topic gate has
  nothing to check coverage against. `MIN_TOKEN=3` also drops 2-letter syllables
  ("hồ sơ") — observed, not changed (kb_clarify_terms, would move every ask-back).
- Gap line is not sent through `check_output` (its words are a subset of the question the
  input guard cleared + fixed persona copy).
