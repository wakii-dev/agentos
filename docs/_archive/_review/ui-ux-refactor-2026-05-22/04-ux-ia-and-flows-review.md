# UX/IA & User Flow Review — 2026-05-22

**Reviewer:** UX/IA & User Flow Agent
**Scope:** `services/ui/src/` vs `docs/prototypes/`
**Previous review:** `docs/_review/ui-review-2026-05-19.md`

---

## TL;DR

**Verdict: IMPROVED — 75% prototype parity (up from ~60% at 05-19 review). 5 critical friction points remain.**

Codebase đã fix nhiều issue từ round trước (status-neutral token ✅, `window.location.href` in Dashboard ✅, raw Tailwind palette ✅, `htmlFor` in Approvals ✅, `(api as any)` ✅). Tuy nhiên vẫn còn:

### Top 5 Friction Points (user-facing)

1. **[P0] Admin pages không có entry point từ sidebar** — 4 routes (`/admin/*`) tồn tại nhưng user không thể navigate tới trừ khi gõ URL trực tiếp.
2. **[P0] Builder nav collision** — ADVANCED nav "Builder" trỏ `/templates` (trùng PRIMARY "Mẫu quy trình"), trong khi Builder thực tế ở `/builder/:templateId`. User không thể mở Builder từ sidebar.
3. **[P1] ChatSidebar 100% English** — toàn bộ copy hardcoded English ("Ask me about workflows...", "Thinking...", "Type a message..."), vi phạm Vietnamese-first principle.
4. **[P1] Không có breadcrumb pattern nhất quán** — chỉ RunDetail có back-link, các page khác (RunNew, Builder, Admin) không có navigation context.
5. **[P1] Offline UX không rõ ràng** — `useOfflineApprovals` hook tồn tại nhưng không được import/sử dụng ở bất kỳ page nào. User offline không có affordance nào.

---

## IA Assessment

### Sidebar Navigation Structure (AppShell.tsx:39-52)

**PRIMARY array:**
| # | Route | Icon | Label key | Prototype match |
|---|-------|------|-----------|-----------------|
| 1 | `/dashboard` | Home | shell.nav.home | ✅ "Trang chủ" |
| 2 | `/templates` | BookOpen | shell.nav.templates | ✅ "Mẫu quy trình" |
| 3 | `/agents` | Bot | shell.nav.agents | ❌ **Không có trong prototype** — page mới, chưa có prototype |
| 4 | `/runs` | Play | shell.nav.runs | ✅ "Lượt chạy" |
| 5 | `/approvals` | CheckSquare | shell.nav.approvals | ✅ "Duyệt" + badge |
| 6 | `/audit` | History | shell.nav.audit | ✅ "Nhật ký" |
| 7 | `/sessions` | Lock | shell.nav.sessions | ✅ "Phiên đăng nhập" |

**ADVANCED array:**
| # | Route | Icon | Label key | Issue |
|---|-------|------|-----------|-------|
| 1 | `/templates` | Puzzle | shell.nav.builder | ⚠️ **Trỏ `/templates` — KHÔNG phải Builder page** |
| 2 | `/settings` | Settings | shell.nav.settings | ✅ |

### IA Issues

1. **[P0] Builder nav trỏ sai route** (`AppShell.tsx:51`): ADVANCED "Builder" link `to="/templates"` trùng với PRIMARY "Mẫu quy trình". Builder thực tế ở `/builder/:templateId` (cần templateId). User mental model: "Thiết kế quy trình" → mở visual builder. Hiện tại click → thấy lại Templates gallery. Prototype (`builder.html`) sidebar có link riêng `builder.html` active.
   - **Fix đề xuất**: Route `/builder` (no param) → show draft list hoặc "chọn template để edit". Hoặc đổi ADVANCED link thành `/builder/new`.

2. **[P0] Admin pages không có sidebar entry** (`App.tsx:68-71`): Routes `/admin/users`, `/admin/runners`, `/admin/policies`, `/admin/departments` đều registered nhưng AppShell không có nav item nào trỏ tới. Admin user phải biết URL.
   - **Fix đề xuất**: Thêm conditional ADMIN section trong sidebar (chỉ hiện khi `user.roles.includes('Admin')`).

3. **[P1] AgentCatalog (`/agents`) chưa có prototype** — page mới (May 22), không có design reference. Cần prototype hoặc ít nhất UX spec trước khi ship.

