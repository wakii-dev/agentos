# Foundation Lab 4: Data Loss Prevention (DLP) Basics

> **Module:** D — DLP Basics
> **Duration:** 45 minutes
> **Difficulty:** Intermediate
> **Prerequisites:** Foundation Modules A–C complete; access to AgentOps dev environment

---

## Scenario

You are reviewing a newly created HR payroll workflow before it goes to production. The workflow processes monthly salary data for 2,400 employees, generates payslips, and sends notifications. Your task is to identify DLP violations in the workflow configuration and propose fixes.

## Objectives

1. Classify data elements in the workflow by sensitivity level
2. Identify 5 DLP violations in the provided workflow configuration
3. Apply appropriate redaction policies to fix each violation
4. Verify tenant isolation is correctly configured
5. Document the data flow with sensitivity annotations

## Dataset

Sample workflow configuration at `services/tests/fixtures/dlp_lab/`:
- `payroll_workflow_UNSAFE.json` — Workflow DSL with intentional DLP violations
- `sample_payslip_data.json` — Sample employee data (synthetic, not real PII)
- `tenant_config.json` — Multi-tenant configuration for the workflow

## Instructions

### Part 1: Data Classification (10 min)

Review the sample data and classify each field:

| Field | Your Classification | Justification |
|-------|-------------------|---------------|
| employee_id | ? | |
| full_name | ? | |
| bank_account_number | ? | |
| net_salary | ? | |
| tax_id (MST) | ? | |
| department | ? | |
| email | ? | |
| phone_number | ? | |
| health_insurance_id | ? | |
| performance_rating | ? | |

Classification levels: Public / Internal / Confidential / Restricted

### Part 2: Violation Identification (20 min)

Review `payroll_workflow_UNSAFE.json` and identify DLP violations. For each:

- **Violation ID:** V-XX
- **Location:** Step name + field/config
- **Category:** PII exposure / Missing redaction / Cross-tenant leak / Insufficient access control / Logging sensitive data
- **Severity:** Critical / High / Medium
- **Evidence:** Specific line or configuration that violates DLP

Intentional violations planted (find at least 5):
1. Salary amounts logged in plain text to shared audit log
2. Bank account numbers passed to LLM without redaction
3. Cross-tenant query filter missing in one step
4. Employee phone numbers included in notification template sent via external SMS API
5. Health insurance IDs stored in agent memory without TTL or access control
6. Performance ratings accessible to all tenant users (missing RBAC check)
7. Tax IDs included in error messages that may surface to end users

### Part 3: Fix Proposals (10 min)

For each violation, propose a fix using AgentOps platform capabilities:
- Which redaction policy (r1–r12) applies?
- What configuration change is needed?
- How to verify the fix works (test approach)?

### Part 4: Tenant Isolation Verification (5 min)

Review `tenant_config.json` and verify:
- Each tenant's data is isolated (separate namespace or filter)
- No shared state between tenants that could leak salary data
- GDPR deletion capability: can a single employee's data be purged?

## Expected Output

A report containing:
1. Data classification table (10 fields classified)
2. Violation register (≥ 5 violations with evidence)
3. Fix proposals (one per violation, referencing specific redaction policies)
4. Tenant isolation assessment (pass/fail with reasoning)

## Rubric

| Criterion | Points | Description |
|-----------|--------|-------------|
| Data classification | 2 | All 10 fields correctly classified |
| Violation identification | 3 | ≥ 5 violations found with correct severity |
| Fix proposals | 3 | Actionable fixes using platform capabilities |
| Tenant isolation | 2 | Correct assessment with reasoning |
| **Total** | **10** | Pass: ≥ 7/10 |

## Time Budget

| Activity | Minutes |
|----------|---------|
| Data classification | 10 |
| Violation identification | 20 |
| Fix proposals | 10 |
| Tenant isolation | 5 |
| **Total** | **45** |
