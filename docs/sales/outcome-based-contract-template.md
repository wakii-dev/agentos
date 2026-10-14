# Outcome-Based Contract Template — AgentOps Service Engagement

> **Version:** 1.0
> **Type:** Hybrid (subscription base + outcome bonus)
> **Legal review:** `[HUMAN-FILL]` — requires legal team review before customer use
> **Jurisdiction:** Vietnamese law (unless otherwise specified)

---

## 1. Parties

- **Service Provider:** FPT Information System Corporation ("FPT IS"), a subsidiary of FPT Corporation
- **Customer:** `[CUSTOMER LEGAL NAME]` ("Customer")
- **Effective Date:** `[DATE]`
- **Initial Term:** `[12/24/36]` months

---

## 2. Service Description

FPT IS provides AI-powered automation services ("AgentOps Services") as described in the attached Service Order Form (Appendix A), including:
- AI agent deployment and operation for agreed use cases
- Platform infrastructure (compute, storage, networking)
- Monitoring, alerting, and incident response
- Quarterly optimization reviews
- Training and knowledge transfer

---

## 3. Pricing Structure

### 3.1 Subscription Base (Fee Floor)

| Component | Monthly Fee (VND) | Description |
|-----------|------------------|-------------|
| Platform access | `[AMOUNT]` | Infrastructure, API access, monitoring |
| Support (business hours) | Included | 8×5 support, 4h response SLA |
| Support (24×7 upgrade) | `[AMOUNT]` | Optional: 24×7, 1h response SLA |
| Training allocation | `[AMOUNT]` | `[N]` Foundation certifications included |
| **Total monthly base** | **`[AMOUNT]`** | Billed monthly, 30-day payment terms |

### 3.2 Outcome-Based Bonus

| KPI | Measurement | Bonus Formula | Cap |
|-----|-------------|---------------|-----|
| `[KPI 1: e.g., Cost savings]` | `[METHOD]` | `[X]`% of demonstrated savings | `[N]`× monthly base |
| `[KPI 2: e.g., Error reduction]` | `[METHOD]` | ₫`[N]` per percentage point below baseline | `[N]`× monthly base |
| `[KPI 3: e.g., Processing speed]` | `[METHOD]` | ₫`[N]` per `[UNIT]` improvement | `[N]`× monthly base |

**Bonus calculation period:** Quarterly
**Bonus payment terms:** Net 30 from quarterly report delivery
**Measurement methodology:** As defined in Appendix B (KPI Definitions)
**Dispute resolution:** Independent third-party audit if >20% disagreement on measurement

### 3.3 Penalty (SLA Breach)

| SLA Metric | Target | Penalty |
|-----------|--------|---------|
| Availability | ≥ `[99.5]`% monthly | `[5]`% credit per 0.1% below target |
| Response time (P95) | ≤ `[N]` seconds | `[2]`% credit per 100ms above target |
| Incident resolution (P1) | ≤ `[4]` hours | `[10]`% credit per hour above target |
| Data processing accuracy | ≥ `[99]`% | `[3]`% credit per 0.1% below target |

**Maximum monthly penalty:** `[25]`% of monthly base fee
**Penalty exclusions:** Force majeure, customer-caused outages, scheduled maintenance

---

## 4. Service Level Agreement (SLA)

### 4.1 Availability
- **Target:** `[99.5]`% monthly uptime (measured by synthetic monitoring)
- **Maintenance window:** Sundays 02:00–06:00 ICT (excluded from calculation)
- **Planned maintenance:** 72h advance notice; max 4h/month

### 4.2 Performance
- **API response time (P95):** ≤ `[N]` ms
- **Batch processing throughput:** ≥ `[N]` records/hour
- **AI quality (accuracy):** ≥ `[N]`% (measured by evaluation harness)

### 4.3 Support
| Priority | Description | Response | Resolution |
|----------|-------------|----------|-----------|
| P1 — Critical | Service down, data loss risk | 1h | 4h |
| P2 — High | Major feature degraded | 4h | 8h |
| P3 — Medium | Minor feature issue | 8h | 3 business days |
| P4 — Low | Enhancement request | 2 business days | Next release |

### 4.4 Reporting
- **Monthly:** Availability report, performance metrics, incident summary
- **Quarterly:** KPI achievement report, optimization recommendations, cost analysis
- **Annual:** Strategic review, roadmap alignment, contract renewal discussion

---

## 5. KPI Definitions (Appendix B Reference)

