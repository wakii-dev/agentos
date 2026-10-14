# AI-Native Service Contract — Default Template

> **Version:** 3.0 (AI-Native)
> **Effective:** 2027-01-01
> **Model:** Outcome-based + Subscription base + Marketplace access
> **Legal review:** `[HUMAN-FILL]` — requires legal team review before customer use
> **Jurisdiction:** Vietnamese law (unless otherwise specified in Appendix E)
> **Compliance:** EU AI Act (Regulation 2024/1689), Vietnam Cybersecurity Law (86/2015/QH13), Vietnam Data Protection Decree (13/2023/NĐ-CP)

---

## 1. Parties

- **Service Provider:** FPT Information System Corporation ("FPT IS"), a subsidiary of FPT Corporation, registered at `[HUMAN-FILL: FPT IS registered address]`
- **Customer:** `[HUMAN-FILL: Customer legal name]` ("Customer"), registered at `[HUMAN-FILL: Customer address]`
- **Effective Date:** `[HUMAN-FILL: Date]`
- **Initial Term:** `[HUMAN-FILL: 12/24/36]` months
- **Auto-renewal:** Yes, 12-month periods unless 90-day written notice

---

## 2. Service Description

FPT IS provides AI-native automation services ("AgentOps Platform") as described in the attached Service Order Form (Appendix A), encompassing:

### 2.1 Core Platform Services
- AI agent deployment, operation, and continuous optimization for agreed use cases
- Platform infrastructure (compute, storage, networking, observability)
- Multi-region deployment with data residency compliance (see §9)
- Monitoring, alerting, incident response, and self-healing automation
- Quarterly optimization reviews with outcome measurement
- Training and knowledge transfer (Foundation + Professional certification tracks)

### 2.2 Marketplace Access
- Access to AgentOps Agent Marketplace with `[HUMAN-FILL: N]` pre-built agent templates
- Ability to install, configure, and operate marketplace agents within Customer tenant
- Publisher access (if applicable) per Marketplace Publisher Terms (Appendix F)
- Quality-gated agents with FPT Verified badge for production-ready templates

### 2.3 AI-Native Operations
- Cross-domain workflow orchestration across Customer's business domains
- Adaptive AI onboarding for new use cases (AI-assisted domain pack generation)
- Continuous model optimization (fine-tuning pipeline, A/B routing, cost optimization)
- Self-healing automation (auto-recovery, auto-scaling, quality rollback)

---

## 3. Pricing Structure

### 3.1 Subscription Base (Fee Floor)

The subscription base guarantees platform access, SLA, and support regardless of outcome performance.

| Component | Monthly Fee (VND) | Description |
|-----------|------------------|-------------|
| Platform access | `[HUMAN-FILL: Amount]` | Infrastructure, API access, monitoring, self-healing |
| Support (business hours) | Included | 8×5 support, 4h response SLA |
| Support (24×7 upgrade) | `[HUMAN-FILL: Amount]` | Optional: 24×7, 1h response SLA |
| Training allocation | `[HUMAN-FILL: Amount]` | `[HUMAN-FILL: N]` Foundation + `[HUMAN-FILL: N]` Professional certifications |
| Marketplace access | Included | Browse, install, operate marketplace agents |
| Data residency (standard) | Included | Vietnam region (primary) |
| Data residency (multi-region) | `[HUMAN-FILL: Amount]` | Additional regions: JP, EU, US |
| **Total monthly base** | **`[HUMAN-FILL: Amount]`** | Billed monthly, 30-day payment terms |

### 3.2 Outcome-Based Bonus

Outcome bonuses align incentives — FPT IS earns more only when Customer achieves measurable, independently verifiable results.

