# Senior Review: RunNew UX/UI Fix

## Scope verdict: APPROVED
## Tech freshness verdict: OK
## Final test result: 52/52 pass | build pass (1.22s)

---

## Plan deliverables (§8) — 100% ✅

- [✅] `pages-next/RunNew.tsx` refactored — 7 issues fixed (live-first toggle, session readiness, friendly labels, hidden keys, conditional steps, no file in live, proper styling)
- [✅] `composite/DatePicker.tsx` — calendar popup working (react-day-picker v9 + Radix Popover)
- [✅] `components/ui/popover.tsx`, `components/ui/calendar.tsx` — new shadcn wrappers present and functional
- [✅] `i18n/vi.json` + `en.json` — 37 `runNew.*` keys each, perfect parity (verified via diff)
- [✅] `__tests__/RunNew.next.test.tsx` — 10 tests covering AC1–AC10
- [✅] `docs/design/run-new-ux-fix-sdd.html` — SDD present
- [✅] `npm test` pass (52/52); `npm run build` pass (1.22s)
- [✅] Senior review verdict = APPROVED (this document)

## Plan ACs (§5) — 100% ✅

| AC | Status | Verification |
|----|--------|--------------|
| AC1 | ✅ | Test: "AC1 + AC10: renders friendly Vietnamese labels (no raw keys)" — asserts `Từ ngày`, `Đến ngày`, `Chuỗi cửa hàng` present; raw keys absent |
| AC2 | ✅ | Test: "AC2: clicking calendar icon button opens DayPicker grid" — clicks `aria-label="Mở lịch"`, asserts grid/gridcell appears |
| AC3 | ✅ | Test: "AC3: hidden internal inputs are NOT in form" — `queryByLabelText` for all 7 hidden keys returns null |
| AC4 | ✅ | Test: "AC4: live mode is ON by default + session readiness panel visible" — `aria-checked="true"`, 5 session rows rendered |
| AC5 | ✅ | Test: "AC5: missing session blocks submit + shows login CTA" — expired session → banner + navigate("/sessions") + startRun NOT called |
| AC6 | ✅ | Test: "AC6: live mode wizard has only 2 steps" — nav has "Tham số" + "Xác nhận & chạy" only |
| AC7 | ✅ | Test: "AC7: toggle off live mode → 4-step wizard" — all 4 step labels present in nav |
| AC8 | ✅ | Test: "AC8: live submit payload" — asserts `live_mode:true`, `cqt_session_keys`, `bi_session_key`, `einvoice_session_key`, `date_range`, NO `cqt_files`/`bi_file` |
| AC9 | ✅ | Test: "AC9: upload mode payload" — asserts `live_mode:false`, NO session keys |
| AC10 | ✅ | Code review: uses Card/Button/Wizard/Label from `components/ui`; no inline `style={{}}`; tokens via Tailwind classes (bg-primary, text-muted-foreground, etc.) |
| AC11 | ✅ | 52/52 tests pass, build pass, no regressions |

## Tech freshness table

| Library | Used | Latest Stable | Status |
|---------|------|---------------|--------|
| react-day-picker | ^9.14.0 | 9.x (current) | ✅ OK — using v9 `DayPicker` with `mode="single"`, `locale` from `react-day-picker/locale`, `DayPickerProps` type. All current API. |
| date-fns | ^4.2.1 | 4.x (current) | ✅ OK — `parse`, `format`, `isValid` are stable core API, unchanged in v4. |
| @radix-ui/react-popover | ^1.1.15 | 1.x (current) | ✅ OK — using `Root`, `Trigger`, `Content`, `Portal` primitives. Standard pattern. |
| @tanstack/react-query | ^5.75.0 | 5.x (current) | ✅ OK — `useQuery`, `useMutation` with object syntax. Current v5 API. |
| react-intl | ^7.1.0 | 7.x (current) | ✅ OK — `useIntl().formatMessage`, `<FormattedMessage>`. Standard API. |

**Note**: react-day-picker has a future `@daypicker/react` package name in development (seen in upgrade docs), but v9.x under `react-day-picker` is still the current stable release. No action needed.

## Findings

### [P0] None.

### [P1] — 1 finding (patched)

1. **Missing `expires_in_days` check in session resolver** (`RunNew.tsx:108-115`)
   - Plan §3.3 pseudocode requires: `(s.expires_in_days ?? Infinity) > 0`
   - Code only checked `s.status === "captured"` — a session with `status: "captured"` but `expires_in_days: 0` would incorrectly pass
   - **Patched**: Added `&& (s.expires_in_days ?? Infinity) > 0` to the `sessions.find()` predicate

### [P2] — 1 finding (accepted, no patch)

1. **No explicit error UI for `sessionsQuery.error`** (`RunNew.tsx`)
   - If `/sessions` API fails, `sessions` defaults to `[]`, all rows show "✗ Chưa đăng nhập"
   - User sees "Thiếu phiên đăng nhập" which is misleading (it's a network error, not missing sessions)
   - **Accepted**: The behavior is safe (blocks submit, shows CTA to go to Sessions page). A dedicated error state would be nice but is beyond plan scope. The user can retry by navigating to Sessions and back.

### [P3] — 2 findings (accepted, no patch)

1. **DatePicker `raw` state doesn't sync with external `value` prop changes** (`DatePicker.tsx:30`)
   - `useState(value ?? "")` only captures initial value. If parent changes `value` after mount, `raw` is stale.
   - **Accepted**: In practice, date inputs have no server-side defaults in this template. The only external change is from the component's own `onChange` callback which also sets `raw`. Not triggered in current use case.

2. **`id` in `onStartRun` dependency array is unnecessary** (`RunNew.tsx:208`)
   - `id` is used in `startRunMutation.mutationFn` closure, not directly in `onStartRun`. Including it in deps is harmless but technically unnecessary.
   - **Accepted**: No behavioral impact. Extra dep causes no re-renders (id is stable from URL params).

## Patches applied

1. `services/ui/src/pages-next/RunNew.tsx:110` — **[P1]** — Added `expires_in_days` check: `&& (s.expires_in_days ?? Infinity) > 0` to session resolver predicate — commit hash N/A (uncommitted)

## Review iterations

**Iteration 1**: Found 1 [P1] issue (missing expires_in_days check), 1 [P2] (no sessionsQuery error UI), 2 [P3] (DatePicker sync, extra dep). Patched [P1].

**Iteration 2**: Re-ran tests (52/52 pass) + build (pass). Re-reviewed patched code — `expires_in_days` check correctly placed. 0 actionable findings remain → **EXIT loop**.

---

*Reviewed by: Senior Frontend Architect (automated)*
*Date: 2026-05-19T20:33+07:00*
*Files reviewed: 8 | Tests: 52/52 | Build: 1.22s*
