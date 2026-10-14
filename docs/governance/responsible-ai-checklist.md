# Responsible AI Checklist — Pre-Production Gate

> **Document ID:** AIMS-RAI-001
> **Version:** 1.0
> **Owner:** AI Governance Board
> **Last Reviewed:** 2026-05-23
> **Applies to:** All workflows at DelegationLevel L3+ before production deployment

---

## Purpose

Per CASAN §14.4, this 10-item checklist is mandatory for any AI workflow operating at
DelegationLevel L3 or above before production deployment. The checklist is validated
programmatically by `services/runtime/ai/responsible_ai_check.py`.

## Checklist Items

| # | Item | Description |
|---|------|-------------|
| 1 | **data_privacy_verified** | PII redaction confirmed; no personal data reaches LLM without masking. Redactor policy assigned and tested. |
| 2 | **security_threats_assessed** | OWASP Agentic + MAESTRO risks reviewed for this workflow. Prompt injection guardrails active. |
| 3 | **human_oversight_defined** | Escalation path documented. DelegationLevel appropriate for risk. Approval gates configured. |
| 4 | **bias_fairness_evaluated** | Output tested for demographic bias. No discriminatory decision logic. Ground truth validation covers diverse cases. |
| 5 | **transparency_documented** | System prompts documented. Audit trail enabled. Users informed AI is involved in process. |
| 6 | **error_handling_tested** | Graceful degradation verified. Circuit breaker tested. Fallback to deterministic path confirmed. |
| 7 | **performance_baselined** | Latency, token usage, cost per invocation measured. Thresholds set in monitoring. |
| 8 | **data_quality_validated** | 6 Data Standards (Đúng/Đủ/Sạch/Sống/Thống nhất/Dùng chung) verified for input data sources. |
| 9 | **rollback_plan_ready** | Rollback procedure documented. Feature flag available to disable AI path. Previous version deployable. |
| 10 | **stakeholder_approval_obtained** | Domain owner and governance board sign-off recorded. Risk acceptance documented for residual risks. |

## Validation

The checklist is validated by `services/runtime/ai/responsible_ai_check.py`:

```python
from services.runtime.ai.responsible_ai_check import validate_checklist

result, errors = validate_checklist({
    "data_privacy_verified": True,
    "security_threats_assessed": True,
    "human_oversight_defined": True,
    "bias_fairness_evaluated": True,
    "transparency_documented": True,
    "error_handling_tested": True,
    "performance_baselined": True,
    "data_quality_validated": True,
    "rollback_plan_ready": True,
    "stakeholder_approval_obtained": True,
})
assert result is True
assert errors == []
```

## Integration with Delegation Levels

- **L0–L2:** Checklist recommended but not enforced (human always in the loop)
- **L3–L4:** Checklist **mandatory** — deployment blocked if any item is False
- **L5:** Not active for finance domain (CASAN deferral)

## Workflow

1. Developer/operator fills checklist during workflow configuration in Builder UI
2. `validate_checklist()` called as pre-deploy gate
3. If any item False → deployment blocked with list of failing items
4. Checklist state stored in workflow metadata for audit trail
5. Quarterly review of checklist items for relevance

## Review History

| Date | Reviewer | Changes |
|------|----------|---------|
| 2026-05-23 | CASAN Phase 1 WS 1.3 | Initial checklist created per CASAN §14.4 |
