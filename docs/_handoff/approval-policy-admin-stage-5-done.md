# approval-policy-admin — stage 5 done (T-6 docs part)

## Files
- EDIT `docs/guide/user-guide.html` (approvals paragraph rewritten, 2 new admin sections `#admin-auto-approval`, `#admin-auto-approval-log`, TOC + tab list), `docs/guide/agentops-user-guide.html` (same, `#s7-auto-approval`, `#s7-auto-approval-log`, admin tab table)
- EDIT `docs/specs/auto-approve-and-access-confirmation.html` (Changelog: part A replaced)
- EDIT `docs/architecture/api-inventory.html` (3 routes)
- EDIT `docs/specs/approval-policy-admin.html` (Changelog, AD-5..AD-15, OQ decisions, §Tasks 🔄 + status note)
- NEW `services/ui-v2/e2e/admin-auto-approval.spec.ts`
- NEW `docs/_handoff/approval-policy-admin.md`, `-stage-1-done.md`, `-stage-2-done.md`, `-stage-3-done.md`, this file

## Open for the operator (not done here)
1. `git rm` the 6 files listed in stage-2-done (before `npm run i18n:extract`, else the old `work.approvals.auto.*` ids stay in `vi.json` without EN).
2. `npm run i18n:extract`, then every check of stages 1–4.
3. Two tests OUTSIDE the spec file list still assert W1-04 `1.9.0`: `services/tests/test_ams_2158_inc03_unviewable_order_code.py` (`test_w1_04_declares_keep_status_as_a_hand_off_flag`) and `services/tests/test_ams_2054_inc031_followups.py` (versions tuple, `wf_ams_w1_04`). Expected red until bumped to `1.9.1` (spec file list gap).
4. Check whether 1.9.1 was ever published on dev EKS (bài học #2250/#2262); if yes, bump again.
5. Snapshot live old rules before deploy (read-only): `SELECT tenant_id, workflow_id, step_id, enabled_by, enabled_at FROM approval_auto_rules WHERE status <> 'off'`.
6. Deploy, E2E (`npx playwright test e2e/admin-auto-approval.spec.ts`), measure manual cards per SR-10.1 → W1-04 chain, senior review, scan, MR `Closes #2285`, OQ-5 (A sign + RAI or ADR).
