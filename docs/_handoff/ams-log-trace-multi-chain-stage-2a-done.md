# ams-log-trace-multi-chain — stage 2a done (T-2 readers + mock multi-argument match)

> Spec `docs/specs/ams-log-trace-multi-chain.html` (R-6, AD-4, AD-5; T-4/T-9 mock). Worktree `tmp/wt-2034`, branch `feat/2034-ams-log-trace-multi-chain`. No commit.
> Every reader goes through the stage-1a rule `tools/mcp_targets.call_targets` / `target_servers`. A bound op (`${…}` server/tool + `allowed_targets`) stands for **each** listed pair. A literal op behaves as before.

## Files changed

| File | Rule per reader |
|---|---|
| `services/runtime/workforce_seed/skill_library.py` | NEW `spec_targets(spec)` gives every `(server, tool)` of a definition's MCP ops. `_check_declarations` now compares the entry's `mcp_server`/`tools` with those pairs. A bound definition spanning several servers **omits `mcp_server`**; if it names a server, that must be the only server. `tools` = the set of listed tools. Before this change a bound definition was refused, because the check compared the literal `${tool}`. |
| `services/runtime/workforce_seed/pack_sync.py` | `contract_servers` now also returns every server of each library entry's `spec_targets`. The fingerprint therefore reads each listed contract file. Size is 500, at the budget; the import moved to the module top to stay there. |
| `services/runtime/skills/contract_trial.py` | `contract_trial` compiles once, then runs `_trial_target` on **every** pair. Error prefix: literal = `skill@ver` (unchanged); bound = `skill@ver → server.tool`. `trial()` now sends an entry to the MCP trial when it has `mcp_server` **or** `spec_targets` (a bound entry has no `mcp_server`). No shipped library entry is MCP-without-`mcp_server` today (checked by script). |
| `services/runtime/workforce_seed/loader.py` (`_validate_workflow`) | Every listed pair must be in the pack's tool index (`mcp_servers[].allow_tools` → contract). Otherwise `PackValidationError` names the pair. `mcp_gate` per-pair levels were already done in 1a. |
| `services/runtime/workforce_seed/pack_checks.py` | `mcp_result_keys`: the provenance label is added when **any** listed server is in the external zone. `check_result_refs`: a usage keeps one `(ref, keys, item)` per pair. A read must be a key of the result of **every** pair, and the error names the pair that lacks it. The for_each `outputs` check also runs per pair. |
| `services/runtime/tools/mcp_provenance.py` | `untrusted_sources`: a step counts when any listed server is external. |
| `services/runtime/capabilities/registry.py` | `mcp_tool_refs` lists every pair. |
| `services/runtime/specs/fetch_sources.py` | `canonical_fetch_params("mcp")` now carries `allowed_targets`. It used to drop the list, so a re-sourced bound op would have failed at build. |
| `scripts/_pack_lint_workflow.py` | NEW `mcp_targets(definition)` → `(step, server, tool)` per pair. `check_tools`, `check_approvals` (level = highest pair; a notice is listed once) and `effective_level` use it. |
| `scripts/_pack_lint_zone.py` (`_calls`) · `scripts/_pack_lint_readiness.py` | One row per pair; a planned-server check runs for each listed server. |
| `scripts/_wf_readiness_layers.py` (`check_tool`, `check_env`) · `scripts/_pack_from_template_include.py` (`_calls`) | Each pair / each server. |
| `tools/mcp_mock/selectors.py` | **new**: `selector_keys`, `selector_problem`, `KEY_SEP="|"`. |
| `tools/mcp_mock/answers.py` · `tools/mcp_mock/contract.py` | The override lookup goes through `selector_keys`. The contract check goes through `selector_problem`. |
| `infra/docker/api.Dockerfile` | Copies `tools/mcp_mock/selectors.py` into the image (the maintainer trial imports it). Caught by `test_image_ships_tool_contracts`. |
| `tools/mcp_mock/fixtures/ict-log-read.json` | HEAVY scenarios only, plus their `_comment` line. |
| `services/tests/test_mcp_bound_readers.py` (12 tests) · `services/tests/test_mcp_mock_selectors.py` (11 tests) | new |

## Readers listed, not changed (why)
- `tools/mcp_egress_bindings.py` and `tools/approval_preview.py` read writes only. A bound op is read-only (1a).
- `workforce_seed/data_flow.py` reads no server/tool of a call step; it only reads the result envelope keys.
- `ai/_mcp_compose.mcp_card_config` is the Dạy việc card (display only). Dạy việc never composes a bound op, so a bound library op would show `mcp:${server}.${tool}`.
- Trigger/options/derive readers (`pack_checks` ticket triggers, `mcp_options`, `intent/slot_derive_spec`, `triggers/*`) read trigger declarations, not fetch ops.
- `scripts/_pack_from_template_finish.step_tools` and `_pack_from_template_library`: the template generator models a library definition by `mcp_server` + `tools`, so a bound definition (no `mcp_server`) is skipped there. Its compiled steps are still covered by `_pack_from_template_include._calls`. The ams pack is hand-written.
- `connectors/agentos-mcps-template/sdk/.../contract.py::ToolSpec.mock_output` reads `fixture_by_argument` as a string. A list there would raise. That SDK does not load the log fixtures; owner: connectors.

