# ams-inc-15-2-aegis — stage 1 (W1) done · #2055 · R-2

Make INC-15.2 a Monitor-only use case in W1, the same change as INC-15.1 (#2065) + the W1-01 bump (#2066).
Not committed.

## Files

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` | `ams_use_case_fields` row `TADS · INC-15.2` (`pl`/`epic`/`assignee` empty, `monitor_only: true`), after INC-15.1; table **1.4.0 → 1.5.0**; `wf_ams_w1_01` **1.31.1 → 1.31.2**; pack `_comment` line `#2055 (2026-11-14)` |
| `services/tests/test_s1_w1_pack.py` | `test_monitor_and_field_tables_are_data_usernames_only` expects the INC-15.2 row; `test_inc21_boom_tickets_…` expects `ams_use_case_fields` 1.5.0 |

The finished pack is edited directly, as #2054/#2062/#2065 did (pack `_comment`: table rows can't be authored
via `extends`). The precedent left `authoring/` and `drafts/` W1 unchanged, so they stay unchanged here (neither holds `ams_use_case_fields` rows).

## Gates

- `python scripts/check_pack_versions.py --base origin/ci <W1 pack>` → **rc 0**. Negative check: with
  `wf_ams_w1_01` left at 1.31.1 it returns rc 1 with the message "workflow wf_ams_w1_01 đọc bảng ams_use_case_fields đã đổi mà version không tăng (#2066)".
- `python scripts/pack_lint.py <W1 pack>` → 1 finding (`[handoff] s07c_action → wf_ams_sr_05_1 missing shop_value`).
  `origin/ci` gives the same finding (pre-existing), so this change adds **no new finding**.
- Tests: the EKS Job did not run. `scripts/test-eks.sh` stopped at `ecr:GetAuthorizationToken` AccessDenied
  for profile `agentos-dev`, the same infra block recorded in the #2065 handoff. Local run without PG
  (`pytest --noconftest -o addopts=''`) on `test_s1_w1_pack.py` + `test_ams_2054_inc031_followups.py` +
  `test_check_pack_versions.py`:
  - branch: 4 failed / 79 passed; `origin/ci` baseline (detached worktree): 3 failed / 80 passed.
  - The 3 reds match on both sides (pre-existing without PG): `test_the_only_lint_finding_is_the_rai_checklist`,
    `test_the_pack_keeps_the_generator_structure`, `test_golden_passes_offline[wf_ams_w1_03]`.
  - **New red (expected, outside this stage's file list):**
    `test_ams_2054_inc031_followups.py::test_w1_02_declares_the_monitor_only_input_and_the_versions_moved`
    pins `wf_ams_w1_01 == "1.31.1"`. To fix it, change line 199 to `"1.31.2"` (comment `# #2055: table 1.5.0 rebinds`).
    The orchestrator or the owner of that file must make this edit.
- Row-removal check: dropping the INC-15.2 row from the pack makes
  `test_monitor_and_field_tables_are_data_usernames_only` fail; restoring the row makes it pass.

## After merge

Before running E2E, check that W1-01 1.31.2 is published (`s07d_fields.applies = 1` for TADS · INC-15.2).
