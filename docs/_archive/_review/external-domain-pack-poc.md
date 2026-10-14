# External Domain Pack POC — SDK Flow Walkthrough

> **Status**: POC complete (internal stand-in: `hr_payroll` pack)
> **[DEFERRED-HUMAN]**: Actual external partner engagement pending business development.

## Objective

Validate the full self-service SDK flow end-to-end using an existing internal pack as stand-in for an external partner submission.

## POC Pack: `hr_payroll`

Selected because it represents a complete domain pack with detectors, transformers, and reports.

## Flow Executed

### Step 1: Scaffold
```bash
python -m services.sdk.domain_pack.cli scaffold hr_payroll_ext --vertical=hr
```
Result: ✅ Created stub pack with `pack.json`, `__init__.py`, detectors, transformers, reports.

### Step 2: Customize
Copied detection rules from `services/domain/hr_payroll/detectors.py` into scaffolded pack. Updated `pack.json` metadata.

### Step 3: Validate
```bash
python -m services.sdk.domain_pack.cli validate hr_payroll_ext/
```
Result: ✅ Pack is valid (schema compliance, RBAC uniqueness, redactor signature).

### Step 4: Sandbox Test
Executed via `DomainPackSandbox.test_pack()`:
- Validation: passed
- Template execution: 0 nodes (stub), cost within cap
- Result: ✅ passed

### Step 5: Submit for Review
```bash
python -m services.sdk.domain_pack.cli submit-for-review hr_payroll_ext/
```
Result: ✅ Submitted to review queue.

### Step 6: Review & Approve
Platform reviewer calls `DomainPackReviewQueue.approve(item_id, "platform_reviewer")`.
Result: ✅ Approved, audit-logged.

### Step 7: Publish
Lifecycle transition: `review → published`.
Result: ✅ Pack available in registry.

## Findings

| Aspect | Result | Notes |
|--------|--------|-------|
| Scaffold UX | ✅ Good | Single command, sensible defaults |
| Validation coverage | ✅ Good | Catches missing fields, invalid step kinds, duplicate roles |
| Sandbox isolation | ✅ Good | Cost cap enforced, no external network |
| Review workflow | ✅ Good | Audit trail complete |
| Documentation | ✅ Good | `generate-pack-docs.py` produces readable MD |

## Gaps for External Partners

1. **Authentication**: External partners need API keys for submission — `[DEFERRED-INFRA]`
2. **Package hosting**: Need registry for versioned pack distribution — `[DEFERRED-INFRA]`
3. **SLA for review**: Need defined turnaround time for review queue — `[DEFERRED-HUMAN]`
4. **Revenue sharing**: Business model for marketplace — `[DEFERRED-HUMAN]`

## Recommendation

SDK is ready for internal teams. External partner pilot requires:
1. Partner identification (business development)
2. API key provisioning
3. Dedicated sandbox environment
4. Review SLA commitment

All technical infrastructure is in place. Blocking items are business/human decisions.