## Mock rule format
`fixture_by_argument`: a string (as before: the value as given) **or** a list of distinct input names. With a list, the key is the values joined by `|`. Keys are tried from most specific to least: all values, then shorter prefixes, down to the first argument alone. The prefix stops at the first argument the call leaves out. A `format: date-time` input is normalised to UTC `…Z` (`+00:00` ≡ `Z`). Contract: every name must be an input, and no key may have more parts than there are names.

```json
"fixture_by_argument": ["phrase", "from", "to"],
"fixture_overrides": {
  "HEAVY-TIMEOUT-0001": {"hits": [/* 7 rows */], "total": 7, "truncated": false},
  "HEAVY-TIMEOUT-0001|2026-11-10T05:00:00Z|2026-11-10T05:10:00Z": {"$tool_error": "call failed, status: 504, …"},
  "HEAVY-TIMEOUT-0001|2026-11-10T05:00:00Z|2026-11-10T05:05:00Z": {/* 3 write rows */},
  "HEAVY-TIMEOUT-0001|2026-11-10T05:05:00Z|2026-11-10T05:10:00Z": {/* 4 write rows, 1× HTTP 500 finish-order */}}
```
`summarizeRsaOrderViews`: `["phrase","after"]`. Key `HEAVY-0001|HEAVY-0001:page-2` = page 2 (2 groups, no `after`). Mode `heavy_page_2` is kept.

Behaviour changes from 1c:
- `HEAVY-TIMEOUT-0001` no longer times out for every range. To test "bisect exhausts ⇒ log_incomplete", use mode `__timeout__`.
- Hit ids are `mock-log-ht0001..7`, traces are `trace-mock-ht…`, and all paths are catalog paths. They match the HEAVY profile (writes 3 / 4, failed 1).

## Exit gate
```
$ ruff check <18 touched/new py files>        → All checks passed!
$ pytest --noconftest -n 0 test_mcp_bound_readers.py   → 12 passed
$ pytest --noconftest -n 0 test_mcp_mock_selectors.py  → 11 passed
red-when-reverted (each file put back to HEAD, one at a time): registry, mcp_provenance, pack_checks (2), loader,
  fetch_sources, _pack_lint_zone, _pack_lint_readiness → each turns its own test red. skill_library / pack_sync /
  contract_trial / _pack_lint_workflow bring new symbols the tests import, so those tests fail when reverted.
$ bash scripts/lint-guardrails.sh | grep <my files>|FAIL|BLOCK   → nothing (whole run: PASSED WITH WARNINGS, none on my files)
Sizes: pack_sync 500, loader 496, contract.py 496, _wf_readiness_layers 496, pack_checks 487, skill_library 464,
  _pack_lint_workflow 436, contract_trial 306, selectors 92; tests 199 / 104.
```
Neighbour tests: 157 files that grep for the touched modules, run one file at a time with `--noconftest -n 0`, in the worktree and in clean `ci` (`agentos/`, HEAD 9db6607f, its own .venv). I compared the failing **lists**.
- Worktree: 3996 passed / 103 failed / 278 errors. Clean ci: 3931 / 76 / 278. The errors are the PG fixtures (`pg_store`/`pg_conn`) that are missing under `--noconftest`; they are the same on both sides.
- **No new red from 2a.** The one my change caused (`test_image_ships_tool_contracts`: selectors.py was not in the image) is fixed. After the fix: 3 passed.
- **Red before (stage 1c's error-tool move; owned by 2b, listed in the 1c handoff):**
  - `test_ams_log_trace_pack` ×4
  - `test_ict_log_library_defs` ×9
  - `test_library_contract_trial` ×4 and `test_library_packs_trial_green` ×4 (`*ErrorLogs` entries still on ict-log-read)
  - `test_mcp_mock_catalog` ×3
  - `test_s3i_gen_platform::test_the_requirements_ask_fptshop…` (`SystemExit: ict-log-read.search*ErrorLogs without a catalog entry`)
  - `test_workforce_seed_pack::test_every_shipped_pack_worker_passes_the_registry_naming_rule` (`ams-log-trace` pack: `searchEinvoiceErrorLogs` unknown)
- `test_ams_log_trace_pack._all_mock_hits` still needs `answer.get("hits") or []`: the wide-range key is a `$tool_error`.
- `test_lc_order_voucher_points_library_defs` exists only in the worktree.

## Chưa kiểm
- Chưa kiểm (PG): the PG-bound tests in the neighbour set (278 errors on both sides), and `scripts/test-eks.sh`. Temporarily waived from G13 under local-overrides; to run at the pre-commit/MR gate.
- A real install/sync of a pack with a bound library usage on EKS, and the full `pack_lint` run on the ams pack (it needs the 2b pack/library/catalog edits).
- `tools/mcp_mock/selftest.py` and the mock pod: the mcp SDK is not in the local .venv.
