# ams-inc-15-1-aegis Draft 5 — stage 1b (T-20, pack) done (offline, not committed)

Spec: `docs/specs/ams-inc-15-1-aegis.html` R-24, OQ-7/8/9 · Issue #2218 · branch `fix/2213-ams-inc-15-1-aegis`
(carries #2213 = INC-15.1 1.5.4, kept working). Engine untouched (pack data + tests only).

## Files changed (this stage)
- `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` — INC-15.1 **1.5.4 → 1.6.0**; server `jira`
  `allow_tools` + `jira_get_user_access`; `_comment` #2218.
- `services/runtime/workforce_seed/packs/drafts/ams-w2-order-payment-investigation.json` — step `s00m_monitor_email` (TODO_AUTHOR
  params) + `s00b.depends_on`, by hand like `s00c` of #2150 (keeps `test_only_author_data_differs_from_the_generator_draft` green).
- `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` — overlay mirror (version, input, s00m
  params, s00b inputs, s01b degrade text, s04e monitor, `_comment`).
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` — W1-01 **1.43.0 → 1.44.0**; table `ams_use_case_fields`
  **1.12.0 → 1.13.0** (+ column `monitor_ams_required`, true only on TADS · INC-15.1); `_comment` #2218 (finished pack only, like #2190).
- Goldens: `wf_ams_inc_15_1.jsonl` (23 cases), `wf_ams_inc_15_1_broken.jsonl` (+ `monitor` input, still rc 1).
- Tests: new `services/tests/test_ams_2218_inc151_monitor_chosen.py` (11); updated `test_ams_2065_inc151_monitor_sso.py`,
  `test_s3_w2_pack.py`, `test_s1_w1_pack.py`, `test_ams_2054_inc031_followups.py`, `test_ams_2190_handoff_version_rsa_403.py`.
- Spec: §Design "Autonomous Decisions (Draft 5, #2218 — T-20)" + T-20 ✅ offline.

## INC-15.1 1.6.0 — contract
- Input `monitor`: `required: true`, not handoff_only / advanced, label "Monitor (AMS)", `pattern ^[A-Za-z0-9._-]{2,64}$`,
  `x-agentos-options-from {"table":"ams_monitors","value":"username","label":"label"}`, pattern-reason + note. Accepted by the
  other agent's `pack_checks.check_option_sources`; `targets.check_declared_inputs` refuses a hand-off without it (checked).
- `s00m_monitor_email` (new): `mcp_jira_jira_get_user_access@1.0.2`, `{username: ${monitor}}`, depends `s00a`.
- `s00b_ticket_facts`: depends `s00m`; rows `{monitor: ${monitor}, monitor_email: ${s00m_monitor_email.email?}, order_code}`;
  `has_monitor` = email found; `lookup[].monitor_email` = chosen Monitor's email (actor_from of all 4 aegis servers, unchanged).
- `s01b_order_facts.degrade_when_skipped`: case/reason name `${monitor}` ("không có email trên tài khoản Jira (hoặc không tìm thấy
  tài khoản)… chọn Monitor khác"); #2213 `unless` kept.
- `s04e_handoff.monitor = ${monitor}`. No step reads `s00a_jira_get_issue.monitor*` any more.

## W1-01 1.44.0 — contract
- `s07d_fields` + `monitor_ams_required` (from the project's fields row, like `monitor_only`); `monitor_reassign` = outside
  `ams_monitors` and (Open group **or** `monitor_ams_required`) ⇒ `monitor ''` ⇒ `s07e` → W1-02, `s07c` skipped with the
  "không thuộc đội AMS" reason; + `handoff_monitor` = username if required else **None**.
- `s07c_action.monitor = ${s07d_fields.rows_derived.0.handoff_monitor || s05a_ask_text.rows_derived.0.monitor_email || s07d_fields.rows_derived.0.monitor || ''}`.
  `None` matters: `executor._lookup` `||` falls through on None only, not ''. Other routes (SR-10.1 approver_from needs the
  email, spec ams-w1-auto-access-monitor R-14) unchanged — deviation from spec table "luôn truyền username", recorded.

## Decisions
- jira_get_user_access 404 = absent / no email ⇒ degraded (resolvable: pick another Monitor); any other error ⇒ step fails, run
  failed (fail-loud). Never another identity.
- Fake engine has no identities: actor asserted through `lookup.monitor_email` (q1), handoff value pinned in test_ams_2218.
- Mock users reused from `tools/mcp_mock/fixtures/jira.json` overrides (90005/90006 email, MauFSO01 no email, 90099 404); mock
  file not touched (tool has no `records`, no error mode).
- No W1-01 golden change needed (all W1 goldens green); routing covered by test_ams_2218 + test_ams_2065 on the real expr engine.

## Golden wf_ams_inc_15_1 (exit 0, 23 cases, 0 red)
a_not_cancelled, b_cancelled_no_voucher_line, c_cancelled_refunded, **q1_ticket_monitor_differs_chosen_signs**,
d_cancelled_not_refunded_no_serial, e_no_phone_anywhere, f_unknown_serial_not_refunded, g_ledger_newer_than_order,
long_ledger_covers_order, typed_phone_refunded, manual_pl_wins_on_not_refunded, window_two_order_rows_middle,
window_order_row_near_top, window_no_order_row_nearest_cancel, **h_monitor_without_jira_email** (replaces h_no_monitor),
**h2_monitor_unknown_on_jira**, e2_phone_on_ticket_only, m1–m4, n1, p1. Every case: `monitor` input + `calls.jira.jira_get_user_access: 1`.
`_broken` rc 1. Revert test (s00b back to the ticket email) ⇒ golden rc 1 (q1, h, h2, c red).

## Tests (offline `--noconftest`)
13 files (W2 golden/pack/inc151_*, 2065, 2218, W1 pack/golden, inc031, monitor_reassign, 2054, 2190, check_pack_versions,
assignee_pl): **352 passed, 5 failed, 2 errors** — failing list identical to a clean `HEAD` worktree:
`test_s1_w1_pack::{test_the_only_lint_finding_is_the_rai_checklist, test_the_pack_keeps_the_generator_structure, test_golden_passes_offline[wf_ams_w1_03]}`,
`test_ams_2065::test_every_aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1` (#2214), `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay` (#2075);
2 ERRORs need PG. Lint findings of W1 identical to HEAD. 9 more neighbour files (2143, 2177, 2055, confirm_gate, 2141,
no_route, s1d/s1c handoff, library defs): failing list = HEAD. No failure from the table source check. ruff clean; secret-scan CLEAN.

## Open / follow-up
- `docs/specs/_tools/dwf-tool-bindings.json` INC-15.1#0 not updated (generator would name the step differently); regenerating
  the draft from the workbook needs it.
- T-21: bind owner PAT for usage `s00m_monitor_email × jira`; E2E 3 entry paths; user guide (form).
