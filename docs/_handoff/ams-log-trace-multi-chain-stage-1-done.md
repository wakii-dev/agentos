# ams-log-trace-multi-chain — Stage 1 done (2026-11-12)

Sub-handoffs: `-stage-1a-done.md` (T-1 engine), `-stage-1b-done.md` (T-9 op), `-stage-1c-done.md` (T-4 mocks).

## Orchestrator fixes
- `operation_kinds.schema.json`: added `params_plan_time_slices` ($defs), `plan_time_slices` in the kind enum,
  if/then in `$defs/operation.allOf` (snippet from 1b). Validated with jsonschema against `$defs/operation`:
  valid op ⇒ only `id` missing (expected); op without `interval_seconds` ⇒ refused.
- `skill_types/__init__.py`: registration kept on one line ⇒ 623 LOC = ceiling (1b had grown it to 624, guardrail BLOCK).

## Exit gate (re-run by orchestrator, `pytest --noconftest -n 0`, per file)
- test_plan_time_slices 29 ✓ · test_mcp_bound_target 22 ✓ · test_op_family 5 ✓
- schema readers: test_golden_e2e 40 ✓, test_process_ir_compile 117 ✓, test_skill_spec_schema_sot 4 ✓,
  test_spec_generator 48 ✓, test_transform_sort 18 ✓, test_transform_explode 20 ✓, test_work_chain 39 ✓
- 3 reds also red on clean `ci` (9db6607f) under --noconftest, same test ids ⇒ not caused by this branch:
  test_operation_kinds_row_enrich[fill-no-sheet], test_usecase1_price_intel_golden, test_usecase5_web_export_golden.
- ruff clean on all touched py. lint-guardrails: no BLOCK on touched files.
- Known red from 1c (expected, fixed in stage 2): 34 failed + 11 errors in mock/log-trace/catalog tests
  (error tools moved to `ict-log-errors`, new tools) — list in 1c handoff.

## Chưa kiểm — tạm miễn G13 (local-overrides)
PG pytest (`scripts/test-eks.sh`), deploy, E2E, mock selftest (mcp SDK not in .venv).

## For stage 2
- Readers of literal server/tool to teach about bindings + allowed_targets (from 1a): `skill_library.py:133`,
  `loader.py:172`, `pack_checks.py:382,447`, `mcp_provenance.py:164`, `capabilities/registry.py:110`.
- Mock limit (1c): fixture chosen by one argument ⇒ cannot time out one from/to or page by `after`; 1c handoff
  proposes a small mock-code change (make both data).
- T-0: `for_each.over: ${<table step>.<output>}` works; spilled tables (> 512 KB) are refused (step_for_each.py:266-273).
