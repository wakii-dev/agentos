# AgentOps On-Call Runbook

> **Document ID:** CASAN-OPS-001
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Senior AgentOps Engineer
> **Status:** Skeleton — to be expanded as team onboards

---

## Rotation Schedule

| Week | Primary | Secondary | Notes |
|------|---------|-----------|-------|
| Odd weeks | Senior AgentOps | Mid AgentOps | Senior leads P0/P1 |
| Even weeks | Mid AgentOps | Senior AgentOps | Mid leads P2/P3; escalates P0/P1 |

- Rotation: week-on/week-off (Monday 09:00 → Monday 09:00 ICT)
- Handoff: 15-min sync at rotation boundary
- Coverage: 24/7 for P0/P1; business hours (08:00–20:00 ICT) for P2/P3

---

## Severity Matrix

| Severity | Definition | Response SLA | Resolution SLA | Notification |
|----------|-----------|--------------|----------------|--------------|
| **P0** | Platform down; all agents non-functional; data loss risk | 5 min | 1 hour | Page + phone + Slack #incidents |
| **P1** | Major feature broken; >50% agents affected; security breach | 15 min | 4 hours | Page + Slack #incidents |
| **P2** | Single agent/domain degraded; performance breach; non-critical alert | 30 min | 8 hours | Slack #incidents |
| **P3** | Minor issue; cosmetic; non-urgent optimization | Next business day | 5 business days | Slack #ops-tickets |

---

## Pager / Channel Routing

| Channel | Purpose | Who |
|---------|---------|-----|
| PagerDuty (or equivalent) | P0/P1 pages | On-call primary |
| Slack `#agentops-incidents` | All incidents | Team + stakeholders |
| Slack `#agentops-alerts` | Automated alerts (Grafana) | On-call + bots |
| Email `agentops-oncall@` | External escalation | Rotation alias |

---

## Top 5 Incident Types — First-Response Actions

### 1. Agent Runtime Crash (Workflow Stuck)

**Symptoms:** Temporal workflow stuck in `Running` >SLA; pod CrashLoopBackOff; SSE stream disconnected.

**First Response:**
```bash
# Check pod status
kubectl get pods -n ho-agentops -l app=agentops-worker

# Get crash logs
kubectl logs -n ho-agentops deployment/agentops-worker --previous --tail=100

# Check Temporal workflow status
# (via Temporal UI or tctl)

# Restart if transient
kubectl rollout restart deployment/agentops-worker -n ho-agentops

# If persistent: check DB connectivity, check LLM API status
kubectl exec -n ho-agentops deployment/agentops-api -- python -c "
import os, psycopg
conn = psycopg.connect(os.environ['AGENTOPS_DB_URL'])
print('DB OK')
"
```

**Escalation:** If not resolved in 15 min → escalate to Validator Lead (possible eval/guardrail issue).

---

### 2. Token Cost Spike (Anomaly on `ai.tokens` metric)

**Symptoms:** Grafana alert: `ai_tokens_total` >2σ above 7-day rolling average; budget burn-rate alert.

**First Response:**
```bash
# Check which agent/tenant is spiking
# Query Prometheus:
# sum(rate(ai_tokens_total[5m])) by (agent_type, tenant_id)

# Check for runaway loops
kubectl logs -n ho-agentops deployment/agentops-worker --tail=200 | grep -i "token"

# If single tenant: check their workflow config for infinite loops
# If platform-wide: check if model changed (API version bump)

# Emergency: disable specific agent type via feature flag
# kubectl set env deployment/agentops-api AGENTOPS_DISABLE_AGENT_{TYPE}=1
```

**Escalation:** If spend >$100/hour unexpected → P1 → Senior + Engineering Manager.

---

### 3. Prompt-Injection Alert from `prompt_guardrail.py`

**Symptoms:** Alert on `prompt_guardrail_blocked_total` spike; security log entries.

**First Response:**
```bash
# Check blocked payloads (redacted in logs)
kubectl logs -n ho-agentops deployment/agentops-api --tail=100 | grep "guardrail"

# Verify block rate still ≥95%
# Check if legitimate traffic is being blocked (FP spike)

# If targeted attack: identify source tenant/IP
# If FP spike: check recent guardrail config changes

# DO NOT disable guardrail without Validator Lead approval
```

**Escalation:** Immediate → Validator Lead + Security & Compliance Lead. If data exfiltration suspected → P0.

---

### 4. Latency P95 Breach

**Symptoms:** Grafana alert: `http_request_duration_seconds{quantile="0.95"}` > threshold (e.g., 5s for API, 30s for agent execution).

**First Response:**
```bash
# Identify slow endpoint
# Query: histogram_quantile(0.95, rate(http_request_duration_seconds_bucket[5m])) by (handler)

# Check resource pressure
kubectl top pods -n ho-agentops

# Check DB connection pool
kubectl logs -n ho-agentops deployment/agentops-api --tail=50 | grep -i "pool\|timeout\|slow"

# Check LLM API latency (external dependency)
# If LLM provider degraded: nothing to do locally; document in incident

# Scale if resource-bound
kubectl scale deployment/agentops-api -n ho-agentops --replicas=3
```

**Escalation:** If sustained >30 min and user-impacting → P2 → Senior.

---

### 5. Data-Standards-Gate Fail Blocking Deploy

**Symptoms:** CI pipeline blocked at data-standards gate; `check-6-data-standards.py` returns non-zero.

**First Response:**
```bash
# Run locally to see which standard failed
python scripts/check-6-data-standards.py --domain tax_reconciliation

# Check if data source is stale (Sống standard)
# Check if schema changed (Đúng standard)
# Check if new domain pack missing config (Đủ standard)

# If false positive: verify with Validator Lead before override
# If real failure: block deploy, create P2 ticket for domain owner
```

**Escalation:** Domain Pack Owner → Validator Lead → Engineering Manager.

---

## Escalation Path

```
AgentOps Engineer (on-call)
    │
    ├── P2/P3: resolve directly
    │
    ├── P1: escalate within 15 min if not resolved
    │   └── Validator Lead (if eval/guardrail related)
    │       └── Engineering Manager
    │           └── CAIXO (if business impact)
    │
    └── P0: immediate escalation
        └── Senior AgentOps + Engineering Manager + CAIXO
```

---

## Postmortem Template

After every P0/P1 (and optionally P2):

```markdown
# Postmortem: [Incident Title]

## Summary
- **Severity:** P0/P1/P2
- **Duration:** [start] → [resolved] (X hours)
- **Impact:** [users/agents/revenue affected]

## Timeline
| Time (ICT) | Event |
|------------|-------|
| HH:MM | Alert fired |
| HH:MM | On-call acknowledged |
| HH:MM | Root cause identified |
| HH:MM | Fix deployed |
| HH:MM | Monitoring confirms resolution |

## Root Cause
[Technical explanation]

## Resolution
[What was done to fix]

## Lessons Learned
- What went well:
- What went poorly:
- Where we got lucky:

## Action Items
| # | Action | Owner | Due | Status |
|---|--------|-------|-----|--------|
| 1 | [action] | [name] | [date] | TODO |

## Prevention
[What systemic change prevents recurrence]
```

Link: Store postmortems in `docs/incidents/YYYY-MM-DD-{short-title}.md`.
