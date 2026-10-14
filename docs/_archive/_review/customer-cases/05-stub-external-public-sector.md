# Reference Case Study 05: Public Sector Customer — Citizen Services & Administrative Automation

> **Customer:** `[HUMAN-FILL: Customer name — Vietnamese government agency or public service organization]`
> **Industry:** Public Sector / Government
> **Use case:** AI-powered citizen service automation, administrative processing, and policy compliance
> **Deployment:** Sovereign stack (mandatory for government — on-premise or government cloud)
> **Contract model:** Subscription (government procurement) with outcome KPIs
> **Status:** `[DEFERRED-SALES: Government engagement pending — requires public procurement process]`

---

## 1. Customer Profile

| Attribute | Detail |
|-----------|--------|
| Organization | `[HUMAN-FILL]` |
| Level | `[HUMAN-FILL: Central / Provincial / Municipal]` |
| Jurisdiction | `[HUMAN-FILL: Province/City or National]` |
| Citizens served | `[HUMAN-FILL]` |
| Employees | `[HUMAN-FILL]` civil servants |
| Service requests | `[HUMAN-FILL]` applications/year |
| Regulatory framework | Government Resolution 17/NQ-CP (e-government); Decree 47/2020/NĐ-CP |

---

## 2. Business Challenge

### 2.1 Pain Points
- **Citizen wait times:** Average `[HUMAN-FILL]` days for administrative procedure completion
- **Paper-based processes:** `[HUMAN-FILL]`% of procedures still require physical documents
- **Staff overload:** `[HUMAN-FILL]` applications per civil servant per day (target: `[HUMAN-FILL]`)
- **Error rate:** `[HUMAN-FILL]`% of applications returned due to incomplete/incorrect information
- **Transparency:** Citizens cannot track application status in real-time
- **Cross-agency coordination:** `[HUMAN-FILL]` procedures require multi-agency approval (avg `[HUMAN-FILL]` days)

### 2.2 Government Digital Transformation Context
- Vietnam National Digital Transformation Program (Decision 749/QĐ-TTg)
- Target: 80% of administrative procedures available online by 2025
- Target: 50% reduction in processing time for Level 3-4 online services
- AI strategy: Government Resolution on AI development (2025-2030)

---

## 3. Solution Design

### 3.1 AgentOps Blueprint

| Component | Implementation |
|-----------|---------------|
| Domain pack | Citizen Services (custom for Vietnamese administrative procedures) |
| AI agents | Application validator, document verifier, routing optimizer, status tracker, cross-agency coordinator, citizen chatbot |
| Data sources | National population database, land registry, tax authority, social insurance, business registry |
| Workflow | Citizen submits → AI validates → auto-route → process → notify citizen |
| Delegation level | L3 (standard procedures); L5 (policy decisions — always human) |
| Deployment | Government cloud (on-premise sovereign stack) |

### 3.2 Expected Outcomes

| KPI | Baseline | Target | Government Target |
|-----|----------|--------|-------------------|
| Processing time (avg) | `[HUMAN-FILL]` days | < 2 days | Resolution 17 target |
| Online completion rate | `[HUMAN-FILL]`% | > 80% | Decision 749 target |
| Application error rate | `[HUMAN-FILL]`% | < 2% | Quality improvement |
| Citizen satisfaction | `[HUMAN-FILL]`/5 | > 4.5/5 | Public service standard |
| Cross-agency coordination time | `[HUMAN-FILL]` days | < 3 days | Inter-agency efficiency |
| Staff productivity | `[HUMAN-FILL]` apps/day | `[HUMAN-FILL]` apps/day | Capacity improvement |

---

## 4. Projected Impact

| Metric | Projected Value |
|--------|----------------|
| Citizen time saved | `[HUMAN-FILL]` hours/year (aggregate) |
| Staff efficiency gain | `[HUMAN-FILL]`% productivity improvement |
| Paper/printing cost reduction | ₫`[HUMAN-FILL]`M/year |
| Error correction cost reduction | ₫`[HUMAN-FILL]`M/year |
| Citizen satisfaction improvement | `[HUMAN-FILL]` points |
| **Total annual value (public benefit)** | **₫`[HUMAN-FILL]`B** |

---

## 5. Sovereign Stack (Mandatory for Government)

| Layer | Implementation |
|-------|---------------|
| Infrastructure | Government data center (on-premise) OR Government Cloud (VNPT/Viettel/FPT) |
| Data residency | All citizen data in Vietnam (no exceptions) |
| Classification | Data classified per Government Decree 13/2023 |
| Access control | Government PKI integration; multi-factor; role-based |
| Model hosting | Fully on-premise (no external AI API calls) |
| Compliance | Cybersecurity Law + Decree 47 + Resolution 17 + AI Resolution |
| Audit trail | Permanent retention (government record-keeping requirements) |
| Certification | Required: TCVN ISO 27001; Government security certification |

---

## 6. Procurement Considerations

| Aspect | Requirement |
|--------|-------------|
| Procurement method | Public tender (per Government Procurement Law 22/2023/QH15) |
| Budget source | `[HUMAN-FILL: Central / Provincial / ODA]` |
| Contract type | Service contract (not product purchase) |
| Payment terms | Government payment terms (45-60 days) |
| Evaluation criteria | Technical (60%) + Financial (40%) per standard government scoring |
| Required certifications | ISO 27001, ISO 42001 (AI management), Government security cert |

---

## 7. Replicability

This use case is replicable across:
- 63 provinces/cities in Vietnam (each has administrative service center)
- Central government ministries (18 ministries)
- State-owned enterprises (SOEs)
- Public hospitals and educational institutions

**Estimated addressable market:** 100+ government organizations; ₫1T+ TAM (government IT spending).

---

*`[DEFERRED-SALES]` — requires government relations team to identify target agency, navigate procurement process, and obtain necessary security certifications. Timeline: 12-18 months from initial engagement to contract.*
