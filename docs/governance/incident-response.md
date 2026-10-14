# AI Incident Response Procedure

> **Document ID:** AIMS-IRP-001
> **Version:** 1.0
> **Owner:** Security & Compliance Lead
> **Last Reviewed:** 2026-05-23

---

## 1. Scope

This procedure covers incidents involving AI/agent systems in AgentOps:
- Prompt injection or jailbreak exploitation
- Agent privilege escalation or unauthorized actions
- PII leakage through AI pipeline
- Model hallucination causing incorrect financial outputs
- Cost explosion from uncontrolled token consumption
- Agent loop or runaway execution

## 2. Severity Classification

| Severity | Definition | Response Time | Examples |
|----------|-----------|---------------|----------|
| P1 Critical | Data breach, financial loss, safety impact | 15 min | PII leaked to LLM, unauthorized transaction executed |
| P2 High | Service degradation, potential data exposure | 1 hour | Prompt injection detected in production, agent escalation |
| P3 Medium | Contained issue, no data loss | 4 hours | Hallucination in narrative (caught by validator), cost spike |
| P4 Low | Minor, no user impact | 24 hours | Eval harness degradation, telemetry gap |

## 3. Response Procedure

### 3.1 Detection

- **Automated:** OTel alerts, Grafana anomaly detection, prompt guardrail blocks logged
- **Manual:** User reports, validator review findings, audit log review
- **CI Gate:** Security test suite failure in pipeline

### 3.2 Containment (Immediate)

1. **Disable affected agent** — set `enabled: false` in agent registry or policy `deny` rule
2. **Circuit breaker** — LLM service circuit breaker auto-triggers on repeated failures
3. **Revoke credentials** — if API key compromise suspected, rotate immediately
4. **Isolate data** — if PII exposure, quarantine affected audit records

### 3.3 Investigation

1. Query `ai_invocations` table for affected time window
2. Review OTel traces for the workflow execution chain
3. Check prompt guardrail logs for blocked/allowed decisions
4. Correlate with deployment history (recent changes?)
5. Assess blast radius: which users/workflows affected?

### 3.4 Remediation

1. Deploy fix (hotfix branch → CI → UAT → PROD)
2. Update adversarial corpus if new attack vector discovered
3. Update Risk Register with new/modified risk entry
4. Add regression test to security test suite

### 3.5 Post-Incident Review

1. Root cause analysis within 48 hours (P1/P2) or 1 week (P3/P4)
2. Update OWASP Agentic mapping if new risk category
3. Update MAESTRO threat model if new threat identified
4. Publish lessons learned to team
5. Update this procedure if process gap found

## 4. Escalation Path

```
L1 (On-call Engineer) → L2 (Platform Lead) → L3 (Security Lead) → AI Governance Board
```

## 5. Communication

- **Internal:** Slack #agentops-incidents channel
- **Stakeholders:** Email to domain owners within 2 hours for P1/P2
- **Regulatory:** If PII breach confirmed, PDPA notification within 72 hours

## 6. Related Runbooks

- Production deployment: `docs/devops-deployment/production-deployment-runbook.md`
- Rollback procedure: `.kiro/steering/deploy.md` §9
- Key rotation: Provider-specific (see Risk Register controls)

## 7. Review

This procedure is reviewed quarterly and after every P1/P2 incident.
