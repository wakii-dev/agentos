# General-Purpose AI (GPAI) Model Usage Register

> **EU AI Act Chapter V — Obligations for GPAI Model Providers**
> **Document ID:** EUAIA-GPAI-001
> **Version:** 1.0
> **Last Updated:** 2026-05-23
> **Owner:** Platform Lead

---

## Purpose

This register documents all foundation/GPAI models used within the AgentOps platform, per Article 53 transparency obligations for downstream deployers.

---

## Model Registry

| # | Model | Provider | Version | First Used | Use Cases | Systemic Risk? |
|---|-------|----------|---------|-----------|-----------|----------------|
| 1 | Claude 3.5 Sonnet | Anthropic | 2024-10-22 | 2025-Q4 | Tax reconciliation, anomaly detection, contract review, HR assistance | No (< 10^25 FLOPs threshold) |
| 2 | Claude 3.5 Haiku | Anthropic | 2024-10-22 | 2025-Q4 | Customer support routing, simple classification, data formatting | No |
| 3 | Claude 3 Opus | Anthropic | 2024-03-04 | 2025-Q4 | Complex reasoning, multi-step analysis (reserved for critical paths) | No |

---

## Systemic Risk Threshold Check (Article 51)

Per Article 51(2), a GPAI model is presumed to have systemic risk if:
- Cumulative compute > 10^25 FLOPs, OR
- Designated by Commission decision

**Assessment for AgentOps usage:**

| Criterion | Status | Notes |
|-----------|--------|-------|
| We are the GPAI model provider | ❌ No | We are a deployer/downstream user |
| Models exceed 10^25 FLOPs | ❌ No | Anthropic Claude models are below threshold per public disclosures |
| Commission designation | ❌ No | No models we use have been designated |

**Conclusion:** AgentOps is a **deployer** of GPAI models, not a provider. Our obligations are per Article 26 (deployer obligations) not Chapter V (provider obligations). We maintain this register for transparency and due diligence.

---

## Deployer Obligations (Article 26)

As a deployer of high-risk AI systems built on GPAI models:

| Obligation | Status | Evidence |
|-----------|--------|----------|
| Use in accordance with instructions | ✅ | API usage per Anthropic's acceptable use policy |
| Human oversight measures | ✅ | `services/runtime/eu_ai_act/human_oversight.py` |
| Monitor for risks | ✅ | Post-market monitoring system |
| Inform provider of serious incidents | ✅ | Serious incident reporting workflow |
| Keep logs as required | ✅ | OTel traces, audit tables |
| Data protection impact assessment | ⬜ | `[DEFERRED-HUMAN]` — DPIA for HR workflows |

---

## Model Change Log

| Date | Change | Rationale |
|------|--------|-----------|
| 2025-Q4 | Initial deployment: Claude 3.5 Sonnet + Haiku | Platform launch |
| 2026-Q1 | Added Claude 3 Opus for critical paths | Complex reasoning needs |
| 2026-Q3 (planned) | Fine-tuned Llama 3.1 for tax extraction | Cost reduction + accuracy (WS 3.3) |

---

## Provider Transparency Information Received

Per Article 53, GPAI providers must supply downstream deployers with:

| Information | Received from Anthropic? | Notes |
|-------------|-------------------------|-------|
| Model capabilities and limitations | ✅ | Model card, usage guide |
| Integration instructions | ✅ | API documentation |
| Acceptable use policy | ✅ | AUP published |
| Training data summary | Partial | General description only (no detailed dataset list) |
| Evaluation results | ✅ | Published benchmarks |
| Energy consumption | ❌ | Not disclosed | `[DEFERRED-HUMAN]` — Request from Anthropic |
