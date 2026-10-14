# UI/UX Refactor v2 — Decisions Locked

> **Locked**: 2026-05-22 21:53.
> **Authority**: Tech Lead (per master plan § 4 Open Decisions).
> **Scope**: 5 quyết định block Stage 4+ trong execution prompt `docs/_handoff/ui-ux-refactor-2026-05-22-execution.md`.

---

## D1 — State management library: **B (drop Zustand requirement)**

**Decision**: Update FE convention §7 — bỏ "Zustand cho UI state global" requirement. State management policy mới: `useState` local + custom event (`window.dispatchEvent`/CustomEvent) là acceptable cho UI state đơn giản.

**Rationale**:
- Codebase 0 use Zustand hiện tại, hệ thống chạy OK.
- Pain chưa tồn tại — adopt sớm = overhead không justify.
- Sidebar open / command palette / prefs hiện dùng `useState` trong AppShell + CustomEvent → work.
- Nếu sau này cross-component UI state phức tạp → revisit, ADR rồi adopt.

**Action items**:
- Stage 9B (Phase F cleanup): update `docs/conventions/frontend-architecture.md` §7 state table, bỏ row Zustand hoặc đổi từ "required" → "optional, when complex".
- Không install zustand package.
- Không touch existing UI state code.

**Revisit**: 2026-08-22 (90 days) hoặc khi feature mới yêu cầu cross-component state >3 component.

---

## D2 — Form library: **B (drop react-hook-form requirement)**

**Decision**: Update FE convention §7 — bỏ "react-hook-form cho form state" requirement. `useState` cho forms là acceptable.

**Rationale**:
- 0 use trong codebase.
- Builder, RunNew, Settings, Admin, Approvals đều dùng useState OK.
- Verbose nhưng explicit, dễ debug.
- shadcn `<Form>` primitive (đã add Phase B) hoạt động tốt với cả useState + useActionState (React 19) và react-hook-form. Không lock vào lib nào.

**Action items**:
- Stage 9B: update §7 convention same approach as D1.
- Không install react-hook-form.
- Stage 7A Approvals redesign + Stage 7B Builder decomp dùng useState pattern hiện tại.

**Revisit**: Khi form Builder/Approvals scale lên >10 field hoặc validation phức tạp.

---

## D3 — Offline UX (`useOfflineApprovals`): **B (defer + delete)**

**Decision**: Defer offline approval UX feature. Xoá `hooks/useOfflineApprovals.ts`, `lib/offline-inbox.ts` + tests.

**Rationale**:
- Hook tồn tại nhưng KHÔNG wire vào page nào → dead code.
- Sales/PO không commit offline là feature Q3.
- Có test infrastructure nhưng không có user research justify.
- Restore dễ từ git history nếu cần sau.
- Tiết kiệm ~150 LOC + 1 P1 từ master plan.

**Action items**:
- Stage 4B: KHÔNG wire `useOfflineApprovals`. KHÔNG add `<OfflineBanner>`. Skip M-P1-15 task.
- Stage 9B (cleanup): xoá:
  - `services/ui/src/hooks/useOfflineApprovals.ts`
  - `services/ui/src/lib/offline-inbox.ts`
  - `services/ui/src/__tests__/offline-inbox.test.ts`
  - `services/ui/src/__tests__/ApprovalCard.test.tsx` (nếu chỉ test offline path)
  - i18n keys liên quan offline trong `vi.json`/`en.json`
- M-P1-02 (offline-inbox.ts:156 raw fetch): VOID — file sẽ bị xoá nên không cần fix raw fetch.

**Re-add path**: Nếu Q3 cần offline → restore hook từ git tag `pre-deadcode-sweep` + wire UI mới. Estimate 2-3 ngày restore + UAT.

---

## D4 — Builder "Submit for Approval" CTA: **A (rename "Xuất bản")**

**Decision**: Rename button "Submit for Approval" → "Xuất bản". Add `<ConfirmDialog>` "Xuất bản template? Hành động này áp dụng ngay."

