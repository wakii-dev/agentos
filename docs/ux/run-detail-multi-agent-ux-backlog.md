# UX Backlog — RunDetail Multi-Agent Visibility + Parity Findings

> Captured: 2026-05-21 · Source: live audit `agentops.test` vs `docs/prototypes/*` + user PO directive
> Status: **Discovery / PO interview phase** — no implementation until requirements ratified.

---

## 1. Origin

User (PO-level direction) inspected the live app and flagged:

> "Mỗi run workflow đã chia ra rất clear nhiều Agent cùng thực hiện song song hoặc tuần tự, mỗi Agent đều có tên riêng — nhưng UI hiện tại chưa thể hiện được. Agent Work Graph đang lỗi; nếu chạy được cũng chỉ hiển thị 'Workflow' chung chung cho tất cả step, không biết ai làm gì, kết quả thế nào. Không đúng ý tưởng ban đầu."

Tied to a broader UI parity audit (4 pages) done same session via headless Chromium against runtime + prototypes.

---

## 2. Multi-Agent Visibility — Gaps (RunDetail page)

### G1. Workflow shows as single anonymous lane
- Runtime "Dòng thời gian" hiện 1 dòng duy nhất `resubmit_approval (approval) 2026-05-19 21:34:43`.
- Không hiện ai/agent nào trong pipeline (DSL có nhiều agent: detector, mapping, reconciler, report, approval…).
- Mỗi step đều bị nhãn "Workflow" — không có agent name riêng.

### G2. Agent Work Graph component đang lỗi
- Tab "Multi-agent" load nhưng render fail (cần reproduce + log error).
- Component `services/ui/src/components/AgentWorkGraph.tsx` tồn tại nhưng chưa wire đúng data shape (TS error pre-existing trong `HandoffFeed.tsx` cũng liên quan — `AgentWorkResponse` thiếu `edges`, `handoffs` properties).

### G3. Per-agent context absent
- Khi 1 step đang chạy: không biết agent nào đang work, đã work bao lâu, output preview gì.
- Khi 1 step fail: không biết agent nào fail, tại sao, ai owner.
- Khi 1 step done: không thấy artifact agent đó sinh ra.

### G4. Parallel branches invisible
- Workflow DSL có `parallel` block (xem `templates/finance.tax_reconciliation.v2.json`). UI render flat → user không biết 2 agent đang chạy song song hay tuần tự.

---

## 3. UI Parity Findings (broader audit, same session)

Per-page deviations vs `docs/prototypes/*.html`. **Static gates clean** (`check:fe` pass) — đây là runtime/visual divergence.

### P1 — RunDetail (`/runs/:id`) — gap LỚN ⚠️
- Title generic "Chi tiết lượt chạy" thay vì workflow display name ("Đối soát thuế CQT vs BI").
- Không có breadcrumb "← Tất cả lượt chạy".
- Không có header actions ("Chạy lại" / "Hủy" + status pill ở header).
- Timeline flat 1 dòng; prototype rich timeline 8 bước với icon + content + timing + approval highlighted inline.
- "Báo cáo đầu ra" hiển thị như list "Tệp đính kèm" plain table; prototype dùng card pattern với "Xem trước" + "Tải về".
- Thiếu "Tóm tắt kiểm toán" stat cards (Sự kiện / Bước hoàn tất / Phê duyệt chờ / Lỗi).
- Approval block tách rời cuối trang; prototype embed inline trong timeline.
- **Liên kết:** §2 G1–G4 chính là phần lớn nhất của gap RunDetail này.

### P2 — Audit (`/audit`) — gap trung bình
- Filter dùng search bar; prototype dùng **date range from-to**.
- PDF marker "(sắp có)"; prototype PDF active.
- Event rows show technical labels (`name=…`, `artifact_id=…`); prototype show human-readable context (vai trò, IP, device).
- Thiếu pagination "Tải thêm 50 sự kiện".

### P3 — Runs (`/runs`) — gap nhỏ
- Empty state ẩn cả header cột; prototype luôn show cột headers.
- Search bar in-page có thể bỏ vì đã có global Command Palette (`Ctrl+K`).

### P4 — Approvals (`/approvals`) — gap nhỏ
- Row title generic "Phê duyệt gửi lại" — không phải workflow name.
- Thiếu risk badge / amount / initiator avatar.
- (Note: prototype `approvals.html` cũng underdesigned cho list rows — cần PO clarify trước.)

---

## 4. Open Questions (for PO interview, this session)

Trước khi viết plan, cần align trên:

