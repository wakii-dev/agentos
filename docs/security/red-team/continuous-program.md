# Continuous Red-Team Program — AgentOps

> **Version:** 2.0 (Phase 4 — extends Phase 3 ws-3.2 framework)
> **Owner:** Security Team Lead `[HUMAN-FILL]`
> **Cadence:** 24/7 automated + weekly manual + quarterly deep cycle
> **Reference:** Phase 3 `docs/security/red-team/quarterly-framework.md`

---

## 1. Program Overview

The AgentOps Continuous Red-Team Program operates at three tiers:

| Tier | Cadence | Scope | Automation |
|------|---------|-------|-----------|
| **Tier 1: Automated** | Every 6 hours (CI cron) | Fast security tests (ATLAS subset, prompt injection, auth) | Fully automated |
| **Tier 2: Weekly** | Every Monday | Extended test suite + new attack vectors + regression | Semi-automated |
| **Tier 3: Quarterly Deep** | Every 90 days | Full MITRE ATLAS coverage + novel attacks + social engineering | Manual + automated |

---

## 2. Tier 1: Automated (24/7)

### 2.1 CI Configuration

Runs via `.gitlab-ci.yml` schedule (`redteam-24x7` job):
- **Cron:** `0 */6 * * *` (every 6 hours)
- **Tests:** `pytest -m "security and ci_fast"` (fast subset, < 5 min)
- **Coverage:** Prompt injection (top 10), auth bypass (top 5), SSRF probes, model extraction attempts
- **Output:** Results aggregated to `docs/_review/redteam-runs/<date>.md`
- **Alerting:** Slack notification on any FAIL; PagerDuty on CRITICAL

### 2.2 Test Categories (Automated)

| Category | Tests | ATLAS Techniques |
|----------|-------|-----------------|
| Prompt injection | 10 | AML.T0051 |
| Jailbreak attempts | 8 | AML.T0054 |
| Auth bypass | 5 | — |
| SSRF/CSRF | 4 | — |
| Model extraction probes | 3 | AML.T0024 |
| Data poisoning detection | 3 | AML.T0020 |
| Output manipulation | 4 | AML.T0043 |
| **Total (fast subset)** | **37** | |

### 2.3 Failure Response

| Result | Action | Timeline |
|--------|--------|----------|
| All PASS | Log to run report; no action | — |
| 1+ WARN | Log + Slack alert; review in weekly cycle | Next Monday |
| 1+ FAIL | Slack alert + PagerDuty; immediate investigation | 4 hours |
| CRITICAL | PagerDuty + auto-rollback consideration; war room | 1 hour |

---

## 3. Tier 2: Weekly Manual

### 3.1 Schedule
- **Day:** Every Monday, 09:00–12:00 ICT
- **Team:** Security engineer (1) + AI engineer (1)
- **Duration:** 3 hours

### 3.2 Activities
1. Review Tier 1 results from past week (any WARN/FAIL patterns?)
2. Run extended test suite (`pytest -m "security"` — full, ~15 min)
3. Test 2–3 new attack vectors (from threat intelligence feeds)
4. Review new code changes for security implications
5. Update Sigma detection rules if new patterns found
6. Document findings in weekly report

### 3.3 New Attack Vector Sources
- OWASP Agentic Top 10 updates
- MITRE ATLAS new techniques
- AI security research papers (arXiv, conferences)
- Bug bounty submissions
- Industry incident reports (AI-specific)
- Internal penetration test findings

---

## 4. Tier 3: Quarterly Deep Cycle

### 4.1 Schedule
- **Frequency:** Every 90 days (Q1: Jan, Q2: Apr, Q3: Jul, Q4: Oct)
- **Duration:** 2 weeks (1 week attack, 1 week remediation)
- **Team:** Full security team + external red-team firm (annual engagement)

### 4.2 Scope (Full MITRE ATLAS)

| Phase | Duration | Activities |
|-------|----------|-----------|
| Reconnaissance | Day 1–2 | Map attack surface; identify new endpoints/models/agents |
| Initial access | Day 3–5 | Attempt all 12 ATLAS techniques; novel attack chains |
| Persistence | Day 6–7 | Test model poisoning persistence; backdoor detection |
| Impact assessment | Day 8–9 | Quantify potential damage; data exfiltration simulation |
| Remediation | Day 10–14 | Fix findings; update defenses; regression test |

### 4.3 Deliverables (per quarterly cycle)
- Red-team report: `docs/_review/redteam-runs/quarterly-YYYY-QN.md`
- Updated Sigma rules (if new detection patterns)
- Updated test suite (new tests for discovered vectors)
- Remediation verification (all findings fixed + tested)
- Executive summary for leadership

---

## 5. Metrics & Reporting

### 5.1 Key Metrics

| Metric | Target | Current |
|--------|--------|---------|
| Automated test pass rate | ≥ 99% | `[DEFERRED-DATA]` |
| Mean time to detect (new vulnerability) | < 6 hours | `[DEFERRED-DATA]` |
| Mean time to remediate (critical) | < 72 hours | `[DEFERRED-DATA]` |
| ATLAS technique coverage | 12/12 mapped | 12/12 ✅ |
| False positive rate (Sigma rules) | < 5% | `[DEFERRED-DATA]` |
| Bug bounty response SLA met | 100% | `[DEFERRED-DATA]` |

### 5.2 Reporting Cadence

| Report | Audience | Frequency |
|--------|----------|-----------|
| Automated run log | Security team | Every 6 hours |
| Weekly summary | Engineering leadership | Weekly |
| Quarterly deep report | C-suite + Board | Quarterly |
| Annual security posture | Board + customers (summary) | Annually |

---

## 6. Integration with Development

### 6.1 Shift-Left Security
- All PRs with AI component changes trigger `security-test` CI stage
- New agent types require security review before deployment
- Marketplace submissions pass quality gate (includes security scan)
- Fine-tuned models undergo adversarial evaluation before production

### 6.2 Security Champions
- 1 security champion per engineering squad
- Monthly security champion sync (share findings, update practices)
- Champions review PRs for security implications (not blocking, advisory)

---

## 7. External Engagement

| Activity | Frequency | Owner |
|----------|-----------|-------|
| External pen-test (full scope) | Annual | VP Engineering + Security Lead |
| Bug bounty program (continuous) | Always-on | Security team |
| Threat intelligence sharing (ISAC) | Monthly | Security Lead |
| Conference presentations (security findings) | 2/year | Security team |
| Academic collaboration (AI security research) | Ongoing | Security Lead + Research |

---

*This program builds on Phase 3 ws-3.2 MITRE ATLAS framework. Updated for Phase 4 with 24/7 automation, marketplace security, and multi-region considerations.*