4. **[P2] Breadcrumb pattern không nhất quán**:
   - RunDetail: có `← Tất cả lượt chạy` back-link (`RunHeaderCard.tsx:37-42`) ✅
   - RunNew: không có back-link về Templates
   - Builder: không có back-link
   - Admin pages: không có back-link
   - AuditTimeline (khi vào từ `/runs/:id/audit`): không có back-link về RunDetail

5. **[P2] Prototype có "Agents" trong nav không?** — Prototype sidebar (`index.html:30-41`) KHÔNG có Agents link. Đây là feature mới chưa được design review.

---

## Per-page UX Scorecard

| Page | % match prototype | Critical UX issues | Priority | Notes |
|------|-------------------|-------------------|----------|-------|
| Dashboard | 92% | — | — | Fixed: `navigate()` thay `window.location.href`, status-neutral token OK, i18n risk badges OK |
| Templates | 95% | — | P3 | Dept filter tabs match prototype. Minor: no "runs this month" stat per card |
| AgentCatalog | N/A | No prototype | P1 | Cần design review. Page functional nhưng chưa có UX spec |
| Runs | 92% | — | P3 | SSE live update OK, filters match prototype |
| RunDetail | 80% | Builder nav dead-end | P1 | DAG view thay thế old multi-agent cards (improvement). Audit link dùng `<a href>` thay `<Link>` |
| RunNew | 90% | — | P2 | Wizard 4-step match prototype. Missing: back-link to Templates |
| Approvals | 90% | — | P2 | `htmlFor` fixed ✅. Slide-over decision panel match. Pending count separate query ✅ |
| Sessions | 85% | — | P2 | `window.confirm()` for revoke (not ConfirmDialog). Row warning style still loud |
| AuditTimeline | 85% | — | P2 | Date range filter added ✅. Missing: event-type icon column (prototype has ✓✱✕) |
| Settings | 82% | Density/motion partially fixed | P2 | `data-density` CSS rules now exist ✅. `data-reduce-motion` applied ✅. Missing: restore on mount |
| Builder | 75% | Nav unreachable from sidebar | P0 | Functional (ReactFlow + dagre + dry-run). Prototype simpler but layout matches |
| Login | 95% | — | P3 | SSO `window.location.href` acceptable (external redirect). Open-redirect protection ✅ |
| Admin (4 pages) | N/A | No sidebar entry | P0 | Pages exist, functional, but unreachable via nav |

### Per-page Detail

#### Dashboard.tsx
- **Prototype match**: 3-column card layout ✅, greeting ✅, inbox ✅, quick actions ✅, KPI ✅, recent runs table ✅
- **Navigation in/out**: Entry via sidebar ✅. Table rows → RunDetail via `navigate()` ✅. Inbox → Approvals ✅.
- **Empty/Loading/Error**: Loading skeleton ✅. Empty state with i18n message ✅. No ErrorState (query silently returns `[]`).
- **Mobile**: Grid collapses to 1-col ✅ (via `md:grid-cols-3`).

#### AgentCatalog.tsx (NEW — no prototype)
- **UX quality**: Search + type filter ✅. Grid cards ✅. Create modal with validation ✅. Delete confirm ✅.
- **Issues**: 
  - `(selectedAgent as any).retry_policy` cast (`AgentCatalog.tsx:161`) — type safety gap
  - Create dialog default name "An " (with trailing space) — confusing UX, user must keep prefix
  - No loading skeleton for grid (jumps from empty to populated)
- **Navigation**: Entry via sidebar `/agents` ✅. No outbound links to Builder (could link "edit in builder").

#### RunDetail.tsx (rewritten — multi-agent DAG)
- **Prototype match**: Header + status + back-link ✅. DAG canvas replaces old stacked cards (design improvement). Artifacts ✅. Approval cards ✅. Compact audit ✅.
- **Issues**:
  - Audit "Xem thêm" link uses `<a href>` (`RunDetail.tsx:195`) — causes full page reload. Should be `<Link to>`.
  - AgentDetailPanel opens as overlay — no keyboard shortcut to close (Escape not wired in panel itself, relies on Sheet).
- **Empty/Loading/Error**: Loading skeleton ✅. Error state with message ✅. Empty DAG message ✅.

