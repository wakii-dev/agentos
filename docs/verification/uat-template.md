# UAT Test Execution Evidence — Sprint 09 Finance E2E

**Environment**: [UAT / Staging URL]  
**Date Range**: [Start] — [End]  
**Facilitator**: [Name]

---

## Scenario 1: Manual Upload Flow (Happy Path)

| Case ID | Steps | Expected | Actual | Pass/Fail | Tester | Date | Screenshots | Notes |
|---------|-------|----------|--------|-----------|--------|------|-------------|-------|
| 1.1 | Login via Keycloak as finance.operator | Redirect to dashboard, see "New Run" | | | | | `screenshots/s1/1.1/` | |
| 1.2 | Create new run: template "Finance Tax Reconciliation", chain "fptshop" | Run form with date inputs + file upload | | | | | `screenshots/s1/1.2/` | |
| 1.3 | Upload CQT File1 (HDDT) + File2 (MTT) + BI CSV | Files accepted, preview shows row counts ≤ 5s | | | | | `screenshots/s1/1.3/` | |
| 1.4 | Review column mapping suggestion | AI suggests mapping with confidence % | | | | | `screenshots/s1/1.4/` | |
| 1.5 | Start run | All steps complete within 2 min for sample data | | | | | `screenshots/s1/1.5/` | |
| 1.6 | View results: DS_HD_Lech, HD_CQT_Loi, HD_BCBH_Loi | 3 Excel reports downloadable, ≥ 95% accuracy | | | | | `screenshots/s1/1.6/` | |

---

## Scenario 2: Live Fetch Flow

| Case ID | Steps | Expected | Actual | Pass/Fail | Tester | Date | Screenshots | Notes |
|---------|-------|----------|--------|-----------|--------|------|-------------|-------|
| 2.1 | Login browser session for CQT portal | Session captured, valid ≥ 30 min | | | | | `screenshots/s2/2.1/` | |
| 2.2 | Login browser session for BI portal | Session captured and valid | | | | | `screenshots/s2/2.2/` | |
| 2.3 | Create run with live_mode=true, 1 month range | Fetch completes within 5 min | | | | | `screenshots/s2/2.3/` | |
| 2.4 | Verify fetched data matches portal | Row counts match manual export (±0) | | | | | `screenshots/s2/2.4/` | |
| 2.5 | Run completes, reports generated | Same quality as manual upload | | | | | `screenshots/s2/2.5/` | |

---

## Scenario 3: Approval Flow

| Case ID | Steps | Expected | Actual | Pass/Fail | Tester | Date | Screenshots | Notes |
|---------|-------|----------|--------|-----------|--------|------|-------------|-------|
| 3.1 | Run detects invalid invoices | Status = "awaiting_approval" | | | | | `screenshots/s3/3.1/` | |
| 3.2 | Approver sees request in inbox | Summary shows count + invoice types | | | | | `screenshots/s3/3.2/` | |
| 3.3 | Approver approves | Run continues, resubmit in audit trail | | | | | `screenshots/s3/3.3/` | |
| 3.4 | Approver rejects | Run completes without resubmit, reason recorded | | | | | `screenshots/s3/3.4/` | |

---

## Scenario 4: Error Handling & Edge Cases

| Case ID | Steps | Expected | Actual | Pass/Fail | Tester | Date | Screenshots | Notes |
|---------|-------|----------|--------|-----------|--------|------|-------------|-------|
| 4.1 | Upload wrong file format (PDF) | Clear error message, no crash, retry possible | | | | | `screenshots/s4/4.1/` | |
| 4.2 | Session expired during live fetch | Retry message, no data loss, run can resume | | | | | `screenshots/s4/4.2/` | |
| 4.3 | Unauthorized user tries to approve | 403 Forbidden, audit logged | | | | | `screenshots/s4/4.3/` | |
| 4.4 | Empty CQT file (0 invoices) | Run completes with 0-row report, no crash | | | | | `screenshots/s4/4.4/` | |
| 4.5 | Duplicate run for same date range | Warning shown, no silent overwrite | | | | | `screenshots/s4/4.5/` | |

---

## Scenario 5: Audit & Compliance

| Case ID | Steps | Expected | Actual | Pass/Fail | Tester | Date | Screenshots | Notes |
|---------|-------|----------|--------|-----------|--------|------|-------------|-------|
| 5.1 | Auditor views run history | All runs visible, filter by date/status works | | | | | `screenshots/s5/5.1/` | |
| 5.2 | Auditor views run detail | Full step timeline with timestamps + actors | | | | | `screenshots/s5/5.2/` | |
| 5.3 | Auditor downloads artifacts | All 3 reports downloadable, match operator view | | | | | `screenshots/s5/5.3/` | |
| 5.4 | Auditor cannot modify or approve | No action buttons visible, RBAC enforced | | | | | `screenshots/s5/5.4/` | |

---

## Summary

| Scenario | Total Cases | Pass | Fail | Blocked | Notes |
|----------|-------------|------|------|---------|-------|
| 1. Manual Upload | 6 | | | | |
| 2. Live Fetch | 5 | | | | |
| 3. Approval Flow | 4 | | | | |
| 4. Error Handling | 5 | | | | |
| 5. Audit & Compliance | 4 | | | | |
| **Total** | **24** | | | | |

## Sign-off

| Role | Name | Signature | Date |
|------|------|-----------|------|
| Finance Tax Lead | | | |
| Finance Approver | | | |
| QA Facilitator | | | |
| Platform Lead | | | |
