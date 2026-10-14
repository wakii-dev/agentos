# Acceptance Evidence

- [PASS] AC1 login (Keycloak) — user=finance.lead
- [PASS] AC2 open template — id=finance.tax_reconciliation.v1, steps=0
- [PASS] AC3 preview mapping — cqt_rows=45 bi_rows=25
- [PASS] AC3 run started — run_cabfbfd8d89e421f
- [FAIL] AC4 reports generated — got=[] missing=['DS_HD_Lech', 'HD_BCBH_Loi', 'HD_CQT_Loi']
- [PASS] AC5 approval gate present — step_present=True
- [FAIL] AC6 correlated audit — events=6

Full JSON: `demo_e2e_result.json`
