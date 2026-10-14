# ADR-0020 — RBAC HR Extension: 4 new roles for HR domain pack

**Status:** Accepted
**Date:** 2026-05-23
**Decider:** vendor.01@frt.vn (AgentOps Engineering)
**Affected pillars:** Pillar 04 (BE — auth.py) · Pillar 06 (Governance — Keycloak) · HR Domain Pack
**Related:** ADR-0006 (RBAC matrix v1), WS 2.1 (CASAN Phase 2)

---

## Context

Phase 2 WS 2.1 introduces the HR domain pack (payroll anomaly detection, recruitment screening, performance review). These workflows handle sensitive employee data (salary, health, contracts, national IDs) and require role-based access control distinct from the existing finance roles.

The existing RBAC matrix (ADR-0006) defines 5 finance roles + 3 builder roles. HR workflows need their own role hierarchy to enforce:
- Separation of duties (operator cannot approve)
- Audit trail (auditor has read-only access)
- Data minimization (only authorized roles see HR PII)

## Decision

Extend the closed-set RBAC inventory with 4 new HR roles:

| Role | Description | Permissions |
|------|-------------|-------------|
| `hr.lead` | Senior HR ops — starts workflows, manages templates, can approve | start_workflow, view_reports, manage_templates, approve |
| `hr.operator` | HR staff — executes workflows, views reports | start_workflow, view_reports |
| `hr.approver` | HR manager — approves workflow outputs only | approve, view_reports |
| `hr.auditor` | Compliance/audit — read-only access to HR audit logs | view_reports, view_audit_log |

### Permission matrix (HR endpoints)

| Action | hr.lead | hr.operator | hr.approver | hr.auditor | platform.admin |
|--------|---------|-------------|-------------|------------|----------------|
| Start HR workflow | ✅ | ✅ | ❌ | ❌ | ✅ |
| View HR reports | ✅ | ✅ | ✅ | ✅ | ✅ |
| Manage HR templates | ✅ | ❌ | ❌ | ❌ | ✅ |
| Approve HR outputs | ✅ | ❌ | ✅ | ❌ | ✅ |
| View HR audit log | ✅ | ❌ | ❌ | ✅ | ✅ |
| Access raw HR PII | ❌ | ❌ | ❌ | ❌ | ❌ |

**Note:** Raw HR PII (salary amounts, national IDs, health data) is NEVER exposed in API responses. All HR data passes through the redactor (policies r7-r12) before reaching any role. The `hr.auditor` sees redacted audit logs only.

### Redaction policy binding

| Policy | Applied when | Masks |
|--------|-------------|-------|
| r7 (salary_numeric) | Any HR workflow output containing compensation data | Salary amounts, bonus figures |
| r8 (health_medical) | Health-related data in HR records | Medical conditions, diagnoses |
| r9 (contract_clauses) | Contract review workflows | Specific clause content |
| r10 (national_id) | Any HR record with CCCD/CMND | 9-digit CMND, 12-digit CCCD |
| r11 (home_address) | Employee profile data | Street addresses |
| r12 (family_info) | Dependent/family data | Spouse, children, parent info |

## Implementation

1. **Keycloak realm** (`infra/keycloak/realm-export.json`): 4 new realm roles + 4 groups.
2. **HR templates** (`templates/hr.*.json`): `owner_role: "hr.lead"`, `approver_role: "hr.approver"`.
3. **Redactor** (`services/runtime/ai/redactor.py`): `register_hr_policies()` adds r7-r12.
4. **BE auth** (future): When HR API endpoints are added, gate with `require_role("hr.lead", "hr.operator", "platform.admin")` etc.

## Consequences

### Positive
- HR data access is explicitly gated — no implicit "any authenticated user can see salary data".
- Redaction policies ensure PII never leaks to LLM or API responses.
- Audit trail shows exactly which role accessed what.

### Negative
- 4 more roles to manage in Keycloak; realm config grows.
- HR endpoints (future) need explicit `require_role` gates — more code.

### Neutral
- `platform.admin` retains superset access (consistent with ADR-0006 pattern).
- HR roles do NOT grant access to finance workflows and vice versa.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Reuse `finance.*` roles for HR | Violates separation of concerns; HR and finance have different data sensitivity profiles |
| A2 | Single `hr.user` role | Insufficient granularity; cannot enforce approval separation |
| A3 | Permission-string model (`can_view_salary`) | Premature; only 4 roles needed now. Revisit if HR grows to 10+ roles |

## References

- ADR-0006: RBAC matrix v1 (finance + builder roles)
- CASAN Roadmap §3.1 WS 2.1: HR domain pack requirements
- VN Labor Law: overtime cap 200h/month (Điều 107, Bộ luật Lao động 2019)
- PDPA/GDPR: data minimization principle for employee PII
