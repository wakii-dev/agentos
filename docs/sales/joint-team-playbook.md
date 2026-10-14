# Joint Team Playbook — FPT + Customer Engagement

> **Version:** 1.0
> **Purpose:** Operating model for joint FPT-Customer teams during pilot and production engagements.
> **Applies to:** All external customer AgentOps engagements.

---

## RACI Matrix

| Activity | FPT Engagement Lead | FPT Engineers | Customer Sponsor | Customer Tech Lead | Customer Engineers |
|----------|--------------------:|:-------------:|:----------------:|:-----------------:|:-----------------:|
| Pilot scope definition | A | C | R | C | I |
| Architecture design | R | R | I | A | C |
| Data access provisioning | C | I | A | R | R |
| Agent development | R | R | I | C | C |
| Integration development | C | R | I | C | R |
| Testing & validation | A | R | I | C | R |
| Security review | R | R | I | A | C |
| Go-live decision | C | I | A | R | I |
| Production monitoring | R | R | I | C | C |
| Incident response | R | R | I | A | C |
| KPI measurement | R | C | A | C | I |
| Quarterly review | R | C | A | C | I |
| Knowledge transfer | R | R | I | A | R |
| Contract renewal | C | I | A | I | I |

**Legend:** R = Responsible, A = Accountable, C = Consulted, I = Informed

---

## Weekly Cadence

### Monday — Planning Sync (30 min)
- **Attendees:** FPT Engagement Lead + Customer Tech Lead
- **Agenda:** Week priorities, blockers, resource needs
- **Output:** Updated task board, blocker escalation if needed

### Wednesday — Technical Standup (15 min)
- **Attendees:** All engineers (FPT + Customer)
- **Agenda:** Progress, blockers, help needed
- **Format:** Async-first (Slack/Teams update); sync only if blockers exist

### Friday — Status Report (async)
- **Owner:** FPT Engagement Lead
- **Distribution:** Customer Sponsor + Tech Lead + FPT Director
- **Format:** 1-page summary: progress vs. plan, risks, metrics, next week focus
- **Template:** `docs/sales/templates/weekly-status-template.md`

### Monthly — Steering Review (60 min)
- **Attendees:** FPT Director + Customer VP/CTO
- **Agenda:** KPI progress, budget status, scope changes, strategic alignment
- **Output:** Decision log, approved changes, updated timeline

---

## Escalation Framework

| Level | Trigger | Escalation To | Response Time |
|-------|---------|---------------|---------------|
| L1 — Operational | Task blocked >1 day | FPT Engagement Lead + Customer Tech Lead | 4h |
| L2 — Project | Milestone at risk, scope change needed | FPT Director + Customer Sponsor | 1 business day |
| L3 — Strategic | Budget overrun >10%, relationship issue, contract dispute | FPT VP + Customer C-level | 3 business days |
| L4 — Critical | Data breach, legal issue, service termination risk | FPT Legal + Customer Legal | Immediate |

### Escalation Process
1. Identify issue and classify level
2. Notify appropriate parties (email + chat)
3. Schedule resolution meeting within response time
4. Document decision and action items
5. Follow up until resolved; update status report

---

## Knowledge Transfer Plan

### Phase 1: During Pilot (Weeks 1–12)
| Activity | Frequency | FPT Delivers | Customer Receives |
|----------|-----------|-------------|-------------------|
| Architecture walkthrough | Week 2 | System design doc + live session | Understanding of platform |
| Pair programming | Weekly | FPT engineer leads | Customer engineer shadows |
| Runbook creation | Ongoing | Draft runbooks | Review and customize |
| Training enrollment | Week 4 | Foundation cert access | ≥ 3 engineers enrolled |

### Phase 2: Transition to Production (Weeks 12–16)
| Activity | Frequency | FPT Delivers | Customer Receives |
|----------|-----------|-------------|-------------------|
| Operations handover | Week 12–13 | Full runbook + monitoring setup | Operational capability |
| Incident response drill | Week 14 | Simulated incident | Response practice |
| Solo operation (supervised) | Week 15–16 | FPT on standby | Customer operates independently |
| Sign-off | Week 16 | Transition complete certificate | Full ownership |

### Phase 3: Ongoing Support (Post-Transition)
| Activity | Frequency | FPT Delivers | Customer Receives |
|----------|-----------|-------------|-------------------|
| Quarterly optimization review | Quarterly | Analysis + recommendations | Improvement plan |
| Platform updates | As released | Release notes + migration guide | Updated platform |
| Advanced training | As needed | Professional cert access | Deep expertise |
| Escalation support | As needed | L3 engineering support | Complex issue resolution |

---

## Runbook Ownership

| Runbook | Initial Author | Ongoing Owner | Review Cadence |
|---------|---------------|---------------|----------------|
| Deployment procedures | FPT DevOps | Customer DevOps (post-transition) | Quarterly |
| Incident response | FPT SRE | Customer SRE (post-transition) | Monthly |
| Data pipeline operations | FPT Data Eng | Customer Data Eng (post-transition) | Quarterly |
| Security procedures | FPT Security | Joint (shared responsibility) | Monthly |
| Business continuity | FPT + Customer | Customer (post-transition) | Semi-annual |

---

## Communication Channels

| Channel | Purpose | Participants | SLA |
|---------|---------|-------------|-----|
| Slack/Teams shared channel | Daily communication, quick questions | All team members | 4h response (business hours) |
| Email | Formal communications, decisions, escalations | Leads + sponsors | 1 business day |
| Video call (scheduled) | Weekly syncs, reviews, presentations | Per meeting type | As scheduled |
| Incident bridge | Active incidents only | On-call engineers | Immediate |
| Document sharing (Confluence/SharePoint) | Specifications, runbooks, reports | All team members | N/A |

---

## Onboarding Checklist (New Team Member)

### FPT Engineer Joining
- [ ] NDA signed with customer
- [ ] Access to customer systems (VPN, repos, tools)
- [ ] Read: pilot scope document, architecture doc, runbooks
- [ ] Meet: customer tech lead (intro call)
- [ ] Complete: customer security awareness training (if required)

### Customer Engineer Joining
- [ ] Access to AgentOps platform (dev environment)
- [ ] Enrolled in Foundation certification
- [ ] Read: platform architecture doc, API documentation
- [ ] Meet: FPT engagement lead (intro call)
- [ ] Complete: AgentOps platform orientation (2h self-paced)

---

## Conflict Resolution

1. **Technical disagreements:** Data-driven decision; prototype both approaches if needed; FPT architect has final call on platform decisions; customer has final call on business logic
2. **Priority conflicts:** Customer sponsor decides business priority; FPT lead decides technical sequencing
3. **Resource conflicts:** Escalate to L2 within 1 business day; temporary reallocation while resolving
4. **Scope disagreements:** Refer to signed pilot scope document; any change requires written change request

---

## Exit Criteria (Engagement Completion)

| # | Criterion | Verification |
|---|-----------|-------------|
| 1 | All pilot KPIs measured and reported | Final KPI report delivered |
| 2 | Knowledge transfer complete | Customer can operate independently for 2 weeks |
| 3 | Documentation delivered | All runbooks, architecture docs, API docs |
| 4 | Training complete | ≥ 3 customer engineers Foundation-certified |
| 5 | Data handling verified | All temporary data deleted; deletion certificate |
| 6 | Transition or termination agreed | Contract decision documented |