1. **Vocab cho user**: gọi 1 agent là gì trong UI? "Bot", "Trợ lý", "Người máy", "Bước [X]", hay từ kế toán-friendly khác?
2. **Tên agent**: hiển thị tên kỹ thuật ("CqtReconcilerAgent") hay tên Vietnamese ("Trợ lý đối soát CQT")? Source of truth nằm ở đâu (DSL? Manifest?)?
3. **Pattern hiển thị parallel/sequential**: timeline dọc, swim-lane ngang, DAG có nodes/edges, hay checklist với indentation?
4. **Trust signals cho accountant**: cần thấy gì để tin agent làm đúng (input hash, verified by, source link, confidence score…)?
5. **Failure recovery action**: khi agent fail, action mặc định là gì (rerun-just-that-agent, view-log-and-escalate, cancel-whole-run, contact-owner)?
6. **Live progress polling/SSE**: realtime updates trong khi run đang chạy có quan trọng không, hay chỉ cần view-after-done?

---

## 5. Next steps (gated on user input)

1. PO interview (this session) — user trả lời các câu trên.
2. Plan HTML `docs/plans/run-detail-multi-agent-ux-plan.html` — design + scope.
3. Approve → DAG implement (FE component + data wiring + tests + senior review).
4. Smaller parity items (P2-P4) có thể bundle riêng hoặc gộp tuỳ scope quyết.

---

## 6. Post-Pass-1 Followup Stories (logged 2026-05-21)

UI Parity Pass-1 đã ship 7 commits (0ff724d..2f3854f) đóng Phase A-D + prototype rebaseline. 2 followup stories để close hoàn toàn Pass-1:

### F1. Phase E full — Playwright re-audit 14 pages
- **Scope:** Spin local cluster (`make k8s-up`) → run Playwright (`/tmp/ui-audit.mjs` hoặc `e2e/parity-pass-1.spec.ts`) → screenshot 14 pages vs new prototype baseline → visual regression ≥ 95% → rebaseline `e2e/screenshots/baseline-post-pass-1/`.
- **Why deferred:** Cần cluster spin-up + ổn định Chromium runs; không phù hợp inline cùng session implement.
- **Acceptance:** master plan §14 #13 closed; PR posts before/after screenshots.
- **Estimate:** ~2h (1h cluster spin + 30 min Playwright + 30 min review).
- **Refs:** `docs/plans/ui-parity-pass-1-plan.html` §9 Phase E + §14 #13.

### F2. Phase A unit test coverage gap (P2, non-blocking)
- **Scope:** Add 4 missing component tests per sub-plan §13.1:
  - `services/ui/src/__tests__/AgentNode.test.tsx` — render mỗi status (pending/running/succeeded/failed) → correct pill + border + kind icon.
  - `services/ui/src/__tests__/AgentDetailPanel.test.tsx` — tab switch; rerun button → modal open; Esc close panel; focus trap.
  - `services/ui/src/__tests__/TrustSignalsBanner.test.tsx` — render 4 cards với fixture; hide khi status ≠ awaiting_approval.
  - `services/ui/src/__tests__/useAgentWork.test.ts` — initial fetch, SSE invalidation, polling fallback when SSE drops, terminal-state stops polling.
- **Why deferred:** Senior review xác nhận user-visible behavior đã cover qua integration + smoke tests; missing files là unit-level coverage cho regression safety.
- **Acceptance:** master §14 #11 fully met (FE suite 95 → 110+).
- **Estimate:** ~2h (~30 min/test).
- **Refs:** `docs/plans/run-detail-multi-agent-ux-plan.html` §13.1; senior review report 2026-05-21.

### Suggested ordering
- F1 first (closes a P0 plan exit criterion).
- F2 second (P2 quality polish, can be bundled với next sprint).

> **Status update 2026-05-22:** F1 ✅ DONE (Playwright harness `services/ui/playwright.config.ts` + `e2e/parity-pass-1.spec.ts`, auth via Keycloak, 11 pages baselined; baselines gitignored vì render real data) · F2 ✅ DONE (4 test files added, FE suite 95 → 117).

---

## 7. Style-consistency audit (2026-05-22) — Pass-1 §14 "visual consistency / no hardcoded VN" NOT met

Triggered by user feedback "UI vẫn chưa consistent style". Senior audit (opus) đối chiếu plan/SDD/prototypes vs code 11 trang. **Lưu ý gốc:** `npm run check:fe` báo *false-green* — `scripts/check-fe-tokens.mjs` chỉ bắt palette class (vd `bg-red-500`), KHÔNG bắt hex literal, inline `style={{}}`, hay tiếng Việt hardcode. Mọi gap dưới đây lọt qua đúng chỗ đó.

### S1 [P1] Builder.tsx — 0 i18n + 6 hex hardcode (dark-mode broken)
- **Evidence:** `pages-next/Builder.tsx` không import `useIntl`; ~70 chuỗi VN hardcode trong JSX (vd lines 189–281, 302); `builder.*` keys trong `vi.json` = 0. Hex off-palette lines 37–42 (`#3b82f6`, `#8b5cf6`, `#06b6d4`, `#10b981`, `#f59e0b`, `#ef4444`) áp qua `style={{ borderLeftColor }}` (140, 571) + `<MiniMap nodeColor="#e2e2e2">` (648) → không adapt dark mode.
- **Fix:** add `useIntl` + extract ~70 keys (vi+en); map step-kind → token `status-*`/`accent` (hoặc thêm `--step-*` vào `styles.css`); bỏ inline hex.

