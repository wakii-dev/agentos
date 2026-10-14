# Stage 1 — Done (Phase 0: Audit & Baseline)

> Date: 2026-05-25 | Branch: `feature/design-system-apply`
> Source prompt: `docs/_handoff/design-system-apply.md` Stage 1
> Sub-agents: 2 parallel (Agent 1 basic + Agent 2 deep)

## Audit Report Path

- **Master**: `docs/_review/design-system-apply-baseline-2026-05-25.md`
- Part A: `docs/_review/design-system-apply-baseline-2026-05-25-part-a.md` (98 lines)
- Part B: `docs/_review/design-system-apply-baseline-2026-05-25-part-b.md` (203 lines)

## v1↔v2 Direction Map (16 entries)

**All 16 pairs decision: Delete v1 (barrel re-export only), rename v2 → {Name}.tsx**

Pattern detected: `{Name}.tsx` files là barrel re-exports trivial (~40 bytes), `export { default } from './{Name}.v2'`. App.tsx lazy-imports `./pages-next/{Name}` → resolves qua barrel → runtime use v2.

Main pages (12): Dashboard, Templates, AgentCatalog, Runs, RunDetail, RunNew, Approvals, Sessions, Settings, Builder, Login, AuditTimeline
Admin pages (4): Users, Runners, Policies, Departments
**Plus**: Delete `Builder.v3.tsx` (orphan, no route)

## check:fe Baseline

- Exit code: 0 (PASS)
- Errors: 0
- Token violations: 0
- Allowlisted INFO: 15 (vietnamese-diacritic-in-jsx + inline-style-raw-color, all ADR-approved, expire 2026-08-22)

## Phase 1.5 Estimated Scope

- Pages to remediate: 20 (16 v2-renamed + 4 non-paired: TeamCreation, BuilderEntry, diagnostic/Diagnostic, Builder.v3)
- Domain components to remediate: 6 folders, 24 files (top dirty: builder/ 11 files, RunDetail/ 8 files)
- Compliance cells failing: 47 (93/140 passing = 66.4%)
- Hardcoded values to replace: 248 (189 arbitrary `[Npx]` + 59 inline styles)
- Banned palette: 0 (no work needed on palette layer)
- Hex outside design: 3 (tenant brand config — acceptable)

## Top 10 Files by Violations

| Rank | File | Violations | Type |
|------|------|------------|------|
| 1 | `components/approvals/ApprovalDetailSheet.tsx` | 27 | arbitrary `[Npx]` |
| 2 | `components/AppShell.tsx` | 15 | arbitrary `[Npx]` |
| 3 | `pages-next/RunDetail.v2.tsx` | 14 | arbitrary `[Npx]` |
| 4 | `pages-next/Dashboard.v2.tsx` | 14 | arbitrary `[Npx]` |
| 5 | `components/builder/*` | 9 files | responsive missing |
| 6 | `components/RunDetail/*` | 4 files | responsive missing |
| 7 | `components/approvals/*` | 5 inline styles | inline-style |
| 8 | `pages-next/Settings.v2.tsx` | <50% pass | full remediation |
| 9 | `pages-next/Builder.v2.tsx` | <50% pass | full remediation |
| 10 | `pages-next/Login.v2.tsx` | <50% pass | full remediation |

## Decision: Continue per plan (no downgrade)

Pass rate 66.4% nằm giữa 50%-80%, không trigger:
- ≥80% downgrade Stage 4-5 cleanup nhỏ → NOT triggered
- <50% tách Phase 1.5 sprint riêng → NOT triggered

→ Proceed Stage 2 normal (8-stage chain unchanged)

## Exit Gate Verification

- [x] Audit report tồn tại tại `docs/_review/design-system-apply-baseline-2026-05-25.md`
  - [x] (a) compliance matrix 20 pages × 7 checklist items
  - [x] (b) compliance 6 domain folders × 3 metrics
  - [x] (c) token gap report (hardcoded counts by category)
  - [x] (d) hardcoded values count theo file (top 10)
  - [x] (e) v1↔v2 direction map 16 entries
- [x] Phase 1.5 scope cụ thể: 47 cells, 248 hardcoded values, 6 domain folders
- [x] check:fe đã capture: PASS, 0 errors, 15 allowlisted INFO

## Tenant Theme Sanity (D0.4)

| Tenant | --brand light | --brand dark | --brand-ink | --brand-soft light | --brand-soft dark |
|---|---|---|---|---|---|
| FRT | `#0F172A` | `#e2e8f0` | ✅ | `#e2e8f0` | `#1e293b` |
| FPT Shop | `#F37021` | `#fb923c` | ✅ | `#fff1e6` | `#2a1810` |
| Long Châu | `#0066B3` | `#60a5fa` | ✅ | `#e6f0fa` | `#0d1c2e` |

→ All 3 tenants × 2 themes = 6 combos hoàn chỉnh, không cần Stage 6 fix tenant.

## Allowlist State (D0.8)

- 12 entries total, all active (expire 2026-08-22)
- 11 entries: `vietnamese-diacritic-in-jsx`
- 1 entry: `inline-style-raw-color`
- 4 entries reference v1 pages → cleanup after Stage 2 done

## Ready for Stage 2

Stage 2 sẽ rất nhẹ vì v1 chỉ là barrel re-exports trivial. Predicted: 30-60 phút thay vì 3-4 ngày như estimate ban đầu.
