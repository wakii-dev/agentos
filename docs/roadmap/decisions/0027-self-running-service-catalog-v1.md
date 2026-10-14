# ADR-0027: Self-Running Service Catalog v1 (5 SKUs)

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** Product Lead, Platform Engineering Lead
> **Context:** CASAN Phase 2 WS 2.10

## Context

AgentOps platform has proven capabilities through Customer Zero (FPT Retail / Long Châu). To scale beyond internal use, we need a productized service catalog with clear SKUs, pricing, SLAs, and sales enablement materials.

## Decision

Define 5 initial service SKUs that reuse existing platform primitives:

| SKU | Service | Reuses |
|-----|---------|--------|
| S1 | Financial Reconciliation | Domain packs, browser worker, narrative agent |
| S2 | Document Processing | Extraction agent, classification, validation |
| S3 | Loss Detection (NEW) | HR anomaly detectors, cross-domain correlator |
| S4 | Contract Review (NEW) | Knowledge layer, redactor, multi-agent debate |
| S5 | Customer Support (NEW) | Agent memory, KB retrieval, MCP tools |

### Pricing Model
- Hybrid: tiered subscription (predictable) + outcome bonus (aligned incentives)
- No lock-in: monthly billing, 30-day notice
- Pilot pricing: 50% of Starter tier for 4 weeks

### Template Architecture
- Each SKU has a workflow DSL template (parseable by existing template loader)
- Templates are minimum-viable for demo, not full production
- Production customization happens during customer onboarding

## Consequences

### Positive
- Clear product offering for sales team
- Reuse of existing primitives minimizes new development
- Outcome-based pricing differentiates from competitors
- Templates enable rapid customer onboarding (days, not months)

### Negative
- 5 SKUs may not cover all customer needs (expand in Phase 3)
- Outcome bonus measurement requires customer cooperation
- New domains (legal, support) need domain expertise for production quality

### Risks
- Market pricing may need adjustment after first 3 customers
- Mitigation: quarterly pricing review, pilot feedback loop

## Alternatives Considered

1. **Custom-only (no SKUs)** — Rejected: doesn't scale, every deal is bespoke
2. **10+ SKUs** — Rejected: too many for initial launch, dilutes focus
3. **Pure subscription (no outcome bonus)** — Rejected: doesn't differentiate, no skin in game
4. **Pure outcome-based** — Rejected: unpredictable revenue, hard to forecast
