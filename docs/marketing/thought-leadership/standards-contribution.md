# Industry Standards Contribution Plan

> **Owner:** AgentOps Governance Team
> **Status:** Active — contributions tracked quarterly
> **Last updated:** 2026-05-23

---

## 1. Target Standards Bodies

### 1.1 OWASP — Agentic Applications Top 10

**Current status:** OWASP Top 10 for Agentic Applications v1.0 published (2025). Next version review expected 2026–2027.

**Our contribution scope:**
- Review next-version draft when published
- Submit feedback based on production experience with 12 agent types
- Propose additions based on MITRE ATLAS mapping findings (WS 3.2)
- Share detection engineering patterns (Sigma rules) as reference implementations
- Propose "Delegation Level Bypass" as a candidate risk category

**Preparation:**
- [ ] Document all agent-specific vulnerabilities encountered in production [DEFERRED-DATA]
- [ ] Map our detection rules to OWASP categories
- [ ] Draft proposed additions with evidence from red-team exercises
- [ ] Identify OWASP working group contact and join mailing list [HUMAN-FILL]
- [ ] Submit formal review comments when next version CFP opens

**Timeline:** Monitor OWASP announcements; target submission within 30 days of CFP opening.

---

### 1.2 CSA MAESTRO (Cloud Security Alliance)

**Current status:** MAESTRO framework published for AI security in cloud environments.

**Our contribution scope:**
- Provide feedback on agentic system security patterns not covered in current version
- Share sovereign AI deployment security considerations (multi-layer, multi-jurisdiction)
- Propose additions for multi-agent coordination security (inter-agent trust, delegation chains)
- Contribute Vietnamese regulatory context for APAC section

**Preparation:**
- [ ] Complete CSA membership process [HUMAN-FILL]
- [ ] Review current MAESTRO framework against our security architecture
- [ ] Document gaps between MAESTRO and our production security posture
- [ ] Draft feedback document with specific recommendations
- [ ] Identify CSA AI Security working group and request observer status [HUMAN-FILL]

**Timeline:** Q4 2026 — submit initial feedback; Q1 2027 — working group participation.

---

### 1.3 ISO AI Working Groups

**Target standards:**
- **ISO/IEC 42001:2023** (AI Management System) — provide implementation experience feedback
- **ISO/IEC 23894:2023** (AI Risk Management) — contribute delegation framework as risk control
- **ISO/IEC TR 24368** (AI Ethics) — share responsible AI checklist implementation
- **ISO/IEC 5338** (AI Lifecycle) — contribute agent lifecycle management patterns

**Our contribution scope:**
- Observer status in ISO/IEC JTC 1/SC 42 (AI) working groups
- Submit national body comments through Vietnam Standards and Quality Institute (VSQI)
- Share implementation experience reports as informative references
- Propose Vietnamese language considerations for AI standards

**Preparation:**
- [ ] Contact VSQI for ISO/IEC JTC 1/SC 42 observer pathway [HUMAN-FILL]
- [ ] Prepare implementation experience report for ISO 42001 (based on our AIMS)
- [ ] Document delegation framework alignment with ISO 23894 risk controls
- [ ] Identify Vietnamese mirror committee and participation requirements [HUMAN-FILL]

**Timeline:** Q1 2027 — observer application; Q2 2027 — first contribution submission.

---

### 1.4 NIST AI RMF Profile Contributions

**Current status:** NIST AI RMF 1.0 published with generic profiles. Sector-specific profiles emerging.

**Our contribution scope:**
- Submit our per-vertical NIST profiles (Finance, HR, Customer Service) as reference implementations
- Propose "Agentic Systems" as a cross-cutting profile category
- Share automated compliance gate implementation as a reference architecture
- Contribute delegation level mapping to NIST Govern function

**Preparation:**
- [ ] Package our 3 NIST profiles into NIST submission format
- [ ] Draft "Agentic Systems Profile" proposal document
- [ ] Review NIST AI RMF Playbook for contribution guidelines
- [ ] Submit via NIST AI RMF public comment process [HUMAN-FILL]
- [ ] Request presentation slot at NIST AI RMF workshop (if available)

**Timeline:** Q3 2026 — public comment submission; Q4 2026 — workshop presentation (if accepted).

---

## 2. Contribution Governance

### 2.1 Approval Process

All external standards contributions must be approved before submission:

1. **Draft:** Author prepares contribution document
2. **Internal review:** Technical review by 2 senior architects
3. **Legal review:** Ensure no IP disclosure beyond approved scope [HUMAN-FILL]
4. **Management approval:** VP Engineering or CTO sign-off for formal submissions
5. **Submit:** Through appropriate channel (national body, public comment, working group)

### 2.2 IP Boundaries

**May share externally:**
- Methodology descriptions (CASAN levels, delegation framework concepts)
- Architecture patterns (generic, not FPT-specific implementation)
- Quantitative outcomes (aggregated, anonymized)
- Detection patterns (Sigma rules, ATLAS mappings)
- Compliance implementation approaches

**Must NOT share:**
- Customer-specific configurations or data
- Proprietary algorithm implementations
- Internal infrastructure details
- Pricing or business model specifics
- Unreleased product roadmap

### 2.3 Tracking

| Standard | Body | Status | Next Action | Owner |
|----------|------|--------|-------------|-------|
| OWASP Agentic Top 10 v2 | OWASP | Monitoring | Join mailing list | [HUMAN-FILL] |
| CSA MAESTRO | CSA | Planning | Membership application | [HUMAN-FILL] |
| ISO 42001 feedback | ISO/VSQI | Planning | Contact VSQI | [HUMAN-FILL] |
| NIST AI RMF Profile | NIST | Planning | Public comment draft | [HUMAN-FILL] |

---

## 3. Expected Outcomes

- **Thought leadership:** FPT recognized as contributor to major AI governance standards
- **Early access:** Working group participation provides early visibility into upcoming requirements
- **Influence:** Shape standards to align with our architecture (reduce future compliance cost)
- **Recruitment:** Standards participation attracts governance-minded talent
- **Customer confidence:** "We contribute to the standards we implement" builds trust
