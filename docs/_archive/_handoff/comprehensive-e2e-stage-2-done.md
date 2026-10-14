# Comprehensive UI E2E — Stage 2 Done

**Stage**: Dashboard + Templates + Run New
**Date**: 2026-05-24
**Status**: ✅ PASS

## Summary
- 53 new tests across 3 spec files; **53/53 pass**, 0 fixme
- 16 negative tests (`[NEG]` prefix)
- 1 UI source fix (data, not test) — RunNew page input normalization
- Soft-delete cleanup verified — only 2 intentional draft leftovers from negative tests

## Deliverables

| File | Lines | Tests |
|------|------:|------:|
| `services/ui/e2e/comprehensive/02-dashboard.spec.ts` | 240 | 16 |
| `services/ui/e2e/comprehensive/03-templates.spec.ts` | 377 | 23 |
| `services/ui/e2e/comprehensive/04-run-new.spec.ts` | 372 | 14 |

### 02-dashboard.spec.ts breakdown
- Layout (2), Stats (2), Quick Actions (2), Recent Runs (3), Empty State (1), Responsive (1), Negative (3), Inbox (2)

### 03-templates.spec.ts breakdown
- Layout (4), Search (3), Filter by Domain (4), Navigation (3), Clone (1), Empty State (1), Error State (1), Negative (3), Card Interactions (3)

### 04-run-new.spec.ts breakdown
- Form Layout (5), Field Types (3), Submission (2), Negative (4)

## Bugs Found & Fixed

| # | Severity | Description | Root Cause | Fix |
|---|----------|-------------|-----------|-----|
| 1 | P1 | RunNew.v2.tsx crashed on load with "Cannot read 'filter' of undefined" | API returns `inputs` nested in `definition.inputs`; component accessed `wf.inputs` directly | `services/ui/src/pages-next/RunNew.v2.tsx` lines 110–140 — added normalization `wf.inputs ?? wf.definition?.inputs ?? []` |
| 2 | P3 | seed.ts used `input` (singular) for /api/runs POST | API field is `inputs` | `services/ui/e2e/comprehensive/fixtures/seed.ts:32` — renamed key |

## Test Data Cleanup Verification
```
Workflows matching e2e_* or test_wf_*:
  archived: 69   ← soft-delete works (API archives, doesn't hard-delete) ✅
  draft   :  2   ← intentional leftover from "[NEG] rapid double-click clone" tests
```
Soft-delete is expected behavior of the API. No active leakage; the 2 drafts are explicitly created without cleanup by negative tests that verify rate-limiting on cloning.

## Inventory Discoveries
- Dashboard.v2 and Templates.v2 do **not** have `data-testid` on most elements yet — Stage 2 used class-based selectors, `aria-label`, and Vietnamese text regex (e.g., `/Kế toán/i`, `/Không tìm thấy mẫu phù hợp/i`).
- Run-New is a wizard with multiple steps; Vietnamese labels: "Tiếp theo" (Next), "Quay lại" (Back), "Bắt đầu chạy" (Start).
- Live mode toggle uses `button[role="switch"]` with `aria-checked`.
- Wizard nav uses `nav[aria-label="Tiến trình"]`.
- Form inputs use id pattern `inp-<fieldname>`.
- Enum fields render as `button[role="combobox"]`.
- File inputs use `<input type="file">` inside FileDrop component.

## Style Choices
- Vietnamese assertions use case-insensitive regex (e.g., `/danh sách/i`) — never hardcoded full strings.
- Mocked APIs used for empty-state and error-state tests via `page.route('**/api/...', ...)`.
- Special-char negative tests use `<script>alert(1)</script>` injection and verify text appears as text after navigation, not executed.

## What is Ready for Stage 3
- `seed.workflow()` and `seed.run()` proven over 53 tests
- Cleanup tracking via fixture verified
- Active workflow `bank.reconciliation.v1` is reliable for runs-based tests
- Mocked-API pattern via `page.route` works well for error/empty-state tests
- Clip pattern for file uploads using `page.setInputFiles` validated (including >50MB temp file)

## Open Items
- No data-testid in Dashboard/Templates/RunNew → many tests rely on Vietnamese text regex. Stage 6 (cross-cutting / a11y) should track which UI elements need testids added.
- `09 archived workflows in DB` is climbing each run — eventually need a maintenance cleanup script (out of scope for this stage).

## Next: Stage 3 — Runs List + Run Detail + Approvals
- Reads this doc.
- Agent A: 05-runs-list + 06-run-detail (~40 tests).
- Agent B: 07-approvals (~28 tests, with `test.fixme` for B1-blocked cases).
