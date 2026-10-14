# Intellectual Property Register

> Master register of FPT Retail AgentOps intellectual property assets.

## Software Assets

| Asset | Type | Owner | Classification | ADR |
|-------|------|-------|----------------|-----|
| AgentOps Platform (Harness) | Platform source code | FPT Retail AI | Confidential | — |
| Workflow DSL v1/v2 | Specification + runtime | FPT Retail AI | Internal | 0005 |
| Policy DSL v1 | Specification + engine | FPT Retail AI | Internal | — |
| CASAN Methodology | Framework + scoring | FPT Retail AI | Confidential | — |
| AI Delegation Framework (L0–L5) | Framework + runtime | FPT Retail AI | Internal | 0010 |

## AI Model Assets

| Asset | Type | Owner | Classification | ADR |
|-------|------|-------|----------------|-----|
| Tax Invoice Extraction Model (UC-1) | Fine-tuned weights | FPT Retail AI | Confidential | 0031 |
| Bank Categorization Model (UC-2) | Fine-tuned weights | FPT Retail AI | Confidential | 0031 |
| Training pipeline | Source code | FPT Retail AI | Internal | 0031 |
| Evaluation framework | Source code | FPT Retail AI | Internal | 0031 |

## Data Assets

| Asset | Type | Owner | Classification |
|-------|------|-------|----------------|
| Training datasets (redacted) | JSONL | FPT Retail AI | Internal |
| CASAN 40Q diagnostic bank | Assessment tool | FPT Retail AI | Internal |
| Domain templates (tax, HR, finance) | JSON DSL | FPT Retail AI | Internal |

## Trademarks

| Mark | Owner | Status | Scope | Filing |
|------|-------|--------|-------|--------|
| CASAN™ | FPT Retail AI | `[DEFERRED-HUMAN]` — pending legal review | Vietnam + international (Madrid Protocol) | `[HUMAN-FILL]` |
| AgentOps™ | FPT Retail AI | `[DEFERRED-HUMAN]` — pending legal review | Vietnam + ASEAN | `[HUMAN-FILL]` |
| AgentOps Harness™ | FPT Retail AI | `[DEFERRED-HUMAN]` — invention disclosure drafted | Vietnam | `[HUMAN-FILL]` |

## Patents (In Flight)

| Invention | Owner | Status | Scope | Filing Ref |
|-----------|-------|--------|-------|------------|
| AI Delegation Level Framework (L0–L5) | FPT Retail AI | `[DEFERRED-HUMAN]` — invention disclosure drafted | Method patent — progressive AI autonomy with policy-gated escalation | `[HUMAN-FILL]` |
| CASAN Maturity Assessment Method | FPT Retail AI | `[DEFERRED-HUMAN]` — invention disclosure drafted | Method patent — 8-axis scoring with automated artifact verification | `[HUMAN-FILL]` |
| Adaptive Model Routing with Token Budget Enforcement | FPT Retail AI | `[DEFERRED-HUMAN]` — disclosure in preparation | Method patent — cost-aware LLM routing with per-tenant budget cascade | `[HUMAN-FILL]` |
| PII Redaction Pipeline for LLM Inference | FPT Retail AI | `[DEFERRED-HUMAN]` — disclosure in preparation | System patent — real-time entity detection + masking before model calls | `[HUMAN-FILL]` |

## Trade Secrets

| Asset | Owner | Classification | Protection Mechanism |
|-------|-------|----------------|---------------------|
| Fine-tuned model weights (UC-1, UC-2) | FPT Retail AI | Confidential | KMS encryption + access control (see `docs/governance/finetuned-model-ip.md`) |
| PII redactor rules + entity patterns | FPT Retail AI | Confidential | Source code access control; not published externally |
| CASAN 40Q diagnostic question bank + scoring algorithm | FPT Retail AI | Confidential | Internal use only; customer sees results not methodology |
| Eval golden datasets (per domain pack) | FPT Retail AI | Confidential | Encrypted storage; used only in CI/CD eval pipelines |
| Domain-specific prompt templates (tax, HR, finance) | FPT Retail AI | Internal | Version-controlled; not shared with customers |
| Cost optimization routing heuristics | FPT Retail AI | Internal | Adaptive router weights are proprietary |

## Copyright

| Work | Owner | Type | Registration |
|------|-------|------|--------------|
| CASAN Foundation Curriculum | FPT Retail AI | Training materials (text + labs) | `[DEFERRED-HUMAN]` |
| CASAN Professional Curriculum | FPT Retail AI | Training materials (text + capstone) | `[DEFERRED-HUMAN]` |
| CASAN Expert Curriculum | FPT Retail AI | Training materials (12-week intensive) | `[DEFERRED-HUMAN]` |
| Customer Materials Kit (12 items) | FPT Retail AI | Sales collateral (templates + tools) | `[DEFERRED-HUMAN]` |
| AgentOps Platform source code | FPT Retail AI | Software | Automatic (Berne Convention) |
| Sovereign AI Stack documentation | FPT Retail AI | Technical documentation | Automatic (Berne Convention) |
| Industry Blueprint templates | FPT Retail AI | Methodology documentation | `[DEFERRED-HUMAN]` |

---

> Last updated: 2026-05-23 (WS 3.6 — Sovereign Stack Aggregator)
> Next review: quarterly with Legal + IP counsel
