# hr-07a v11.2 — Stage 1 done (2026-11-12)

> Plan: `docs/_handoff/hr-07a-econtract-import-prep-v11.md`. Reports: `.superpowers/sdd/hr-07a-econtract-import-prep/task-v11-S1A-report.md`, `task-v11-S1B-report.md`.

## S1-A aegis (branch feat/lc-inside-hr-profiles-by-codes, uncommitted)
- `kong-routes/apis/lc-inside-hr/tools.yaml`: select = 18 fields, `currentContract` after `longChauStartDate`; descriptions "tối đa 500".
- `openapi.yaml`: comment + `EmployeeCode` "at most 500 per call (1000 -> 414)"; schema already had `currentContract` (string, nullable).
- `kong-routes/tests/mcp_tool_test.py`: new allowlist test (19 DTO fields minus placeOfBirth, order), red-when-removed checked.
- `docs/guide/console/console-guide.md:122`.
- Gate (orchestrator re-ran): `kong-routes/scripts/build.py lint` ok (81 tools); agent: build ci ok, 7 suites 56 tests OK. Not verified: Higress runtime render; `kong config parse` (Docker).

## S1-B AgentOS contract (uncommitted)
- Contract `lc-hr-profile.getEmployeeProfilesByCodes`: output 18 fields, `currentContract` required key, `string|null`, no pattern at the hub (row checks own validity); input pattern `{0,499}` ⇒ 1…500 codes.
- Files: `tools/mcp_mock/fixtures/lc-hr-profile.json`, `packs/library-inside.json` (skill 1.0.0 in place), `docs/specs/_tools/dwf_catalog.py`, `docs/specs/_tools/dwf_server_notes.py:21`, `services/tests/test_lc_hr_profile_contract.py` (26 tests), `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` (regenerated twice, identical).
- Mock `currentContract` (synthetic): 0701 null (HDTV); 0702, 0706–0713 "0018" (→ 0005); 0703, 0715–0717 "0005" (→ 0006); 0704, 0714 "0006" (→ 0008); 0705 "0007" (→ 0008); 0799 absent (not-found case).
- Gate (orchestrator re-ran 6 modules): 1 failed = baseline `test_no_deferred_tool_is_asked_for`, 528 passed, 16 PG errors. `check_pack_versions` rc 0; scan CLEAN.

## For Stage 2
- Rebuild both doc builders in `docs/integrations/_tools/` after the fragment uses `currentContract` (the contracts doc's "AgentOS dùng?" column reads the fragment) — `test_mcp_tool_contracts_doc` goes red until then.
- The xlsx fixture's codes are still "new code" semantics; Stage 2 rewrites them to current codes (mapping above is the mock side).
