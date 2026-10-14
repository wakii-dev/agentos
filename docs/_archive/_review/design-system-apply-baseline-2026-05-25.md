# Design System Apply — Baseline Audit (Stage 1 / Phase 0)

> Generated: 2026-05-25 from execution prompt `docs/_handoff/design-system-apply.md`
> Branch: `feature/design-system-apply` | Commit: d7e040a (parent)
> Sub-agents: 2 parallel — Agent 1 (basic D0.1-D0.4) + Agent 2 (deep D0.5-D0.8)

---

## Executive Summary

| Metric | Value |
|---|---|
| **v1 files to delete** | 16 (all are barrel re-exports, ~40 bytes each) + 1 orphan `Builder.v3.tsx` |
| **v1 files to migrate** | 0 (all 16 pages already route through v2) |
| **check:fe baseline** | ✅ PASS (0 errors, 0 violations, 15 allowlisted INFO) |
| **Legacy CSS class total** | 23 occurrences, isolated to 7 broken pages |
| **Tenant theme completeness** | ✅ 3/3 tenants × 2 themes = 6 combos all complete |
| **Compliance pass rate (20 surviving pages)** | 66.4% (93/140 cells passing) |
| **Pages ≥ 80% pass** | 2 (Templates.v2, AgentCatalog.v2) |
| **Pages < 50% pass** | 6 (Settings.v2, Builder.v2, Login.v2, Policies.v2, TeamCreation, Builder.v3) |
| **Biggest gap** | Responsive (13/20 = 65% missing breakpoints) |
| **Second gap** | Error state (9/20 = 45% missing) |
| **Token depth violations** | 248 hardcoded (189 arbitrary `[Npx]` + 59 inline styles) |
| **Banned palette** | 0 (clean) |
| **Hex outside design system** | 3 (acceptable — tenant brand config) |
| **Allowlist** | 12 entries all active, 4 reference v1 pages (cleanup after Stage 2) |

## Phase 1.5 Scope (chốt sau audit)

- **47 cells failing** across 20 pages × 7 checklist items
- **Estimated remediation effort**: ~5-7 ngày 1 dev (đúng plan, không cần downgrade hay tách sprint)
- **Top 4 dirtiest files (arbitrary px)**: ApprovalDetailSheet.tsx (27), AppShell.tsx (15), RunDetail.v2.tsx (14), Dashboard.v2.tsx (14)
- **Top 3 dirtiest domain folders**: builder/ (11 files, 9 need responsive), RunDetail/ (8 files, 4 need responsive), schedule + agents + ai (all need responsive)
- **0 banned palette + 0 hex** → Phase 1.5 KHÔNG cần lo về palette migration, chỉ cần focus: arbitrary px → tokens, inline styles → className, responsive breakpoints, error state coverage

## Decision: Continue per plan (no downgrade)

Per ERROR RECOVERY rule trong execution prompt:
- ≥80% pass rate → downgrade Stage 4-5: **NOT triggered** (66.4%)
- <50% pass rate → split into separate sprint: **NOT triggered** (66.4%)
- → Proceed Stage 2 normal

---

## Part A — Basic Audit (D0.1-D0.4)

See: `docs/_review/design-system-apply-baseline-2026-05-25-part-a.md`

## Part B — Deep Audit (D0.5-D0.8)

See: `docs/_review/design-system-apply-baseline-2026-05-25-part-b.md`

---

## Next Stage Hand-off Pointers

- **Stage 2 (kill v1)**: All 16 main pairs are simple delete-v1 + rename-v2 → trivial. Plus delete Builder.v3.tsx orphan. Update App.tsx imports + tests.
- **Stage 3 (rewrite 7 broken)**: Confirmed 7 pages — 4 marketplace + 2 onboarding + admin/DomainPacks. Legacy class concentrations match plan §11.1.
- **Stage 4-5 (compliance remediation)**: 20 surviving pages need 47 cells worth of remediation, mostly responsive + error states. Token side already clean.
- **Stage 6 (PWA + tenant)**: Tenant theming already complete — Stage 6 only needs maskable icon + Lighthouse audit + Builder mobile overlay.
- **Stage 7 (CI)**: 4 allowlist entries reference v1 pages — clean up after Stage 2.

