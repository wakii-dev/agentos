# Track 4 — Sprint 9 UAT Finance Preparation

**Status**: ✅ COMPLETE  
**Started**: 2026-05-17T22:54  
**Completed**: 2026-05-17T23:05  
**Branch**: main (local commits)

## Progress

| Unit | Description | Status |
|------|-------------|--------|
| 1 | conftest.py + __init__.py | ✅ Done |
| 2 | Scenario test scripts (1–5) | ✅ Done |
| 3 | Masked fixtures + _mask_data.py | ✅ Done |
| 4 | Evidence templates | ✅ Done |
| 5 | Daily Runbook (appended to plan) | ✅ Done |

## Verification Results

```
pytest services/tests/uat/ --collect-only -q → 44 tests collected
pytest services/tests/uat/ -v → 21 passed, 23 skipped, 0 failed
```

## Deliverables

### Test Scripts (services/tests/uat/)
- `test_scenario_1_manual_upload.py` — 12 tests (8 auto + 4 manual)
- `test_scenario_2_live_fetch.py` — 10 tests (2 auto + 8 manual)
- `test_scenario_3_approval_flow.py` — 8 tests (3 auto + 5 manual)
- `test_scenario_4_error_handling.py` — 7 tests (4 auto + 3 manual)
- `test_scenario_5_audit_compliance.py` — 7 tests (4 auto + 3 manual)

### Fixtures (services/tests/uat/fixtures/uat-sample-data/)
- `CQT_HDDT_uat.xlsx` — masked from sample_data/CQT_File1_HDDT.xlsx
- `CQT_MTT_uat.xlsx` — masked from sample_data/CQT_File2_MTT.xlsx
- `BI_FPTShop_uat.csv` — masked from sample_data/BI_FPTShop.csv
- `README.md` — masking documentation
- `_mask_data.py` — regeneration helper

### Evidence Templates (docs/verification/)
- `uat-template.md` — per-scenario evidence table
- `uat-bugs-template.md` — bug log with severity P0–P3

### Runbook
- Day 1–5 runbook appended to `docs/plans/sprint-09-uat-finance-end-to-end-plan.html`
