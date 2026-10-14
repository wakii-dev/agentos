# AI System Card — Contract Review (SKU S4)

> **System ID:** contract_review.s4.v1
> **Risk Tier:** Limited Risk (Article 50 — AI-generated content, transparency obligations)
> **Last Updated:** 2026-05-23

## Purpose

AI-assisted review of vendor and supplier contracts for FPT Retail. Extracts key terms, identifies risks, flags non-standard clauses, and generates review summaries.

## Model Information

- **Foundation Model:** Claude 3.5 Sonnet (Anthropic)
- **Usage:** Contract clause extraction, risk identification, summary generation
- **Fine-tuning:** None

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain knowledge: Vietnamese commercial law, FPT Retail procurement policies
- No real contracts used in training

## Evaluation

- Clause extraction accuracy: ≥ 95%
- Risk identification recall: ≥ 90%
- Summary quality: Human-rated ≥ 4/5

## Intended Use

- **Users:** Legal team, procurement managers
- **Context:** New contract review, renewal assessment
- **Deployment:** AgentOps platform

## Foreseeable Misuse

- Treating AI review as legal advice
- Signing contracts based solely on AI assessment

## Fairness Assessment

- N/A (document processing, no individual-level decisions)

## Human Oversight

- **Mode:** Override + Audit (mandatory legal review)
- **Transparency:** AI-generated summaries clearly marked
- **Approval Gate:** Legal counsel must approve before contract execution

## Residual Risk

- R001: Prompt injection via contract text (Residual: 15)
- R011: Hallucinated clause interpretations (Residual: 12)
- Legal liability: Incorrect risk assessment leading to unfavorable terms
