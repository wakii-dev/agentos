# ams-w1-auto-access-monitor — #1945 done (W1-02 fixes from TADS-66630 on CI)

Spec: `docs/specs/ams-w1-auto-access-monitor.html` R-16 / T-18. Branch `fix/1945-ams-w1-auto-access-monitor`. Not committed.

## Files changed
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` — W1-02 1.8.1 → **1.9.0**, W1-01 1.21.0 → **1.22.0** (edited in the finished pack, like #1939/#1942; the authoring overlay was already behind it before this change — `test_the_finished_pack_is_the_draft_plus_the_overlay` is red on `origin/ci` too).
- `services/tests/_golden_fake_engine.py` — `_bind`: step outputs are flattened into the run vars with `setdefault`, the same way `workflow.py` / `Executor` do it.
- `services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl` — 6 new cases.
- `services/tests/test_s1_w1_pack.py` — `test_w1_02_fields_only_card_title_and_inputs_read_before_the_ticket`.
- `docs/specs/ams-w1-auto-access-monitor.html` — Changelog, R-16, T-18.

## Contract / shape
- W1-02 new optional input `fields_only` (boolean, advanced, `handoff_only`). Only W1-01 `s07e_fields_handoff` sends it (`true`). All 29 workflows that hand off to W1-02 still pass `check_declared_inputs` (the test checks every pack).
- New first step `s00_run_inputs` (column_derive): `assignee_in`, `duedate_in`, `labels_in`, `fields_only_run`, `run_mode` (AUTO when `_handoff.parent_run_id` or `_trigger.kind` is set, MANUAL otherwise) and `card_title`.
- `s04_narrative` and `s06b_jira_add_comment` have the guard `not s00_run_inputs.rows_derived.0.fields_only_run`. `s05_approval.payload.title = ${s00_run_inputs.rows_derived.0.card_title}`, and the summary stays the card body.
- `s02e_transform` now reads assignee / duedate / labels from `s00`; nothing else in it changed, so the narrative gets the same columns as before. A new step `s02f_assignee_line` runs after `s02e`. It derives `assignee_written` (= `s02e.fields.assignee.name`) and `assignee_source` (team role / "do quy trình chuyển giao chỉ định" / masterdata role). Both are null when empty, so the `||` fallback in the comment template still applies. The comment line "Người phụ trách" uses them. In `test_ams_w1_access_confirmation.py` the W1-01 version pin moves from 1.21.0 to 1.22.0.

## Root cause: due date 2025-06-05
- **Failure:** the W1-02 comment showed "Hạn xử lý: 2025-06-05" for a ticket created 2026-11-09.
- **Root:** the real engines flatten each step's output keys into the run vars with `setdefault` (`workflow.py` ~l.1633, `executor.py` ~l.372). When nobody passes a `duedate` input, `${duedate || ''}` in `s02e` reads `s02a_jira_get_issue.duedate`, which is the due date already on the Jira ticket. That value then overrides the priority rule. `assignee` and `labels` have the same problem: an unpassed assignee picked up the ticket's current Jira assignee.
- **Why tests missed it:** the golden fake engine did not flatten step outputs.
- **Fix:** the pack reads its inputs in `s00`, before any step output exists. The fake engine now flattens like the real engines. The case `stale_jira_duedate_and_assignee_not_reused` gives 2025-06-05 on the old pack and 2026-11-25 on the new one.

## "1. Confirm" vs the To-Do status category (report only, nothing changed)
The W1-01 trigger query has `statusCategory = "To Do"`. W1-04 scans `status in ("1. Confirm", …)` as work already handed on. If Jira maps "1. Confirm" to the In Progress category, then once W1-02 runs `s07c` the ticket leaves the W1-01 scan, and an ask-back answered later is never re-checked by W1-01. Which category "1. Confirm" belongs to is Jira configuration and is not checked here; it needs to be read on Jira. On the fields-only path W1-02 still runs `s07a`–`s07c` (kept unchanged on purpose).

## Verification
- `check_pack_versions --base origin/ci` passes (rc=0). py_compile passes.
- Goldens: W1-02 strict 1.0, with the 6 new cases, all red on the old pack. W1-01 strict 1.0.
- Scope: the 49 test files that use the golden engine plus the 5 named in the task, run with `-n 8`. The FAILED/ERROR list is identical to the `origin/ci` baseline (196 failed and 24 errors, all pre-existing on both). Passed: 993 vs 992; the extra pass is the new test. `lint-guardrails.sh` exits 0 with no BLOCKED.