| KPI | Measurement Method | Bonus Formula | Cap | Measurement Period |
|-----|-------------------|---------------|-----|-------------------|
| `[HUMAN-FILL: KPI 1 — e.g., Cost savings]` | `[HUMAN-FILL: Method — e.g., Before/after comparison of FTE hours × hourly rate]` | `[HUMAN-FILL: X]`% of demonstrated savings | `[HUMAN-FILL: N]`× monthly base | Quarterly |
| `[HUMAN-FILL: KPI 2 — e.g., Error reduction]` | `[HUMAN-FILL: Method — e.g., Error count baseline vs current, audited]` | ₫`[HUMAN-FILL: N]` per percentage point below baseline | `[HUMAN-FILL: N]`× monthly base | Quarterly |
| `[HUMAN-FILL: KPI 3 — e.g., Processing speed]` | `[HUMAN-FILL: Method — e.g., P95 processing time reduction]` | ₫`[HUMAN-FILL: N]` per `[HUMAN-FILL: unit]` improvement | `[HUMAN-FILL: N]`× monthly base | Quarterly |
| `[HUMAN-FILL: KPI 4 — e.g., Revenue uplift]` | `[HUMAN-FILL: Method]` | `[HUMAN-FILL: X]`% of incremental revenue attributable to AI | `[HUMAN-FILL: N]`× monthly base | Quarterly |

**Bonus calculation period:** Quarterly (calendar quarters)
**Bonus payment terms:** Net 30 from quarterly outcome report delivery
**Measurement methodology:** As defined in Appendix B (KPI Definitions & Measurement Protocol)
**Baseline establishment:** 30-day observation period at contract start; baseline locked by mutual agreement
**Dispute resolution:** Independent third-party audit if >15% disagreement on measurement; cost split 50/50

### 3.3 Penalty (SLA Breach)

| SLA Metric | Target | Penalty Formula | Monthly Cap |
|-----------|--------|-----------------|-------------|
| Availability (per-region) | ≥ `[HUMAN-FILL: 99.5/99.9/99.95]`% monthly | `[HUMAN-FILL: 5]`% credit per 0.1% below target | 30% of monthly base |
| Availability (global) | ≥ `[HUMAN-FILL: 99.9/99.95/99.99]`% monthly | `[HUMAN-FILL: 10]`% credit per 0.1% below target | 50% of monthly base |
| Response time (P95) | ≤ `[HUMAN-FILL: N]` seconds | `[HUMAN-FILL: 2]`% credit per 100ms above target | 20% of monthly base |
| Incident response (P1) | ≤ `[HUMAN-FILL: 15/30]` minutes | `[HUMAN-FILL: 5]`% credit per 15min delay | 25% of monthly base |
| Incident resolution (P1) | ≤ `[HUMAN-FILL: 2/4]` hours | `[HUMAN-FILL: 10]`% credit per hour delay | 40% of monthly base |
| Data processing accuracy | ≥ `[HUMAN-FILL: 95/99]`% | `[HUMAN-FILL: 3]`% credit per 1% below target | 30% of monthly base |

**Maximum aggregate monthly penalty:** 100% of monthly base fee (service credit, not cash refund)
**Force majeure exclusion:** Penalties do not apply during force majeure events (defined in §12)

### 3.4 Usage-Based Components (if applicable)

| Usage Metric | Included Allowance | Overage Rate | Billing |
|-------------|-------------------|--------------|---------|
| AI token consumption | `[HUMAN-FILL: N]`M tokens/month | ₫`[HUMAN-FILL: N]` per 1K tokens | Monthly |
| Document processing | `[HUMAN-FILL: N]`K docs/month | ₫`[HUMAN-FILL: N]` per document | Monthly |
| Workflow executions | `[HUMAN-FILL: N]`K runs/month | ₫`[HUMAN-FILL: N]` per run | Monthly |
| Storage (object) | `[HUMAN-FILL: N]` GB | ₫`[HUMAN-FILL: N]` per GB/month | Monthly |
| Marketplace agent installs | `[HUMAN-FILL: N]` agents | Per marketplace pricing | Monthly |

### 3.5 Marketplace Revenue Share (if Customer is also Publisher)

