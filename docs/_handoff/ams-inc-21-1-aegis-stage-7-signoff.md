# ams-inc-21-1-aegis — Stage 7: AD-7…AD-11 decided, Console T-6 done

> Spec `docs/specs/ams-inc-21-1-aegis.html` (Changelog 2026-11-13 "Chốt AD-7…AD-11", §Design AD table,
> T-6). Follows `ams-inc-21-1-aegis-stage-6-review-fix.md` (merged in !474, #2051).

B delegated the decision ("đề xuất giải pháp hợp lý, thiếu context thì dùng RAI, duyệt quyết định code tiếp").

| AD | Decision | Change |
|---|---|---|
| AD-7 | Boom data age measured against the **ticket creation time**, no run clock | `wf_ams_inc_21_1` 1.2.0: `s03b` carries `ticket_created` = `${s00a_jira_get_issue.created?}`; `s03d` `data_age_hours = dt_hours_between(last_modified, ticket_created)`; `last_modified_text` adds "(trước khi tạo ticket X giờ)" / "(sau khi tạo ticket)". Display only, no branching |
| AD-8 | Keep (no-token case = pack test); real check at T-7 | — |
| AD-9 | Keep the shared W1 keyword rule; T-8 threshold: > 5 % real INC-21.1 tickets wrongly excluded ⇒ open an issue | — |
| AD-10 | Keep Monitor-first | — |
| AD-11 | `ams_team_pic` 1.1.0: FADS `data` → ThaoPTT32, FADS `be_rsa` → VanLTB8 | From FADS history via RAI (boom/hotsale/in bom, Done 2026): `data_updated` fixes (FADS-48617, FADS-48625) by ThaoPTT32; be-rsa release fix FADS-51027 by VanLTB8. AMS changes a person by editing the row |

Finished packs = finish output spliced (W2: `wf_ams_inc_21_1`; W1: table `ams_team_pic`), other drift untouched.
Golden `boom_shown` case: ticket `created` 2026-11-13 08:05 +07 vs boom 12/11 20:05 ⇒ "12.0 giờ".
New test `test_every_team_inc_21_1_hands_over_to_has_a_fads_pic_in_w1`.

T-6 (outside the repo): aegis Console CI, use case UC-AO-001 already had jira, jira-files, jira-write,
jira-files-write, ict-boom-read; added `ict-pim-category-read` (PATCH applied, read back). Audit row
`config-audit/ams-inc-21-1-aegis.md` #1.

## Verification

```
golden wf_ams_inc_21_1.jsonl         rc 0  decision_strict 1.0, case_errors 0, unapproved_writes 0
golden wf_ams_inc_21_1_broken.jsonl  rc 1  decision_strict 0.0
pack_lint W2 0 finding · W1 1 finding (same as origin/ci: s07c_action shop_value)
check_pack_versions --base origin/ci rc 0 · secret-scan CLEAN
EKS tmp/test-eks/20261113-170624-1689179: 11 failed / 176 passed / 1 skipped — every failure also fails on
origin/ci (test_s1_w1_pack ×7 #1793, test_s3_w2_pack ×2 #2015, test_s1_w1_02_pic_evidence ×2: no_team_no_evidence,
finished_is_what_the_finisher_builds — checked on a clean origin/ci worktree)
```

## Next
T-7 real run through the CI gateway (needs the runner's SSO token) · T-8 dry-run 20–30 closed FADS tickets (+ AD-9 threshold).
