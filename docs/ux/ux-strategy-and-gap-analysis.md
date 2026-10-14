# HO AgentOps — UX Strategy, Design Principles & Gap Analysis

**Author:** Product Office (PO with UX/UI lead role)
**Date:** 2026-05-17
**Status:** Draft v1 — ready for stakeholder review
**Scope:** Whole AgentOps platform (multi-domain: Finance / HR / Legal / Operations), with deep-dive on the Finance tax-reconciliation use case that already has a working but dev-only UI in `services/ui/`.

---

## 0. TL;DR

The platform is technically working end-to-end (Helm cluster, Temporal, MinIO, RBAC, audit, evidence bundles). The current React UI in `services/ui/` is a *dev-test scaffold*: 7 pages, 49 lines of CSS, English-only labels, raw JSON dumps in two production surfaces (approvals + audit), and no design system. **Non-technical users (accountants, HR, legal, ops) cannot use it as-is.**

This document defines:

1. **Five personas** the UX must serve and the critical journeys for each.
2. **Twelve design principles** that every new screen must satisfy.
3. **A component library outline** (what to build once, reuse everywhere).
4. **Per-page gap analysis** of the existing 7 pages vs. the redesigned bar.
5. **A three-sprint rollout** (Sprint 13 UX Foundation → Sprint 14 Workflow Builder → Sprint 15 Polish & Accessibility), with risks and acceptance criteria.

The deliverable that follows this doc is a clickable HTML prototype (`docs/prototypes/`) shipped via GitLab Pages so non-tech stakeholders can review without installing anything.

---

## 1. Why now

| Driver | Detail |
|---|---|
| **Audience shift** | MVP shipped to engineers. Roadmap expansion (HR, Legal, Operations) requires non-technical adopters. |
| **Adoption blocker** | Current UI exposes dev language (`run_id`, `awaiting_approval`, raw JSON) that non-tech users cannot parse — they will reject the tool. |
| **Trust requirement** | Workflows trigger irreversible business actions (e.g. e-invoice resubmit). Approver screens must show *what will happen* in business language, not API payloads. |
| **Sales optics** | Internal demos to other departments need a polished surface; the current UI looks like an unfinished prototype. |
| **Compliance** | Auditor journey (events lookup, evidence download) is currently a `<pre>` JSON dump — fails any compliance review. |

---

## 2. Personas

Five personas, mapped to roles and to current `services/runtime/agents/__init__.py` `AgentKind` taxonomy where relevant.

### 2.1 End-user — Operational Specialist (60% of traffic)
- **Examples:** Finance Accountant (tax reconciliation), HR specialist (payroll deltas), Legal officer (contract review queue), Operations analyst (incident dispatch).
- **Goals:** Run a pre-built workflow on today's data; get the report; share/download it.
- **Pains today:** Doesn't know what `finance.tax_reconciliation.v1` means; confused by JSON; afraid to click "Start run" because there is no preview of consequences.
- **Tech level:** Excel/email power user. Has never opened DevTools. Reads Vietnamese natively, scans English keywords.

### 2.2 Approver — Department Lead / Manager (20%)
- **Examples:** Finance team lead approving e-invoice resubmit; HR head approving payroll adjustment; Legal lead approving contract send.
- **Goals:** Decide approve/reject within seconds, on mobile if possible, with enough context to be accountable.
- **Pains today:** Approval card shows raw JSON, no "what changes" summary, no risk indicator, no link back to the originating run, no audit trail of past similar decisions.
- **Tech level:** Same as end-user. Time-poor. Decision is the value, not the data exploration.

### 2.3 Auditor — Compliance / Internal Audit (10%)
- **Examples:** Internal audit reviewing tax recon evidence; legal reviewing data-export logs; security reviewing session-vault access.
- **Goals:** Search past runs, drill into evidence bundle, export PDF/Excel for audit file.
- **Pains today:** Audit tab is `<pre>{JSON.stringify(audit, null, 2)}</pre>`. No filtering, no export, no link to underlying artifacts.
- **Tech level:** Spreadsheet expert. Reads structured data but expects tabular, not nested JSON.

### 2.4 Builder — Domain SME / Business Analyst (8%)
- **Examples:** Finance senior analyst designing a new reconciliation template; HR ops designing onboarding; Operations analyst creating an incident triage workflow.
- **Goals:** Create or modify workflow templates without writing code; share with team for approval; iterate.
- **Pains today:** Workflow templates are JSON DSL hand-edited in `services/runtime/templates/*.json`. No visual builder. SMEs are entirely dependent on engineers.
- **Tech level:** Power user, comfortable with formulas and conditional logic but not JSON syntax or git.