If Customer publishes agents on the AgentOps Marketplace:
- **Revenue split:** Publisher `[HUMAN-FILL: 70]`% / FPT IS `[HUMAN-FILL: 30]`%
- **Payment terms:** Monthly, Net 30 from marketplace transaction settlement
- **Minimum payout:** ₫`[HUMAN-FILL: 1,000,000]`
- **Tax responsibility:** Each party responsible for own tax obligations
- **Quality requirements:** All published agents must pass quality gates (security scan, eval pass, performance baseline)

---

## 4. Service Level Agreement (SLA)

### 4.1 Availability

| Tier | Target | Measurement | Exclusions |
|------|--------|-------------|------------|
| Standard | 99.5% monthly | Synthetic monitoring + real user monitoring | Scheduled maintenance (≤4h/month, 72h notice) |
| Professional | 99.9% monthly | Same | Same |
| Enterprise | 99.95% monthly per-region, 99.99% global | Same + multi-region failover | Same |

### 4.2 Performance

| Metric | Standard | Professional | Enterprise |
|--------|----------|--------------|------------|
| API response (P50) | ≤ 500ms | ≤ 200ms | ≤ 100ms |
| API response (P95) | ≤ 2s | ≤ 1s | ≤ 500ms |
| Workflow completion (P95) | ≤ 30s | ≤ 15s | ≤ 10s |
| AI inference (P95) | ≤ 5s | ≤ 3s | ≤ 2s |

### 4.3 Support Response

| Priority | Standard | Professional | Enterprise |
|----------|----------|--------------|------------|
| P1 (Critical) | 4h | 1h | 15min |
| P2 (High) | 8h | 4h | 1h |
| P3 (Medium) | 24h | 8h | 4h |
| P4 (Low) | 72h | 24h | 8h |

### 4.4 Self-healing Automation

FPT IS operates self-healing automation that targets:
- Auto-recovery rate: ≥ 70% of incidents resolved without human intervention
- Mean Time to Recovery (MTTR): ≤ 10 minutes for auto-recoverable incidents
- Proactive alerting: Anomaly detection with ≤ 5 minute detection latency

---

## 5. Outcome Measurement Protocol

### 5.1 Baseline Establishment
- **Duration:** 30 calendar days from service activation
- **Method:** Automated data collection from Customer's existing systems + manual audit
- **Deliverable:** Baseline Report (Appendix B attachment) signed by both parties
- **Dispute:** If parties cannot agree on baseline within 45 days, independent auditor appointed

### 5.2 Ongoing Measurement
- **Frequency:** Continuous automated collection; quarterly formal reporting
- **Dashboard:** Real-time outcome dashboard accessible to Customer (read-only)
- **Quarterly Report:** Delivered within 10 business days of quarter end
- **Audit rights:** Customer may request independent audit once per year at own cost

### 5.3 KPI Adjustment
- KPIs may be adjusted annually by mutual written agreement
- If Customer's business materially changes (>30% volume change), baseline reset triggered
- New use cases added mid-term: 30-day baseline period for new KPIs

---

## 6. Intellectual Property

### 6.1 Platform IP
- AgentOps Platform, including all algorithms, models, frameworks, and tools, remains FPT IS property
- Customer receives a non-exclusive, non-transferable license to use the Platform during the Term

### 6.2 Customer Data
- All Customer data remains Customer property at all times
- FPT IS processes Customer data solely to provide the Services
- Upon termination: Customer data exported within 30 days; deleted within 60 days (with certification)

### 6.3 Custom Models & Workflows
- Fine-tuned models trained on Customer data: jointly owned (Customer owns data contribution; FPT IS owns model architecture + training methodology)
- Custom workflows created for Customer: Customer owns workflow logic; FPT IS owns underlying DSL engine
- Customer may export workflow definitions in standard format at any time

