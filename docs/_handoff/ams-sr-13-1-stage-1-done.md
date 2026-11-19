# ams-sr-13-1 — Stage 1 done (T-4 contract)

Branch `feat/2172-ams-sr-13-1` (worktree `tmp/wt-2172`), nothing committed.

## Files changed
- `tools/mcp_mock/fixtures/ptt-notify.json` — new contract + modes.
- `services/runtime/workforce_seed/packs/library-ptt-notify.json` — skill 1.1.0 added, 1.0.0 byte-identical, pack_version 1.0.0 → 1.1.0.
- `services/tests/fixtures/workflow_golden/wf_ams_sr_15_1.jsonl`, `wf_ams_sr_15_1_broken.jsonl` — expected `outputs.s02a_list_messages.messages` now carries `"from_sys": "WebVaccine"` (the tool output changed; SR-15.1 asserts the whole list). Workflow SR-15.1 untouched.

## Contract `ptt-notify.list_messages`
- Input: `phone` (string 6–20), `from`, `to` (string, `pattern ^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?$` = a date OR a date-time; `format` is never checked by the hub, see `services/runtime/tools/mcp_arg_validate.py`, so the shape is enforced with `pattern`), `channel?` enum sms/zns/otp.
  - Why not `anyOf` of formats: `services/runtime/skills/contract_trial.py::example_value` does not synthesize a property-level `anyOf` (gave `{}` ⇒ trial red).
- Output item: `at` (date-time), `channel` (sms/zns/otp — unchanged, real values measured at T-2), `from_sys` (string 1–64, required), `status` (sent/delivered/failed), `template` (optional now).
- Modes: `default` = 1 msg 2026-10-19T08:00 zns WebVaccine delivered `nhac_lich_tiem` (old message + from_sys); `__several__` = 6 msgs 09:08–09:45 on 2026-10-19, zns/sms, WebVaccine + WEBKHICT; `__none__` = []; `__error__` = `$tool_error` 401 key invalid/expired.
- The mock does NOT filter by from/to (only `fixture_filter` substring/equals on one argument, `tools/mcp_mock/answers.py`). Window correctness must be asserted on the call arguments / the workflow's computed window, not on what the mock returns.

## Skill `mcp_ptt_notify_list_messages@1.1.0`
Parameters `phone`, `date_from`, `date_to` (all required; a date or an ISO date-time) → arguments `phone`, `from`, `to`. Same input names as 1.0.0, so the I/O contract is unchanged (R-20; first draft renamed them to `window_from` / `window_to` and the seed refused it on EKS 2026-11-18).

## Tests (offline, `.venv` python, `--noconftest -p no:cacheprovider -o addopts=''`)
- `test_dwf_library_defs.py test_dwf_s1_library_defs.py test_mcp_mock_contract.py test_mcp_mock_catalog.py test_mcp_mock_list_tools.py` → 636 passed, 7 errors (all = PG fixtures missing under `--noconftest`; need the EKS run).
- `test_s3_w2_golden.py -k "inc_10_1 or sr_13_1"` → 5 passed. `test_s3_w5_golden.py -k sr_15_1` → 2 passed (was 1 failed before the golden update).

## Open points
- `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current` is RED on clean ci 44897127 too (proven by restoring the 4 files): `mcp-tool-contracts.html` already lags other MRs (INC-07.1, promotion…). Same for `mcp-requirements.html`. Regenerate both with `docs/integrations/_tools/build_mcp_tool_contracts.py` / `build_mcp_requirements.py` at the END of stage 2 (they read the packs too) and say in the MR that the regen carries other MRs' drift. `docs/specs/mcp-enabler.html` ptt row is server-level only (tool count, workflows) — no change needed.
- EKS test run not possible from this machine (no `~/.kube/agentos-eks-dev.yaml`).