### 2.5 Admin — Platform / IT (2%)
- **Examples:** AgentOps platform admin enabling new departments, managing RBAC, rotating session vault keys, watching SLO dashboards.
- **Goals:** Govern the platform without becoming a bottleneck; delegate template approval to builders.
- **Pains today:** No admin surface exists in the UI. Everything is done via `kubectl`, SQL, and config files.
- **Tech level:** Engineer-equivalent. UX target is "fast, dense, keyboard-driven" — different from the other four.

---

## 3. Whole-system surface (use-case grid)

Today: 1 domain (Finance), 1 workflow (`finance.tax_reconciliation.v1`). Roadmap promises HR / Legal / Operations. The UX must scale from 1 → N domains without a redesign each time.

|  | Finance (MVP — exists) | HR (Sprint 07+) | Legal (post-MVP) | Operations (post-MVP) |
|---|---|---|---|---|
| **End-user workflows** | Tax reconciliation; e-invoice resubmit; revenue/COGS reconciliation; e-wallet recon | Payroll delta; onboarding checklist; offboarding checklist; leave anomaly | Contract review queue; data-export approval; NDA workflow | Incident triage; deploy approval; on-call rotation handoff |
| **Approver patterns** | Resubmit ≥ N invoices; over-threshold adjustment | Salary change > X%; new hire above grade Y | Outbound contract; bulk data export | Production deploy outside window |
| **Auditor evidence** | CQT report PDFs, run audit trail, mapping decisions | Payroll change log, signed off by HR head | Contract version diff, send log | Deploy log, runbook execution |
| **Builder templates** | 4 reconciliation templates seeded | 3 templates seeded | 2 templates seeded | 3 templates seeded |

**Implication for UX:** template gallery must group by department with icons + descriptions; navigation must be department-aware; permissions must scope visibility (a Finance accountant should not see Legal templates in their gallery).

---

## 4. Design principles

Twelve principles. Every screen must justify itself against this list during design review.

| # | Principle | What it means concretely |
|---|---|---|
| 1 | **Vietnamese-first** | All labels, errors, tooltips, status badges in Vietnamese by default. English allowed only for product nouns (AgentOps), code-like artifacts (`run_id` shown as "Mã lượt chạy"), and admin/builder surfaces where Vietnamese is awkward (e.g. JSON keys in advanced view). Locale toggle in user menu. |
| 2 | **Progressive disclosure** | Default view shows only what the current task needs. "Advanced" / "Chi tiết kỹ thuật" toggle reveals technical detail (raw payload, full audit). Never dump JSON by default. |
| 3 | **Wizard-first for destructive or multi-step actions** | Run creation, approval decision, session capture → step-by-step (1/4, 2/4, ...) with clear "Back / Next / Cancel" and an explicit final confirmation summarizing what will happen. |
| 4 | **Evidence-first** | Every async action shows what is happening (live timeline), what was produced (artifact cards with preview thumbnails), and what was decided by whom (approval cards with reason). |
| 5 | **No jargon at the user surface** | Replace `awaiting_approval` → "Đang chờ duyệt", `run_id` → "Mã lượt chạy XYZ", `step_id` → step name. Map ALL backend enums to localized human labels in 1 place. |
| 6 | **Recoverable mistakes** | Confirm before destructive (cancel run, revoke session). Undo where possible (re-run with same inputs). Soft delete with restore window. |
| 7 | **Drag-and-drop where it speeds up** | File upload (Finance), column-to-column mapping (Finance), workflow-step ordering (Builder), approval re-routing (Admin). Always with keyboard equivalent for accessibility. |
| 8 | **Inline AI assistance, never blocking** | Column-mapping suggestions, anomaly explanations, payroll-delta plain-language summaries appear as suggestions with confidence badges. User always has the final click. |
| 9 | **Mobile-aware for approvers** | Approver inbox must work one-handed on phone. End-user/builder/auditor are desktop-first; admin is desktop-only. |
| 10 | **Accessibility: WCAG 2.1 AA minimum** | Color contrast ≥ 4.5:1; keyboard reachable for all flows; focus visible; screen-reader labels on icons; respects `prefers-reduced-motion` and `prefers-color-scheme`. |
| 11 | **Notification, not polling** | Replace 3-second `setInterval` polling with WebSocket / SSE push for run progress, approvals, session capture. Reduce server load AND give crisper feel. |
| 12 | **Empty / loading / error states are first-class** | Every list view designs empty (with illustration + CTA), loading (skeleton, not spinner), partial (some failed, some passed), and error (with recovery action) variants. Today the UI has none of these. |