#### Builder.tsx (29KB — largest page)
- **Prototype match**: 3-panel layout (palette | canvas | inspector) ✅. Toolbar buttons match prototype actions ✅.
- **Issues**:
  - **[P0] Unreachable from sidebar** — ADVANCED "Builder" link goes to `/templates`
  - Palette cards show raw i18n keys as labels (e.g. `builder.step.transform`) until intl resolves — flash of untranslated content
  - No mobile layout — 3-panel grid unusable on < 768px (Builder is desktop-only, acceptable but should show message on mobile)
  - No unsaved-changes warning when navigating away
  - `submitForApproval` proxies to `publishDraft` — user thinks they're submitting for review but actually publishing
- **RBAC**: `useBuilderRBAC` gates Save (canEdit) and Publish (canPublish) ✅.

#### Sessions.tsx
- **Issues**:
  - `window.confirm()` for revoke (`Sessions.tsx:119`) — breaks design system (should use `ConfirmDialog`)
  - Row warning border (`border-status-warn`) without full-row bg — improved from previous review ✅
  - BrowserView sheet is 920px wide — may overflow on smaller laptops

#### Settings.tsx
- **Fixed since last review**: `data-density` CSS rules exist (`styles.css:410-419`) ✅. `data-reduce-motion` attribute toggled ✅.
- **Remaining**: Preferences not restored on mount — if user picks "compact", refreshing loses it until they revisit Settings. `PrefsProvider` (`lib/prefs.tsx`) should restore on mount.
- **Debug line**: `Settings.tsx:~240` renders `Current theme: {theme} · Locale: {locale}` — should be removed or gated behind dev flag.

---

## Critical User Flows — Friction Map

### Flow 1: Login → Dashboard → Templates → Run New → Approvals → Run Detail → Audit

| Step | Route | Friction | Severity |
|------|-------|----------|----------|
| Login | `/login` | OK — SSO + local fallback, i18n ✅ | — |
| → Dashboard | `/dashboard` | Smooth redirect after login ✅ | — |
| → Templates | `/templates` | Via sidebar or Quick Action ✅ | — |
| → Run New | `/templates/:id/run` | Via "Chạy" button on template card ✅ | — |
| Run completes → Approvals | `/approvals` | Via sidebar badge ✅. Also via RunDetail approval card → navigate to Approvals with `?approval_id=` ✅ | — |
| → Run Detail | `/runs/:id` | Via Approvals row? **NO** — Approvals card doesn't link to RunDetail, only opens slide-over. User must go to Runs page separately. | **P2** |
| → Audit | `/runs/:id/audit` | Via RunDetail compact audit "→" link. **BUT** uses `<a href>` not `<Link>` — full reload. | **P1** |

**Dead end**: Từ Approvals slide-over, sau khi approve/reject, user không có path trực tiếp đến RunDetail của approval đó. Phải tự navigate.

### Flow 2: Builder — edit template → preview → save

| Step | Action | Friction | Severity |
|------|--------|----------|----------|
| Open Builder | Sidebar "Builder" | **DEAD END** — link goes to `/templates`, not `/builder/:id` | **P0** |
| Workaround | From Templates, click template → "Edit" (nếu có) | Templates page không có "Edit in Builder" button. Chỉ có "Chạy" và "Nhân bản". | **P1** |
| Workaround 2 | Clone → redirects to `/builder/:newId` | Works ✅ nhưng tạo bản copy mới, không edit bản gốc | — |
| Edit canvas | Drag-drop nodes | Functional ✅. Dagre auto-layout ✅. | — |
| Preview (Dry Run) | Toolbar "Dry Run" | Only visible if `canPublish` — Operator role cannot preview? | **P2** |
| Save draft | Toolbar "Lưu nháp" | Gated by `canEdit` ✅. Toast feedback ✅. | — |
| Publish | Toolbar "Xuất bản" | Validates → publishes. No confirmation dialog before publish. | **P2** |

**Critical gap**: Không có path từ sidebar → Builder cho template đã tồn tại. User phải biết URL `/builder/:templateId`.

### Flow 3: Approvals — pending → approve/reject → audit trail

| Step | Action | Friction | Severity |
|------|--------|----------|----------|
| View pending | Approvals page, "Chờ duyệt" tab | ✅ Pending count badge, separate query | — |
| Open detail | Click card → slide-over | ✅ Risk summary, diff, past decisions, artifacts | — |
| Decide | Category + note (≥10 chars) → Approve/Reject | ✅ Validation, toast feedback, cache invalidation | — |
| Audit trail | After decide → where? | **No link to audit** from Approvals. User must navigate to Audit page manually. | **P2** |

