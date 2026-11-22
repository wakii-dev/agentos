# ams-approval-card-ticket-info — stage 3, T-7 (pack W1) handoff

Branch feat/2310-ams-approval-card-ticket-info. Nothing committed.

## Pack edits (`services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json`, CRLF kept, diff ~71 lines)
Current pack matched the spec (W1-02 1.29.1, W1-03 1.10.4); no intent-changing mismatch.
- wf_ams_w1_02 1.29.1 -> **1.30.0**
  - `s00_run_inputs`: `card_title` / `card_title_run` no longer include `cell_text(col['issue_key'])` -> "[AUTO|MANUAL ASSIGN] Gắn trường monitor và chuyển team dự án (bước 5)" / "… Gắn PL theo kết luận và …".
  - Step `s02g_card_title` removed. `s05_approval` and `s05c_conclusion_approval`: `payload.title = ${s00_run_inputs.rows_derived.0.card_title_run}`; depends_on `s02g_card_title` -> `s00_run_inputs` (same position). No other step referenced s02g.
  - `s05t_confirm_approval.payload.title` = "Kéo ticket sang 1. Confirm (đã có xác nhận của TBP)"; `s05a_assign_approval.payload.title` = "Gắn Assignee = Monitor cho ticket".
  - All 4 `ticket_view` blocks gain `"description": "${s02a_jira_get_issue.description?}"`.
- wf_ams_w1_03 1.10.4 -> **1.10.5**: `s04_approval.payload.ticket_view = {"issue_keys": "${s03_stale.stale.*.key}"}` (the step had no ticket_view; title unchanged).
- `pack_version` stays 0.1.0. Two `_comment[]` lines appended (#2310, 2026-11-20).

## Overlay (`packs/authoring/ams-w1-ticket-coordination.json`)
Holds none of the titles / ticket_view / s02g. Only change: wf_ams_w1_02 version 1.29.1 -> 1.30.0 (test_ams_2317 pins overlay == pack) + one `_comment` line. Overlay W1-03 is 1.10.0 (already behind the pack's 1.10.4), left alone.

## Tests / golden
- Deleted `test_ams_2145_card_title_summary.py`; new `test_ams_w1_02_card_title.py` (no s02g; title refs of s05/s05c; evaluates s00 card_title/card_title_run with expr_engine for TADS-1, AUTO/MANUAL x conclusion on/off: no key, has mode tag; s05t/s05a titles; description in 4 ticket_views).
- Updated: test_ams_w1_02_ticket_view (TICKET_KEYS + description, title ref), test_ams_w1_02_conclusion_approval (title ref, version 1.30.0, no key), test_ams_w1_monitor_reassign (s00 var instead of s02g), test_s1_w1_pack (title ref), test_ams_sr10_status_flow (s05t title, version).
- Version pins 1.29.1 -> 1.30.0 also in test_2259_w1_pack, test_ams_2054_inc031_followups, test_ams_2317_w1_02_no_team, test_s1_w1_02_pic_evidence (outside the given list, forced by the bump).
- Golden `wf_ams_w1_02.jsonl` (6 expectations) and `wf_ams_w1_02_broken.jsonl` (1): `[AUTO|MANUAL ASSIGN][TADS-n]` -> `[… ASSIGN]`. Not replayed (needs PG/EKS).

## Gate
- Both JSON files load. `git grep s02g_card_title -- services` -> only the two #2310 `_comment` lines and one negative assert.
- Pure run (--noconftest): 313 passed, 10 failed across the 11 files (incl. test_demo_pack_boot_seed.py: passed).
- Failures NOT caused by T-7 (verified by reading; baseline worktree run hung on PG so not re-measured): test_no_write_step_consumes_ticket_view (s05t/s05a/s05c already had ticket_view); test_s1_w1_pack lint handoff / generator_structure / monitor_and_field_tables (INC-13.1 data) ; test_s1_w1_02_pic_evidence finisher test (draft is stale vs finished pack, structure diff identical before/after); sr10 `test_w1_02_transition_only…` (s05t has no `monitor`, pre-existing); `test_sr_10_1_hands…` expects W6 1.26.1/1.0.0 but W6 pack (other agent) is now 1.26.2/1.0.1.
- Needs PG (not run): `test_s1_w1_pack::test_golden_passes_offline[wf_ams_w1_03]` (run.status failed without DB) and other golden replays.

## Notes
- I created and removed a temp worktree tmp/wt-2310-base and killed python processes started in the last minutes while its PG-hanging tests ran; another agent's local pytest could have been among them.