---

## 5. Component library outline

Build once in `services/ui/src/components/`, reuse across all domains.

**Stack (updated 2026-05-17 per [`fe-stack-assessment-2026-05.md`](fe-stack-assessment-2026-05.md)):** React 19.2 + React Compiler · Tailwind CSS 4.3 + `@tailwindcss/vite` · shadcn v3 (`npx shadcn@latest init -t vite`) · lucide-react · react-intl 7 · react-hook-form 7 (complex multi-step forms) + `useActionState` (simple forms) · **TanStack Query 5** (server state) + Zustand 5 (UI state) · **dnd-kit** (a11y drag-drop, replaces native HTML5 DnD) · **`@microsoft/fetch-event-source`** (SSE with `Authorization` header) · **TanStack Table** via shadcn DataTable.

**Tooling:** Vite 6 · Vitest 2 + `@vitest/coverage-v8` · Playwright Test · Storybook 8 · `@axe-core/react` · `babel-plugin-react-compiler`.

Match the visual language already established in the sprint HTML docs (SF Pro, dark-mode aware via `[data-theme]`, soft shadows, rounded-2xl). Multi-tenant theming via `[data-tenant]` per §9.0.

### Atomic / form
- `Button` (variants: primary, secondary, danger, ghost, link; sizes: sm/md/lg; loading state)
- `Input`, `Textarea`, `Select`, `Combobox`, `DatePicker` (with Vietnamese locale), `FileDrop` (drag-drop + click)
- `Checkbox`, `RadioGroup`, `Switch`
- `Label`, `FieldError`, `FieldHelp`

### Composite / domain
- `Card` (default, interactive, elevated)
- `StatusBadge` — replaces today's `.badge` divs; bound to localized status enum
- `Table` (sortable, filterable, paginated, with column-visibility toggle, CSV export, sticky header)
- `Wizard` (multi-step with progress bar, validation per step, summary review step)
- `MappingMatcher` — left column = target fields, right column = detected source columns, drag connections; AI suggestions shown as pre-drawn dashed lines with "Accept all" button
- `ApprovalCard` — summary | risk badge | "what changes" | comparison side-by-side | decision buttons | comment box
- `AuditTimeline` — vertical timeline grouped by hour, expandable events, search/filter, export CSV/PDF
- `ArtifactCard` — file icon | name | size | quick preview (Excel: first 10 rows; PDF: first page) | download | share link
- `ProgressTimeline` — for run detail; shows steps as a vertical timeline with live status, expected vs actual duration, drilldown
- `WorkflowDiagram` — read-only visualisation of a workflow DSL (for Templates gallery) and editable for Builder
- `SessionTile` — for the Sessions page; status indicator, expiry countdown, "Re-capture" CTA, no JSON in sight

### Shell
- `AppShell` — left sidebar with department filter + collapsed mode, top bar with global search + notifications + user menu
- `NotificationCenter` — bell icon dropdown; categorized (Approvals waiting | Run completed | Session expiring | System); jump to source on click
- `CommandPalette` — `Cmd/Ctrl+K` quick navigation (Admin/Builder targeted, but free for all)
- `EmptyState`, `LoadingSkeleton`, `ErrorState`, `Toast`

### Tokens
- Colors: align with the dark-mode-aware palette in the sprint HTML docs (`--accent: #007a78`, `--bg`, `--paper`, `--ink`, `--muted`, `--line`). Codify in Tailwind 4's CSS-native `@theme inline { ... }` block (not the legacy `tailwind.config.js` — v4 dropped JS config).
- Typography: SF Pro Display/Text 14/16 body, scale 12 → 56. Vietnamese tone marks render correctly at all sizes.
- Spacing: 4/8/12/16/24/32/48/64.
- Radius: 8 (controls), 14 (cards), 18 (sections), 999 (pills).
- Motion: 150ms default ease-out; respect `prefers-reduced-motion`.

---

## 6. Information architecture

