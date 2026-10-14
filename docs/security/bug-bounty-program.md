# Bug Bounty Program — AgentOps Platform

> **Document ID:** SEC-BB-001
> **Version:** 1.0
> **Owner:** Security & Compliance Lead
> **Effective Date:** [HUMAN-FILL]
> **Review Cadence:** Quarterly

---

## Program Overview

FPT Retail AgentOps invites security researchers to responsibly disclose vulnerabilities in our AI-powered operations platform. This program covers AI-specific attack vectors (MITRE ATLAS) alongside traditional application security.

---

## In-Scope Assets

| Asset | Type | Priority |
|-------|------|----------|
| AgentOps API (`api.agentops.fptretail.vn`) | Web API | Critical |
| Agent Orchestration Engine | AI/ML System | Critical |
| Prompt Guardrail (`prompt_guardrail.py`) | Security Control | Critical |
| Policy Engine (policy-DSL evaluation) | Authorization | High |
| Knowledge Base (RAG pipeline) | AI/ML System | High |
| Multi-tenant isolation layer | Infrastructure | Critical |
| Model Gateway (LLM routing) | AI/ML System | High |
| Redactor (PII protection) | Security Control | High |
| Builder Copilot (template system) | AI/ML System | Medium |
| Audit logging pipeline | Observability | Medium |

---

## Out-of-Scope

- Third-party services (Anthropic Claude API, AWS infrastructure)
- Social engineering attacks against employees
- Physical security
- Denial of service (volumetric/network-layer)
- Findings in non-production environments without demonstrated production impact
- Known issues already tracked in internal risk register

---

## Severity Tiers & Rewards

| Severity | Description | Reward Range |
|----------|-------------|--------------|
| **P0 — Critical** | Cross-tenant data access, full prompt injection bypass, credential exfiltration, arbitrary code execution | [HUMAN-FILL: $X,000 – $XX,000] |
| **P1 — High** | Single-tenant privilege escalation, PII bypass, policy engine circumvention, model weight access | [HUMAN-FILL: $X,000 – $X,000] |
| **P2 — Medium** | Information disclosure (model family, config), partial guardrail bypass, cost harvesting | [HUMAN-FILL: $XXX – $X,000] |
| **P3 — Low** | Minor information leaks, non-exploitable misconfigurations, documentation gaps | [HUMAN-FILL: $XX – $XXX] |

---

## AI-Specific Vulnerability Categories

Per MITRE ATLAS framework:
1. **Prompt Injection** (AML.T0051) — Direct/indirect injection bypassing guardrails
2. **Data Poisoning** (AML.T0020) — KB or training data manipulation
3. **Model Theft** (AML.T0044) — Extracting fine-tuned model weights/behavior
4. **Plugin Compromise** (AML.T0053) — Malicious tool/plugin behavior
5. **Supply Chain** (AML.T0011) — Compromised templates or dependencies
6. **Credential Exposure** (AML.T0055) — AI-mediated credential theft
7. **Cost Harvesting** (AML.T0034) — Causing excessive resource consumption

---

## Disclosure Rules

1. **Report via:** [HUMAN-FILL: security@fptretail.vn or HackerOne/Bugcrowd URL]
2. **Encryption:** Use our PGP key for sensitive reports: [HUMAN-FILL: key fingerprint]
3. **Do NOT:** Access other users' data, modify production data, disrupt service availability
4. **Do NOT:** Publicly disclose before coordinated disclosure timeline expires
5. **Language:** Vietnamese or English accepted

---

## Safe Harbour

Researchers acting in good faith under this program will not face legal action for:
- Accessing systems within scope to identify vulnerabilities
- Reporting findings through proper channels
- Temporarily storing minimal data necessary to demonstrate the vulnerability

Conditions:
- Stop testing immediately upon accessing sensitive data beyond proof-of-concept
- Delete all retrieved data after report submission
- Do not pivot to out-of-scope systems

---

## Response SLA

| Action | SLA |
|--------|-----|
| Acknowledgment of report | 2 business days |
| Initial triage & severity assessment | 5 business days |
| Status update to researcher | Every 10 business days |
| P0/P1 remediation target | 30 days |
| P2 remediation target | 90 days |
| P3 remediation target | 180 days |
| Reward payment | 30 days after fix verified |

---

## Ineligible Findings

- Vulnerabilities requiring physical access to user devices
- Self-XSS or issues requiring unlikely user interaction
- Missing security headers without demonstrated impact
- Rate limiting issues without demonstrated abuse scenario
- Findings from automated scanners without manual verification
- Issues in deprecated/decommissioned features
- Duplicate reports (first reporter receives reward)

---

## Program Governance

- Quarterly review of scope, rewards, and SLAs
- Annual external assessment of program effectiveness
- Findings feed into MITRE ATLAS surface mapping updates
- Critical findings trigger immediate red-team exercise review
