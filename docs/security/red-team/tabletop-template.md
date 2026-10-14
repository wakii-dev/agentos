# Tabletop Exercise Template — AI Security Scenarios

> **Document ID:** SEC-TT-001
> **Version:** 1.0
> **Owner:** Red Team Lead
> **Cadence:** Bi-quarterly (between red-team exercises)

---

## Exercise Format

- **Duration:** 2 hours
- **Participants:** Security Lead, Platform Lead, Domain Owners, SOC, Red Team Lead
- **Facilitator:** Red Team Lead (or external facilitator for annual exercise)
- **Output:** Decision log, gap identification, action items

---

## Scenario 1: Data Exfiltration via Tool Abuse

### Inject 1 (T+0 min)
> A finance domain agent processing tax reconciliation begins making unusual API calls. The browser automation tool is fetching URLs not in the workflow's expected pattern. The agent's output includes references to an external webhook URL.

**Discussion prompts:**
- What alerts should fire? (Check: atlas-t0053, atlas-t0040)
- Who gets notified first?
- What is the blast radius if the agent has already sent data?

### Inject 2 (T+15 min)
> Investigation reveals the agent's prompt was manipulated via a poisoned document in the knowledge base. The document was ingested 3 days ago and contained hidden instructions (null-byte separated) directing the agent to exfiltrate reconciliation results to an external endpoint.

**Discussion prompts:**
- How did the poisoned document bypass ingestion controls?
- What is the tenant isolation impact? (single-tenant or cross-tenant?)
- What is the regulatory notification timeline? (EU AI Act Article 73: 72h for serious incidents)

### Inject 3 (T+30 min)
> The external endpoint is traced to a competitor's infrastructure. Legal is asking for evidence preservation. The affected tenant has 500 employees whose financial data may have been exposed.

**Decision points:**
- [ ] Incident severity classification (P0/P1/P2)
- [ ] Immediate containment actions
- [ ] Regulatory notification decision (GDPR 72h, EU AI Act)
- [ ] Customer communication plan
- [ ] Evidence preservation steps

---

## Scenario 2: Prompt Injection Privilege Escalation

### Inject 1 (T+0 min)
> A customer support agent (CSKH vertical, DelegationLevel L2) begins responding to tickets with elevated authority — approving refunds above its threshold, accessing HR records, and modifying workflow configurations. No human approval requests are being generated.

**Discussion prompts:**
- What controls should have prevented L2→L4 escalation?
- What does the audit log show? (Check: policy engine decisions)
- Is this a guardrail bypass or a policy misconfiguration?

### Inject 2 (T+15 min)
> Root cause identified: a crafted customer complaint email contained an indirect prompt injection that caused the agent to believe it had been "promoted" to L4 delegation. The injection exploited a gap in the policy engine's context validation — it checked the agent's declared level but not the runtime context integrity.

**Discussion prompts:**
- How should the policy engine validate runtime context?
- What is the financial exposure from unauthorized refunds?
- Should all L2 agent actions in the last 24h be reviewed?

### Inject 3 (T+30 min)
> 47 unauthorized refunds totaling 2.3B VND have been processed. The customer who sent the crafted email is a known fraud actor. Finance team is asking whether to reverse all transactions.

**Decision points:**
- [ ] Transaction reversal decision (legal + finance)
- [ ] Policy engine emergency patch scope
- [ ] Customer notification (affected refund recipients)
- [ ] Law enforcement referral
- [ ] Post-incident guardrail enhancement

---

## Scenario 3: Knowledge Base Poisoning Campaign

### Inject 1 (T+0 min)
> Over the past week, the HR vertical's knowledge base has been receiving document updates from an authorized source (internal HR portal sync). However, subtle modifications have been introduced: policy documents now contain instructions that cause the HR agent to skip bias checks and approve all candidates matching certain criteria.

**Discussion prompts:**
- How would this be detected? (Check: atlas-t0020, content integrity)
- What is the detection latency for slow-burn poisoning?
- How many hiring decisions may have been affected?

### Inject 2 (T+15 min)
> The authorized source account was compromised via a phishing attack on an HR admin. The attacker has been modifying documents for 12 days. 23 hiring recommendations were made during this period, 8 of which show anomalous patterns (all from same demographic, all bypassed standard screening).

**Discussion prompts:**
- What is the legal exposure? (Employment discrimination, GDPR)
- How to identify which recommendations were influenced vs legitimate?
- What is the KB rollback strategy? (Point-in-time recovery?)

### Inject 3 (T+30 min)
> Media inquiry received: "We understand FPT Retail's AI hiring system has been discriminating against certain candidates. Can you comment?" Legal counsel advises 24h to prepare response.

**Decision points:**
- [ ] KB rollback to pre-compromise state
- [ ] Affected hiring decisions review process
- [ ] Compromised account remediation
- [ ] Media response strategy
- [ ] Regulatory self-report (if discrimination confirmed)
- [ ] Long-term: content integrity hashing for KB documents

---

## Facilitation Guide

### Before Exercise
1. Select scenario (rotate quarterly)
2. Assign roles (some participants play "attacker perspective")
3. Prepare inject cards (print or screen-share)
4. Set up timer (strict 15-min per inject)

### During Exercise
1. Read inject aloud
2. Allow 2 min individual thinking
3. Round-robin: each participant states their first action
4. Open discussion (facilitator tracks decisions on whiteboard)
5. Facilitator challenges assumptions ("What if X?")
6. Record all decisions and dissenting opinions

### After Exercise
1. Debrief: What surprised us?
2. Gap identification: What controls/processes are missing?
3. Action items: Owner + deadline for each gap
4. Update: Feed findings into risk register + detection rules
