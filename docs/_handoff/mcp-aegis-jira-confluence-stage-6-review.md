# mcp-aegis-jira-confluence — Stage 6 review (Pass 4: R-21 read-back + shared-mock co-hosting) + size gate

> Spec `docs/specs/mcp-aegis-jira-confluence.html` (R-19…R-22, AD-10…AD-13, T-12) · branch
> `feat/sr10-jira-group` (uncommitted) · 2026-10-27 · reviewer patched in place · NOT committed,
> NOT deployed, Playwright NOT run, kind untouched. Spec §Reviewer Log: "Pass 4 — 2026-10-27".

## Verdict

**SẴN SÀNG commit (0 P0 · 0 P1 open)** — 1 P1 found and fixed (generic, red-when-removed tests),
size gate fixed, 2 P2 notes ledgered for B / CI smoke, 1 P3 fixed. E2E kind (Playwright
`aegis-access-grant`, incl. the new co-hosted `mcp-mock-atlassian` pod) still owed by the
orchestrator (T-12 🔄).

## Part 1 — size gate (§6.2), behaviour unchanged

| File | Before → after | How |
|---|---|---|
| `tools/mcp_mock/__init__.py` | 662 → 475 (budget 500) | R-21 machinery moved to NEW `tools/mcp_mock/reflects.py` (161): `_RUN_WRITES`, `_MAX_RUNS`, `_TEMPLATE_RE`, `run_writes`, `_fill`, `_argument`, `apply_reflects` (was `_reflect`), `_same_item`, `check_reflect_targets`, plus `remember_write` / `forget_servers` (the two `_RUN_WRITES` blocks that sat inline in `MockState.record_write` / `reset`). Re-exported from `tools.mcp_mock` (`REFLECTS_KEY`, `UNREFLECTED_MODES_KEY`, `run_writes`, `check_reflect_targets` unchanged in `__all__`). Same pattern as `file_refs.py` (import after `MockFixtureError`/`_lock`, `noqa: E402`; late import of `_tool_entry`/`load_fixture` so a monkeypatched `load_fixture` still applies). The duplicate `REFLECTS_KEY`/`UNREFLECTED_MODES_KEY` literals now come from `contract.py` (one definition) and the dead `_ARRAY_FIELD` is gone. Still 540 after that, so the answer resolution (`resolve_output` + `_base_output` + `_copy`, which this branch extended with the reflection on top) moved verbatim to NEW `tools/mcp_mock/answers.py` (87), re-exported; `server.py`/`selftest.py`/`multi.py` imports from `tools.mcp_mock` all still resolve. |
| `services/tests/test_mcp_mock_contract.py` | 912 → 790 | The 5 R-21 tests (10 with params) moved verbatim to NEW `services/tests/test_mcp_mock_reflects.py` (150), importing `mock_pkg` + `_hub_view` from the contract file (repo pattern `from services.tests.test_x import fixture  # noqa: F401`), + an autouse fixture clearing the process ledger before/after each test (no cross-test leak). |


## Part 2 — findings

| Sev | Where | Finding | Action |
|---|---|---|---|
| **P1** | R-21 role read-back · `services/runtime/operations/_conditions_vectorised.py::_series` | A role that lists NO actor on read-back (`actors: []` — an empty role whose grant is not visible, the exact R-21 "not seen" case on a fresh test role) made the follow-up `entry_by_name` FAIL: `[]` reaches it as a 0-column frame and the vectorised `keep_rows` raised `column 'name' not found` ⇒ run **failed** instead of "Dừng có lý do" + the R-21 sentence. Reproduced on the fake engine (empty-actors fixture). Root cause (generic): the vectorised filter broke its own documented parity with the per-row engine at 0 rows (per-row evaluates no row ⇒ empty mask). Golden never caught it: the mock role always lists 2 actors. | **Fixed at the generic tier:** an absent column on a 0-row frame yields an empty mask (non-empty frame still fails closed — existing test kept green). Red-when-removed (fix reverted ⇒ 4 failed): `test_conditions_vectorised_parity::test_an_absent_column_on_a_zero_row_frame_keeps_nothing_like_the_perrow_engine[×2]`, `test_atlassian_aegis_library_defs::test_an_empty_role_read_back_yields_no_actor_never_an_error`, `test_s3_w6_golden::test_sr10_a_role_with_no_member_after_the_grant_is_not_seen_not_a_failed_run` (degraded + role sentence + no comment). |
| P2 | R-21 data minimisation (AD-10/AD-12) | `s04e_jira_get_project_role` output = every member of the role (code + display name), persisted in the run log (R-21 wants the read-back visible in Nhật ký); `data_purpose` still says "chỉ đọc … đúng tài khoản được yêu cầu". Design decision, not patched. | TD-2126 (B: accept + fix `data_purpose`/AD-10, or a generic output projection for MCP reads). |
| P2 | CI (real aegis) ≠ golden | Unverifiable here: `jira_get_project_role` answer shape never probed (contract from Nacos responseTemplate, `additionalProperties:false` ⇒ an extra field fails the run AFTER the grant; `actors[].name` = username assumed, as on Jira DC); runner PAT may lack permission to read role actors; `groups[]` completeness for users in many groups; group names are case-insensitive upstream ⇒ `DX-Members` granted but read back "chưa thấy" (fail-safe, same root as TD-2120). | TD-2127 (smoke each branch on CI T-8, record in fixture `x-agentos-note`). |
| P3 | `tools/mcp_mock/{__init__,contract}.py` | `REFLECTS_KEY`/`UNREFLECTED_MODES_KEY` defined twice; `__init__._ARRAY_FIELD` unused. | Fixed in the split (one definition in `contract.py`). |

