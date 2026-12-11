# kb-chat-answer-integrity — stage 3 done (T-6, R-5, #3107)

OQ-1 was decided by B on 11/12: do it. Branch `feat/3107-kb-chat-answer-integrity` (from origin/ci), not committed.

## Files
- `services/runtime/intent/stage_a_decide.py` (432 → 461 LOC): new `kb_lead(question, ranked, margin)`, the mirror of `effectful_rival`; `resolve()` calls it after `_mood_label` / `_command_target` and before `policy_to_kb`; exported in `__all__`.
- `services/tests/test_intent_r8_kb_golden.py` (331 → 390 LOC): 5 new tests (6 cases) at the end of the file.
- `docs/specs/kb-chat-answer-integrity.html`: Changelog Rev 2, R-5, a §Design row, the trade-off and an Autonomous Decision, T-6 ⬜, OQ-1 marked decided.

## Rule (R-5)
The rule applies only when all of these hold:
- The turn is question-shaped: it ends with "?" (after `rstrip`), or `asks_about(question)` reads it as a question. `asks_about` already handles a WH word inside a request, so "rà hộ t xem hóa đơn … có cái nào sai" stays a request.
- In `ranked` (the scores before the request-mood demotion), `ranked[0]` is a `kb:*` label.
- That label's score minus the best effectful score (`workflow:`/`skill:`/`action:`) is at least `settings.effectful_margin`. At least one effectful label must be present.
- After the demotion, the best label is not that KB label. Otherwise the old branches already pick the KB, and their `reason` stays the same.

When it applies, the turn goes to `_to_kb(ranked, …, "kb_lead_question")`: a route to that `kb:*` label if `best >= tau_route`, otherwise a fallback to `kb:default`. The tier setting does not matter: it applies with the tier on or off.

There is no new config key. It reuses `IntentSettings.effectful_margin` (default 0.02, tenant key `intent.effectful_margin`).

Trade-off, already in the spec: a polite request that ends with "?" and whose KB reading leads every run by at least the margin gets a KB answer, not a clarify. This is the R-7 loosening B accepted. It can never start a run.

## Tests (local, /tmp/agentos-venv python 3.11, `--noconftest`)
- `test_intent_r8_kb_golden.py`: 123 passed, 1 skipped.
- With the R-5 call disabled, the 2 cases of `test_a_question_whose_kb_reading_leads_every_run_goes_to_the_kb` fail (tier off and tier on).
- Other files that call resolve, same results with and without R-5:
  - `test_intent_router_decide` 19/19 · `test_intent_router_rfix` 12/12 · `test_intent_code_prefix` 13/13 · `test_intent_ticket_ref` 31/31 · `test_intent_golden_fixture` 34/34 · `test_kb_chat_intent_access` 31/31.
  - `test_intent_router_r2b` 45 passed + 1 failed (`AGENTOS_DB_URL` missing; it also fails without R-5).
  - `test_intent_router_golden` 8 passed + 1 failed (`test_the_factory_scenario_is_the_packs_text`; it also fails without R-5) + PG errors.
- ruff (uvx) is clean; `py_compile` OK.

## Not run
These need PG or the baked embedder and must run on EKS:
- `test_intent_router_golden.py`, `test_intent_chat_golden.py`, `test_intent_chat_kinds.py`, `test_intent_grounding.py` (pinned-choice tests), `test_intent_examples_seed.py`.
- These may change: golden turns that end with "?", carry a request marker, and where a `kb:*` label leads every run by ≥ 0.02 before the demotion (they become a KB route, reason `kb_lead_question`). The hand-written `resolve()` tests did not change.

E2E through `/bff/api/kb/chat` on dev EKS has not been run.

## Next
- EKS pytest on the files above; compare the failing list with origin/ci.
- Deploy, then E2E: a "?" question with a request marker gets a KB answer, and "em muốn xin nghỉ phép 2 ngày" still goes to the workflow.
- Mark T-6 ✅ with that evidence.

## Orchestrator patch (2026-12-11)
kb_lead returns None when mood.has_request_marker(question): a polite request ending in "?" ("cho em xin nghỉ phép 2 ngày được không?") keeps the R-7 reading. Main R-5 case is now "Làm sao để đăng ký nghỉ phép năm?" (work verb, no marker). New test test_a_polite_request_ending_with_a_question_mark_keeps_the_demotion. Local: test_intent_r8_kb_golden.py 124 passed, 1 skipped.
