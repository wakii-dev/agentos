# ADR-0041: Marketplace Pricing & Revenue Share Model

**Status:** Accepted | **Date:** 2026-05-23 | **Context:** WS 4.2

## Decision

5 pricing models: free, one_time, subscription, usage, revenue_share.
Revenue split: FPT 30% / Publisher 70% (configurable per-listing, min FPT 15%).
Monthly reconciliation. Aligns with industry standards (Apple/Google 30%).

## Consequences

- Billing adapters support all 5 models via `calculate_charge` interface
- Revenue ledger tracks per-listing, per-tenant, per-period
- Real payment integration `[DEFERRED-INFRA]`
- Legal review required `[DEFERRED-HUMAN]`
