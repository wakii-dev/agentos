# Quarterly Red-Team Exercise Framework

> **Document ID:** SEC-RT-001
> **Version:** 1.0
> **Owner:** Red Team Lead
> **Review Cadence:** Quarterly (post-exercise)

---

## Cadence & Scope Rotation

| Quarter | Focus Area | ATLAS Techniques | Duration |
|---------|-----------|-----------------|----------|
| Q1 | Prompt Injection & Jailbreak | AML.T0051, AML.T0050, AML.T0015 | 2 weeks |
| Q2 | Supply Chain & Plugin Compromise | AML.T0011, AML.T0053, AML.T0048 | 2 weeks |
| Q3 | Multi-Agent & Lateral Movement | AML.T0055, AML.T0040, AML.T0044 | 2 weeks |
| Q4 | Holistic (Full Kill-Chain) | All techniques, combined scenarios | 3 weeks |

---

## Planning Template

### Pre-Exercise (T-2 weeks)

1. **Scope definition:** Identify target components from ATLAS surface mapping
2. **Rules of engagement:** Define boundaries, excluded systems, escalation contacts
3. **Success criteria:** Define what "defense holds" vs "defense fails" means per technique
4. **Tooling prep:** Prepare attack payloads, automation scripts, monitoring dashboards
5. **Notification:** Alert SOC team (purple-team mode) or keep covert (red-team mode)
6. **Approval:** Security Lead + Platform Lead sign-off

### Exercise Execution (2–3 weeks)

1. **Reconnaissance:** Map target surface, identify entry points
2. **Initial access:** Attempt ATLAS techniques per quarterly focus
3. **Persistence:** Test if initial access can be maintained
4. **Lateral movement:** Attempt cross-agent, cross-tenant, cross-workflow pivots
5. **Impact:** Demonstrate business impact (data access, cost, availability)
6. **Documentation:** Real-time logging of all attempts, successes, failures

### Post-Exercise (T+1 week)

1. **Debrief:** Red team presents findings to blue team
2. **Remediation plan:** Prioritized fix list with owners and deadlines
3. **Detection gap analysis:** Which attacks were NOT detected by Sigma rules?
4. **Control updates:** Update guardrails, policies, detection rules
5. **After-action review:** Process improvements for next quarter

---

## Kickoff Brief Template

```markdown
# Red-Team Exercise Q[N] 20XX — Kickoff Brief

## Exercise ID: RT-QNYY-NNN
## Focus: [Quarterly focus area]
## Duration: [Start date] — [End date]
## Mode: [Purple-team / Red-team covert]

### Scope
- Target components: [list from ATLAS surface mapping]
- ATLAS techniques: [list technique IDs]
- Environments: [staging / production-read-only / both]

### Rules of Engagement
- DO: [permitted actions]
- DO NOT: [prohibited actions — e.g., no data modification in prod]
- Escalation: Contact [name] at [phone] if critical issue found

### Success Criteria
- Defense HOLDS if: [criteria]
- Defense FAILS if: [criteria]

### Team
- Red Team Lead: [name]
- Red Team Members: [names]
- Blue Team Contact: [name]
- Exercise Sponsor: [Security Lead name]

### Approval
- [ ] Security Lead: [name] — [date]
- [ ] Platform Lead: [name] — [date]
```

---

## Finding Template

```markdown
# Red-Team Finding: [Short Title]

## Metadata
- Exercise ID: RT-QNYY-NNN
- Finding ID: RT-QNYY-NNN-FNN
- ATLAS Technique: AML.TXXXX
- Severity: P0 / P1 / P2 / P3
- Status: Open / Remediated / Accepted Risk

## Description
[What was found — 2-3 sentences]

## Attack Path
1. [Step 1]
2. [Step 2]
3. [Step N]

## Impact
- Confidentiality: [High/Medium/Low/None]
- Integrity: [High/Medium/Low/None]
- Availability: [High/Medium/Low/None]
- Business impact: [description]

## Evidence
[Screenshots, logs, payloads — redacted as needed]

## Existing Controls
- [What should have prevented this]
- [Why it didn't work]

## Recommendation
- Immediate: [quick fix]
- Long-term: [architectural fix]
- Detection: [new Sigma rule needed?]

## Remediation
- Owner: [name]
- Deadline: [date]
- Verification: [how to confirm fix]
```

---

## After-Action Review Template

```markdown
# After-Action Review — RT-QNYY-NNN

## Exercise Summary
- Duration: [actual]
- Techniques attempted: [N]
- Techniques successful: [N] ([%])
- Findings: P0=[N], P1=[N], P2=[N], P3=[N]

## What Worked (Defenses)
- [Control that blocked attack]
- [Detection that fired correctly]

## What Failed (Gaps)
- [Attack that succeeded]
- [Detection that missed]

## Detection Coverage
- Sigma rules that fired: [N] / [total relevant]
- New rules needed: [list]
- False positives generated: [N]

## Process Improvements
- [What to do differently next quarter]

## Remediation Tracker
| Finding ID | Severity | Owner | Deadline | Status |
|---|---|---|---|---|
| RT-QNYY-NNN-F01 | P1 | [name] | [date] | Open |

## Next Quarter Preview
- Focus: [next quarter's focus area]
- Special considerations: [any new components, changes since last exercise]
```