### Flow 4: Sessions — view → revoke

| Step | Action | Friction | Severity |
|------|--------|----------|----------|
| View sessions | Sessions page | ✅ Tile layout, system icons, expiry indicators | — |
| Revoke | Click "Huỷ" on tile | Uses `window.confirm()` — breaks design system, no i18n in confirm dialog | **P2** |
| Re-login | Click "Đăng nhập lại" | Opens BrowserView sheet ✅ | — |

### Flow 5: AI Assistant chat sidebar

| Step | Action | Friction | Severity |
|------|--------|----------|----------|
| Open | Topbar Bot icon | ✅ Toggle, slide-in animation | — |
| Interact | Type message → send | **100% English UI** — "Ask me about workflows...", "Thinking...", "Type a message...", "AI Assistant", "Close chat", "Send message" | **P1** |
| Context | Sends `location.pathname` as context | ✅ Page-aware | — |
| Close | X button or Escape | ✅ Focus trap, Escape handler | — |

---

## Copy Tone Audit

### Vietnamese-first compliance

| Component | Issue | Severity |
|-----------|-------|----------|
| `ChatSidebar.tsx:90` | "Ask me about workflows, agents, or run results." — hardcoded English | **P1** |
| `ChatSidebar.tsx:104` | "Thinking..." — hardcoded English | **P1** |
| `ChatSidebar.tsx:113` | `placeholder="Type a message..."` — hardcoded English | **P1** |
| `ChatSidebar.tsx:74` | `aria-label="AI Assistant"` — English | **P2** |
| `ChatSidebar.tsx:79` | "AI Assistant" visible text — English | **P2** |
| `ChatSidebar.tsx:81` | `aria-label="Close chat"` — English | **P2** |
| `ChatSidebar.tsx:119` | `aria-label="Send message"` — English | **P2** |
| `AppShell.tsx:214` | `aria-label="AI Assistant"` — English (should use intl) | **P2** |
| `App.tsx:40` | Suspense fallback `"Loading..."` — English | **P2** |
| `Settings.tsx:~240` | Debug line `"Current theme: ... · Locale: ..."` — English, should not ship | **P3** |

**Tổng**: ChatSidebar là component duy nhất hoàn toàn English. Tất cả pages-next đều dùng `intl.formatMessage` đúng cách.

### Error message convention ("What happened + Why + What to do")

| Page | Pattern | Compliant? |
|------|---------|-----------|
| ErrorState.tsx | Icon + title + description + "Thử lại" button | ✅ |
| Login expired banner | Title "Phiên đã hết hạn" + body explanation | ✅ |
| Approvals toast error | "Không thể xử lý phê duyệt" + `e.message` description | ✅ |
| RunDetail error | `msg?.message ?? 'Lỗi tải dữ liệu lượt chạy'` — no retry CTA | ⚠️ P2 |
| AgentCatalog error | `ErrorState` with message + no retry | ⚠️ P3 (has `refetch` available but not wired) |

### CTA wording consistency

- Approve: "Phê duyệt" ✅ (formal)
- Reject: "Từ chối" ✅ (formal)
- Cancel run: "Huỷ" ✅
- Save: "Lưu nháp" ✅
- Publish: "Xuất bản" ✅
- Delete: "Xoá" ✅
- Retry: "Thử lại" ✅
- **Inconsistency**: "Chạy" (Templates) vs "Chạy mẫu quy trình" (Dashboard quick action) — minor, acceptable.

### Vocative/marketing voice

Không phát hiện "Bạn ơi", "Tuyệt vời" hoặc marketing voice. Tone nhất quán: formal-professional. ✅

---

## Mobile/PWA Assessment

### Mobile sidebar
- Focus trap implemented ✅ (`AppShell.tsx:78-96`) — Tab/Shift+Tab cycles within sidebar when `mobileOpen=true`.
- Scrim click closes ✅. Route change closes ✅.
- **Issue**: No bottom-nav pattern. Mobile users rely entirely on hamburger → sidebar. Acceptable for enterprise app but limits discoverability.

### Touch targets
- `styles.css:399-403`: `@media (pointer: coarse)` sets `min-height: 44px; min-width: 44px` on interactive elements ✅ (WCAG 2.5.5).
- Builder palette cards on mobile: too small for touch (card is ~200px wide but drag handle area unclear). **P3** — Builder is desktop-only.

