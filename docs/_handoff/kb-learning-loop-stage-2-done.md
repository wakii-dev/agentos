# kb-learning-loop — Stage 2 done (2026-10-29)

Per-agent detail: `-stage-2-{diag,retrieval,answer,redact-recall}.md`.

## Delivered

**R-1 / R-2 backend (diag)**
- New columns `kb_unanswered.diagnosis`, `diagnosis_group` and `diagnosis_version` (migration `kb_unanswered_diagnosis`).
- The diagnosis is persisted in `refuse`.
- Grouping rules are data (`kb_unanswered_groups.fixture.json`).
- API: `GET /kb/unanswered/groups` and `GET /kb/unanswered/{id}/diagnosis`, plus a `?group=` filter.
- Metrics added; TD-2290 closed.
- **R-2 agreement: 85/114 (74.6%), below the 85% target.** The structural groups agree 58/59. The miss is in the composer/ranking/gap/vague groups, which need a term-coverage trace feature (stage 3a).

**R-8 retrieval**
- Lexical rank uses cover density per character (floor 100; PG 16.4 docs verified).
- Unaccented questions are re-spelt for the vector leg.
- A lead-in ending ":" stays with its list or table.
- The follow-up gate checks every admitted passage.
- Bench recall@5: dev 93 → 107/124, held-out 42 → 51/68. Leaks, held-out: 40 → 30.

**R-10 / R-11 answer**
- A lead-in inherits the citation of what it introduces, or is dropped.
- Table figures are checked against their row and column.
- Partial-answer contract (`[[THIEU:…]]`), checked deterministically.
- Vague questions get topic options instead of a refusal.

**R-9b redaction recall**
- New `redactor_patterns.py` and `.json`.
- Independent held-out set: **0/46 + 0/33 leaks in both modes** (before: regex 22 + 11, NER 14 + 6). Keep floors pinned.
- Permanent test `test_redaction_heldout.py`.

**Orchestrator**
- Fixed `test_kb_golden_sanitise::test_residual_identifier_fails_closed` to keep testing the residual branch (it disables the new recognisers in-test; the assertion is unchanged).
- Ledgered TD-2291..2285.

## Exit gate (orchestrator)

- ruff clean; no file over budget.
- `pytest test_kb_*.py test_faq_clean.py test_redact*.py test_guard*.py -n 4`: **6736 passed, 5 failed**. The 5 failures are the same pre-existing set as stage 1.

## Open for stage 3

- T-3 regression set + nightly replay.
- R-2 term-coverage feature.
- UI: unanswered groups/trace + mark-as-case, conflict reconcile review, health on Dashboard AI, content-gap view (R-5) via `?group=content_gap` + department.
- User guides VN/EN, tracker.
- Backfills to run on CI after deploy:
  - `tenant_vocabulary` backfill;
  - `kb_reingest` re-chunk, dry-run first;
  - the conflict reconcile plan.
