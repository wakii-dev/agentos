# GPAI Transparency Report

> **EU AI Act Article 53 — Transparency for GPAI Deployers**
> **Document ID:** EUAIA-GPAI-002
> **Version:** 1.0 (stub)
> **Last Updated:** 2026-05-23
> **Status:** Draft — `[DEFERRED-HUMAN]` formal publication pending legal review

---

## Executive Summary

FPT Retail AgentOps platform deploys General-Purpose AI models (Claude family by Anthropic) as components within domain-specific AI systems. This report documents our transparency practices as a downstream deployer.

## AI Systems Using GPAI Models

| AI System | GPAI Model | Risk Tier | Transparency Measures |
|-----------|-----------|-----------|----------------------|
| finance.tax_reconciliation.v2 | Claude 3.5 Sonnet | High Risk | System card, tech doc, human oversight |
| hr.payroll_anomaly.v1 | Claude 3.5 Sonnet | High Risk | System card, bias monitoring, mandatory review |
| hr.recruitment_screening.v1 | Claude 3.5 Sonnet | High Risk | System card, fairness audit, candidate disclosure |
| customer_support.s5.v1 | Claude 3.5 Haiku | Limited Risk | AI disclosure to users (Article 50) |
| contract_review.s4.v1 | Claude 3.5 Sonnet | Limited Risk | AI-generated content marking |

## Transparency Measures Implemented

1. **AI System Cards** — Published for every production workflow (`docs/ai-system-cards/`)
2. **Technical Documentation** — Annex IV format auto-generated (`scripts/generate-tech-doc.py`)
3. **User Disclosure** — Chatbot interactions clearly marked as AI (Article 50)
4. **Content Marking** — AI-generated reports include provenance metadata
5. **Model Register** — All GPAI models tracked with versions and use cases

## Limitations Acknowledged

- We do not have access to GPAI model training data details
- Energy consumption data not available from provider
- Model behavior may change with provider updates (mitigated by version pinning)

## Annual Review

This report is reviewed annually and updated when:
- New GPAI models are adopted
- Existing models are upgraded to new versions
- New high-risk AI systems are deployed
- Regulatory guidance is updated

---

*Next review scheduled: 2027-Q1*
