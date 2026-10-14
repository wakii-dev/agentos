# ADR-0042: Marketplace Architecture

**Status:** Accepted | **Date:** 2026-05-23 | **Context:** WS 4.2

## Decision

- Data: PostgreSQL tables (marketplace_listing, _install, _review, _revenue_ledger). Per-tenant isolation.
- API: FastAPI router with standard auth. Endpoints: browse/search/filter, detail, publish, install, review, discovery, admin verify.
- Business logic: `services/runtime/marketplace/` — pricing, billing, discovery, versioning, revenue_share.
- Quality gates: `scripts/check-marketplace-agent.mjs` — SDK validate + security + perf + eval.
- UI: React pages — Marketplace, ListingDetail, PublisherPortal, MyInstalls.
- Builds on Phase 3 SDK (`services/sdk/domain_pack/`).
- Region-aware (region_code for data residency).
- Semver auto-update (minor/patch auto; major explicit).

## Consequences

- In-memory store for tests; PostgreSQL migration ready for prod deploy
- Real billing `[DEFERRED-INFRA]`
- Publisher terms `[DEFERRED-HUMAN]`