### 6.4 Marketplace Contributions
- Agents published by Customer on Marketplace: Customer retains IP ownership
- FPT IS receives distribution license per Marketplace Publisher Terms
- Customer may withdraw published agents with 30-day notice

---

## 7. Data Protection & Privacy

### 7.1 Data Processing Agreement (DPA)
- Attached as Appendix C (GDPR-compliant DPA template)
- FPT IS acts as Data Processor; Customer is Data Controller
- Sub-processors listed in Appendix C.1; 30-day notice for changes

### 7.2 Data Residency
- Primary data storage region: `[HUMAN-FILL: Vietnam / Japan / EU / US]`
- Data does NOT leave designated region unless explicitly authorized in writing
- Cross-region replication (if multi-region tier): encrypted in transit + at rest; region-locked encryption keys

### 7.3 AI-Specific Data Protections
- Customer data is NEVER used to train general-purpose models shared with other customers
- Fine-tuned models are tenant-isolated; model weights stored in Customer's designated region
- PII redaction applied before any AI processing (configurable redaction policies)
- AI inference logs retained for `[HUMAN-FILL: 30/90/365]` days; Customer controls retention

---

## 8. Security

### 8.1 Security Standards
- ISO 27001 certified infrastructure (certificate reference: `[HUMAN-FILL]`)
- SOC 2 Type II report available upon request (NDA required)
- Annual penetration testing by independent third party; summary shared with Customer
- Continuous red-team automation (24/7 adversarial testing of AI components)

### 8.2 Incident Response
- Security incident notification: within 72 hours (GDPR) / 24 hours (critical)
- Incident response plan: documented, tested quarterly
- Post-incident: Root Cause Analysis within 5 business days; remediation plan within 10 business days

### 8.3 AI Safety
- OWASP Agentic Top 10 + LLM Top 10 mitigations implemented
- MITRE ATLAS threat model coverage (12+ techniques)
- Prompt injection protection: multi-layer defense (input validation, output filtering, sandboxing)
- Human-in-the-loop for high-risk decisions (Delegation Level L3+)

---

## 9. Regulatory Compliance

### 9.1 EU AI Act Compliance (if applicable)
- AI systems classified per EU AI Act risk taxonomy (Regulation 2024/1689)
- High-risk systems: conformity assessment documentation available
- Transparency obligations: AI system cards provided for each deployed agent
- Human oversight: 4 modes available (Stop, Override, Intervene, Audit)
- Post-market monitoring: continuous performance tracking with drift detection

### 9.2 Vietnam Cybersecurity Law Compliance
- Data localization: Vietnamese citizen data stored in Vietnam (primary region)
- Cross-border transfer: only with Customer's explicit written consent + legal basis
- Government access: cooperation with lawful requests per Vietnamese law
- Security assessment: completed for systems processing Vietnamese citizen data

### 9.3 Vietnam Data Protection Decree (13/2023/NĐ-CP)
- Data subject rights: access, correction, deletion, portability implemented
- Consent management: granular consent tracking for AI processing
- Data Protection Impact Assessment: completed for high-risk processing activities
- Data breach notification: within 72 hours to authorities; without undue delay to data subjects

### 9.4 Industry-Specific Compliance
- `[HUMAN-FILL: Additional industry regulations — e.g., banking (SBV circulars), healthcare (MOH regulations), retail (MOIT regulations)]`

---

## 10. Governance & Oversight

### 10.1 Joint Steering Committee
- **Composition:** 2 representatives from each party (executive sponsor + operational lead)
- **Cadence:** Monthly (first 6 months); quarterly thereafter
- **Scope:** Strategic direction, KPI review, expansion planning, issue escalation

### 10.2 Operational Cadence
- **Weekly:** Status sync (15min) — metrics, incidents, upcoming changes
- **Monthly:** Optimization review — cost, performance, new use case opportunities
- **Quarterly:** Outcome report + bonus calculation + strategic review

