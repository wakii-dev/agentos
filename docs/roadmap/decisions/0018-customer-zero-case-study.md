# ADR 0018: Customer Zero Case Study — Domain Selection Rationale

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** Product Manager, AIX Chief Architect, Engagement Manager
> **Context:** CASAN Phase 1 WS 1.10

## Context

CASAN framework mandates a "Customer Zero" proof point before commercialization (§2.1 WS 1.10). AgentOps has 3 active domain packs: `tax_reconciliation`, `bank_reconciliation`, `longchau_cash`. We must select one for the formal case study.

## Decision

**Selected: `tax_reconciliation` (FPTShop)**

## Rationale

| Criterion | tax_reconciliation | bank_reconciliation | longchau_cash |
|-----------|-------------------|--------------------|--------------| 
| Production readiness | Highest — full pipeline implemented | Partial — auto-match only | Early — variance detection only |
| Business impact (₫) | ₫720M/year penalty exposure | ₫200M/year (lower volume) | ₫100M/year |
| Governance complexity | High (6 agents, L0-L3, tax regulation) | Medium (3 agents) | Low (2 agents) |
| CASAN level demonstration | Best — shows full 5-tier + all 6 data standards | Partial | Minimal |
| Stakeholder visibility | CFO + tax authority interface | Treasury team only | Store ops only |
| Scalability story | 700+ stores → compelling volume | 50 bank accounts | 200 pharmacies |

### Why not bank_reconciliation?
- Lower penalty exposure (less compelling ROI)
- Fewer agent types involved (doesn't showcase full architecture)
- Auto-match is simpler problem (less impressive AI value-add)

### Why not longchau_cash?
- Different legal entity (Long Châu vs FPTShop) — complicates narrative
- Earliest stage of development
- Cash variance is operationally important but not strategically differentiating

## Consequences

- Case study focuses on tax_reconciliation with FPTShop branding
- Bank and cash become "expansion roadmap" slides in executive deck
- 4-week production data collection targets tax pipeline specifically
- Validator Engineer golden dataset prioritizes tax domain first

## Risks

- Tax reconciliation has regulatory sensitivity — external publication requires legal review `[DEFERRED-HUMAN]`
- Baseline numbers are estimates until production data validates them `[DEFERRED-TEMPORAL]`