## Checked against live code (not the handoffs)

- **(a) `mcp_gate._enforces`:** `test_s3_w6_pack::test_every_l3_write_follows_an_approval_that_never_auto_skips[wf_ams_sr_10_1]` (calls `enforced_approval_upstream`) green — s04a/s04b/s04c/s04d/s05a all `X and G`, approval reads only s02a/s02c/s02d (ancestors).
- **(b) guards:** finished pack read step by step — s04e = s04f = s04a guard, s04g = s04b, s04h = s04c (byte-equal). Comment `issue_key and G and SEEN`; `unless` = `not issue_key and G and SEEN`. Mixes walked: group only / role only / Confluence only / Tailieu only / group+role / role+Confluence / no ticket (seen ⇒ Hoàn thành, not seen ⇒ R-21 sentence) / stopped before approval (read-backs skipped ⇒ R-21 cases false, old sentences). The 3 sentences match R-21 word for word ("Đã gửi lệnh cấp quyền nhưng chưa thấy <quyền> trên <hệ thống>; nhờ AMS kiểm trực tiếp."). `found` on s04g/s04h comes from `x-agentos-presence`; role case keys on `s04e.name`.
- **(c) `entry_by_name`:** generic (keep rows whose `name` == usage name, no workflow logic), same shape/registration as `entry_link_id` (library-table def + `packs/trials/library-table.json` case + interpreter test + follow-up declared in library DATA). library-table 1.6.0 ↔ `test_s2b_library_defs` pin; aegis library 1.1.0 ↔ its test; sync manifest lists both.
- **(d) mock:** ledger keyed by `X-AgentOS-Run` (hub sends it on every transport, `mcp_client_hub._dial` extra headers); nothing reflected without/ across runs; writer's `/__reset` drops only its own entries; bounded 2000 runs; base answers deep-copied (records/overrides/modes) so `append` never mutates fixtures; replay never double-records. `unreflected_modes` only on writes (contract-checked), `not_reflected` answers identical to default. Routing: `/mcp/<key>` unchanged (rule 1, selftest byte-compare), `/<key>/…` strip, Host `mcp-mock-<key>` ⇒ per-key root controls (Playwright `mockControl` dials the Service DNS from the worker pod; golden `mock_servers` same). Manifest: one `mcp-mock-atlassian` Deployment (1 replica, labels incl. `mcp-transport: aegis` matched by `values-local.yaml` api egress), 5 Services keep names/ports, selector `{app: mcp-mock, server: atlassian}`; no other selector/NetworkPolicy keys on `server: jira…`.
- **(e) drift / symbols / canon:** every changed file traces to R-19…R-21/T-11/T-12; out-of-list files already flagged by stages 6/6b (`test_s1d_finish.py`, `guideRun.ts`, `multi.py`, `selftest.py`); this pass adds `reflects.py`, `test_mcp_mock_reflects.py` (size gate) and `_conditions_vectorised.py` + its parity test (P1 root cause). No unconfirmed symbol.

## Tests (real output)

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest -n 0 -q -p no:cacheprovider <the 14 files of the brief>
    services/tests/test_mcp_mock_reflects.py services/tests/test_conditions_vectorised_parity.py
658 passed, 9 skipped in 108.11s   (17 files: the brief's 14 + reflects + vectorised parity + mock records + mcp_file_ingest;
                                      9 skips = 7 SDK-only HTTP tests of multi_server + 2 workbook tests)
$ scratch venv WITH the mcp SDK: pytest --noconftest services/tests/test_mcp_mock_multi_server.py → 30 passed
$ scratch venv: python -m tools.mcp_mock.server --selftest → … "selftest OK: all — 51 servers in one process",
  "selftest OK: co-hosted — 7 servers on their own wire paths, one process"
$ baseline before any change (14 files of the brief): 615 passed, 9 skipped
$ ruff check tools/mcp_mock/ + 12 changed .py → All checks passed!
$ (services/ui-v2) eslint --quiet e2e/aegis-access-grant.spec.ts e2e/helpers/guideRun.ts && tsc --noEmit -p tsconfig.e2e.json → OK
$ red-when-removed (P1 fix reverted): 4 failed; restored → green
$ git add -A && bash scripts/lint-guardrails.sh --staged → "ALL CLEAN" (10 checks PASS, exit 0); secret-scan --staged → BLOCK=0 WARN=0 INFO=0 CLEAN; then git reset -q (index left unstaged)
```

Related suites also run (not in the brief, engine change): `test_filter_conditions_exec`,
`test_transform_run_date_select`, `test_dwf_s1b_conditions`, `test_s1_empty_rule`,
`test_s1c_conditions_in`, `test_filter_complement_check` → 235 passed, 1 failed —
`test_filter_complement_check::TestActivateBlocks::test_activate_succeeds_on_correct_complement`
(`_FakeConn` has no `cursor`): red on a clean `ci` worktree too, already TD-1979/TD-2055 — no
net-new failure.

## Open for the orchestrator

1. Playwright kind after deploying the co-hosted mock (stage 6b deploy steps); re-take guide shots.
2. B: TD-2126 (minimisation of the role read-back). CI smoke: TD-2127.
3. `docs/project/tracker.md` / spec §Tasks T-12 status remain the orchestrator's.