```
/                                  → Dashboard (Inbox + Recent runs + Quick actions)
/templates                         → Workflow gallery, grouped by department, with search & filter
/templates/:id                     → Template detail (read-only diagram, sample inputs, "Run this")
/runs                              → My runs (default filter = me) | All runs (with RBAC)
/runs/:id                          → Run detail (live timeline + artifacts + approvals + audit)
/runs/:id/audit                    → Full audit drill (auditor surface)
/runs/new?template=:id             → Run wizard (4 steps)
/approvals                         → Inbox (pending | mine to decide | history)
/approvals/:id                     → Approval card (full context, decision form)
/sessions                          → Session console (only roles that need it)
/sessions/new                      → Live browser capture flow
/builder                           → Workflow templates I own / can edit
/builder/:id                       → Visual workflow editor
/admin/users                       → RBAC matrix
/admin/runners                     → Worker / runner health (links to OTel dashboards)
/admin/policies                    → Approval policies & threshold rules
/settings                          → User: language, notifications, theme, MFA
/help                              → Localized help + guided tour replay
```

Navigation hierarchy:
- **Left sidebar (always visible):** Dashboard · Templates · Runs · Approvals · (Sessions for Finance) · (Builder for SMEs) · (Admin for platform team). Sections collapse based on RBAC.
- **Top bar:** global search (templates + runs + approvals), department switcher (if user belongs to >1), notification bell, user menu (language, theme, MFA, logout).
- **Right rail (contextual):** on run detail, quick actions + related templates. On approval, "similar past decisions".

---

## 7. Critical user journeys

For each journey: current flow → pain → proposed flow → acceptance criteria.

### Journey A — End-user runs Finance tax reconciliation (MVP, must reach parity first)

**Current flow** (Templates.jsx → RunNew.jsx → RunDetail.jsx):
1. Templates page lists JSON workflow IDs.
2. Click "Open & Run" → single long form with file inputs + raw mapping table + JSON textarea + live-mode checkbox.
3. Submit → redirect to RunDetail → poll every 2s; status shown as bare badge; audit dumped as JSON.

**Pain:** intimidating single form, browser-default file pickers, mapping uses tiny dropdowns, no preview confidence, no progress narration, no result preview, raw JSON.

**Proposed flow (4-step wizard):**
1. **Step 1 — Chọn kỳ & nguồn dữ liệu**: date range (calendar with Vietnamese months), entity (HNI/HCM/DAG visual chips), data source toggle (Upload Excel / Live fetch). For Live fetch: show session readiness with green/red badges (re-using `SessionTile`), block Next if missing with deep-link "Đăng nhập tại Sessions".
2. **Step 2 — Tải lên & xem trước**: drag-drop area accepting CQT file(s) + BI file with progress, file thumbnails, validation (size, format) inline. Right panel shows first 50 rows of each file with detected columns highlighted.
3. **Step 3 — Khớp cột (Column mapping)**: `MappingMatcher` component. Left = required target columns; right = detected source columns. AI pre-fills via dashed suggestion lines with confidence badge ("Tự tin cao 92%"). User drags to confirm/adjust. "Khớp tự động" CTA accepts all suggestions ≥ 80% confidence. Validation: cannot proceed if required targets unmapped.
4. **Step 4 — Xác nhận & chạy**: summary card ("Bạn sắp chạy đối soát cho kỳ DD/MM/YYYY – DD/MM/YYYY, 3 file CQT (12,345 dòng) + 1 file BI (8,901 dòng). Sẽ tạo 3 báo cáo: lệch, lỗi CQT, lỗi BCBH."). Estimated duration. Big primary button "Bắt đầu chạy". Cancel back to Step 1.

After submit → **Run progress page** with:
- Hero: progress timeline (5 steps as horizontal stepper for desktop, vertical for mobile) with live status, current step highlighted, ETA per step.
- Below: artifact cards as they materialize (skeleton until ready, then thumbnail + download + share).
- Approval inline-card if step pauses for approval — does NOT bounce user to /approvals.
- Audit tab: human-readable timeline. "Xem dữ liệu kỹ thuật" toggle reveals raw JSON for engineers.

**Acceptance criteria:**
- Non-tech tester can complete the flow without help in ≤ 5 minutes.
- Zero raw JSON visible at default disclosure level.
- Vietnamese labels, dates, numbers (thousand-separator `12.345`).
- Wizard recoverable: refresh keeps draft state for 30 minutes.
- Mobile-readable to inspect status; not editable on mobile.

### Journey B — Approver decides on an inbox item

**Current:** Approvals.jsx lists pending approvals. Each card shows step + role + raw JSON payload + comment box + Approve/Reject. No context, no risk indicator, no link back.

