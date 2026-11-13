# kb-learning-loop — stage 2 · diag (T-2: R-1 + R-2 backend) done

> Spec: `docs/specs/kb-learning-loop.html` (T-2) · Owner: KhoiPD@fpt.com · 2026-10-29
> Harness component: 6 Observability (feeds 3 Validation via the R-3 replay). Reads:
> `kb-learning-loop-stage-1-done.md`, `-stage-1-trace.md`.

## What changed

| File | Change |
|---|---|
| `services/runtime/migrations/kb_unanswered_diagnosis.py` | NEW — `kb_unanswered.diagnosis JSONB`, `diagnosis_group TEXT`, `diagnosis_version TEXT`, index `idx_kb_unanswered_diagnosis_group (tenant_id, diagnosis_group, created_at DESC)`. Idempotent, lock-free `schema_complete` probe, self-skips without the KB layer. |
| `services/runtime/migrations/__init__.py` | registered after `kb_tenant_vocabulary` (2 comment lines folded; 500 LOC). |
| `services/runtime/ai/kb_unanswered_diagnosis.py` | NEW — `build(turn, reason, tier, verdict)` (trace `to_dict()` + `row{reason,stopped_at_tier,verdict}` + `backends.rerank_status`, all through `kb_turn_trace.redaction_safe`), `rerank_status()` (off / degraded / misconfigured / not_applied via `component_health`, read-only), `record()` (classify + one UPDATE + metric; never raises, never retracts the refusal). |
| `services/runtime/ai/kb_unanswered_diagnosis.schema.json` | NEW — JSON Schema of the column. Its `safe` `$def` IS the redaction rule (every string = identifier ≤ 64 ASCII or `<dropped>`), so prose cannot validate. |
| `services/runtime/ai/kb_unanswered_groups.py` + `kb_unanswered_groups.fixture.json` | NEW — rules as versioned DATA (`version 2026-10-29.1`, 12 groups with `label_vi`, one named threshold, ordered first-match rules, unconditional fallback). `features()` flattens a diagnosis; `classify()` evaluates. Load is fail-loud (unknown group/feature/operator/threshold, no fallback). Pattern = `attribute_registry.fixture.json`. |
| `services/runtime/ai/kb_answer_frames.py` | `refuse`: keep `log_unanswered`'s row id → `unanswered_diagnosis.record(...)`. |
| `services/runtime/ai/kb_answer_router.py` | `find_faq(..., turn=None)` / `find_faq_for_turn(..., turn=None)`: top-k rows → `kb_turn_trace.note_faq_candidates`. Result unchanged. |
| `services/runtime/ai/kb_faq_grounding.py` | **outside my file list, 1 call-site line**: the T1 lookup passes `turn=turn` (the router had no other way to reach the turn; no other agent's list names this file). |
| `services/runtime/ai/kb_turn_trace.py` | small additions: `query.unaccented`, `conflict_documents` (doc ids of the blocking conflicts), `note_faq_candidates` MERGES across formulations (best sim per id, top-k), public `redaction_safe`. Additive — `TRACE_VERSION` stays 1. |
| `services/tests/test_kb_turn_trace.py` | the shape pin gained `conflict_documents` (one line). |
| `services/runtime/ai/metrics.py` | `agentos_kb_unanswered_total{group}` (`undiagnosed` when the diagnosis could not be built), `agentos_kb_tenant_vocabulary_errors_total{stage}` (TD-2290). |
| `services/runtime/knowledge/tenant_vocabulary.py` | `_count_error(stage)` in the 5 except branches (index/backfill/read/cache/invalidate). |
| `services/api/_kb_unanswered_db.py` | NEW — the backlog read SQL moved out of the routes file (400-LOC budget): `filters` (+ `group`), `rows` (+ `diagnosis_group`, `diagnosis_version`), `total`, `reasons`, `group_counts`, `diagnosis_row`. |
| `services/api/routes_kb_unanswered.py` | 398 → 359 LOC. `?group=` on list + export (validated against the rules vocabulary, 422 otherwise); NEW `GET /kb/unanswered/groups?days=1..90` and `GET /kb/unanswered/{row_id}/diagnosis`. All `kb.admin`, tenant + department scoped by the one predicate builder. |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/*` | both new paths, `group` param ×2, `KbUnansweredItem.diagnosis_{group,version}`, `KbUnansweredGroups`, `KbUnansweredDiagnosis`; `make contracts-gen` ok (ts/py/rs). |
| `docs/techdebt/TECHDEBT.md` | TD-2290 → Done (evidence). |
| `services/tests/test_kb_unanswered_diagnosis.py` | NEW — see exit gate. |

## API contract (for the UI stage)

- `GET /kb/unanswered?group=<code>` → rows now carry `diagnosis_group`, `diagnosis_version` (null on old rows).
- `GET /kb/unanswered/groups?days=14&include_resolved=true` →
  `{days, since, until, version, groups:[{code,label}], counts:[{day:"YYYY-MM-DD", group:str|null, count}], totals:{group|"undiagnosed": n}}`.
  `group: null` = undiagnosed (pre-migration rows) — never folded into a group.
- `GET /kb/unanswered/{row_id}/diagnosis` → `{id, reason, stopped_at_tier, created_at, diagnosis, diagnosis_group, diagnosis_version}`; 404 when not visible.
- Diagnosis JSON = trace v1 (shape in `kb_turn_trace` docstring) + `conflict_documents`, `query.unaccented`, `faq.nearest`, `backends.rerank_status`, `row`.

## Grouping rules (summary, first match wins)

conflict_open + conflict doc is the top evidence doc → `conflict_real`; conflict_open → `conflict_block`;
`followup_off_topic` → `followup_gate`; sentinel leftover → `redaction_masked_term`; verdict `verify_failed` →
`verifier_reject`; «NAME» placeholder in the question → `redaction_masked_term`; unaccented question →
`no_diacritics`; ask-back/rewrite reasons → `vague`; weak-evidence stop while rerank degraded/misconfigured →
`rerank_down`; `no_retrieval_hits` → `content_gap`; weak evidence with best vector ≥ 0.85 →
`retrieval_ranking`, else `content_gap`; `composer_no_answer` + a FAQ pinned as grounds → `composer_declined`;
`composer_no_answer` + best admitted vector < 0.85 → `vague`; `composer_no_answer` → `content_gap`; else `other`.

## Agreement — replay of the 114 diagnosed RCA questions (R-2 acceptance ≥ 85 %)

Throwaway mapper `…/scratchpad/replay_groups.py` (company data read in place, not copied; prints counts only).
Mapping: reference diag → diagnosis (`blocking_conflicts`→`kb_conflict_open` + conflict docs, replay verdict
`verify_failed`→verdict, regex/name layer of the redactor on the question → `redaction.kinds` (prod also runs NER),
top hits/admitted ids/FAQ pinned + nearest as-is, rerank `misconfigured` (the CI 404)).

| Human group (RCA) | Classifier group | Agree |
|---|---|---|
| G1 conflict gate wrong | conflict_block | 24/25 |
| G2 real conflict | conflict_real | 4/4 |
| E verifier | verifier_reject | 14/14 |
| F redaction | redaction_masked_term | 10/10 |
| B retrieval/ranking | retrieval_ranking / no_diacritics | 6/13 (all 6 = the unaccented ones) |
| D vague / not answerable as asked | vague | 14/21 |
| C content gap | content_gap | 9/18 (3 → redaction: NAME masked in a C question; 5 → vague) |
| A composer declined | composer_declined | 4/9 |
| H follow-up gate (6) | — | not in the diag set (not replayed) |
| **Overall** | | **85/114 = 74.6 %** |

**Verdict: R-2's 85 % is NOT met on the diag replay (74.6 %).** The groups the trace can see structurally
(conflict, verifier, redaction, no-diacritics) agree 58/59. The miss is entirely in the 55 questions that all
end in the same `composer_no_answer` with near-identical features (A composer declined / B ranking / C content
gap / D vague): their human labels came from reading passage text, which the diagnosis never carries. 10 of the
21 D are replay artefacts (follow-ups replayed without their thread). Raising this honestly needs ONE more
trace feature, not more thresholds: a deterministic **question-term coverage of the admitted evidence**
(count only, computed where the pool is admitted — `kb_answer_evidence`, not in this agent's files), and the
real rewrite outcome of live threads (already in the trace; the replay could not produce it). Only one number
is tuned (`weak_vector` 0.85, on the same 114 — no independent held-out); a grid search over the available
features peaks at 89/114 (78 %), so the threshold route cannot reach 85 % either. → OQ for B / stage 3.

## Exit gate

- **New tests:** `test_kb_unanswered_diagnosis.py` 34 passed (+ `test_kb_turn_trace.py` 18 passed) on PG :5434.
- **Suite** `pytest services/tests/test_kb_*.py services/tests/test_faq_clean.py -n 4`: **6 failed, 6292 passed, 5 skipped**.
  - `test_kb_openapi_route_coverage` ×2 — only `('/kb/chat/recheck', 'POST')` missing (known baseline; my 2 new paths are covered).
  - `TestOneClock` — known (TD-2289).
  - `test_kb_golden_sanitise::test_residual_identifier_fails_closed` — redactor/eval path; `redactor.py`/`redactor_entities.py` are being edited by another stage-2 agent (R-9b); none of my files is on that path. NOT baseline-checked by me.
  - `test_kb_retrieval_r8` ×2 — the retrieval agent's in-progress test (`lexical_leg.py`), not my files.
  - (the `settings_admin` flake did not occur this run)
- **Migrations twice on a throwaway DB** (`kbl2_diag_migtwice` on :5434, full `python -m services.runtime.migrate` ×2, then dropped): exit 0 both; columns `diagnosis jsonb`, `diagnosis_group text`, `diagnosis_version text`; index `(tenant_id, diagnosis_group, created_at DESC)`.
- **ruff** clean on every touched file (`migrations/_apply_guard.py` has a pre-existing F401, file untouched). **Budgets:** routes 359/400, `_kb_unanswered_db` 171, `migrations/__init__` 500/500, `kb_answer_frames` 461, `kb_answer_router` 466, `kb_turn_trace` 404, `tenant_vocabulary` 413, `kb_unanswered_groups` 164, `kb_unanswered_diagnosis` 129, test 386/800.
- **Red-on-revert** (each fix reverted in place → its test, then restored → green):

| Fix reverted | Test | Reverted | Restored |
|---|---|---|---|
| R-1 `record()` call in `refuse` | `test_no_hits_row_carries_a_valid_redaction_safe_diagnosis` | RED | GREEN |
| R-1 FAQ-nearest hook in `find_faq` | `test_weak_evidence_row_records_the_nearest_faqs` | RED | GREEN |
| R-1 off/degraded rerank status | `test_rerank_status_tells_off_from_degraded_and_misconfigured` | RED | GREEN |
| R-1 `conflict_documents` | `test_open_conflict_on_the_answering_document_is_a_real_conflict` | RED | GREEN |
| R-2 `conflict_real` rule (data) | `test_each_group_is_reached_by_the_feature_that_defines_it` | RED | GREEN |
| R-2 fail-loud rules load | `test_a_malformed_rules_file_fails_loud` | RED | GREEN |
| migration index | `test_migration_is_idempotent_and_complete` | RED | GREEN |
| API `group` predicate | `test_row_diagnosis_and_group_filter` | RED | GREEN |
| TD-2290 counter | `test_tenant_vocabulary_faults_are_counted_by_stage` | RED | GREEN |

## Not done / for later stages

- R-2 85 % (above). UI tab (stage 3). R-3 replay consumes `diagnosis_group` per row.
- Per-turn rerank status reads the process-local `component_health` state at refusal time (latest observation —
  the turn's own call a moment earlier, or a probe); a different replica's state is not visible (by design of R-6).
