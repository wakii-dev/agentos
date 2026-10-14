# ADR-0037: Sovereign AI Stack — 4-Layer Architecture

## Status
Accepted

## Date
2026-05-23

## Context
FPT Retail AI needs a clear architectural model that communicates:
1. What FPT owns vs. what is commodity/third-party
2. How customers can deploy with data sovereignty guarantees
3. Where intellectual property boundaries lie for investor/partner conversations
4. How deployment flexibility (cloud/on-prem/hybrid) is achieved without fragmenting the platform

Previous phases built components across all layers but lacked a unifying framework to position them as a coherent stack.

## Decision

Adopt a **4-layer sovereign AI stack** model:

- **L1 Hạ tầng (Infrastructure):** Compute/storage/network — FPT AI Factory, FPT Cloud, hyperscaler, or on-premise. Commodity layer; customer chooses.
- **L2 Mô hình (Models):** Foundation models (global APIs) + fine-tuned domain models (FPT IP) + open-weight (sovereignty). Partially commodity, partially FPT IP.
- **L3 Harness (Platform):** AgentOps — orchestration, policy, observability, multi-tenant, redactor, memory, MCP, multi-agent. **Core FPT IP.**
- **L4 Tri thức (Knowledge):** CASAN methodology, 6 Data Standards, AI Delegation, industry blueprints, training curriculum. **FPT methodology IP.**

### Layer Ownership Philosophy
- L1 + L2 = replaceable/swappable (customer choice, no lock-in)
- L3 + L4 = FPT's defensible moat (years of development + domain expertise)

### Deployment Options
5 Helm-values overlays enable same platform code on different infrastructure:
- `values-fpt-cloud.yaml` — managed, Vietnam-resident
- `values-fpt-ai-factory.yaml` — GPU + privacy zone, air-gap capable
- `values-hyperscaler-aws.yaml` — global, multi-region
- `values-hyperscaler-gcp.yaml` — AI-heavy, Vertex integration
- `values-on-prem.yaml` — maximum sovereignty, air-gapped

## Consequences

**Positive:**
- Clear IP narrative for investors and partners
- Customer deployment flexibility without platform fragmentation
- Regulatory positioning (Vietnam, EU, Singapore) is explicit per option
- Sales team has concrete deployment recommendation flowchart

**Negative:**
- 5 Helm overlays to maintain (mitigated: base chart shared, overlays are thin)
- Fine-tuned models require FPT AI Factory access (`[DEFERRED-INFRA]`)
- On-premise option limits model capability to open-weight only

## Related
- [Sovereign AI Stack Master Document](../../architecture/sovereign-ai-stack.html)
- [Deployment Options Matrix](../../architecture/deployment-options.html)
- [ADR-0034: Cost Optimization](0034-cost-optimization-architecture.md)
- [ADR-0031: Fine-tuned Models](0031-fine-tuned-models-strategy.md)