**Proposed:**
- Inbox view: card list with title ("Duyệt resubmit 27 hoá đơn — Sprint reconciliation 15/05"), risk chip (Thấp / Trung bình / **Cao**), age ("2 giờ trước"), submitter avatar, deadline if any.
- Click → Approval detail panel (slide-over on desktop, full-page on mobile):
  - **What changes** (top, plain Vietnamese): "Hệ thống sẽ gửi lại 27 hoá đơn lỗi lên cổng CQT. Sau khi gửi, các hoá đơn này sẽ có MST đúng và trạng thái pass."
  - **Why this needs approval**: "Đây là hành động không thể hoàn tác trên hệ thống CQT."
  - **Comparison** (side-by-side table): before → after; highlight diffs.
  - **Linked artifacts**: list of relevant evidence (CQT file, mapping snapshot, run audit link).
  - **Past similar decisions**: 3 most recent approvals on this template by same approver group, with outcome.
  - **Decision form**: Approve | Approve with comment | Reject (reason required) | Defer to ... (delegate).
- Push notification when assigned (browser + email + optional MS Teams/Slack later).
- Mobile-first layout: thumb-reachable Approve/Reject buttons at bottom.

**Acceptance criteria:**
- Approver can read context + decide in ≤ 60 seconds on desktop, ≤ 90 s on mobile.
- Raw JSON only via "Xem payload kỹ thuật" expansion.
- Reject requires non-empty reason (≥ 10 chars).
- All approvals carry a tamper-evident audit row including IP, device, location (where allowed).

### Journey C — Auditor traces a run end-to-end

**Current:** /runs/:id audit tab = `<pre>JSON</pre>`. No search, no export.

**Proposed:**
- **/runs/:id/audit** dedicated page. Vertical timeline of events grouped by hour, filterable by event type (login | step start | step end | approval | artifact created | error | RBAC check). Each event has actor (avatar + name + role), event noun in Vietnamese, key parameters in human form, expand for raw payload, anchor link.
- Search box (regex optional) + date filters + actor filter.
- Export: CSV (full audit), PDF (formatted for filing).
- Cross-link: "Open evidence bundle in MinIO" (one-click signed URL); "Open run replay" (placeholder for future).

**Acceptance criteria:**
- Auditor can find any event in ≤ 30 seconds.
- Export to CSV preserves all fields with stable schema.
- PDF export is digitally signed (post-MVP, flag the requirement).

### Journey D — Builder creates a new reconciliation variant

**Current:** None. SMEs must edit `services/runtime/templates/*.json` via PR.

**Proposed (Sprint 14 scope, kept here for context):**
- **/builder**: list of templates I own or have edit access to. "+ Template mới" → choose starting point: blank | duplicate existing | from library.
- **/builder/:id**: visual canvas using **`@xyflow/react` v12** (React Flow rebranded to xyflow in 2024). Left palette: step types (Transform, Detect anomalies, Reconcile, Report, Approval, Action). Drag onto canvas, connect with arrows. Right inspector panel: per-step config (Vietnamese form, no JSON). Top bar: Save draft / Validate / Test with sample data / Publish for approval.
- **Publish** = approval request to Admin; existing runs unaffected; version bump.

**Acceptance criteria (Sprint 14):**
- Domain SME with no engineering background can duplicate Finance template, change 1 step config, and publish → reviewed → live, in under 1 day.
- Visual canvas exports the same JSON DSL the runtime already consumes (no schema change).

### Journey E — Admin onboards a new department

**Current:** Manual: Postgres rows, Keycloak realm, Helm values, kubectl restart.

**Proposed (Sprint 15+, scope sketch):**
- **/admin/departments**: add department (name, icon, default role mapping). Provisioning runs as a background job; admin sees progress.
- **/admin/users**: matrix view (rows = users from Keycloak SCIM sync, columns = department × role). Bulk role assignment with diff preview before save.
- **/admin/policies**: approval thresholds per department × template; effective-policy viewer ("If this user runs this template now, who approves?").

**Acceptance criteria (Sprint 15+):**
- Admin can onboard HR department + assign 20 users in ≤ 30 minutes via UI, no kubectl.

---

## 8. Per-page gap analysis (current 7 pages)

For each page: current state → top 3 gaps → redesign action → target sprint.

