# ams-inc-11-1-aegis — spec sync + W1 VADS row (#2091 follow-up) — done

Branch `feat/2091-inc-11-1-spec-sync` (from `origin/ci` 75a29f8f). Not committed, not pushed.

## Files changed
- `docs/specs/ams-inc-11-1-aegis.html` — Changelog row 2026-11-17; §Tasks per merged code (T-1…T-4 ✅ !511/!512, T-5 🔄 blocked by #2248, T-7 ✅, T-9 ✅ !541, T-8 ⬜); AD-2 (upstream = the VAC chain's CI Kong, aegis `kong-routes/apis/vac-rsa-be-v2/api.yaml`, aegis !240; no host); AD-15 note; OQ-1/2/3/4/11/14/16/19/20 with RAI evidence (index `vaccine/vaccine-rsa-v2-service` `ac70b96`, ~5 days old) and real-ticket facts (VADS keys only); Reviewer Log Pass 4 (append).
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (finished pack only, like #2171) — `ams_use_case_fields` INC-11.1 row TADS → VADS, table 1.14.0 → 1.15.0, `wf_ams_w1_01` 1.44.0 → 1.44.1, `_comment` note.
- `services/tests/test_ams_w1_inc111_monitor_first.py` — VADS row/decision; other-project cases FADS/LADS; new `test_a_real_vads_ticket_is_monitor_only_and_a_tads_one_is_not`.
- Version pins: `test_s1_w1_pack.py`, `test_ams_2054_inc031_followups.py`, `test_ams_2126_sr231_pack.py`, `test_ams_2132_sr221_pack.py`, `test_ams_2190_handoff_version_rsa_403.py`.

## B decision (evidence)
Changed. Detection keywords for INC-11.1 have `project: ""` (any project), routes have no project, but
`s07d_fields` takes `monitor_only` from the (project, use case) row of `ams_use_case_fields`. With the
TADS row a real VADS INC-11.1 ticket without a Monitor got `monitor_only` False + note "chưa có cấu hình
PL/Epic cho project VADS" (pinned by the old parametrized test). Precedent: SR-23.x / INC-21.1 rows carry
their real project (FADS). Data only, no logic.

## Tests (EKS, `scripts/test-eks.sh`)
- Task command (`test_ams_w1_inc111_monitor_first.py test_s3_w2_pack.py -n 4`): 36 passed, 2 failed, 1 skipped — the 2 failures are the stated pre-existing reds (`test_the_finished_pack_is_the_draft_plus_the_overlay`, `test_installs_per_workflow_tenant_and_publishes_only_once_bound`); all 6 inc111 tests pass.
- Pinned W1 suites (9 files): 304 passed, 6 failed; the same 6 fail on a clean `origin/ci` worktree (309 passed, 6 failed incl. inc111) — no net-new red.
- Revert check: new inc111 test file on `origin/ci` (TADS row): 3 failed, 3 passed (the VADS tests are red).
- `ruff check` clean; `pack_lint` W1: 3 findings identical to `origin/ci`; `check_pack_versions.py --base origin/ci` rc 0; `secret-scan.sh` CLEAN.

## Not done / not checked
- T-8 real runs; lane `pack_goldens` (#2248); OQ-1 FE host; OQ-4/OQ-19 payment-core source.
- `ci` already has `wf_ams_inc_11_1` 2.0.2 (#2231); the task text says 2.0.1 published on CI — recorded both.