### 10.3 Change Management
- Material changes to AI models: 14-day advance notice + Customer approval for production deployment
- Platform updates (non-breaking): 7-day advance notice; opt-out available for Enterprise tier
- Emergency patches (security): immediate deployment with post-hoc notification within 24h

---

## 11. Term & Termination

### 11.1 Term
- Initial term: `[HUMAN-FILL: 12/24/36]` months from Effective Date
- Auto-renewal: 12-month periods unless 90-day written notice before renewal date

### 11.2 Termination for Convenience
- Either party: 90-day written notice
- Early termination fee: `[HUMAN-FILL: N]` months of base fee (waived after initial term)

### 11.3 Termination for Cause
- Material breach not cured within 30 days of written notice
- Insolvency, bankruptcy, or cessation of business
- Repeated SLA failures (3+ consecutive months below target)
- Data breach caused by gross negligence

### 11.4 Transition Assistance
- Upon termination: 90-day transition period at standard rates
- Data export: complete within 30 days in standard formats (JSON, CSV, SQL dump)
- Knowledge transfer: 5 business days of handover sessions included
- Model export: fine-tuned model weights provided if jointly owned (§6.3)

---

## 12. General Provisions

### 12.1 Force Majeure
Natural disasters, war, government actions, pandemic, infrastructure failures beyond reasonable control. Affected party must notify within 48 hours; obligation suspended for duration. If force majeure exceeds 90 days, either party may terminate without penalty.

### 12.2 Limitation of Liability
- **Direct damages:** Capped at 12 months of fees paid/payable
- **Indirect/consequential damages:** Excluded (except for IP infringement, data breach due to gross negligence, or willful misconduct)
- **Uncapped:** Fraud, willful misconduct, death/personal injury due to negligence

### 12.3 Confidentiality
- Mutual NDA incorporated by reference (Appendix D)
- Survival: 3 years post-termination
- Exceptions: publicly available, independently developed, legally compelled disclosure

### 12.4 Dispute Resolution
- **Governing law:** Laws of Vietnam
- **Negotiation:** 30 days good-faith negotiation
- **Mediation:** Vietnam International Arbitration Centre (VIAC) mediation rules
- **Arbitration:** VIAC arbitration rules; seat: Ho Chi Minh City; language: Vietnamese (English translation available)

### 12.5 Assignment
- Neither party may assign without prior written consent (not unreasonably withheld)
- Exception: assignment to affiliate or successor in merger/acquisition

### 12.6 Entire Agreement
This Contract, together with all Appendices, constitutes the entire agreement. Amendments require written agreement signed by authorized representatives of both parties.

---

## 13. Signatures

| | Service Provider | Customer |
|---|---|---|
| **Company** | FPT Information System Corporation | `[HUMAN-FILL: Customer name]` |
| **Name** | `[HUMAN-FILL: Authorized signatory]` | `[HUMAN-FILL: Authorized signatory]` |
| **Title** | `[HUMAN-FILL: Title]` | `[HUMAN-FILL: Title]` |
| **Date** | `[HUMAN-FILL: Date]` | `[HUMAN-FILL: Date]` |
| **Signature** | _________________________ | _________________________ |

---

## Appendices

- **Appendix A:** Service Order Form (use cases, volumes, tier selection)
- **Appendix B:** KPI Definitions & Measurement Protocol
- **Appendix C:** Data Processing Agreement (GDPR-compliant)
- **Appendix C.1:** Sub-processor List
- **Appendix D:** Mutual Non-Disclosure Agreement
- **Appendix E:** Jurisdiction-Specific Terms (if non-Vietnam governing law)
- **Appendix F:** Marketplace Publisher Terms (if applicable)
- **Appendix G:** Sovereign Stack Deployment Options (on-premise / hybrid / cloud)
- **Appendix H:** AI System Cards (per deployed agent type)

---

*This template is provided for reference. All `[HUMAN-FILL]` placeholders must be completed by authorized personnel before execution. Legal review is mandatory.*