| # | Page (file) | Current state | Top gaps | Redesign action | Sprint |
|---|---|---|---|---|---|
| 1 | **Login** (`Login.jsx`, 46 LOC) | Username/password form. Prefilled dev creds. Footer leaks `infra/keycloak/realm-export.json` path. English labels. | (a) Leaks IT internals to end users; (b) no SSO/MFA hint; (c) no Vietnamese; (d) no "Forgot password"; (e) no terms link. | Replace with Keycloak SSO-first ("Đăng nhập bằng tài khoản FRT" button) + fallback local login (hidden behind "Đăng nhập khác"). Strip dev hints from production builds. Vietnamese. | 09 |
| 2 | **Templates** (`Templates.jsx`, 26 LOC) | Bare card list with workflow ID, version, step IDs as text. | (a) No department grouping; (b) no search/filter; (c) shows backend IDs not human names; (d) no preview; (e) no empty state. | Replace with `TemplateGallery`: department tabs (Finance / HR / Legal / Ops), filter chips, search, cards with icon + plain-Vietnamese name + 1-line description + "Bắt đầu" CTA. | 09 |
| 3 | **RunNew** (`RunNew.jsx`, 276 LOC) | Single long form: enum/date inputs, raw file pickers, preview button, mapping table with yellow background for unmapped, raw JSON for "json" inputs, live-mode checkbox exposing session keys. | (a) No wizard / steppering; (b) browser-default file picker; (c) mapping is functional but visually noisy; (d) live-mode session linking is opaque; (e) no consequence preview. | Decompose into 4-step `Wizard` (Journey A). Build `MappingMatcher`. Move live-mode under Step 1 source-toggle. Use `FileDrop` with thumbnails. Final step = consequence summary. | 09 |
| 4 | **Runs** (`Runs.jsx`, 36 LOC) | Table: run_id link, workflow_id, status badge, started_at, initiator. Polls every 3 s. | (a) Shows raw IDs; (b) no filter/sort/search; (c) no pagination; (d) no my-runs view; (e) polling vs push. | Replace with `RunsList` with tabs (My runs / All runs / Awaiting approval / Failed), filters (template, date, status), pagination, friendly names, SSE push for status updates. | 09 |
| 5 | **RunDetail** (`RunDetail.jsx`, 118 LOC) | 4 sections (status, steps table, artifacts, approvals, audit). Audit = `<pre>JSON</pre>`. | (a) Steps as table not timeline; (b) artifacts no preview; (c) approvals nested here AND on /approvals (duplicate); (d) audit is raw JSON; (e) no live narration. | Hero `ProgressTimeline`; `ArtifactCard` with inline preview; inline `ApprovalCard` if step blocked; tab `AuditTimeline` (human) with toggle for raw. SSE-driven. | 09 |
| 6 | **Approvals** (`Approvals.jsx`, 37 LOC) | List card with run_id, step, role, raw JSON payload, comment, Approve/Reject. | (a) Raw JSON to non-tech approver; (b) no risk indicator; (c) no context (what changes); (d) no past-decision reference; (e) no mobile layout. | Full Journey B redesign with `ApprovalCard` (summary, risk, comparison, past decisions, decision form). Mobile-first. | 09 |
| 7 | **Sessions** (`Sessions.jsx`, 154 LOC) | New session form + live BrowserView embed + "Capture Session" prompts user to paste cookies JSON from DevTools(!). | (a) **End user does not know what DevTools is**; (b) capture flow expects technical action; (c) entity selection only for CQT; (d) no expiry countdown UI; (e) no policy guard explanation. | Replace capture flow: when BrowserView signals "captured", auto-trigger backend extraction; never ask user to paste anything. `SessionTile` shows expiry countdown ("Hết hạn sau 6 ngày"), one-click "Re-capture". | 09 (capture flow) + 11 (polish) |

**Cross-cutting gaps (apply to all pages):**
- No design tokens (49 lines of CSS, ad-hoc hex codes).
- No empty / loading / error states beyond an `error` div.
- No localization layer (mix of Vietnamese text and English status enums).
- No notification system.
- No accessibility audit (color contrast, keyboard focus, ARIA).
- Polling everywhere (`setInterval(load, 3000)`) — replace with SSE/WebSocket.
- `prompt()` and `confirm()` used for destructive flows (Sessions, RunDetail cancel). Replace with `ConfirmDialog`.

---

## 9. Visual language

### 9.0 Multi-tenant theming (decided 2026-05-17, round 2)

FRT operates both **FPTShop** (retail, orange identity) and **Long Châu** (pharmacy, medical-blue identity). A single brand color for AgentOps would either collide with one subsidiary or feel foreign to both. Decision: **multi-tenant theming** with a neutral house default and tenant overrides.

