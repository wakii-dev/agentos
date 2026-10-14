# ADR-0007 — Bounded admin pagination: offset/page accepted for in-house read views

**Status:** Accepted
**Auto-lock rationale:** Single decision-maker (vendor.01@frt.vn) + audit-based: 3 admin/auditor read endpoints landed by the overnight 2026-05-20 DAG (T2 Inbox, T5 Builder drafts, T8 Policy decisions) already use the `?page=` / `?offset=` pattern. The endpoints are bounded read paths (`page_size` clamped to 200, no public exposure, no high write churn within a page window) where the stability problems cursor pagination solves do not materialise. This ADR codifies the carve-out so the existing `scripts/check-be-pagination.mjs` CI gate keeps blocking accidental drift on new public endpoints, while explicitly allowing the 3 in-scope sites for the next 60 days while the team evaluates whether to (a) keep offset for admin-only, (b) backfill cursor.
**PM revisit deadline:** 2026-07-20 (60 days — re-evaluate after Phase 4 ships)
**Date:** 2026-05-21
**Decider:** vendor.01@frt.vn (single decision-maker for Roadmap Reset; see `docs/plans/roadmap-reset-master-plan.html` §7)
**Affected pillars / streams:** Pillar 04 (BE — `services/api/app.py` + repos) · Pillar 05 (DevOps — CI gate `scripts/check-be-pagination.mjs`)
**Related plan(s):** `docs/plans/overnight-2026-05-20-plan.html` §02 rows T2 / T5 / T8 · `docs/_review/overnight-2026-05-20-final-review.md` §5 (P11-R4)

---

## Context

`docs/conventions/api-contract.md §3` (Pagination) — written for the public API contract — mandates cursor-based pagination (`?cursor=…&limit=…`) for any new list endpoint and reserves `?page=`, `?offset=`, `?per_page=` as forbidden names. `scripts/check-be-pagination.mjs` enforces this by scanning `services/api/app.py` for any `Query(...)` argument that matches a forbidden name. The gate is mandatory in CI (`W4.1`).

The cursor mandate has 2 motivating concerns:

1. **Stability under writes** — offset pagination skips rows in the middle of an active result set when concurrent inserts shift the offset of every following row.
2. **No raw row-id leakage** — opaque cursors mask the primary key, which matters for tenant-scoped public APIs.

The overnight 2026-05-20 DAG landed 3 read endpoints that surface admin / auditor data and use `?page=` instead:

| # | Endpoint | File:line | Track | Audience | Underlying repo |
|---|----------|-----------|-------|----------|-----------------|
| 1 | `GET /api/templates/{tid}/drafts`     | `services/api/app.py:1271` (`offset`) | T5 (S14 Builder) | per-template draft list, owner-scoped | `services/api/repos/workflow_drafts.py::list_paginated` |
| 2 | `GET /api/inbox/tasks`                | `services/api/app.py:1601` (`page`)   | T2 (Phase 4B Inbox) | finance.tax_lead / operator / approver / auditor / platform.admin | `services/api/repos/tasks.py::list_tasks` |
| 3 | `GET /api/policies/decisions`         | `services/api/app.py:1787` (`page`)   | T8 (Phase 4C Policy) | finance.tax_lead / approver / auditor / platform.admin | `services/api/repos/policy_decisions.py::list_decisions` |

For all 3 endpoints, the cursor-mandate motivation is weakened:

- **Bounded result sets** — `page_size` is clamped to `200` server-side (`max(1, min(int(page_size), 200))` in each repo). The `_total_` count is returned so the FE can render a "Page X of N" widget without expensive estimation.
- **Bounded write churn** — Inbox tasks change state through controlled FE actions (claim / complete); policy decisions are append-only with timestamp ordering; workflow drafts are scoped per `template_id` × `owner`. None of these surfaces experience the high-velocity insert pattern that breaks offset stability.
- **In-house only** — no public API consumer reaches these endpoints (gated by `Depends(require_role(...))` on auditor-or-above roles in 2/3, owner-scoped on the 3rd). Row IDs are already exposed in the response body for follow-up `GET /…/{id}` lookups, so cursor opacity adds zero security.
- **FE wired pattern** — the existing FE pages built against these endpoints (Builder.tsx, Inbox UI follow-up, governance audit UI follow-up) already use a "show pagination control with page numbers" UX that maps cleanly to `?page=` and would need re-architecting for cursors.

