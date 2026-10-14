# Track 5 — Bank Reconciliation Status

**Session**: 2026-05-17 overnight  
**Branch**: main (local commits only)

## Progress

| Unit | Description | Status |
|------|-------------|--------|
| 1 | SDD document | ✅ Done |
| 2 | Domain scaffold | ✅ Done |
| 3 | Workflow template | ✅ Done |
| 4 | Plan update | ✅ Done |

## Verification

- `from services.domain.bank_reconciliation import BankReconciler, MATCHERS` → ✅ 6 rules
- `json.load(open("templates/bank.reconciliation.v1.json"))` → ✅ valid
- `pytest services/tests/ -x -q` → 25 pass + 1 pre-existing failure (postgres dep)
- HTML parse → ✅ OK

## Commits

1. `c12a80f` docs(track-5-bank): add SDD for bank reconciliation scaffold
2. `1b26d40` feat(track-5-bank): scaffold bank_reconciliation domain module with 6 matchers
3. `1af2eae` feat(track-5-bank): add bank.reconciliation.v1.json workflow template
4. `279e31a` docs(track-5-bank): update plan with implementation status overnight 2026-05-17

## Files Created

- `docs/design/sprint-10-bank-reconciliation-sdd.html`
- `services/domain/bank_reconciliation/__init__.py`
- `services/domain/bank_reconciliation/core.py`
- `services/domain/bank_reconciliation/schemas.py`
- `services/domain/bank_reconciliation/reports.py`
- `services/domain/bank_reconciliation/matchers/__init__.py`
- `services/domain/bank_reconciliation/matchers/exact.py`
- `services/domain/bank_reconciliation/matchers/fuzzy.py`
- `services/domain/bank_reconciliation/matchers/reference.py`
- `services/domain/bank_reconciliation/matchers/date_window.py`
- `services/domain/bank_reconciliation/matchers/partial.py`
- `services/domain/bank_reconciliation/matchers/manual.py`
- `services/domain/bank_reconciliation/transformers/__init__.py`
- `services/domain/bank_reconciliation/transformers/bank_statement.py`
- `services/domain/bank_reconciliation/transformers/erp_export.py`
- `templates/bank.reconciliation.v1.json`

## Remaining TBDs

All matcher implementations raise `NotImplementedError` pending Finance confirmation:
- Fuzzy description similarity threshold
- Allowed date drift days (reference-only)
- N days for date-window rule
- Grouping rules for partial matching
- Bank statement column schema per bank
- ERP export column schema