| Tenant | Primary (logo, hero CTA, active nav) | Use case |
|---|---|---|
| **FRT (house default)** | Slate `#0F172A` | Admin / holding-level surfaces; users with multiple tenant memberships |
| **FPTShop** | Orange `#F37021` | Users provisioned under the FPTShop department/group |
| **Long Châu** | Medical blue `#0066B3` | Users provisioned under the Long Châu department/group |
| **Accent (functional)** | Teal `#007a78` | Stable across all tenants — links, focus ring, success badge. Decoupled from brand so behavior is predictable. |

Implementation:
- CSS custom properties scoped by `[data-tenant="<id>"]` on `<html>` (see prototype `docs/prototypes/shared/tokens.css`).
- Tenant resolved at login from Keycloak group claim (`tenant` attribute on the JWT) — user cannot self-elect.
- Topbar shows current tenant badge + name; admins can preview other tenants for QA. Production switching is read-only.
- Logo letter changes per tenant (F / FS / LC); brand sub-text changes (`FRT · <tenant label>`).
- Dark-mode `--brand-soft` overridden per tenant to maintain contrast.

This pattern scales to future subsidiaries (e.g. FPT Telecom, FPT Education) without redesign — add a new `[data-tenant="..."]` block + Keycloak group mapping.

### 9.1 Typography &amp; tokens

- **Typography**: `-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Segoe UI", system-ui, sans-serif`. Body 15px, h1 clamp(30–46px), h2 22px, code `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace`.
- **Light mode tokens**: `--bg #f5f5f7`, `--paper #fff`, `--ink #1d1d1f`, `--muted #6e6e73`, `--line #d2d2d7`, `--accent #007a78`, `--soft #eef7f5`, `--shadow rgba(0,0,0,.05)`.
- **Dark mode tokens** (via `@media (prefers-color-scheme: dark)`): `--bg #111113`, `--paper #1c1c1e`, `--ink #f5f5f7`, `--muted #a1a1a6`, `--line #3a3a3c`, `--soft #10211f`, `--shadow rgba(0,0,0,.35)`.
- **Status colors** (mapped to localized labels):
  - Running / "Đang chạy" → blue `#1e40af` on `#dbeafe`
  - Awaiting approval / "Chờ duyệt" → amber `#92400e` on `#fef3c7`
  - Succeeded / "Hoàn tất" → green `#166534` on `#dcfce7`
  - Failed / "Lỗi" → red `#991b1b` on `#fee2e2`
  - Cancelled / "Đã huỷ" → slate `#475569` on `#e2e8f0`
- **Spacing scale**: 4, 8, 12, 16, 24, 32, 48, 64 (Tailwind defaults).
- **Radius**: controls 8, cards 14, sections 18, pills 999.
- **Shadow**: cards `0 18px 60px var(--shadow)`; overlays `0 24px 80px rgba(0,0,0,.18)`.
- **Motion**: 150 ms `ease-out` default; 250 ms for modal open; honour `prefers-reduced-motion`.
- **Iconography**: `lucide-react` (open-source, consistent stroke). Use for navigation, status, action affordances.

---

## 10. Accessibility & internationalization

- **Vietnamese-first**: full UI string catalogue (i18n via `react-intl` or `formatjs`). English as secondary locale. Status enums mapped through a single localization table in `services/ui/src/i18n/`.
- **Date / number formatting**: `Intl.DateTimeFormat('vi-VN')`, thousand separator `.`, decimal `,`.
- **Diacritics**: SF Pro and system Vietnamese fonts render correctly; avoid custom webfonts that drop diacritic marks.
- **Color contrast**: all text ≥ 4.5:1; large text ≥ 3:1; status badges checked against both light and dark backgrounds.
- **Keyboard**: every action reachable via Tab; focus ring visible (`focus-visible:outline-2 outline-accent`); skip-to-content link; ESC closes modals/wizards.
- **Screen readers**: ARIA labels on all icon buttons; `aria-live="polite"` for progress; `role="dialog"` + `aria-modal` on overlays.
- **Reduced motion**: skip enter/exit animations when `prefers-reduced-motion: reduce`.
- **High-contrast / dark mode**: tokens above already support both via `prefers-color-scheme`; explicit user override in Settings.
- **Mobile**: approver inbox + read-only run status hit tested at 360 × 640. Everything else desktop-first ≥ 1024.

---

## 11. Notification & realtime layer

- Replace 3-second polling in `Runs.jsx`, `RunDetail.jsx`, `Approvals.jsx` with **SSE** (`/api/runs/:id/stream`, `/api/approvals/stream`) emitted from FastAPI.
- Browser push notifications (opt-in) for: approval assigned to me, run I started finished, session expiring within 24 h.
- Notification center stores last 50 events with read/unread state.
- Email + (later) MS Teams / Slack hooks for approvals — out of UI scope but referenced in Sprint 15+.