## Decision

The 3 endpoints listed in the table above MAY use offset-style pagination (`?page=` or `?offset=`) AS LONG AS the following invariants hold:

- `page_size` MUST be clamped server-side (current cap: `200`).
- Authentication MUST be required (no anonymous access).
- The endpoint MUST NOT be exposed on the public marketing-API path (`/v1/public/...`).
- The repo MUST validate filter inputs (closed-set ENUMs for status / effect / role).

All OTHER new list endpoints MUST use cursor-based pagination per `docs/conventions/api-contract.md §3`. The CI gate `scripts/check-be-pagination.mjs` continues to enforce the cursor rule for new endpoints; the 3 in-scope sites are added to `scripts/.be-checks-allowlist.json` with this ADR as the reference and a 60-day expiry to force a follow-up review by 2026-07-20.

### Consequences

#### Positive
- Zero rewrite cost for 3 already-shipped endpoints + their FE consumers.
- Preserves the strict cursor mandate for public-facing APIs.
- Makes the carve-out explicit + reviewable (60-day expiry forces re-evaluation, not silent acceptance).

#### Negative
- A future "stuck on page 5 because someone inserted 50 rows" bug surface exists for high-velocity scenarios. Mitigated by (a) bounded write churn on these 3 surfaces, (b) the always-returned `total` count letting FE detect mismatch, (c) the 60-day re-review.
- Two pagination styles coexist in the codebase. Mitigated by the allowlist being explicit + audit-friendly (`--show-allowlist` flag).

#### Neutral
- The 60-day expiry forces a follow-up either to migrate to cursor or to renew the allowlist with a fresh ADR.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Rewrite all 3 endpoints to cursor pagination immediately | Engineering cost: 3 repos × cursor encode/decode + 3 FE callers × pagination-state rewrite + ≥ 9 new tests. Cost not justified by the bounded admin-read context. |
| A2 | Drop the CI gate entirely | Loses the public-API guard. Cursor mandate is still right for public surfaces. |
| A3 | Add allowlist entries with no ADR + indefinite expiry | Loses traceability + creates "silent drift" that the project's audit-first culture explicitly rejects. |
| A4 | Mark the 3 endpoints with a separate `@admin_read_only` decorator that the gate recognises | Adds new mechanism for 3 sites; allowlist is already the documented escape hatch (`docs/conventions/api-contract.md §3` cross-references it). |

## Implementation Tasks

### Backend (`services/api/`)

- No code change. The 3 endpoints already exist:
  - `services/api/app.py:1271` — `list_drafts(... offset: int = Query(0, ge=0) ...)`
  - `services/api/app.py:1601` — `list_inbox_tasks(... page: int = Query(1, ge=1) ...)`
  - `services/api/app.py:1787` — `list_policy_decisions(... page: int = Query(1, ge=1) ...)`

### Infra / CI

- `scripts/.be-checks-allowlist.json` — add 3 entries (one per file:line) with `rule="be-pagination/forbidden-param"`, `adr_ref="ADR-0007"`, `expires="2026-07-20"`.

### Tests

- No test change required — existing repo + endpoint tests already cover the pagination paths (`test_phase4b_tasks.py`, `test_phase4c_policy.py`, `test_builder_persistence.py`).

### Documentation

- `docs/conventions/api-contract.md §3` — add a one-line cross-reference at the bottom of the section: "Bounded admin/auditor read endpoints MAY use offset pagination per ADR-0007 + an explicit allowlist entry."

## References

- Plan: `docs/plans/overnight-2026-05-20-plan.html` §02 rows T2 / T5 / T8
- Senior review: `docs/_review/overnight-2026-05-20-final-review.md` §5 finding P11-R4
- Convention: `docs/conventions/api-contract.md` §3 (Pagination — cursor rule)
- CI gate: `scripts/check-be-pagination.mjs`
- Related ADRs: ADR-0005 (SSE contract), ADR-0006 (RBAC matrix)
