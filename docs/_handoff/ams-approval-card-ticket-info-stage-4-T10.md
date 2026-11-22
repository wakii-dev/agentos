# ams-approval-card-ticket-info — stage 4, T-10 (pack-scan test)

Worktree `tmp/wt-2310`, branch `feat/2310-ams-approval-card-ticket-info`. Not committed.
Only new file: `services/tests/test_ams_approval_title_rules.py` (20 test cases, 8 test functions).

## Tests
- `test_scan_covers_at_least_46_ams_approval_steps` — actual count today: **46** (assert `>= 46`).
- `test_effective_title_never_references_the_ticket_key_or_summary` — effective title = `payload.title` else `approval_ticket.default_title(step)`; for workflows with a ticket-key input, no `${…}` body may use `issue_key`/`ticket_key`/`ticket` or `<jira_get_issue step>.summary|key` (step ids found via `skill_ref.skill_id` ending `jira_get_issue` / `tool`).
- `test_every_ams_approval_workflow_declares_a_known_ticket_key_input` — input name within `TICKET_KEY_INPUTS` (root of `ticket.key` = `ticket` counts, W1-01); exception list `{wf_ams_w1_03}` (scheduled stale scan, no inputs; commented); also fails if an exception goes stale.
- `test_default_title_of_every_ams_approval_step_is_clean` — no `${`, no "Lấy duyệt:", ≤120.
- `test_w1_02_run_titles_evaluated_hold_no_ticket_key` (x4) — `expr_engine.evaluate` of s00 `run_mode`/`card_title`/`card_title_run`, no "TADS-1", has `[AUTO|MANUAL ASSIGN]`.
- `test_d7_target_titles_are_exact` (x7) — the 7 D-7 titles (W1-02 s05/s05c as the `card_title_run` ref; s05t, s05a, INC-15.1, SR-10.1, access_grant literal).
- `test_r9_w1_02_ticket_view_carries_the_description` (x4); `test_r9_w1_03_ticket_view_is_a_key_set_without_description`.

## Gate
- `pytest --noconftest -p no:cacheprovider -o addopts="" services/tests/test_ams_approval_title_rules.py -q --timeout 60` → **20 passed**; `ruff check` clean.
- Red when reverted: patched `Path.read_text` in a scratch run (deleted afterwards) to give `wf_ams_sr_10_1/s01_select_systems` the old `[${issue_key}] …` title → **2 failed, 18 passed** (`test_effective_title_never_references…` listing `wf_ams_sr_10_1 / s01_select_systems / ['issue_key']`, and the D-7 exact-title case). A first attempt that edited the pack bytes directly was restored byte-for-byte (hash equal, `git diff --stat` of the W6 pack still 6+/5-, the old title not present).
- No pack file changed by this task; scratch files removed.

## Notes
- Pack versions are not pinned here (other tests do); wf_ams_inc_15_1 is 1.11.3 per T-8/T-9 handoff.
