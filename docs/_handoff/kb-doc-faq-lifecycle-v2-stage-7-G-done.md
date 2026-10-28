# kb-doc-faq-lifecycle v2 — Stage S7 · Agent G · exit-gate reds fixed

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 · rules §13.3 · branch `feat/kb-doc-faq-lifecycle`,
> worktree `tmp/wt-kb-lifecycle`. **Not committed.** Only test files changed; **no production code changed**.

## Files changed
| File | Change |
|---|---|
| `services/tests/_kb_doc_fixtures.py` | `today()` = `business_date.business_today(conn)` (was `SELECT CURRENT_DATE`) |
| `services/tests/test_kb_faq_lifecycle_invariant.py` | `TestOneClock`: liveness test now compares with the business date and is pinned hour-independent; new `test_the_suites_today_is_the_business_date_not_current_date` (709 LOC ≤ 800) |
| `services/tests/test_faq_clean.py` | `_ingest` files the doc under the HR category (`_kb_faq_support.file_under_hr`); `_release` passes `as_hr(stage.role)` claims |
| `services/tests/test_kb_answer_cascade.py` | `_turn(..., turn_id=None)` pass-through; FAQ-hit test pins `turn_id` and asserts the exact frame (800 LOC = budget) |

## Group A — one clock (8 tests)
- **Failure:** at 04:56 +07 (= 21:56 UTC the day before), 8 lifecycle tests built windows on 2026-10-27 while the code decided on 2026-10-28. Example: `assert 'cut_over' == 'deferred'`. A replacement with `effective_from = today()+1` was already effective for the code, so it cut over.
- **Root cause (test layer, not production):** production has ONE clock: `knowledge/business_date.py` (`BUSINESS_DATE_SQL` = `(now() AT TIME ZONE <daily_job_timezone>)::date`, and `business_today(conn)`). Review pass 1 decision 2 introduced it in 08ff800c. `faq_lifecycle._db_today` (faq_lifecycle.py:317) and the serving SQL already use it. Two test-side copies were not moved over:
  - `services/tests/_kb_doc_fixtures.py:55` `today()` still ran `SELECT CURRENT_DATE`, the PG session's UTC date.
  - `test_kb_faq_lifecycle_invariant.py::TestOneClock` still asserted `== CURRENT_DATE`.
  - Every suite that imports `today` (lifecycle, replacement, admin filters, review fixes, wiring, job, reads, warnings, v2 documents, actions matrix, lifecycle api) used the wrong clock.
- **Why the design allowed it / why yesterday missed it:** the test helper re-implemented the clock instead of importing the canonical one. Business date and `CURRENT_DATE` agree from 07:00 to 24:00 VN. They disagree only from 00:00 to 07:00, and every earlier run happened in that agreeing window. No test pinned the split.
- **Fix (once, generic):** the fixture `today()` now calls the same helper as production. The one-clock test now compares with `BUSINESS_DATE_SQL`.
- **Production grep:** no lifecycle path reads `date.today()` or `CURRENT_DATE` (`grep` over `knowledge/`, `activities/`, `api/`). `faq_gate.verify_source_live` without `today=` falls back to `business_today()` (the process clock in the business zone). Every lifecycle caller passes `today=`, and the invariant test guards that.
- **Red-when-reverted tests (hour-independent):**
  - `TestOneClock::test_the_liveness_decision_reads_the_database_clock`. Setup: session `SET TIME ZONE 'Etc/GMT+12'` (UTC-12), business zone setting `Etc/GMT-14` (UTC+14), and the process clock monkeypatched 2 days ahead (`business_date.datetime`). The two zones are 26 h apart, so the clocks never agree at any hour. Verified red with `_db_today` reverted to `SELECT CURRENT_DATE` (R1) and to `business_today()` without a connection, i.e. the process clock (R2).
  - `TestOneClock::test_the_suites_today_is_the_business_date_not_current_date` pins the business zone to whichever of UTC+14 or UTC-12 is not on the session's date right now. Verified red with the fixture reverted to `SELECT CURRENT_DATE` (R3).
- **Finding (business date):** the right business date is "the DB clock in Asia/Ho_Chi_Minh". That is already the canonical path: BR-08, spec §Reviewer Log review pass 1 (2), §SLA business days, and `business_date.DEFAULT_TIMEZONE` plus the platform setting `daily_job_timezone`. The DB session timezone was **not** changed and needs no change. `CURRENT_DATE` must not be used by any lifecycle code or test.
- **`test_kb_lifecycle_job::test_running_the_job_twice…`** belongs to this group (the job ran on fixture `today()` = UTC date). It is green after the fixture fix.

