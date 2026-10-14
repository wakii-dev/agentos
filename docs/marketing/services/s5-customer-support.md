# S5: Customer Support Agent — AI Tier-1 Support with Human Escalation

> **Service ID:** AGENTOPS-S5
> **Version:** 1.0
> **Category:** Customer Experience
> **Status:** New (reuses agent memory + knowledge layer + MCP tool protocol)

---

## Target Customer Profile

- **Industry:** Retail, E-commerce, Telecom, Banking, Insurance
- **Size:** 500+ support tickets/day
- **Pain:** High support costs (30–50% of OpEx for service businesses), long wait times, inconsistent quality, agent turnover
- **Buyer:** VP Customer Experience, Head of Contact Center, COO
- **User:** Customer support team, quality assurance, operations managers

## Problem Statement

Vietnamese enterprises face escalating customer support costs as business scales. Tier-1 support (password resets, order status, FAQ, basic troubleshooting) consumes 60–70% of agent time but requires minimal expertise. High agent turnover (30–50% annually in Vietnam contact centers) means constant retraining. Customers expect 24/7 availability but staffing night shifts is expensive.

Key challenges:
- Vietnamese language nuance (regional dialects, informal vs. formal register)
- Multi-channel consistency (Zalo, Facebook Messenger, web chat, phone)
- Knowledge fragmentation (answers scattered across wikis, SOPs, past tickets)
- Compliance requirements (financial services, healthcare) limit full automation

## AgentOps Solution Architecture

```
┌─────────────────────────────────────────────────────┐
│  Customer Channels (Zalo, Messenger, Web, Phone IVR) │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Intent Classification Agent                         │
│  • Vietnamese NLU (intent + entity extraction)       │
│  • Sentiment detection (escalation trigger)          │
│  • Channel-appropriate response formatting           │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Knowledge Retrieval (RAG from KB)                   │
│  • Product/service knowledge base                    │
│  • Policy & procedure documents                      │
│  • Past ticket resolution patterns                   │
│  • Citation-backed answers (verifiable)              │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Action Agent (MCP Tool Protocol)                    │
│  • Order lookup (ERP integration)                    │
│  • Account status check                              │
│  • Ticket creation & routing                         │
│  • Appointment scheduling                            │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Response Generation + Memory                        │
│  • Context-aware response (conversation history)     │
│  • Tone matching (formal/informal per customer)      │
│  • Escalation to human when confidence < threshold   │
│  • Session memory for multi-turn conversations       │
└──────────────────────┬──────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────┐
│  Human Escalation (Tier-2/3)                         │
│  • Seamless handoff with full context                │
│  • AI-suggested responses for human agent            │
│  • Quality monitoring & coaching insights            │
└─────────────────────────────────────────────────────┘
```

## Service Level Agreement

| Metric | Target | Measurement |
|--------|--------|-------------|
| Uptime | 99.9% | Monthly |
| First response time | < 5 seconds | P95 |
| Resolution rate (no human) | ≥ 60% of Tier-1 tickets | Monthly |
| Customer satisfaction (CSAT) | ≥ 4.2/5.0 | Post-interaction survey |
| Escalation accuracy | ≥ 90% (correct routing) | Monthly audit |
| Hallucination rate | < 2% | Citation verification audit |

## Pricing

| Tier | Volume | Monthly (VND) | Includes |
|------|--------|---------------|----------|
| Starter | ≤ 5K conversations/month | 15,000,000 | 1 channel, basic KB, 5 intents |
| Professional | ≤ 50K conversations/month | 45,000,000 | 3 channels, full KB, unlimited intents, API |
| Enterprise | Unlimited | Custom | All channels, custom model, dedicated SLA |

**Outcome bonus:** 8% of demonstrated support cost reduction (capped at 2× monthly fee).

## Outcome KPIs

| KPI | Baseline (human-only) | Target (with AgentOps) | Measurement |
|-----|----------------------|----------------------|-------------|
| Cost per ticket | 25,000–50,000 VND | 5,000–10,000 VND | Monthly average |
| First response time | 2–5 minutes | < 5 seconds | P95 |
| Resolution time (Tier-1) | 10–30 minutes | < 2 minutes | Median |
| Agent utilization | 60–70% | 90%+ (focus on complex cases) | Monthly |
| 24/7 availability | No (shift-based) | Yes | Coverage hours |
| CSAT | 3.5–4.0 | ≥ 4.2 | Survey |

## Case Study Placeholder

[CASE-STUDY: First customer pilot results — target Q4 2026]

Technical validation: Agent memory enables multi-turn conversations with 95% context retention; knowledge layer RAG achieves p95 retrieval < 500ms on 10K document corpus.

## Technical Reuse

- **Agent memory** (`services/runtime/memory/store.py`) — conversation context, customer preferences
- **Knowledge layer** (`services/runtime/knowledge/`) — product KB, FAQ, SOP retrieval with citations
- **MCP tool protocol** (`services/runtime/tools/`) — CRM/ERP integration for order lookup, account actions
- **Redactor** — PII protection for customer data in LLM context
- **Model router** (`services/runtime/agents/patterns/model_router.py`) — haiku for simple queries, sonnet for complex

## Deployment Model

- **SaaS:** Multi-tenant, shared model with per-customer KB namespace
- **Dedicated:** For financial services / healthcare (compliance requirements)
- **Integration:** Webhook/API for existing contact center platforms (Genesys, NICE, Freshdesk)

## Getting Started

1. Knowledge audit (3 days) — catalog existing FAQ, SOPs, product docs
2. KB ingestion (1 week) — ingest and index knowledge base
3. Intent mapping (1 week) — define customer intents and response templates
4. Pilot (4 weeks) — shadow mode (AI suggests, human sends), measure quality
5. Go-live — AI handles Tier-1, human handles Tier-2+
6. Continuous improvement — weekly KB updates, monthly intent expansion

---

## Data Sovereignty & Deployment Options

This service runs on the FPT Sovereign AI Stack. Customer conversation data and support knowledge bases stay within your chosen deployment: **FPT Cloud** (Vietnam-managed, low-latency for Vietnamese users), **FPT AI Factory** (isolated for regulated industries), **AWS/GCP** (global multi-region for international customers), or **On-Premise** (air-gapped). Real-time PII redaction protects customer data before any model inference. See [Deployment Options](../../architecture/deployment-options.html).
