# Technical Documentation — Finance Tax Reconciliation

> **EU AI Act Annex IV Compliance Document**
> **Workflow ID:** finance.tax_reconciliation.v2
> **Version:** 2.0.0
> **Generated:** 2026-05-23
> **Domain:** finance
> **Owner:** finance.tax_lead

---

## 1. General Description of the AI System

**Name:** Finance Tax Reconciliation
**Purpose:** Reconcile internal BI sales vs CQT (tax authority) e-invoices. Produces DS_HD_Lech, HD_CQT_Loi, HD_BCBH_Loi.
**Domain:** finance
**Version:** 2.0.0

### 1.1 Intended Purpose

Reconcile internal BI sales vs CQT (tax authority) e-invoices. Produces DS_HD_Lech, HD_CQT_Loi, HD_BCBH_Loi.

### 1.2 Persons Responsible

- **Provider:** FPT Retail / AgentOps Platform
- **Owner Role:** finance.tax_lead
- **Contact:** agentops@frt.vn

---

## 2. Design and Development

### 2.1 System Architecture

The AI system operates within the AgentOps platform using a workflow-based architecture:
- **Orchestration:** Temporal-based workflow executor
- **AI Models:** Claude (Anthropic) via LLM service with model routing
- **Data Layer:** PostgreSQL with JSONB for flexible schemas
- **Observability:** OpenTelemetry traces + metrics

### 2.2 Inputs and Outputs

**Inputs:**
  - **chain** (enum): 
  - **tu_ngay** (date): 
  - **den_ngay** (date): 
  - **cqt_files** (file[]): CQT File1 + optional File2 from the tax authority portal.
  - **bi_file** (file): BI FPTShop export (UTF-16 tab-separated).
  - **column_map** (json): Optional column-mapping overrides. Default uses chain conventions.
  - **session_key** (string): Vault session key for live fetch mode (fallback for all sources).
  - **cqt_session_key** (string): Single CQT session key (legacy). Use cqt_session_keys for multi-entity.
  - **cqt_session_keys** (array): Array of CQT session keys — one per entity (HNI, HCM, DAG).
  - **bi_session_key** (string): Session key for BI portal. Overrides session_key for BI.
  - **einvoice_session_key** (string): Session key for E-Invoice portal. Overrides session_key for E-Invoice.
  - **live_mode** (boolean): When true, fetch sources from portals using saved session.
  - **date_range** (object): Date range for live fetch: {from, to} in ISO format.


**Outputs:**
- Structured results per workflow step
- Audit trail of all AI decisions
- Artifacts stored in object storage (MinIO)

### 2.3 Training Data and Methodology

- **Foundation Model:** Pre-trained by Anthropic (Claude)
- **Fine-tuning:** `[DEFERRED-HUMAN]` — Domain-specific fine-tuning planned (WS 3.3)
- **Prompt Engineering:** Domain-specific prompts maintained in workflow templates
- **Data Lineage:** All input data sources documented in workflow template metadata

---

## 3. Monitoring, Functioning and Control

### 3.1 Performance Metrics

- Workflow success rate (target: ≥ 99%)
- Step-level latency (P50, P95, P99)
- AI invocation accuracy (evaluated via grounding harness)
- Cost per workflow run

### 3.2 Human Oversight Mechanisms

Per Article 14, the following oversight modes are available:
- **Stop:** Halt workflow execution immediately
- **Override:** Replace AI output with human decision
- **Intervene:** Modify AI operation parameters in real-time
- **Audit:** Post-hoc review of all AI decisions

### 3.3 Logging and Traceability

- All AI invocations logged via OpenTelemetry (agent_observability.py)
- Approval decisions recorded with actor, timestamp, and rationale
- Full audit trail maintained in PostgreSQL (ai_invocations table)

---

## 4. Risk Management

### 4.1 Identified Risks

See `docs/governance/risk-register.md` for the full risk register.
Key risks for this workflow:
- Prompt injection (R001)
- Data tampering (R009)
- Hallucination in multi-step workflows (R011)

### 4.2 Mitigation Measures

- Server-side prompt templates (not user-editable)
- Parameterized queries for all data access
- Grounding evaluation harness for AI outputs
- Human approval gates for high-impact decisions

---

## 5. Change Log

| Date | Version | Change | Author |
|------|---------|--------|--------|
| 2026-05-23 | 2.0.0 | Initial Annex IV documentation generated | AgentOps Platform |

---

## 6. EU Declaration of Conformity

`[DEFERRED-HUMAN]` — Formal EU Declaration of Conformity requires legal review and notified body assessment per Article 47.

---

## 7. Post-Market Monitoring Plan

### 7.1 Monitoring Scope

- Continuous performance monitoring via OpenTelemetry metrics
- Complaint tracking via post-market monitoring system
- Serious incident detection and reporting (Article 73)

### 7.2 Reporting

- Quarterly performance reports to system owner
- Immediate escalation for serious incidents (2/10/15 day deadlines)
- Annual review of risk assessment

### 7.3 Corrective Actions

- Automated alerting on performance degradation
- Human oversight escalation path
- Incident response per `docs/governance/incident-response.md`
