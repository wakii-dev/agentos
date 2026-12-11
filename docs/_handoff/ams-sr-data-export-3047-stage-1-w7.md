# ams-sr-data-export #3047 — Stage 1 (agent B: W7 + mail) done (2026-12-10)

Branch `fix/3047-ams-sr-data-export` (worktree tmp/wt-3047, base origin/ci a8c618510). Nothing committed.
Spec §Tasks T-11 / T-12 not ticked here (orchestrator owns the spec file).

## T-11 (R-26) ✅
- `ams_data_export_asks` 1.1.0 → **1.2.0** (overlay `packs/authoring/ams-w7-data-export.json` + finished pack):
  - confirm_bod: `Nhờ anh/chị {mention} cung cấp thêm confirm của BOD vì yêu cầu xuất data này có dữ liệu cá nhân của khách hàng`
  - confirm_tbp: `Nhờ anh/chị {mention} cung cấp thêm confirm của Trưởng bộ phận cho yêu cầu này`
- `{mention}` mechanism unchanged (ib_decide reply_text). Table change ⇒ SR-06.1 2.4.0→**2.5.0**, SR-07.1 / SR-08.1 2.2.0→**2.3.0**
  (version-only, fragments `_comment` #3047). Goldens wf_ams_sr_0{6,7,8}_1.jsonl texts updated.

## T-12 (R-27, AD-45, AD-46) ✅
a. `activities/mail_flows.py::track_replies` result adds `subject` (whenever stored) and `reply_sender` (= reply["sender"], only when replied).
   Subject was NOT stored before ⇒ new column `mail_pending.subject TEXT` (idempotent `ADD COLUMN IF NOT EXISTS` in
   `migrations/mail_flows.py`), written in `_record_result` from the send payload. Rows sent before the column: no `subject` ⇒ agree degrades to review.
   `mail-worker.json` 1.2.0→**1.3.0**, `wf_mail_test_result` 1.1.0→**1.2.0** (+ optional inputs `reply_sender`, `subject`).
   Result contract now: `request_id, correlation_id, status, sent_at, expires_at` (req) + `reply_ref, received_at, reply_sender, subject` (opt).
b. `wf_ams_sr_data_export_mail_result` 1.0.0→**1.1.0** (fragment + finished pack): inputs + `reply_sender`, `subject`; r04_decide new columns
   `to_account` (fold_text of part before '@'; '' if no '@'), `reason` (r03 body cut at first quoted-header line `>`/`From:`/`Từ:`/
   `-----Original Message-----`/`________`/`On … wrote:`, trimmed, ≤1000 chars), `mail_subject` (trimmed), `team_comment`.
   New outcome `reply-incomplete` (agree w/o to_account|subject, refuse w/o to_account|reason) ⇒ r07 «Cần xử lý» `mail_reply_incomplete`.
   - refuse_body (→ W1-04 reply_body): `Dear anh/chị [~reporter], anh <to> không đồng ý cho yêu cầu xuất dữ liệu của ticket này. Nhờ anh/chị kiểm tra lại thông tin.\nLý do: <reason>`
   - r05_w102 handoff_inputs + `team_comment` = `Dear anh/chị {assignee}, nhờ anh chị xử lý tick này giúp em\nEm đính kèm tiêu đề mail đã được anh <to> approve : <subject>`, `skip_narrative: true`
     (both already declared inputs of wf_ams_w1_02; `{assignee}` substitution is agent A's W1-02 work).
   - W7 pack 1.4.0→**1.5.0**.
c. Golden `wf_ams_sr_data_export_mail_result.jsonl`: replied cases carry sender+subject; a pins team_comment+skip_narrative, b pins reply_body;
   new `h_refuse_sender_missing` ⇒ reply-incomplete (RESULT_CASES in test_ams_2613_golden.py). No `_broken` twin exists for it.
   New `services/tests/test_ams_3047_w7_comments.py` (exact agree/refuse, 5 quote styles, 1000 cap, 5 incomplete cases, asks texts).
   `test_mail_flows.py` +3 (replied ⇒ reply_sender+subject; timeout ⇒ subject only; wf_mail_test_result declares inputs).
d. Version pins updated: test_s1_w7_pack.py, test_ams_2613_w7_flow.py, test_ams_2936_w7_asks.py, test_ams_3007_title_policy.py,
   test_ams_2613_w7_review_fixes.py.
- `scripts/check_pack_versions.py --base origin/ci` on both packs ⇒ exit 0.

## Tests (EKS)
Run `tmp/test-eks/20261210-182222-1466628/`: 12 files (mail_flows, 3047_w7_comments, 2613_golden/w7_flow/w7_review_fixes, 2936, 3007,
s1_w7_pack, s1d_platform, 2102, 3044, pack_sync_plan) ⇒ **413 passed, 3 failed** — all pre-existing:
- `test_ams_2613_w7_flow::test_lint_user_text_is_clean` — same hits (s09_needs_review / r07_needs_review) on origin/ci pack (checked).
- `test_ams_2613_w7_flow::test_the_finished_pack_is_the_finish_…` — finish raises on W1 overlay (`s03r_required_values` not a step of the
  draft) on HEAD; W7 content I changed matches the finish output (remaining diff = pre-existing comment/shop_value drift).
- `test_pack_sync_plan::test_the_manifest_lists_every_shipped_pack_exactly_once` — mail-worker not in manifest, #2785.
The broad `-k` run (timeout at 98 %, 3187 s) was killed by my own timeout; not rerun.

## Not done / notes
- Finished pack edited in parallel with overlay (finish script not runnable because of the W1 overlay error, agent A's area).
- Did not touch ams-w1-ticket-coordination.json or W1 tests.
