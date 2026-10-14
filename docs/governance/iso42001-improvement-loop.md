# ISO 42001 Continuous Improvement Loop

> **Document ID:** AIMS-IMP-001
> **Version:** 1.0
> **Owner:** Platform Engineering Lead
> **Last Reviewed:** 2026-05-23

---

## 1. Purpose

Define the closed-loop process for identifying, tracking, and resolving nonconformities and improvement opportunities within the AI Management System.

## 2. Process Flow

```
Finding → Ticket → Fix → Verify → Close → Re-audit
   ↑                                          |
   └──────────────────────────────────────────┘
```

### 2.1 Finding Identification

Sources:
- Internal audit drills (quarterly)
- CASAN self-assessment tool (`services/iso42001/self_assess.py`)
- Incident post-mortems
- Management review actions
- External surveillance audit observations

### 2.2 Finding Classification

| Severity | Definition | SLA |
|----------|-----------|-----|
| Major NC | Control absent or systematically failing | 30 days |
| Minor NC | Control exists but partially ineffective | 60 days |
| Observation | Improvement opportunity, no nonconformity | Next quarter |
| Positive | Good practice worth replicating | Document only |

### 2.3 Ticket Creation

Each finding → Jira ticket (or equivalent) with:
- **Title:** `[ISO42001] {clause} — {finding summary}`
- **Priority:** Maps from severity (Major=P1, Minor=P2, Observation=P3)
- **Labels:** `iso42001`, `audit-finding`, `{clause-number}`
- **Due date:** Per SLA above
- **Assignee:** Control owner from SoA

Automation: `scripts/iso42001-finding-to-ticket.py` (dry-run default)

### 2.4 Corrective Action

Owner implements fix following standard development workflow:
1. Root cause analysis (5-why or fishbone)
2. Corrective action plan
3. Implementation (code/doc/process change)
4. Evidence of effectiveness

### 2.5 Verification

Verifier (different from implementer) confirms:
- Root cause addressed (not just symptom)
- Control now effective
- No regression in related controls
- Evidence documented

### 2.6 Closure & Re-audit

- Finding ticket closed with evidence link
- Next audit drill includes re-test of previously failed control
- Trend analysis: recurring findings → systemic improvement needed

## 3. Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Finding closure rate | ≥ 90% within SLA | Monthly |
| Repeat findings | ≤ 10% | Quarterly |
| Time to close (Major NC) | ≤ 30 days | Per finding |
| Improvement actions implemented | ≥ 80% | Quarterly |

## 4. Automation

- `scripts/iso42001-finding-to-ticket.py` — creates tickets from audit findings
- `services/iso42001/self_assess.py --phase=2` — automated conformity scoring
- Grafana dashboard: finding aging, closure trends

## 5. Review

This process is reviewed:
- Annually as part of management review
- After each internal audit cycle
- When finding patterns indicate process ineffectiveness
