# kb-role-clarify-conflict-precision — Stage 4 done (Rev 3, T-11) — 2026-10-29

Reads: spec Changelog Rev 3 (B), R-5/R-8/R-9, T-11, Reviewer Log Pass 2; `-stage-3-e2e.md`, `-stage-1-ctx.md`,
`-stage-1-facts.md`, `-stage-2-done.md`. Owner KhoiPD@fpt.com. No commit, no deploy, permissions untouched.

B's acceptance rule: cases differ by role + question names none ⇒ ask back (≥ 2 clean options) OR list every
role; one role silently = defect. A named role cites only that role.

## Files

| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/kb_branch_family.py` | **new** — document families (R-8/R-9): `same_family`, `named_member`, `with_siblings` (ACL'd sibling pull), `decide` (document-level case decision), `branch_step` (the cascade's one case step), `faq_case_ok` (T1 gate) | 392 |
| `services/runtime/ai/kb_answer.py` | case step = `family.branch_step(...)` (was `clarify.decide`); docstring compacted to stay at budget | 500 |
| `services/runtime/ai/kb_answer_stages.py` | `t1_faq`: after the near-exact check, `branch_family.faq_case_ok` may send the turn to T2 | 471 |
| `services/runtime/ai/kb_branch.py` | `option_cases` (one option per document), `option_labels` (title case phrase intact; replaces `option_label`), `Branch.documents/rival_documents` + `narrow` keeps the named document whole / drops rival-only documents (N6), `_naming_words` uses `shared_words` | 458 |
| `services/runtime/ai/kb_clarify.py` | `detect` uses `option_cases` + `option_labels` | 435 |
| `services/runtime/ai/kb_clarify_terms.py` | `shared_words` (marks count when typed); `topic_phrase` keeps a short leading syllable before the first term ("kỹ thuật viên …") | 321 |
| `services/runtime/knowledge/fact_conflict_rules.py` | R-5(b) Rev 3: category no longer a lineage; `normalise_value` drops closing punctuation | 163 |
| `services/runtime/ai/eval/kb_golden_synth.py` / `_pack.py` | expectation key `cites_all` (graded + validated on load); import block / one line compacted for budget | 500 / 500 |
| `services/tests/test_kb_branch_family.py` | **new** — 21 tests (12 pure, 9 PG incl. 5 cascade) | 300 |
| `services/tests/test_kb_fact_conflict_rules.py` | category test inverted (E2E amounts), rescan test on doc_code lineage, 2 punctuation pairs | 212 |
| `services/tests/test_kb_verify_subject.py` | `_without_narrowing` also switches off the family step (same seam purpose) | 197 |
| `services/tests/fixtures/kb_retrieval_bench/{cases,heldout}.yaml` + `README.md` | 6 role-unnamed turns → `verdict_any: [needs_clarify, answered]` + `cites_all`; vocabulary row | — |
| `docs/specs/…html` | §Design Autonomous Decisions: 8 Rev-3 bullets; §Tasks T-11 ✅ (code+test), E2E pending | — |
| `docs/techdebt/TECHDEBT.md` | TD-2271, TD-2272 → Done (evidence); new TD-2275 (abbreviations), TD-2276 (leading word), TD-2277 (follow-up abbreviation turns) | — |

## Root cause + fix per group

| Group | Root (layer · file) | Fix (generic) |
|---|---|---|
| G1 U1 | Governance/Context · `kb_answer_stages.t1_faq` answered before any case check | `faq_case_ok`: FAQ of a family member answers verbatim only if the question names THAT member; else T2 decides |
| G2 U6/U7 | Context · retrieval returned one member; section rule also needs the TOP section on topic (a member's "Đối tượng áp dụng" ranks first) | `with_siblings` (one parameterised SQL over `KB_CHUNK_FROM` + `KB_ACL_PREDICATES`, ≤ 120 rows, ≤ 4 siblings × 2 sections × 2 chunks, appended) + document-level `decide`; + `shared_words` ("nhận" ≠ "Nhân") |
| G3 | eval · no way to grade "ask OR list all" | `cites_all`; verifier/narrowing already off for unnamed questions (test pins it) |
| G4 TD-2272 | Context · word-wise "drop shared words" + one option per section | title-part diff (intact phrase) + one option per document |
| G5 R-5b | Governance · `comparable` treated one category as one lineage (6 false E2E conflicts) | lineage = same doc / doc_code / supersedes; closing punctuation normalised. "Chi cùng lương tháng." vs "cùng lương tháng" NOT equated (leading word, no safe generic rule — TD-2276; no longer a false conflict across role docs since lineage differs) |
| G6 N6 | **harness, not composer**: `kb_branch.narrow` dropped the named document's own "3. Điều kiện" because rival documents' "Điều kiện" made "kiện" a competing term ⇒ no "60 ngày" ⇒ `composer_no_answer`; refusal topic cut "Kỹ" | named-only document kept whole, rival-only document dropped whole (same-document cases keep the term rule); topic phrase keeps the leading short syllable. Mechanism reproduced in pure + PG test; **not re-run on kind** |

## Contracts

- `kb_branch_family.branch_step(turn, hits, *, requested, resolution) -> (hits, Clarification)` — same `Clarification`
  shape as `kb_clarify.decide`. SSE `done.clarify_options[]` shape unchanged (`section_id`, `label`, `document_title`).
- Sibling hits carry the retrieval hit shape (+ `family_of: <seed document id>`), score = seed's best score.
- `kb_branch.option_label` → `option_labels(chosen) -> list[str]` (only caller was `kb_clarify.detect`).
- `kb_branch.Branch(section_ids, competing, documents=frozenset(), rival_documents=frozenset())` (defaults keep old calls).
- Bench expectation: `cites_all: [doc keys]` (unknown key ⇒ `ValueError` on load).
- Metrics unchanged in shape; `agentos_kb_clarify_total{kind=cross_document|narrowed}` also counted by the family step.
- Answer cache: no schema bump (v5 is unreleased; the kind v5 entries of stage 3 point at removed documents, so the
  R-3 source revalidation rejects them).

## Exit gate (PG 5434, mutex)

`pytest services/tests/test_kb_*.py services/tests/test_faq_clean.py -n 4 -p no:logging`:
**6124 passed, 5 skipped, 3 failed, 11 errors** (338 s).
- failed = `test_kb_openapi_route_coverage` ×2 (pre-existing) + `test_kb_settings_admin::TestFaqVariantSettings::test_put_variant_is_audited_and_read_by_the_generator` (known flaky — passed on rerun).
- the 11 errors are `caplog` tests broken by `-p no:logging`; rerun of those 5 files + `test_kb_settings_admin` without the flag: **175 passed, 1 skipped**.
- ⇒ failing list == known pre-existing set. ruff clean on all 15 touched files; `lint-guardrails` no finding on them.
- Budgets: kb_answer 500, kb_answer_verify 500 (untouched), kb_verify_salvage 500 (untouched), faq_publish 500 (untouched),
  kb_golden_synth 500, kb_golden_synth_pack 500, new kb_branch_family 392, tests ≤ 300.

## Red-on-revert (each mutation alone; file hash restored after each)

| Mutation | Red |
|---|---|
| G1 T1 ignores the family | `test_role_free_faq_of_one_member_does_not_answer_verbatim` |
| G2 no sibling pull | 3 (`with_siblings_pulls…_through_the_acl`, `unnamed…one_retrieved_member_asks_back`, `named_question_answers_from_a_member_retrieval_missed`) |
| G2 no document-level decision | `test_role_free_faq_of_one_member_does_not_answer_verbatim` |
| G2 family without topic grounding | `test_two_rules_sharing_only_the_case_are_not_a_family_for_the_question` |
| G2 marks ignored when naming | 2 (`names_a_member_by_its_own_words_only`, `unnamed…asks_back`) |
| G3 `cites_all` not graded | `test_bench_cites_all_accepts_a_full_listing_and_rejects_one_case` |
| G4 one option per section | `test_ask_back_offers_each_document_once_with_its_case_phrase_intact` |
| G4 title labels off | 3 (`…once_with_its_case_phrase_intact`, `title_labels_keep_a_shared_word…`, `unnamed…asks_back`) |
| G5 category = lineage | 3 (`gate_same_category_different_lineage_publishes_both`, `rescan_matches_the_gate_rules`, `unrelated_documents_are_not_comparable`) |
| G5 trailing punctuation kept | 2 (`equivalent_forms_normalise_equal` ×2 params) |
| G6 named document not kept whole | `test_narrowing_to_a_named_document_keeps_its_condition_and_drops_the_rivals` |
| G6 leading syllable dropped | `test_refusal_topic_keeps_the_short_leading_syllable` |

ACL: `test_with_siblings_pulls_the_missing_members_through_the_acl` — a sibling with audience `role=hr.only` is never pulled.

## Bench (kb_retrieval_bench, mock embedding, README command, throwaway DBs `kb_bench_s4_{cases,heldout}` on 5434, dropped)

Baseline = stage-2/3 run (scratchpad `bench-cases.json` / `bench-heldout.json`, 13:11, same pack, old expectation).

| | baseline | stage 4 |
|---|---|---|
| dev turns passed | 85/121 · leaks 22 · recall@5 0.8678 | **87/121** · leaks **20** · recall@5 0.8678 |
| held-out turns passed | 63/114 · leaks 32 · recall@5 0.75 | **66/114** · leaks **28** · recall@5 0.75 |
| role NAMED, full / no-diacritics / long (dev 5 + ho 3) | 8/8 | **8/8** |
| role NAMED by abbreviation (CHT/NVBH/KTV, dev 3 + ho 1) | 1 answered right (luck), 3 wrong incl. 2 wrong-role leaks | 0 answered, **4/4 ask back** (no wrong role) — TD-2275 |
| role UNNAMED (dev 4 + ho 2): ask back or list all | 1/6 (5 answered one role) | **6/6** (all ask back) |
| follow-up "em là KTV" / "mình bên NVBH nha" (turn 2) | fail ×2 | fail ×2 — unchanged, pre-existing (TD-2277) |
| off-topic conflict cases (dev 3 + ho 2) | 4/5 | 4/5 — `h_conflict_offtopic_overtime_synonym` cites a foreign doc, pre-existing, not a conflict-gate block |

TD-2271 (ask-back rate 2/6) → **Done** with these numbers; kind/H100 numbers are T-12.

## Not done / for the orchestrator

- **E2E on kind not run** (no deploy in this stage): re-run stage-3 N1–N6 / U1–U7 after `deploy-fast.sh api worker`.
  Expected: U1 no longer T1_faq; U3/U6/U7 ask back with "Nhân viên bán hàng / Kỹ thuật viên / Cửa hàng trưởng";
  U4 offers B1/B2 once each ("Nhân viên thu ngân" / "Nhân viên kho"); N6 answers 60 ngày; FAQ publish opens no
  `kb_conflict` between the role docs.
- Abbreviation-named questions ask back until the tenant registers `kb_shorthand` abbreviation rows (data) — TD-2275.
- Old `kb_conflict` 428–433 on kind still `open` (stage 3 note).
- Senior review, scan, tracker/MR still to do.