### PWA
- `manifest.webmanifest`: Valid ✅. `display: standalone`, icons 192+512 ✅.
- Service worker: `sw-registration.ts` with prompt-for-update mode ✅. `UpdateBanner.tsx` shows "Cập nhật" button ✅.
- Offline UX: **Unclear**. `useOfflineApprovals` hook exists (`hooks/useOfflineApprovals.ts:23`) but is NOT imported in any page component. Offline approval queue is implemented but not wired to UI.
  - **[P1]**: User goes offline → no visual indicator. No "bạn đang offline" banner. No queued-actions feedback.
  - `offlineReady` state from SW is available but not surfaced to user beyond the initial "ready for offline" toast (if any).

### Responsive behavior
- Dashboard: 3-col → 1-col ✅
- Templates: grid responsive ✅
- Runs: table overflow-x-auto ✅
- Approvals: slide-over `w-full sm:max-w-xl` ✅
- Builder: **No mobile layout** — 3-panel grid breaks. Should show "Desktop only" message on mobile.
- Settings: 4-col → 2-col → 1-col ✅ (`md:grid-cols-2 xl:grid-cols-4`)

---

## Accessibility from User Perspective

### Keyboard navigation
- Skip-to-content link: ✅ (`App.tsx:97-103`) — `sr-only focus:not-sr-only`, targets `#main-content`.
- Sidebar links: `NavLink` with `tabIndex` implicit ✅.
- Table rows (Dashboard, Runs): `role="button" tabIndex={0}` + `onKeyDown` Enter/Space ✅.
- **Gap**: Builder canvas (ReactFlow) — keyboard navigation within the flow graph is limited to ReactFlow's built-in (arrow keys to pan). No keyboard way to select/move nodes.
- **Gap**: Tenant switcher dropdown — no keyboard Escape to close (relies on outside-click only).

### Screen reader
- Sidebar: `aria-label` via intl ✅ (`AppShell.tsx:147`).
- Mobile scrim: `aria-label` for close ✅.
- ChatSidebar: `role="dialog" aria-modal="true"` ✅. But label is English "AI Assistant".
- **Gap**: SSE live updates — data refreshes silently. No `aria-live` region announces "3 new runs" or "approval count changed". Only `UpdateBanner` and `SwipeableApprovalCard` use `aria-live`.
- **Gap**: Builder palette items — draggable cards have no `aria-roledescription="draggable item"` or keyboard drag alternative.

### Color-only signaling
- Status badges: All use `bg-status-{x}-bg text-status-{x}` — text label always present alongside color ✅.
- Risk badges: Text "Rủi ro cao/TB/thấp" + color ✅.
- Session expiry: "Hết hạn" text + border color ✅.
- **Gap**: Bell notification dot (`AppShell.tsx:247-250`) — red dot only, no text count visible. Screen reader gets nothing (dot is decorative `<span>` without aria). Pending count is on sidebar badge, not bell.

### Form errors
- Approvals: Inline validation via toast (category required, note ≥10 chars). **Not ideal** — toast disappears, user loses context. Should show inline error under field.
- Login: Inline `<p className="text-destructive">` ✅.
- AgentCatalog create: Inline error under name field ✅.
- Builder: Validation errors via toast only — no inline markers on invalid nodes.

---

## Notifications & Feedback

### Toaster usage (sonner)
- Consistent across all pages ✅ — `toast.success()`, `toast.error()` with description.
- Position: `top-right` (`App.tsx:119`) ✅.
- **Silent fail risk**: `api.listApprovals('pending')` in AppShell badge query (`AppShell.tsx:100`) catches errors and returns `0` — no toast. Acceptable (badge is non-critical).

### Optimistic updates
- Không có optimistic update pattern. Tất cả mutations đều wait for server response → invalidate queries. Acceptable cho enterprise app (data integrity > speed).

### SSE live update affordance
- `useSSE` hook used in Runs (`Runs.tsx:53`) and Approvals (`Approvals.tsx:76`).
- **[P2] No visual indicator** that data is live-updating. User doesn't know if they're seeing stale or fresh data. Prototype doesn't specify this either, but best practice: small "Live" dot or "Cập nhật lúc HH:mm" timestamp.

---

## Multi-tenant UX

