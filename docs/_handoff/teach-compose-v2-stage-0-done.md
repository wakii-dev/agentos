# teach-compose-v2 — Stage 0 done (contracts · fixtures · executor · base)

> 2026-10-22 · Agent sections: `-stage-0-{t0,t1a,t1b,t2,t3}.md`

## Exit gate (orchestrator re-ran)
- `make contracts-check` → OK.
- pytest (PG 5434, private template) `test_process_ir_schema.py`, `test_transform_run_date_select.py`, `test_process_ir_metrics.py` → 113 passed.
- `secret-scan.sh services/tests/fixtures/teach_compose_golden` → CLEAN; cases_v2 23 · heldout_v2 24 · rule_phrasings_v2 47.

## Scope
| T | Status | Evidence |
|---|---|---|
| T-0 | ✅ | process-ir/rule-ir JSON Schemas (closed, evidence required, no nodes/edges), generated clients; 80 tests |
| T-1a | ✅ | cases_v2.json (same ids/expect + samples rows, answers, expect.executable), tools/build_cases_v2.py --check |
| T-1b | ✅ | heldout_v2.json 24 cases + rule_phrasings_v2.json 47 (independent author B) |
| T-2 | ✅ | `run_date` (from `_param_clock`) + transform `select`; 18 tests |
| T-3 | ✅ | process_ir package base: metrics (D-14), enums (D-6 PendingReason, D-9 ApprovalIntent, normalizers from executor) |

## Carry into Stage 1
- T-7: score retry cases (tc18–21) AFTER scripted answers against `expect.executable` (t1a); map heldout_v2 `_meta.expect_shape` onto v1 keys without editing expectations (t1b REQ-1); answer matching by keyword first, reason as tie-break (OQ-3 proposal); pin the run date for hv10 (date-window risk).
- T-6: `strip_leading_zeros` exists only in KEY_NORMALIZERS (accept via key_normalize or refuse named); transform `derive` lacks `col[...]` aliases for spaced column names (t2).
- T-8: trial/dry-run must stamp a `_param_clock` so `run_date` rules run.
- T-4: element kinds used in metrics must exist in `enums.IrElement`.
- Generated Python models alias Python keywords (`as_`, `from_`, `if_`) ⇒ dump with `by_alias=True`.