## Group B
1. **`test_faq_clean.py` ×5: `DepartmentDenied`.**
   - Root cause: the R-25/D-17 change in S6/S7 (no "by role alone" branch; `department_access.token_claims` refuses a plain role list). The suite's `_ingest` filed the document under no category, and `_release` passed `roles=(stage.role,)`.
   - Fix: the wrong side was the test. It now uses the canonical runtime-level helpers `_kb_faq_support.file_under_hr` and `as_hr`, as `test_kb_faq_approval.py` does. `department_access` was not touched.
   - Red-when-reverted: the 5 tests themselves (the 04:41 gate shows them red without the fix).
2. **`test_kb_lifecycle_reads.py::test_history_has_revisions_and_journal_lines`: `TypeError … plain role list`.**
   - Not reproduced. The trace is in `scratchpad/out_chunk_a2.txt` from **2026-10-27 16:36**, when line 166 passed a role list. The test now passes `claims(AUTHOR, "kb.author")` (fixed by an S7 agent at 22:21).
   - The 04:41 gate output (`out_chunk_aa*.txt`) does not list it; `s7_fails.txt` merged in stale results. It is green in its file and in chunk aac. No change needed.
3. **`test_kb_answer_cascade.py::test_faq_hit_answers_verbatim_without_llm`: `'Tím' in 'Văn bản của nhà mình…'`.**
   - Root cause: a latent ~3.7% flake (111/3000 turn ids), **not** caused by S7-C. `kb_persona` and the test are unchanged since the v2 port (`30d2dfaf`). The frame is `_pick(sha256(turn_id))`, `turn_id` is a random `store.new_id("kbt")`, and the opener "Văn bản của nhà mình ghi thế này nha:" plus the empty closer carry no "Tím".
   - Fix: pin `turn_id` and assert the exact frame, `reply == persona.wrap_reply(answer, turn_id=…, question=…)`. This is stronger than before and keeps the name check. Persona copy is untouched (§4.7).
   - Reproduction: forcing `turn_id="kbt_000016"` gives exactly the reported `assert 'Tím' in 'Văn bản của nhà mình ghi thế này nha:\n\n…'`.
   - The S7 gate (04:41) did not list this test either; it came from an earlier run.
4. **`test_kb_lifecycle_job.py::test_running_the_job_twice…`:** part of Group A, see above.

## Before / after
| Run | Before | After |
|---|---|---|
| Reported A+B ids (subset run) | 14 failed / 97 passed | — |
| All A+B test files (10 files) | — | **302 passed, 0 failed** (run twice: 301 → 302 after the added test) |
| `test_kb_answer_cascade.py` + TD-2164 alone | — | 32 passed (TD-2164 green alone ⇒ still only order-dependent) |
| Gate chunk aaa | 6 failed (faq_clean ×5, guard[intent]) | 1 failed / 1595 passed: `test_guard_surfaces[intent]` (TD-2168) |
| Gate chunk aab | — | 0 failed / 2040 passed / 4 skipped |
| Gate chunk aac | many (Group A, openapi ×2, TD-2164) | 1 failed / 1904 passed: TD-2164 |
| Gate chunk aad | — | 2 failed / 1337 passed / 2 skipped: `test_sot_guard`, `test_teams_session_store_dsn_guard` (TD-2170) |

Only known-not-yours reds remain. The `test_kb_openapi_route_coverage` ×2 tests are now green (S8 progress).

## Gates
- ruff: clean on the 4 changed files.
- `lint-guardrails.sh --staged` against a throwaway index copy (`GIT_INDEX_FILE`; the real index is untouched): ALL CLEAN.
- Sizes: fixtures 269, invariant 709, faq_clean 619, cascade 800 (test budget 800).

## Open items
- `faq_gate.verify_source_live(doc)` without `today=` still falls back to the process clock in the business zone. It is correct in zone but is a second source. Consider making `today` required (needs a caller sweep); not done (out of scope). Ledger candidate P3.
- The orchestrator's `s7_fails.txt` mixed results from different runs. Build the next gate list only from that run's own `out_chunk_*`.