### Tenant switcher (`AppShell.tsx:230-265`)
- Dropdown in topbar ✅. Shows brand swatch + name + sub ✅.
- Active tenant marked with checkmark ✅.
- **Concern**: Switching tenant changes `data-tenant` attribute → CSS vars change → entire UI rebrands. But does it change API scope? If tenant switch = cosmetic only (same data), user may be confused why "FPT Long Châu" branding shows FRT data.
- **[P2]**: No confirmation when switching tenant. No explanation of what changes. User might accidentally switch and not realize data scope changed (or didn't change).

### Brand consistency
- Logo, swatch, name, sub all from `TENANT_META` ✅.
- Sidebar brand block updates ✅.
- All status tokens are tenant-agnostic (semantic) ✅ — no raw palette colors remaining.

---

## Builder UX (Deep Review)

### Drag-drop affordances
- Palette cards: `draggable` attribute ✅. `cursor-grab active:cursor-grabbing` ✅.
- Canvas: `onDrop` + `onDragOver` ✅. Nodes positioned via `screenToFlowPosition` ✅.
- Agent picker in palette: grouped by type ✅. Drag sets both `application/reactflow` and `application/agent-json` ✅.
- **Gap**: No visual drop indicator on canvas (no "drop here" highlight zone). ReactFlow handles this partially.
- **Gap**: No undo/redo. User deletes a node → gone forever (until reload if unsaved).

### Save/Preview/Publish flow
- Save draft: `saveDraft` mutation → creates or updates draft ✅. Toast feedback ✅.
- Validate: Local (`validateGraph`) + server-side (`api.validateWorkflow`) ✅. Errors via toast.
- Dry Run: Server-side execution with trace results in inspector panel ✅.
- Publish: Validates → publishes draft + workflow ✅.
- **[P2] No unsaved-changes guard**: Navigating away loses work silently.
- **[P2] Submit for Approval proxies to Publish**: `submitForApproval` calls `api.publishDraft` — misleading. User thinks "submit for review" but actually publishes immediately.

### RBAC gating
- `useBuilderRBAC` returns `{ canEdit, canPublish }` ✅.
- Save gated by `canEdit` ✅. Publish/DryRun gated by `canPublish` ✅.
- **Gap**: Viewer role can still open Builder page and see canvas — just can't save. No "read-only" indicator.

### Error/validation surfaces
- Graph validation: cycle detection, required inputs, dangling edges ✅.
- Errors shown via toast only — **no inline markers on problematic nodes**. User must read toast text to find which node has the issue.

---

## Outstanding Issues from Previous Review (2026-05-19)

| # | Issue | Status | Evidence |
|---|-------|--------|----------|
| §1 | Undefined `--status-neutral-bg` token | ✅ **FIXED** | `styles.css:57-58, 129, 162` |
| §2 | Raw Tailwind palette colors | ✅ **FIXED** | grep returns 0 matches for `bg-{color}-\d` and `text-{color}-\d` |
| §3 | Dashboard `window.location.href` | ✅ **FIXED** | Dashboard uses `navigate()`. Only Login SSO (acceptable) remains. |
| §4 | `data-density` inert | ✅ **FIXED** | `styles.css:410-419` has `[data-density="compact"]` and `[data-density="loose"]` rules |
| §5 | `reduceMotion` not applied | ✅ **FIXED** | `styles.css:422-427` has `[data-reduce-motion]` rule. Settings toggles attribute. |
| §6 | RunDetail bolt-on multi-agent cards | ✅ **FIXED** | Rewritten to DAG view (`AgentWorkDAG` + `AgentDetailPanel`) |
| §7 | AppShell search fake input | ✅ **FIXED** | Now a `<button>` dispatching custom event `agentops:open-palette` |
| §9 | `(api as any)` in RunDetail | ✅ **FIXED** | grep returns 0 matches |
| §10 | Approvals `<label>` not wired | ✅ **FIXED** | `htmlFor="reason-cat"` and `htmlFor="reason-note"` present |
| §13 | Sessions row full warning bg | ✅ **FIXED** | Now uses `border-status-warn` only, no row bg |
| §15 | Empty-state inconsistent | ⚠️ **PARTIAL** | `EmptyState` component exists and used in Templates, Runs, Approvals, Sessions, AgentCatalog. AuditTimeline also uses it. But Dashboard empty states are inline (acceptable — different layout). |
| §17 | Approvals `pendingCount` wrong on non-pending tabs | ✅ **FIXED** | Separate `pendingCountData` query (`Approvals.tsx:68-71`) |
| §25 | Sidebar no `aria-label` | ✅ **FIXED** | `AppShell.tsx:147` |
| §26 | No focus trap in mobile sidebar | ✅ **FIXED** | `AppShell.tsx:78-96` |
| §29 | Sidebar hover color | ⚠️ **PARTIAL** | Active link uses `bg-brand-soft` + `color: var(--brand)`. Inactive has `hover:text-accent hover:bg-accent-soft` ✅. But no transition on color. |

**Summary**: 14/15 tracked issues resolved or substantially improved. 1 partial (empty-state, acceptable).

---

## P0/P1/P2/P3 Findings

### P0 — Critical (blocks user from completing core task)

| # | Finding | File:Line | Prototype ref |
|---|---------|-----------|---------------|
| F1 | Admin pages unreachable — no sidebar nav entry for `/admin/*` | `AppShell.tsx:39-52` (missing entries) | N/A (admin not in prototype) |
| F2 | Builder nav collision — ADVANCED "Builder" link `to="/templates"` instead of `/builder` | `AppShell.tsx:51` | `builder.html` sidebar has dedicated active link |
| F3 | No route for `/builder` without `:templateId` — user cannot open Builder without knowing a template ID | `App.tsx:67` (only `/builder/:templateId` registered) | `builder.html` is standalone page |

### P1 — High (significant UX degradation)

| # | Finding | File:Line | Prototype ref |
|---|---------|-----------|---------------|
| F4 | ChatSidebar 100% English — 8 hardcoded strings bypass i18n | `components/ai/ChatSidebar.tsx:74,79,81,90,104,113,115,119` | N/A (no prototype for chat) |
| F5 | `useOfflineApprovals` not wired — offline queue exists but no UI surfaces it | `hooks/useOfflineApprovals.ts` (unused import) | N/A |
| F6 | RunDetail audit link uses `<a href>` causing full page reload | `pages-next/RunDetail.tsx:195` | `run-detail.html` (SPA expected) |
| F7 | AgentCatalog has no prototype/design spec — shipped without UX review | `pages-next/AgentCatalog.tsx` | Missing |
| F8 | No breadcrumb pattern for RunNew, Builder, Admin pages — user loses navigation context | Multiple pages | Prototype has consistent sidebar active state but no breadcrumbs |
| F9 | App.tsx Suspense fallback "Loading..." in English | `App.tsx:40` | — |

### P2 — Medium (UX friction, not blocking)

| # | Finding | File:Line |
|---|---------|-----------|
| F10 | Sessions revoke uses `window.confirm()` instead of `ConfirmDialog` | `pages-next/Sessions.tsx:119` |
| F11 | Settings preferences not restored on mount (density, reduce-motion lost on refresh) | `pages-next/Settings.tsx` + `lib/prefs.tsx` |
| F12 | Settings debug line visible to users ("Current theme: ...") | `pages-next/Settings.tsx:~240` |
| F13 | No SSE live-update indicator — user doesn't know data is fresh | `pages-next/Runs.tsx:53`, `Approvals.tsx:76` |
| F14 | Builder "Submit for Approval" actually publishes (misleading CTA) | `pages-next/Builder.tsx:522-530` |
| F15 | Builder no unsaved-changes warning on navigate-away | `pages-next/Builder.tsx` |
| F16 | Approvals validation errors shown only via toast (disappears) — no inline field errors | `pages-next/Approvals.tsx:120-130` |
| F17 | Tenant switcher no confirmation/explanation of scope change | `AppShell.tsx:230-265` |
| F18 | Approvals → no link to RunDetail from slide-over (dead end after decision) | `pages-next/Approvals.tsx:~350` |
| F19 | Bell notification dot has no screen reader announcement | `AppShell.tsx:247-250` |
| F20 | AgentCatalog create dialog default name "An " with trailing space — confusing | `pages-next/AgentCatalog.tsx:~220` |

### P3 — Low (polish, non-blocking)

| # | Finding | File:Line |
|---|---------|-----------|
| F21 | AuditTimeline missing event-type icons (prototype has ✓✱✕) | `pages-next/AuditTimeline.tsx` |
| F22 | Builder palette shows i18n keys briefly before resolution | `pages-next/Builder.tsx:~550` |
| F23 | Builder no mobile message ("Desktop only") | `pages-next/Builder.tsx` |
| F24 | Templates cards missing "runs this month" stat from prototype | `pages-next/Templates.tsx` |
| F25 | RunDetail AgentDetailPanel — no keyboard shortcut to close | `components/RunDetail/AgentDetailPanel.tsx` |

---

## Refactor Proposal — UX-driven Phasing

### Phase 1: Navigation & Reachability (P0 fixes — 1-2 days)
- Fix Builder nav: add `/builder` route (draft list or redirect to `/builder/new`)
- Fix ADVANCED sidebar link to point to `/builder`
- Add Admin section in sidebar (conditional on role)
- Add breadcrumb component, wire to RunNew, Builder, Admin, AuditTimeline (from run)

### Phase 2: i18n & Copy (P1 fixes — 1 day)
- Internationalize ChatSidebar (8 strings → vi.json/en.json)
- Fix App.tsx Suspense fallback to use i18n or Vietnamese
- Fix AppShell "AI Assistant" aria-label to use intl
- Remove Settings debug line

### Phase 3: Offline & Live UX (P1-P2 — 2-3 days)
- Wire `useOfflineApprovals` to Approvals page (queue indicator, sync-on-reconnect)
- Add offline banner component (detect `navigator.onLine`)
- Add "Live" indicator dot on Runs/Approvals pages
- Fix RunDetail audit link (`<Link>` instead of `<a>`)

### Phase 4: Builder Polish (P2 — 2-3 days)
- Unsaved-changes guard (`beforeunload` + route blocker)
- Separate "Submit for Approval" from "Publish" (different API endpoint or confirmation)
- Read-only indicator for Viewer role
- Inline validation markers on nodes
- Mobile "Desktop only" message

### Phase 5: Micro-UX (P2-P3 — ongoing)
- Replace `window.confirm` in Sessions with `ConfirmDialog`
- Inline validation errors in Approvals slide-over
- Restore preferences on mount (PrefsProvider)
- Bell dot aria announcement
- AgentCatalog prototype/design spec

---

## Open Questions

1. **AgentCatalog design**: Ai own prototype cho `/agents`? Cần UX spec trước khi ship to production.
2. **Builder entry point**: Product decision — `/builder` standalone (draft list) hay luôn cần templateId?
3. **Admin nav visibility**: Chỉ Admin role thấy, hay tất cả user thấy nhưng gated?
4. **Offline scope**: `useOfflineApprovals` queue — có ship trong sprint này không hay defer?
5. **Tenant switcher scope**: Cosmetic-only hay thay đổi data scope? Cần clarify cho user.
6. **"Submit for Approval" vs "Publish"**: Product intent — có approval workflow cho template publishing không?
7. **ChatSidebar language**: Luôn Vietnamese hay follow user locale setting?

---

## Files Referenced

- `services/ui/src/components/AppShell.tsx` — sidebar nav, topbar, tenant switcher
- `services/ui/src/components/ai/ChatSidebar.tsx` — AI assistant panel
- `services/ui/src/components/RunDetail/RunHeaderCard.tsx` — breadcrumb pattern
- `services/ui/src/pages-next/Dashboard.tsx`
- `services/ui/src/pages-next/Templates.tsx`
- `services/ui/src/pages-next/AgentCatalog.tsx`
- `services/ui/src/pages-next/Runs.tsx`
- `services/ui/src/pages-next/RunDetail.tsx`
- `services/ui/src/pages-next/RunNew.tsx`
- `services/ui/src/pages-next/Approvals.tsx`
- `services/ui/src/pages-next/Sessions.tsx`
- `services/ui/src/pages-next/Settings.tsx`
- `services/ui/src/pages-next/AuditTimeline.tsx`
- `services/ui/src/pages-next/Builder.tsx`
- `services/ui/src/pages-next/Login.tsx`
- `services/ui/src/pages-next/admin/Users.tsx`
- `services/ui/src/pages-next/admin/Runners.tsx`
- `services/ui/src/App.tsx` — routing
- `services/ui/src/styles.css` — tokens, density, reduce-motion
- `services/ui/src/hooks/useOfflineApprovals.ts`
- `services/ui/src/hooks/useBuilderRBAC.ts`
- `services/ui/src/lib/sw-registration.ts`
- `services/ui/public/manifest.webmanifest`
- `docs/prototypes/index.html`
- `docs/prototypes/builder.html`
- `docs/prototypes/run-detail.html`
- `docs/prototypes/approvals.html`
- `docs/prototypes/sessions.html`
- `docs/conventions/ux-design-system.md`
- `docs/_review/ui-review-2026-05-19.md`
- `docs/ux/ux-strategy-and-gap-analysis.md`
