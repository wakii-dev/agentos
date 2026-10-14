# Security Vulnerability Disclosure Policy — AgentOps

> **Effective:** 2027-01-01
> **Owner:** Security Team Lead `[HUMAN-FILL]`
> **Contact:** security@agentops.fpt.com `[HUMAN-FILL: Confirm email]`
> **PGP Key:** `[HUMAN-FILL: PGP public key fingerprint]`

---

## 1. Scope

This policy covers security vulnerabilities in:
- AgentOps Platform (API, runtime, UI, marketplace)
- AgentOps infrastructure (deployment, networking, storage)
- AgentOps AI components (models, agents, workflows, eval harness)
- AgentOps documentation and public-facing websites
- AgentOps open-source components (`services/oss-toolkit/`)

**Out of scope:**
- Third-party services (cloud providers, AI model providers)
- Social engineering attacks against FPT employees
- Physical security of FPT offices/data centers
- Denial of service attacks (volumetric)
- Vulnerabilities in customer-deployed configurations (report to customer directly)

---

## 2. Safe Harbor

We will not pursue legal action against security researchers who:
- Act in good faith and follow this disclosure policy
- Do not access, modify, or delete customer data
- Do not disrupt service availability
- Do not exploit vulnerabilities beyond proof-of-concept
- Report findings promptly and do not disclose publicly before resolution
- Do not use automated scanning tools that generate excessive load

**We commit to:**
- Acknowledging receipt within 2 business days
- Providing initial assessment within 5 business days
- Keeping researchers informed of remediation progress
- Crediting researchers (with permission) in security advisories
- Not filing legal complaints against good-faith researchers

---

## 3. Reporting Channels

| Channel | Use Case | Response Time |
|---------|----------|---------------|
| Email: security@agentops.fpt.com | Primary channel (encrypted with PGP) | 2 business days |
| Bug bounty platform: `[HUMAN-FILL: HackerOne/Bugcrowd URL]` | Structured submission with rewards | 2 business days |
| Emergency: `[HUMAN-FILL: Phone number]` | Critical/active exploitation only | 4 hours |

### 3.1 PGP Key

```
[HUMAN-FILL: Full PGP public key block]
Fingerprint: [HUMAN-FILL: Key fingerprint]
```

### 3.2 What to Include in Report

- Vulnerability type and severity assessment (CVSS if possible)
- Affected component(s) and version(s)
- Step-by-step reproduction instructions
- Proof of concept (code, screenshots, video)
- Impact assessment (what could an attacker achieve?)
- Suggested remediation (if known)
- Your contact information (for follow-up)

---

## 4. Response SLA

| Severity | Acknowledgment | Assessment | Fix Target | Advisory |
|----------|---------------|------------|-----------|----------|
| Critical (CVSS 9.0–10.0) | 4 hours | 24 hours | 72 hours | Within 7 days |
| High (CVSS 7.0–8.9) | 1 business day | 3 business days | 14 days | Within 30 days |
| Medium (CVSS 4.0–6.9) | 2 business days | 5 business days | 30 days | Within 60 days |
| Low (CVSS 0.1–3.9) | 2 business days | 10 business days | 90 days | Quarterly batch |

---

## 5. Bug Bounty Rewards

| Severity | Reward Range (VND) | Examples |
|----------|-------------------|---------|
| Critical | 20,000,000 – 50,000,000 | RCE, auth bypass, data exfiltration, model poisoning |
| High | 10,000,000 – 20,000,000 | Privilege escalation, SSRF, prompt injection bypass |
| Medium | 3,000,000 – 10,000,000 | XSS, CSRF, information disclosure, rate limit bypass |
| Low | 500,000 – 3,000,000 | Open redirect, verbose errors, minor info leak |

**Bonus multipliers:**
- AI-specific vulnerability (prompt injection, model extraction, training data leak): 1.5×
- Vulnerability with working exploit: 1.5×
- Vulnerability affecting customer data: 2×
- First report of a new vulnerability class: 2×

See full bug bounty program: `docs/security/bug-bounty-program.md`

---

## 6. Disclosure Timeline

1. **Day 0:** Researcher reports vulnerability
2. **Day 0–2:** FPT IS acknowledges receipt
3. **Day 2–5:** FPT IS assesses severity and impact
4. **Day 5–N:** FPT IS develops and tests fix (N = per severity SLA above)
5. **Day N:** Fix deployed to production
6. **Day N+7:** Security advisory published (with researcher credit if desired)
7. **Day N+30:** Researcher may publish their own write-up (coordinated disclosure)

**If we miss SLA:** Researcher may publish after 90 days regardless (standard responsible disclosure).

---

## 7. Recognition

With researcher's permission, we will:
- Credit in security advisory (name + affiliation)
- Add to Hall of Fame page: `[HUMAN-FILL: URL]`
- Provide reference letter for career purposes
- Invite to annual security researcher appreciation event

---

*This policy is reviewed annually. Last review: `[HUMAN-FILL: Date]`. Next review: `[HUMAN-FILL: Date + 1 year]`.*
