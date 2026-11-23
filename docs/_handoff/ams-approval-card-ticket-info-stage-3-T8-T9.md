# ams-approval-card-ticket-info — stage 3 T-8 / T-9 (packs W2, W6)

Worktree `tmp/wt-2310`, branch `feat/2310-ams-approval-card-ticket-info`. Not committed. Files use CRLF; preserved.

## Current state read (differs from the spec's older measurement)
- W2 `wf_ams_inc_15_1`: pack version is **1.11.2** (spec said 1.10.1). Title was `[MANUAL][${issue_key}] Ticket không khớp use case INC-15.1 — tiếp tục hay dừng`.
- W6 titles carried a suffix ` — ticket ${issue_key || 'xin qua chat'}`. Versions matched the spec (1.0.0, 1.26.1).

## Edits
| File | Change |
|---|---|
| `packs/ams-w2-order-payment-investigation.json` | `ib_use_case_approval` title → `[MANUAL] Ticket không khớp use case INC-15.1 — tiếp tục hay dừng`; `wf_ams_inc_15_1` 1.11.2 → **1.11.3**; 1 `_comment[]` line |
| `packs/authoring/blocks/ams_ticket_intake.json` | same title with `{{use_case}}`; `[${issue_key}]` removed |
| `packs/ams-w6-access-config-admin.json` | `wf_ams_access_grant/s03_approval` → `Cấp quyền ${system} cho tài khoản ${username}` (1.0.0 → **1.0.1**); `wf_ams_sr_10_1/s01_select_systems` → `Chọn hệ thống cần cấp cho ${username}` (1.26.1 → **1.26.2**); 1 `_comment[]` line |
| `packs/authoring/ams-w6-access-config-admin.json` | same two titles and versions (overlay versions were equal to the pack's); 1 `_comment[]` line |

`pack_version` unchanged in all packs.

## Shared block check
`ams_ticket_intake` is included only by `wf_ams_inc_15_1` (W2 authoring overlay, one `include_blocks` entry; the built pack holds the single expanded copy). `ams-w1-ticket-coordination.json` and `library-ams-intake.json` only mention the name in `_comment` text, so no other workflow changes. Only one "Ticket không khớp use case" title exists in the W2 pack.

## Not changed / notes
- `packs/authoring/ams-w2-order-payment-investigation.json`: contains no title string; its `wf_ams_inc_15_1` version is 1.11.0 (already behind the pack's 1.11.2 before this work), left alone. A rebuild from the overlay would lag the pack's version; this drift predates this task.
- No test pins the old titles (grep under `services/tests`; the only related pin is `test_s3_w6_golden.py:541` `startswith("Cấp quyền jira cho tài khoản 90002")`).

## Verification
- JSON valid for all 4 files (`json.load`).
- `git diff --stat`: W2 pack 7 lines, W6 pack 11, W6 authoring 11, block 2 (W1 pack diff belongs to the other agent).
- `pytest --noconftest ... test_s3_w6_golden.py -k test_sr10_the_card_names_requester_grantee_request_and_the_suggestions_with_their_role` → 1 passed (6.7 s), line 541 holds.
- The whole `test_s3_w6_golden.py` file did not finish within the 120 s tool timeout (not a failure; not rerun in full). `test_demo_pack_boot_seed.py` not run (needs PG/EKS).
