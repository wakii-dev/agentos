# ADR 0031: Fine-tuned Models Strategy

- **Status**: Accepted
- **Date**: 2026-05-23
- **WS**: 3.3
- **Deciders**: AgentOps Engineering (B), AI/ML Lead (B)

## Context

AgentOps currently uses Claude Sonnet for all AI inference tasks. For high-volume, structured-output use cases (tax invoice extraction, bank transaction categorization), this is cost-inefficient and introduces latency. We need domain-specific models that are cheaper, faster, and potentially more accurate on narrow tasks.

## Decision

1. **LoRA over full fine-tune**: Use Parameter-Efficient Fine-Tuning (PEFT/LoRA) with r=16, alpha=32 targeting attention projections. Rationale: 10x less compute, same quality for structured tasks, easier to version and deploy multiple adapters.

2. **Base model: Llama 3.1**: 8B for dev/testing, 70B for production. Rationale: open-weight (Meta Community License allows commercial derivatives), strong multilingual (Vietnamese), FPT AI Factory compatible.

3. **A/B routing strategy**: 90/10 baseline/fine-tuned split with per-tenant override and hard kill-switch. Graduate to higher fine-tuned traffic after 2-week observation. Rationale: safe rollout, measurable comparison, instant rollback.

4. **Cost vs quality tradeoff**: Accept up to 5% accuracy regression if cost reduction ≥50%. For critical workflows (approval-gated), maintain baseline as fallback. Rationale: most extraction tasks are human-reviewed anyway; cost savings compound at scale.

5. **FPT AI Factory dependency**: Training compute exclusively on FPT AI Factory (sovereign, data stays in-country). Inference can run on any compatible GPU cluster. Rationale: data sovereignty requirement, IP protection.

## Alternatives Considered

| Option | Pros | Cons | Decision |
|--------|------|------|----------|
| Full fine-tune | Potentially higher accuracy | 10x compute cost, harder to iterate | Rejected |
| Prompt engineering only | No training needed | Higher per-call cost, latency | Rejected for high-volume |
| Distillation from Sonnet | Good accuracy transfer | Legal gray area (model provider ToS) | Rejected |
| External fine-tuning service | Faster setup | Data leaves FPT infra | Rejected (sovereignty) |

## Consequences

- **Positive**: 60%+ cost reduction on high-volume tasks; lower latency; FPT IP ownership of weights
- **Negative**: Operational complexity (model registry, A/B routing, retraining pipeline); FPT AI Factory dependency for training
- **Risks**: Model drift without continuous learning; base model updates require re-training; FPT AI Factory availability

## Implementation

- Pipeline: `services/runtime/finetuning/`
- Training scripts: `scripts/finetuning/`
- Evaluation: `services/runtime/ai/eval/finetuning_eval.py`
- A/B routing: `services/runtime/finetuning/ab_router.py`
- Continuous learning: `services/runtime/finetuning/continuous_learning.py`
- IP protection: `docs/governance/finetuned-model-ip.md`
