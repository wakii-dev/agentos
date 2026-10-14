# AI System Card — Customer Support Automation (SKU S5)

> **System ID:** customer_support.s5.v1
> **Risk Tier:** Limited Risk (Article 50 — chatbot interaction, transparency obligations)
> **Last Updated:** 2026-05-23

## Purpose

AI-powered customer support automation for FPT Retail chains. Handles routine inquiries, routes complex issues to human agents, and generates response drafts.

## Model Information

- **Foundation Model:** Claude 3.5 Haiku (Anthropic) for routine; Sonnet for complex
- **Usage:** Intent classification, response generation, escalation decision
- **Fine-tuning:** None

## Training Data Lineage

- Foundation model: Anthropic public training data
- Domain knowledge: FPT Retail product catalog, FAQ database, policy documents
- No customer conversation data used for training

## Evaluation

- Intent classification accuracy: ≥ 92%
- Customer satisfaction (CSAT): Target ≥ 4.2/5
- Escalation accuracy: ≥ 95% correct routing

## Intended Use

- **Users:** End customers of FPTShop / Long Châu
- **Context:** Multi-channel support (chat, email)
- **Deployment:** AgentOps platform

## Foreseeable Misuse

- Impersonating human agents without disclosure
- Processing sensitive health information (Long Châu pharmacy)
- Providing medical/legal advice

## Fairness Assessment

- Language bias monitoring (Vietnamese dialects)
- Response quality parity across customer segments

## Human Oversight

- **Mode:** Intervene + Audit
- **Transparency:** Clear AI disclosure at conversation start (Article 50 compliance)
- **Escalation:** Automatic handoff to human for sensitive topics
- **Audit:** Random sample review of AI responses

## Residual Risk

- R001: Prompt injection via customer messages (Residual: 15)
- R003: PII in conversation logs (Residual: 10)
- Reputation risk: Inappropriate AI responses