**Rationale**:
- Hiện tại API call `api.publishDraft()` = publish ngay, không có approval state máy chủ.
- "Submit for Approval" CTA misleading — user nghĩ submit-for-review nhưng actually publish.
- Implement real approval flow (option B) tốn 1-2 sprint cho BE state machine + FE pending state. Roadmap Q3 chưa commit.
- Match behavior thực tế là minimum viable fix.

**Action items**:
- Stage 7B (Builder redesign): rename CTA. Dùng `<ConfirmDialog>` shadcn pattern + i18n keys `builder.publish.confirm.{title,body,confirm,cancel}`.
- Update test snapshot Builder nếu có dependency on text.
- KHÔNG implement BE endpoint `submit-for-approval`.

**Revisit**: Khi roadmap Q3+ commit template approval workflow.

---

## D5 — Tenant switcher scope: **C with fallback A**

**Decision**: Verify với BE trước. Fallback nếu BE không reachable trong 2 ngày: option A (cosmetic-only + warning banner).

**Rationale**:
- Topbar tenant switcher đổi `data-tenant` attribute → CSS rebrand chắc chắn.
- KHÔNG rõ data scope đổi không. Nguy cơ: user click switch → nhầm scope, thấy data tenant khác mà nghĩ là tenant đang chọn.
- Cần BE confirm: API có scope tenant theo JWT claim không? Switch FE attribute có gửi header tenant mới không?
- Default safe: cosmetic + banner "Đang xem branding [tenant]. Dữ liệu vẫn theo tài khoản đăng nhập."

**Action items**:
- **Pre-Stage 8** (AppShell polish): tôi (main agent) sẽ check `services/api/auth.py` + `services/api/app.py` để xem có tenant scoping không. Nếu rõ → quyết định A hoặc B. Output ghi tại `docs/_review/ui-ux-refactor-2026-05-22/d5-tenant-scope-investigation.md`.
- **Fallback (default sau 2 ngày)**: option A
  - Stage 8 sub-agent thêm `<ConfirmDialog>` khi click switch: "Đổi tenant branding? Dữ liệu vẫn theo tài khoản đăng nhập."
  - Banner trong AppShell topbar (subtle text-tiny muted): "Branding: [tenant]" — clarity scope chỉ visual.
- **Nếu BE confirm option B**: Stage 8 sub-agent ngoài CSS rebrand, gọi `queryClient.invalidateQueries()` để refetch data với tenant context mới + add header `X-Tenant: <id>` vào `lib/api.ts`.

**Block**: D5 fallback ready cho Stage 8 (Day 8-9 estimate). Investigation BE pre-Stage 8 nếu có context.

---

## Summary table (5 locks)

| # | Decision | Outcome | Affects stage | LOC delta |
|---|---|---|---|---|
| D1 | Zustand requirement | DROP — convention update only | Stage 9B (cleanup) | ~0 (doc only) |
| D2 | react-hook-form requirement | DROP — convention update only | Stage 9B (cleanup) | ~0 (doc only) |
| D3 | Offline UX | DEFER + DELETE | Stage 4B (skip wire), Stage 9B (delete) | -150 LOC |
| D4 | Builder Submit CTA | RENAME "Xuất bản" + Confirm | Stage 7B | +20 LOC (dialog wire) |
| D5 | Tenant switcher | VERIFY BE → fallback cosmetic+banner | Stage 8 | +30 LOC (banner + dialog) |

## Block status

✅ Stage 2-3 unblocked (Day 2-5 compliance)
✅ Stage 4 unblocked
✅ Stage 5-7 unblocked
⚠️ Stage 8 — D5 best-effort verify pre-stage; fallback A confirmed safe nếu không có BE response

---

*Locked 2026-05-22 21:53 by Tech Lead (user). Revisit deadline 2026-08-22 (90 days). Reference: master plan § 4 + execution prompt § DECISIONS PENDING.*