---

## 12. Telemetry the UX must capture

To validate the redesign with data, instrument from day one:

- Time-to-first-decision per approver, per template.
- Wizard step completion rate + drop-off (Step 1 → 2 → 3 → 4 → Run).
- Mapping suggestion acceptance rate (AI confidence vs user override).
- Empty-state CTA click-through.
- Error rate per page; recovery rate after error toast.
- Mobile vs desktop sessions per persona.
- Search query log (templates / runs / approvals) — feeds future autocomplete.

All events go through the existing OTel collector; PII stripped at SDK level.

---

## 13. What we are NOT doing in this round

- No native mobile app — responsive web only.
- No real-time collaborative editing in the workflow builder (single-editor lock).
- No public marketplace of templates outside FRT.
- No AI-driven workflow generation ("describe and the system builds the template") — explicit Sprint 12+ scope.
- No chat/conversational interface — kept under research, not committed.
- No Figma file as primary artifact (HTML prototype is the single source of truth so non-tech reviewers can interact without an account).

---

## 14. Open questions for stakeholders

| # | Question | Needs answer from |
|---|---|---|
| Q1 | Which 3 HR / Legal / Ops workflows do we mock in the prototype besides Finance? | Product + department leads |
| Q2 | SSO via Keycloak — is FRT corporate IdP federated, or do users authenticate with local Keycloak credentials? Affects Login screen. | IT / Security |
| Q3 | Push notification channel priority: in-app + email (default) only, or include MS Teams / Zalo? | Heads of departments |
| Q4 | Mobile: do approvers need offline-capable inbox (PWA), or is online-only acceptable? | Approver persona interviews |
| Q5 | Workflow builder — first audience: Finance SME only (Sprint 14), or HR + Finance together? Affects backlog. | Product |
| Q6 | Approval reason taxonomy: free-text only, or pre-defined categories (compliance / risk / data quality / other) for analytics? | Compliance |
| Q7 | Retention of UI-side telemetry (clickstream): 30 days, 90 days, 1 year? | Legal / DPO |
| Q8 | Branding: FRT corporate logo/color or AgentOps stand-alone identity? | Marketing |

Answers will be captured in `docs/_review/UX_DECISIONS.md` and folded into the Sprint 13 SDD.

---

## 15. Next deliverables (after this doc is reviewed)

1. **Clickable HTML prototype** at `docs/prototypes/` covering:
   - Dashboard
   - Templates gallery (4 departments mocked)
   - Run wizard (Journey A — 4 steps with `MappingMatcher` interactive demo)
   - Run detail with progress timeline + artifact preview + inline approval
   - Approvals inbox + approval decision panel (Journey B, desktop + mobile)
   - Audit timeline (Journey C)
   - Sessions console redesign
   - Settings (language + theme + notifications)
   Published automatically via the existing GitLab Pages job — reviewers get a URL.

2. **Sprint 13 SDD + Plan** (`docs/design/sprint-13-ux-foundation-sdd.html` + `docs/plans/_archive/sprints/sprint-13-ux-foundation-plan.html`):
   - Adopt the 2026 FE stack per §5 (Tailwind 4 + shadcn v3 + React 19 + React Compiler + TanStack Query + dnd-kit + fetch-event-source + Vitest + Storybook).
   - Build the component library and localization layer.
   - Migrate the 7 existing pages to the new components without changing backend contracts.
   - Add SSE for runs + approvals.

3. **Sprint 14 SDD + Plan** — visual workflow builder (Journey D) using `@xyflow/react` v12 (React Flow) on top of the existing DSL.

4. **Sprint 15 SDD + Plan** — accessibility audit, mobile polish, notification center, admin surfaces (Journey E).

5. **Telemetry plan** — events listed in §12 wired into OTel and a Grafana dashboard.

---

## 16. References

- Current UI source: `services/ui/src/pages/*.jsx`, `services/ui/src/components/*.jsx`, `services/ui/src/styles.css`
- Backend API contract: `services/api/app.py`
- Workflow DSL: `services/runtime/dsl.py`
- Agent taxonomy: `services/runtime/agents/__init__.py` (used in §2 persona mapping)
- Existing visual language source-of-truth: `docs/design/sprint-*.html` and `HO_AgentOps_Platform_Roadmap_Architecture.html`
- Senior doc review signoff: `docs/_review/SENIOR_REVIEW_SIGNOFF.md`