Each KPI must satisfy:
- **Measurable:** Quantitative, not subjective
- **Attributable:** Clearly caused by AgentOps service (not external factors)
- **Baselined:** Current-state measurement captured before service start
- **Agreed:** Both parties sign off on measurement methodology
- **Auditable:** Third party can independently verify

### KPI Measurement Methodology

| KPI | Baseline Capture | Measurement Tool | Frequency | Responsible |
|-----|-----------------|-----------------|-----------|-------------|
| `[KPI 1]` | Week 1–2 of engagement | `[TOOL]` | `[FREQ]` | `[PARTY]` |
| `[KPI 2]` | Week 1–2 of engagement | `[TOOL]` | `[FREQ]` | `[PARTY]` |
| `[KPI 3]` | Week 1–2 of engagement | `[TOOL]` | `[FREQ]` | `[PARTY]` |

### Baseline Capture Window
- Duration: 2 weeks minimum (4 weeks recommended for seasonal businesses)
- Method: Automated measurement using agreed tooling
- Validation: Both parties review and sign off on baseline values
- Adjustment: If baseline is unrepresentative (holiday period, outage), extend or re-capture

---

## 6. Data Handling

### 6.1 Data Ownership
- Customer retains full ownership of all customer data
- FPT IS has no rights to customer data beyond service delivery
- AI models trained on customer data belong to customer (no cross-customer training)

### 6.2 Data Protection
- All data encrypted at rest (AES-256) and in transit (TLS 1.3)
- Data residency: `[COUNTRY/REGION]` (per customer requirement)
- Access control: role-based, least-privilege, audit-logged
- PII handling: per agreed redaction policies (Appendix C)

### 6.3 Data Retention and Deletion
- Operational data: retained during contract term + 30 days
- Audit logs: retained for `[N]` years (regulatory minimum)
- Upon termination: all customer data deleted within 30 days; deletion certificate provided
- Customer can request data export at any time (standard format, 5 business day SLA)

---

## 7. Intellectual Property

- **Platform IP:** FPT IS retains all rights to AgentOps platform, tools, and methodologies
- **Customer configurations:** Customer owns workflow configurations, policies, and domain-specific rules
- **Joint developments:** Negotiated per case; default: customer owns domain-specific, FPT owns platform-generic
- **Open source:** Any open-source components disclosed in Appendix D

---

## 8. Term and Termination

### 8.1 Term
- Initial term: `[12/24/36]` months
- Auto-renewal: `[12]`-month periods unless 90-day notice given

### 8.2 Termination for Convenience
- Either party: 90-day written notice
- Early termination fee: `[N]` months of base fee (waived after initial term)

### 8.3 Termination for Cause
- Material breach unremedied after 30-day cure period
- Insolvency or bankruptcy of either party
- Regulatory prohibition on service delivery

### 8.4 Transition Assistance
- Upon termination: 90-day transition period at standard rates
- Knowledge transfer, data export, documentation delivery
- No lock-in: customer can migrate to alternative provider

---

## 9. Governance

- **Steering committee:** Quarterly meeting (VP-level from both parties)
- **Operational review:** Monthly (engagement leads)
- **Escalation path:** Engagement Lead → Director → VP → C-level
- **Change management:** Written change request → impact assessment → approval → implementation

---

## 10. Legal Placeholders

> `[HUMAN-FILL]` — The following sections require legal team review and customization:

- [ ] Limitation of liability clause (cap at `[N]`× annual contract value)
- [ ] Indemnification (mutual vs. one-way)
- [ ] Force majeure definition (include pandemic, regulatory change)
- [ ] Dispute resolution (arbitration vs. litigation; venue)
- [ ] Governing law (Vietnamese law default; international arbitration for foreign customers)
- [ ] Insurance requirements (professional liability, cyber insurance)
- [ ] Compliance with Vietnamese Cybersecurity Law (Luật An ninh mạng 2018)
- [ ] Compliance with PDPD (Personal Data Protection Decree)
- [ ] Anti-corruption and anti-bribery clause
- [ ] Confidentiality and non-disclosure (mutual NDA or embedded)

---

## Appendices

- **Appendix A:** Service Order Form (use cases, volumes, pricing specifics)
- **Appendix B:** KPI Definitions and Measurement Methodology
- **Appendix C:** Data Handling and Redaction Policies
- **Appendix D:** Open Source Component Disclosure
- **Appendix E:** Authorized Personnel and Access Matrix
- **Appendix F:** Escalation Matrix and Contact List