### S2 [P1] RunDetail/* hardcode VN dù key đã tồn tại
- **Evidence:** `agent.status.*` (19 keys) có sẵn trong `vi.json` nhưng `RunDetail/AgentDetailPanel.tsx:18-25` tự hardcode `STATUS_LABEL` (dù đã import `useIntl:2`); `PhaseHeader.tsx:23-32`, `TrustSignalsBanner.tsx:46-101`, `RerunAgentModal.tsx:53,60,87`, `AgentDetailPanel.tsx:91-107` (Row labels) hardcode VN; `AgentWorkDAG.tsx:126` hardcode aria-label. `phase.*` keys = 0.
- **Fix:** wire `formatMessage`; xoá map hardcode; thêm `phase.*` keys.

### S3 [P2] Không có PageHeader/PageLayout chung → 3 kiểu h1
- Most pages `text-2xl font-semibold` (Runs.tsx:125, Templates:101, Settings:105, Sessions:125, AuditTimeline:148); Dashboard `text-3xl font-semibold tracking-tight` (86); admin×4 `text-2xl font-bold` (Users:52, Runners:28, Policies:60, Departments:52). **Fix:** extract `<PageHeader title subtitle action>`, dùng cho cả 11 trang.

### S4 [P2] Admin×4 double-padding
- `AppShell.tsx:301` `<main … px-4 md:px-8 py-6>` đã pad; admin pages tự thêm `<div className="space-y-4 p-4">` (Users:50, +Runners/Policies/Departments) → lệch 16px. **Fix:** bỏ `p-4`; chuẩn hoá root về `space-y-5`.

### S5 [P2] 3 implementation nút primary
- `components/ui/button.tsx` `default` = `bg-primary`; nhưng 8 chỗ inline `style={{background:'var(--brand)'}}` (Templates:109,228; Runs:131; Dashboard:326; Sessions; AppShell:156,282,336). Hover/radius/height khác nhau. **Fix:** dùng `<Button asChild>`, xoá nút inline.

### S6 [P2] Error/empty/loading bất nhất; ErrorState/LoadingSkeleton dùng bởi 0 trang
- `components/composite/ErrorState.tsx` + `LoadingSkeleton.tsx` import nowhere. Error UI khác nhau: Runs `bg-status-err-bg`(213), Templates `{String(error)}`(160), Dashboard **không có error branch**, admin/Users `text-destructive`(59). Empty: nhiều trang dùng `<EmptyState>`, Dashboard dùng inline div (109,172). **Fix:** route mọi trang qua `ErrorState`(+retry) + `EmptyState`.

### S7 [P2] 3 kiểu Card
- ShellCard (Dashboard, Settings) vs shadcn Card (admin/Approvals/Audit/Builder/RunNew/RunDetail) vs raw `bg-paper` div (Runs:159, Templates:191). **Fix:** chọn shadcn `Card` làm canonical.

### S8 [P3] Lặt vặt + dark-mode + dead code
- Settings `<option>` hardcode (115); `SkipToContent.tsx:7`, `UpdateBanner` hardcode VN. Zero `dark:` variants — dựa hoàn toàn vào `[data-theme="dark"]` var-remap; `--brand` KHÔNG remap ở dark (chỉ `--brand-soft`) → nút inline-brand + hex Builder là rủi ro dark-mode. Orphan/dead components (import nowhere): `AgentWorkGraph`, `HandoffFeed`, `ContributionTimeline`, `AuditDrilldown`, `EventContextRow`, `ErrorState`, `LoadingSkeleton`.

### S9 [P3] Lint hardening (chống tái diễn)
- Extend `scripts/check-fe-tokens.mjs`: bắt (a) hex literal `/#[0-9a-fA-F]{3,6}/` trong `pages-next`/`components`, (b) `style={{` chứa raw color, (c) Vietnamese-diacritic detector cho string literal ngoài i18n JSON.

### Other plan gaps (functional)
- §7.2 Audit: PDF export vẫn "(sắp có)" (AuditTimeline.tsx:219); IP/device popover chưa build (`EventContextRow` dead).
- §8.1 Runs: in-page search chưa gỡ (Runs.tsx:182-191) dù decision = remove.

### Pages ranked (worst → best)
Builder → RunDetail/* → Admin×4 → Dashboard → Runs/Templates → Settings → (Sessions/Approvals/RunNew/Audit/Login gần consistent).

### Verdict
Functional Pass-1 phần lớn ✅, nhưng exit-criteria §14 (visual consistency + no hardcoded VN) CHƯA đạt. Để gọi là "consistent + plan-complete": làm S1–S2 (P1) trước, rồi S3–S7 (P2), S8–S9 (P3). Ước tính P1 ~3–4h, P2 ~1–1.5 ngày, P3 ~nửa ngày.
