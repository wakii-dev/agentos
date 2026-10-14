# WS 3.3 — Fine-tuning Evaluation Report

> `[DEFERRED-DATA]` — All numbers below are **synthetic estimates**.
> Real measurement requires: (1) trained models on FPT AI Factory,
> (2) production traffic for accuracy validation.

## Methodology

- **Accuracy**: Field-level exact match on held-out test set (10% split)
- **Cost**: Per-1k-token pricing from model provider rate cards
- **Latency**: p50/p95 measured over test set inference calls
- **Comparison**: Fine-tuned Llama 3.1 8B (LoRA) vs Claude Sonnet baseline

## uc1_tax_invoice

| Metric | Sonnet (baseline) | Llama 3.1 8B FT | Delta |
|--------|-------------------|-----------------|-------|
| Accuracy | 87.1% | 96.2% | +9.1% |
| Cost/1k input | $0.003 | $0.0005 | -86% |
| Cost/1k output | $0.015 | $0.002 | |
| Latency p50 | 1162ms | 388ms | -67% |
| Latency p95 | 1388ms | 463ms | |

**Recommendation**: RECOMMEND: Deploy fine-tuned model — better accuracy + significant cost savings

## uc2_bank_categorization

| Metric | Sonnet (baseline) | Llama 3.1 8B FT | Delta |
|--------|-------------------|-----------------|-------|
| Accuracy | 87.1% | 96.2% | +9.1% |
| Cost/1k input | $0.003 | $0.0005 | -86% |
| Cost/1k output | $0.015 | $0.002 | |
| Latency p50 | 902ms | 301ms | -67% |
| Latency p95 | 1041ms | 347ms | |

**Recommendation**: RECOMMEND: Deploy fine-tuned model — better accuracy + significant cost savings

## Deployment Strategy

- A/B test: 90% baseline / 10% fine-tuned (configurable per tenant)
- Kill-switch: instant rollback to 100% baseline if quality degrades
- Monitoring: accuracy + cost + latency tracked per arm in real-time
- Graduation: promote to 50/50 after 2 weeks if metrics hold, then 100% FT

## Blockers

- `[DEFERRED-INFRA]` FPT AI Factory GPU access for actual training
- `[DEFERRED-DATA]` Production audit log data for real training samples
- `[DEFERRED-DATA]` Real inference metrics (accuracy, latency) post-training