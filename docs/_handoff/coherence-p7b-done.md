# Stage P7b — FE flake-anti-pattern sweep · DONE

> Branch `harden/uc10-succeed`. Test-only changes under `services/ui` (parallel-safe with BE agent). **No commit/push.**

## Mục tiêu
Loại bỏ anti-pattern **fixed-timer chờ async state** trong các test a11y: `await new Promise(r => setTimeout(r, N))` chờ "đủ lâu" rồi chạy `axe`. Sleep không bọc `act()` ⇒ state-update sau khi query resolve (react-query + effect mount của Radix Select) fire **ngoài act()** → vừa sinh `"not wrapped in act()"` warning, vừa là **nguồn flake**. Thay bằng chờ **nội dung đã SETTLED** qua `findBy*`/`waitFor` (polling bọc act).

## Files fixed + wait-mechanism change (per file/test)

| File | Test (describe > it) | WAIT: trước → sau |
|------|----------------------|-------------------|
| `src/__tests__/insights-pages.test.tsx` | Bottlenecks (insights) > has no a11y violations | `await new Promise(r=>setTimeout(r,120))` → `await screen.findAllByText("Approval gate")` |
| `src/__tests__/insights-pages.test.tsx` | Goals (insights) > has no a11y violations | `setTimeout(120)` → `await screen.findByText("Reduce escalation")` |
| `src/__tests__/pages-v2.test.tsx` | Dashboard (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByText("Không có việc gì chờ bạn.")` (inbox empty-state) |
| `src/__tests__/pages-v2.test.tsx` | Runs (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByText("Chưa có lịch sử")` |
| `src/__tests__/pages-v2.test.tsx` | Sessions (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByText(/Chưa có phiên nào/)` |
| `src/__tests__/pages-v2.test.tsx` | Settings (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByTestId("settings-security-dev")` **+ thêm mock `getIdentity`** |
| `src/__tests__/pages-v2.test.tsx` | Templates (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByText("Chưa có công việc nào")` |
| `src/__tests__/pages-v2.test.tsx` | AuditTimeline (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByText("Không có sự kiện nào khớp bộ lọc.")` |
| `src/__tests__/pages-v2.test.tsx` | Approvals (V2) > has no a11y violations | `setTimeout(100)` → `await screen.findByText("Không có yêu cầu nào đang chờ bạn.")` |
| `src/__tests__/a11y-admin.test.tsx` | (re-check) | **Không sửa** — đã đúng từ trước (findBy trên settled content); 0 setTimeout call, 0 act-warning |

### Vì sao mỗi chuỗi await là "settled content"
- **pages-v2**: mock trả data **rỗng** ⇒ settled = **empty-state** (chỉ render khi `isLoading===false`; `EmptyState` = `<h3>` trong `role="status"`). Heading render đồng bộ nên KHÔNG dùng được làm điểm chờ.
- **insights**: mock trả **có data** ⇒ chờ chính data đó (khớp các test sibling trong cùng describe).
- **Settings**: không có empty-state. `SettingsV2` gọi `GET /me/identity` nhưng mock pages-v2 **thiếu `getIdentity`** (query lỗi thầm lặng = 1 nguồn warning). Thêm `getIdentity: () => Promise.resolve({ provider: "dev", account_url: null })` ⇒ Security panel render `dev-auth note` (testid `settings-security-dev`) **chỉ sau khi identity settle** → điểm chờ load-gated, bắt trọn update của cả `channels` + `identity` trong act. Assertion `toHaveNoViolations` giữ nguyên.

Mọi comment giải thích vẫn nhắc "setTimeout(N)" cũ (documentation, đồng nhất với phong cách comment có sẵn trong `a11y-admin.test.tsx`).

## Exit gate results

### Gate 1 — `cd services/ui && npx tsc --noEmit`
```
tsc exit: 0
```

### Gate 2 — full suite ×5 (`for i in 1 2 3 4 5; do npx vitest run 2>&1 | grep -E "Tests "; done`)
```
      Tests  741 passed (741)
      Tests  741 passed (741)
      Tests  741 passed (741)
      Tests  741 passed (741)
      Tests  741 passed (741)
```
→ Cùng total (741), 0 failed cả 5 lần. (Đã chạy thêm 1 lượt **cold-cache** 5x sau khi xoá `node_modules/.vite` — cũng 741/741 × 5.)

### Gate 3 — `grep -rn "setTimeout" services/ui/src --include=*.test.tsx --include=*.test.ts`
11 hit, **tất cả là comment** (mỗi dòng prefix `//`), 0 call thực tế:
```
a11y-admin.test.tsx:63   // ... replaces a fixed setTimeout(100) race ...
a11y-admin.test.tsx:99   // ... the fixed setTimeout(100) that let the data-load update fire outside act().
insights-pages.test.tsx:118  // ... setTimeout(120) race ...
insights-pages.test.tsx:156  // ... replaces a fixed setTimeout(120) race.
pages-v2.test.tsx:84,123,164,227,271,310,351  // ... fixed setTimeout(100) race ... (7 comment lines)
```
Grep CALL thực tế → **NONE**:
```
=== ACTUAL race-wait CALLS (new Promise + setTimeout) — must be 0 === : NONE
=== Bare setTimeout( CALLS not in comments — must be 0 ===          : NONE
```
**Remaining legit `setTimeout` (debounce/timer) tests: KHÔNG có.** Không một test nào dùng `setTimeout` làm timer/debounce hợp lệ — file fake-timer duy nhất `useAgentWork.test.ts` dùng `vi.useFakeTimers()` + `vi.advanceTimersByTimeAsync()` (đúng cách) và có `afterEach(vi.useRealTimers())` (không leak), không dùng `setTimeout` trực tiếp.

### Gate 4 — act() warnings của các suite đã fix
Per-file (chạy cô lập, attribution sạch):
```
a11y-admin   : 3 passed,  0 "not wrapped in act"
insights-pages: 6 passed, 0 "not wrapped in act"   (Bottlenecks/Goals/ForwardRef đều biến mất)
pages-v2     : 21 passed, 0 "not wrapped in act"   (7 component-warning + Select×18 + SelectItemText×90 + SettingsV2×2 đều biến mất)
```
Full-suite ×5: act-warning tham chiếu component đã fix (DashboardV2|RunsV2|SessionsV2|SettingsV2|TemplatesV2|AuditTimelineV2|ApprovalsV2|Bottlenecks|Goals|Users|Policies|Departments) = **0** cả 5 lần.

> Ghi chú: full-suite còn 13 act-warning "tổng" — đến từ **file KHÁC** (không thuộc P7b), ổn định qua mọi run, ngoài scope sweep này.

## Flake investigation (vì sao tự tin flake đã hết)
- Lần fail DUY NHẤT: run-5 của loop full-suite **đầu tiên** trong phiên (`1 failed | 740 passed`), lúc cache esbuild lạnh + máy đang tải nặng sau tsc/grep.
- Sau đó: **~148 full-suite run** (12 + 30 + 40 + 60 + cold 5x + canonical 5x) → **0 fail tái hiện**, kể cả khi **cố tình xoá `node_modules/.vite`** để mô phỏng cold-start.
- 3 file đã sửa chạy **cô lập 60/60 sạch** → fix của tôi ổn định độc lập (`findBy` real-timer không tự flake).
- Kết luận: lần fail là **fluke môi trường nhất thời** (CPU contention ở full-suite run đầu phiên), không phải flake tái hiện do thay đổi. Anti-pattern fixed-timer (nguồn flake mục tiêu) đã bị loại bỏ dứt điểm.

## SDD
W2: đã append section **"Stage P7b"** vào `docs/design/teams-wizard-coherence.html` (Context / Design decisions / File changes / Boundary shape / Verification).

## Scope / constraints tuân thủ
- ✅ Test-only (chỉ `services/ui/src/__tests__/`), không đổi source production.
- ✅ Assertion mỗi test giữ nguyên — chỉ đổi cơ chế WAIT (+ bổ sung 1 mock thiếu cho Settings).
- ✅ Không thêm dependency. Không thêm fake-timer (tránh leak tenant-pin). Giữ real-timer `findBy` (an toàn nhất).
- ✅ Không commit/push.
