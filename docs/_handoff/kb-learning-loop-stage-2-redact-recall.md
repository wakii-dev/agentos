# kb-learning-loop — stage 2 · redact-recall (R-9b) — done

> Agent: redact-recall · Spec: `docs/specs/kb-learning-loop.html` R-9b · 2026-10-29 · no commit

## What changed

| File | Change |
|---|---|
| `services/runtime/ai/redactor_patterns.py` (new, 244) | Deterministic recognisers: `EMAIL_ADDRESS`, `PHONE_NUMBER` (VN mobile/landline, any grouping, `+84`, `(0xx)`), `EMPLOYEE_ID`, contextual `ACCOUNT`/`NATID`/`TAXID`/`PASSPORT`, ALL-CAPS and lower-case `NAME`; `resolve_overlaps` |
| `services/runtime/ai/redactor_patterns.json` (new) | Business vocabulary as data: employee-code prefixes, role mailboxes, context keywords + window, middle-name markers, blocker pairs, stopwords. Missing/corrupt ⇒ raise |
| `services/runtime/ai/redactor.py` (500 → 465) | `_find_identities` appends `find_pattern_identities(...)` and returns `resolve_overlaps(...)`. The place/religion allowlist block moved out (re-exported) |
| `services/runtime/ai/redactor_entities.py` (202 → 245) | Now hosts `_fold_ascii`, `_PLACE_RELIGION_ALLOW`, `_is_place_or_religion` (moved verbatim) |
| `services/tests/test_redaction_heldout.py` (new) | Permanent scorer of `fixtures/redaction_heldout` in regex and NER mode, PG gazetteer seeded, vocabulary per case |
| `services/tests/test_redactor_patterns.py` (new) | Per-family positives + negatives, overlap, `assert_no_leak`, data file fail-loud |
| `docs/specs/kb-learning-loop.html` | 4 Autonomous Decisions rows (R-9b) |

Not touched: `redactor_hr.py`, `redactor_ner.py`, `chat_turn_redaction.py`, the held-out fixture.

## Design

- **Harness component:** Security (redaction before the model). NER stays as layer 2, fail-closed unchanged (`ner_required` path untouched).
- **One rule set:** everything enters through `redactor._find_identities`, so `_mask_identities`, `Redactor.assert_no_leak` and the golden sanitiser (`eval/kb_golden_sanitise`, which calls `_find_identities`) all see the same findings.
- **Template:** `redactor_entities.py` + its JSON data file (same load/fail-loud shape).
- **Exemptions:** the new NAME shapes use the same exemptions as the Title-Case NAME (`_is_place_or_religion` + tenant gazetteer/vocabulary `allows`). Numbers/emails never consult the allowlist.
- **Links:** names read the link-blanked view; a phone inside a declared-host link stays (category `PHONE_NUMBER`, same as NER, so `in_declared_link` applies).
- Autonomous decisions are in the spec (phone shape, contextual window, caps/lower name rules, accent-exact blockers, role mailbox).

## Held-out score (independent set, never edited)

| Mode | Category | must_mask leaked before → after | must_keep kept before → after |
|---|---|---|---|
| regex | real_pii | 22/46 → **0/46** | 46/46 → 46/46 |
| regex | hard_mixed | 11/33 → **0/33** | 13/35 → 13/35 |
| regex | non_pii_in_vocabulary | — | 15/26 → 15/26 |
| regex | non_pii_not_in_vocabulary | — | 14/27 → 14/27 |
| ner | real_pii | 14/46 → **0/46** | 46/46 → 46/46 |
| ner | hard_mixed | 6/33 → **0/33** | 12/35 → 12/35 |
| ner | non_pii_in_vocabulary | — | 15/26 → 15/26 |
| ner | non_pii_not_in_vocabulary | — | 14/27 → 14/27 |

"Before" = this branch with R-9, without R-9b (matches the orchestrator's numbers). The floors are pinned in `KEEP_FLOOR` of the test.

## Exit gate evidence

- New tests: `test_redactor_patterns.py` + `test_redaction_heldout.py` green (NER mode ran, presidio + `en_core_web_sm` present in the venv).
- Red-on-revert (scratch pytest plugin disabling one family at a time, run on those two files): phone 13 failed · email 6 · employee 7 · contextual 9 · caps 4 · lower 6 · overlaps 1 · whole wiring 31. Baseline 58 passed.
- All 142 test files that mention "redact" + new files, `-n 4`: 4 failed / 3252 passed — none from this change:
  - `test_config_sot_p5_clean` / `test_sot_guard::test_no_raw_os_environ…`: raw `os.environ` in `eval/kb_faq_golden_run.py:341`, `eval/kb_faq_golden_build.py:245` (files not modified in the worktree).
  - `test_dataset_read::test_dataset_source_skill_type_is_ingest_l3` (registry order under xdist) and `test_dataset_persist::test_concurrent_first_write_is_serialized` (passed alone): flaky/ordering.
- `pytest services/tests/test_kb_*.py -n 4`: 7 failed / 6201 passed. Known: `openapi_route_coverage` ×2, `TestOneClock`. Others:
  - `test_kb_golden_sanitise::test_role_mailbox_and_amounts_are_kept` — caused by this change, **fixed** (role mailboxes are data in `redactor_patterns.json`).
  - `test_kb_golden_sanitise::test_residual_identifier_fails_closed` — **caused by this change, needs the orchestrator** (test file not mine). The test turns off the sanitiser's extra rules and expects the platform redactor to MISS `+84 912 345 678` so the residual check raises. The redactor now masks it, so nothing is residual. The fail-closed property is intact; the fixture value is no longer residual. Suggested fix: in that test also add `monkeypatch.setattr("services.runtime.ai.redactor.find_pattern_identities", lambda *a, **k: [])` (the residual scan uses the sanitiser's own `_PHONE_RE` via `_extra_findings`, so it still raises).
  - `test_kb_ingest_retrieve::TestKnowledgeSearchTool::test_handler_ignores_identity_in_input` and `test_kb_retrieval_bench::test_every_gold_needle…[]` — **not from this change**: they still fail with `redactor.find_pattern_identities` disabled. They match the retrieval work in progress (`knowledge/retrieve.py`, `hybrid.py`, `fixtures/kb_retrieval_bench/*` modified by another agent).
- Ruff: clean on all my files. Budgets: redactor 465, redactor_patterns 244, redactor_entities 245, tests 175/141.
- `bash scripts/secret-scan.sh` on my files: BLOCK=0 WARN=0 (INFO only: synthetic zero-padded phones in tests).

## Residual risk / for the orchestrator

- Lower-case names without `văn`/`thị` ("trần minh tuấn") and caps names on an all-caps line still pass the regex layer (NER may catch some).
- Lower-case pair typed without diacritics never blocks (masks): "ngay mai thi truong" loses "mai thi truong". Safe direction.
- `hr*`/`finance*` ingest namespaces redact documents: phones/emails/accounts in those documents are now masked by the regex layer too (NER already masked phones/emails when on). Role mailboxes stay.
- Candidate ledger row (DRY): `eval/kb_golden_sanitise.py` keeps its own `_EMAIL_RE`/`_PHONE_RE`/`_CMND_RE`/`_EMPCODE_RE`/`ROLE_MAILBOX_LOCALS`; they could read `redactor_patterns` instead.
- Tracker / spec §Tasks / TECHDEBT left for the orchestrator.
