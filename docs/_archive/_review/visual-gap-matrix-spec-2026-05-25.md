# Visual Parity — Spec Axis Gap Matrix

> Generated: 2026-05-25T17:09+07:00
> Scope: A1 (Token), A2 (Component), A3 (Spacing), A4 (Typography), A5 (Motion), A8 (Depth)
> Routes: 27 | Total findings: 38 | P0: 0 | P1: 18 | P2: 17 | P3: 3

---

## Spec Axis Gap Matrix

| Route | A1 Token | A2 Component | A3 Spacing | A4 Typography | A5 Motion | A8 Depth |
|-------|----------|--------------|------------|---------------|-----------|----------|
| /login | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /dashboard | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /templates | ✅ | ⚠️ raw `<button>` L137, raw `<input>` L120 | ✅ | ✅ | ✅ | ✅ |
| /templates/:id/run (RunNew) | ✅ | ⚠️ raw `<button>` L301 | ✅ | ✅ | ✅ | ✅ |
| /agents | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /runs | ✅ | ⚠️ raw `<button>` L245, raw `<input>` L289 | ✅ | ✅ | ✅ | ✅ |
| /runs/:id | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /runs/:id/audit (AuditTimeline) | ✅ | ⚠️ raw `<input type=date>` L205,L215 | ✅ | ⚠️ text-[12px] L329, text-[10px] L331 | ✅ | ✅ |
| /audit (AuditTimeline) | ✅ | ⚠️ raw `<input type=date>` L205,L215 | ✅ | ⚠️ text-[12px] L329, text-[10px] L331 | ✅ | ✅ |
| /approvals | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /sessions | ✅ | ⚠️ raw `<button>` L333,L412 | ✅ | ✅ | ✅ | ✅ |
| /settings | ✅ | ⚠️ raw `<button>` L171,L249; raw `<input type=checkbox>` L337 | ✅ | ✅ | ✅ | ✅ |
| /builder | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /builder/:templateId (BuilderEntry) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /teams/new (TeamCreation) | ✅ | ⚠️ raw `<button>` L193; raw `<input>` L322,L516,L520; raw `<input type=checkbox>` L527; raw `<table>` L482 | ✅ | ⚠️ text-[10px] L418 | ✅ | ✅ |
| /marketplace | ✅ | ⚠️ raw `<input>` L32 | ✅ | ✅ | ✅ | ✅ |
| /marketplace/:id (ListingDetail) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /marketplace/publish (PublisherPortal) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /marketplace/installs (MyInstalls) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /onboarding (OnboardingWizard) | ✅ | ⚠️ raw `<input type=file>` L105 | ✅ | ✅ | ✅ | ✅ |
| /onboarding/review (OnboardingReviewQueue) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /admin/users | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /admin/runners | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /admin/policies | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /admin/departments | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /admin/domain-packs | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| /diagnostic | ✅ | ⚠️ raw `<button>` L190,L195,L259,L278,L294; raw `<input>` L241; raw `<table>` L166 | ✅ | ⚠️ text-[8px] L77 | ✅ | ✅ |

---

## Findings Detail

### A2 — Component Library Violations

#### F-A2-001 [P1] /templates — raw `<input type="search">`
- File: services/ui/src/pages-next/Templates.tsx:120
- Code: `<input type="search" placeholder={...} value={query} onChange={...} className="w-full pl-9 pr-3 py-2 rounded-md border border-line bg-paper text-sm ..." />`
- DS ref: design-system.md §6.1 — use `<Input>` from `components/ui/input`
- Fix: Replace with `<Input type="search" />` from shadcn

#### F-A2-002 [P2] /templates — raw `<button>` for tab
- File: services/ui/src/pages-next/Templates.tsx:137
- Code: `<button key={d.key} onClick={() => setActiveDept(d.key)} className={cn('px-4 py-2.5 text-sm ...')} ...>`
- DS ref: design-system.md §6.1 — use `<Button variant="ghost">` or Tabs component
- Fix: Replace with shadcn `<Tabs>` or `<Button variant="ghost">` for tab-like navigation

#### F-A2-003 [P2] /templates/:id/run — raw `<button>` toggle switch
- File: services/ui/src/pages-next/RunNew.tsx:301
- Code: `<button type="button" role="switch" aria-checked={liveMode} ... className={cn("relative inline-flex h-6 w-11 ...")}>`
- DS ref: design-system.md §6.1 — use `<Toggle>` from `components/ui/toggle`
- Fix: Replace with shadcn `<Toggle>` or a dedicated Switch component

#### F-A2-004 [P2] /runs — raw `<button>` for tab
- File: services/ui/src/pages-next/Runs.tsx:245
- Code: `<button key={k} onClick={() => setTab(k)} className={cn('px-4 py-2.5 text-sm ...')} ...>`
- DS ref: design-system.md §6.1 — use `<Tabs>` component
- Fix: Replace with shadcn `<Tabs>`

#### F-A2-005 [P1] /runs — raw `<input type="search">`
- File: services/ui/src/pages-next/Runs.tsx:289
- Code: `<input type="search" placeholder={...} value={query} onChange={...} className="w-full pl-8 pr-3 py-1.5 rounded-md border ..." />`
- DS ref: design-system.md §6.1 — use `<Input>` from shadcn
- Fix: Replace with `<Input type="search" />`

#### F-A2-006 [P1] /runs/:id/audit — raw `<input type="date">` ×2
- File: services/ui/src/pages-next/AuditTimeline.tsx:205,215
- Code: `<input type="date" value={dateFrom} onChange={...} className="rounded border border-line bg-paper px-2 py-1.5 text-sm" />`
- DS ref: design-system.md §6.1 — use `<Input>` or Calendar component
- Fix: Replace with `<Input type="date" />` from shadcn

#### F-A2-007 [P2] /sessions — raw `<button>` icon button (revoke)
- File: services/ui/src/pages-next/Sessions.tsx:333
- Code: `<button onClick={() => onRevoke(session)} className="p-1.5 rounded-md hover:bg-bg ..." aria-label={...}>`
- DS ref: design-system.md §6.1 — use `<Button variant="ghost" size="icon">`
- Fix: Replace with `<Button variant="ghost" size="icon">`

#### F-A2-008 [P2] /sessions — raw `<button>` entity selector
- File: services/ui/src/pages-next/Sessions.tsx:412
- Code: `<button key={e.code} type="button" onClick={() => setEntity(e.code)} className={cn('px-3 py-1.5 rounded-md ...')} ...>`
- DS ref: design-system.md §6.1 — use `<Button variant="outline">` or `<Toggle>`
- Fix: Replace with `<Button variant="outline">` with active state

#### F-A2-009 [P2] /settings — raw `<button>` density selector
- File: services/ui/src/pages-next/Settings.tsx:171
- Code: `<button key={d} type="button" onClick={() => onDensity(d)} className={cn('rounded px-2 py-1.5 text-xs ...')}>`
- DS ref: design-system.md §6.1 — use `<Button variant="ghost" size="sm">`
- Fix: Replace with `<Button variant="ghost" size="sm">` or `<Toggle>`

#### F-A2-010 [P3] /settings — raw `<button>` link-style
- File: services/ui/src/pages-next/Settings.tsx:249
- Code: `<button className="text-xs text-accent hover:underline">`
- DS ref: design-system.md §6.1 — use `<Button variant="link" size="sm">`
- Fix: Replace with `<Button variant="link" size="sm">`

#### F-A2-011 [P3] /settings — raw `<input type="checkbox">`
- File: services/ui/src/pages-next/Settings.tsx:337
- Code: `<input type="checkbox" checked={checked} disabled={disabled} onChange={...} className="h-4 w-4 rounded border-line" />`
- DS ref: design-system.md §6.1 — use `<Checkbox>` from shadcn
- Fix: Replace with `<Checkbox>` from `components/ui/checkbox`

#### F-A2-012 [P2] /teams/new — raw `<button>` phase nav
- File: services/ui/src/pages-next/TeamCreation.tsx:193
- Code: `<button key={p} type="button" onClick={() => {...}} className={...}>`
- DS ref: design-system.md §6.1 — use `<Button variant="secondary" size="sm">`
- Fix: Replace with `<Button>` variants for phase navigation

#### F-A2-013 [P1] /teams/new — raw `<input>` text fields ×3
- File: services/ui/src/pages-next/TeamCreation.tsx:322,516,520
- Code: `<input className="... rounded-md border border-input bg-background px-3 py-2 text-sm ..." />`
- DS ref: design-system.md §6.1 — use `<Input>` from shadcn
- Fix: Replace with `<Input>` component

#### F-A2-014 [P1] /teams/new — raw `<input type="checkbox">`
- File: services/ui/src/pages-next/TeamCreation.tsx:527
- Code: `<input type="checkbox" checked={notifyOn.includes(opt)} onChange={...} />`
- DS ref: design-system.md §6.1 — use `<Checkbox>` from shadcn
- Fix: Replace with `<Checkbox>` component

#### F-A2-015 [P1] /teams/new — raw `<table>`
- File: services/ui/src/pages-next/TeamCreation.tsx:482
- Code: `<table data-testid="trial-results" className="mt-4 w-full text-sm border-collapse" role="table">`
- DS ref: design-system.md §6.2 — use `<DataTable>` from foundation
- Fix: Replace with `<DataTable>` component from `components/foundation/DataTable`

#### F-A2-016 [P1] /marketplace — raw `<input type="search">`
- File: services/ui/src/pages-next/marketplace/Marketplace.tsx:32
- Code: `<input type="search" placeholder={...} value={search} onChange={...} className="w-full pl-9 pr-3 py-2 rounded-md border ..." />`
- DS ref: design-system.md §6.1 — use `<Input>` from shadcn
- Fix: Replace with `<Input type="search" />`

#### F-A2-017 [P3] /onboarding — raw `<input type="file">`
- File: services/ui/src/pages-next/onboarding/OnboardingWizard.tsx:105
- Code: `<input id="file-upload" type="file" accept=".csv,.json,.xlsx,.xls" className="sr-only" />`
- DS ref: design-system.md §6.2 — use `<FileDrop>` from composite
- Fix: Consider using `<FileDrop>` from `components/composite/FileDrop` (note: sr-only hidden input is a common pattern for file uploads, low severity)

#### F-A2-018 [P1] /diagnostic — raw `<button>` ×5
- File: services/ui/src/pages-next/diagnostic/Diagnostic.tsx:190,195,259,278,294
- Code: `<button onClick={handlePrint} className="flex items-center gap-2 px-4 py-2 rounded-lg bg-accent ...">`
- DS ref: design-system.md §6.1 — use `<Button>` from shadcn
- Fix: Replace all 5 raw buttons with `<Button>` variants (primary, outline, ghost)

#### F-A2-019 [P1] /diagnostic — raw `<input type="text">`
- File: services/ui/src/pages-next/diagnostic/Diagnostic.tsx:241
- Code: `<input id="org-name" type="text" value={orgName} onChange={...} className="px-3 py-2 rounded-lg border ..." />`
- DS ref: design-system.md §6.1 — use `<Input>` from shadcn
- Fix: Replace with `<Input>` component

#### F-A2-020 [P1] /diagnostic — raw `<table>`
- File: services/ui/src/pages-next/diagnostic/Diagnostic.tsx:166
- Code: `<table className="w-full text-sm">`
- DS ref: design-system.md §6.2 — use `<DataTable>` from foundation
- Fix: Replace with `<DataTable>` component

### A4 — Typography Violations (non-token sizes only)

#### F-A4-001 [P2] /runs/:id/audit — text-[12px] (not in token scale)
- File: services/ui/src/pages-next/AuditTimeline.tsx:329
- Code: `<TimestampRelative value={event.created_at} formatMode="both" className="text-[12px]" />`
- DS ref: design-system.md §8 — token scale: 11, 13, 14, 16, 20, 32, 40
- Fix: Use `text-[11px]` (tiny) or `text-[13px]` (small) — closest token

#### F-A4-002 [P2] /runs/:id/audit — text-[10px] on Badge
- File: services/ui/src/pages-next/AuditTimeline.tsx:331
- Code: `<Badge variant="outline" className="text-[10px] px-1.5 py-0">`
- DS ref: design-system.md §8 — 10px not in token scale (tiny=11px is minimum)
- Fix: Use `text-[11px]` (tiny token)

#### F-A4-003 [P2] /teams/new — text-[10px] on Badge
- File: services/ui/src/pages-next/TeamCreation.tsx:418
- Code: `<Badge variant="outline" className="text-[10px]">{a.archetype}</Badge>`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)

#### F-A4-004 [P2] /diagnostic — text-[8px] SVG label
- File: services/ui/src/pages-next/diagnostic/Diagnostic.tsx:77
- Code: `className="fill-ink text-[8px] font-medium">{s.axis}</text>`
- DS ref: design-system.md §8 — 8px not in token scale
- Fix: Use `text-[11px]` (tiny) — though SVG context may justify smaller size for radar chart labels. Consider P3 if SVG-only.

### Component-level A4 findings (affect multiple routes)

#### F-A4-005 [P2] (multi-route) — text-[10px] in EventContextRow
- File: services/ui/src/components/composite/EventContextRow.tsx:48,57,63,69,72
- Code: `<dt className="text-[10px] uppercase tracking-wider text-muted-foreground">`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)
- Affects routes: /runs/:id, /runs/:id/audit

#### F-A4-006 [P2] (multi-route) — text-[12px] in CopilotPanelV3
- File: services/ui/src/components/builder/CopilotPanelV3.tsx:110,135
- Code: `className={...text-[12px] leading-[1.5]...}`
- DS ref: design-system.md §8 — 12px not in token scale
- Fix: Use `text-[11px]` (tiny) or `text-[13px]` (small)
- Affects routes: /builder/:templateId

#### F-A4-007 [P2] (multi-route) — text-[10px] in CopilotPanelV3
- File: services/ui/src/components/builder/CopilotPanelV3.tsx:96,113,119
- Code: `<span className="ml-auto text-[10px] text-muted-foreground">`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)
- Affects routes: /builder/:templateId

#### F-A4-008 [P2] (multi-route) — text-[12px] in CopilotPanel
- File: services/ui/src/components/builder/CopilotPanel.tsx:57,82
- Code: `<p className="text-[12px] leading-[1.5] text-muted-foreground">`
- DS ref: design-system.md §8 — 12px not in token scale
- Fix: Use `text-[13px]` (small token)
- Affects routes: /builder/:templateId

#### F-A4-009 [P2] (multi-route) — text-[10px] in StepNode
- File: services/ui/src/components/builder/StepNode.tsx:26,39
- Code: `className="text-[10px] px-1.5 py-0.5 rounded-full ..."`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)
- Affects routes: /builder/:templateId

#### F-A4-010 [P2] (multi-route) — text-[9px] in StepNode
- File: services/ui/src/components/builder/StepNode.tsx:39
- Code: `className="... text-[9px] font-bold ..."`
- DS ref: design-system.md §8 — 9px not in token scale
- Fix: Use `text-[11px]` (tiny token) — badge counter may need design review
- Affects routes: /builder/:templateId

#### F-A4-011 [P2] (multi-route) — text-[10px] in AppShell
- File: services/ui/src/components/AppShell.tsx:232
- Code: `<kbd className="text-[10px] text-muted-foreground ...">`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)
- Affects routes: ALL (shell component)

#### F-A4-012 [P2] (multi-route) — text-[9px] in AppShell
- File: services/ui/src/components/AppShell.tsx:294
- Code: `className={cn('w-5 h-5 rounded-full grid place-items-center text-[9px] font-bold ...')}`
- DS ref: design-system.md §8 — 9px not in token scale
- Fix: Use `text-[11px]` (tiny token) — tenant swatch badge
- Affects routes: ALL (shell component)

#### F-A4-013 [P2] (multi-route) — text-[10px] in AgentNode/PhaseHeader/AgentDetailPanel/TrustSignalsBanner
- File: services/ui/src/components/RunDetail/AgentNode.tsx:75, PhaseHeader.tsx:62, AgentDetailPanel.tsx:155, TrustSignalsBanner.tsx:116
- Code: `text-[10px] font-semibold uppercase`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)
- Affects routes: /runs/:id

#### F-A4-014 [P2] (multi-route) — text-[10px] in AgentPicker/DirectivePanel
- File: services/ui/src/components/builder/AgentPicker.tsx:52, DirectivePanel.tsx:109
- Code: `text-[10px] uppercase text-muted-foreground`
- DS ref: design-system.md §8 — 10px not in token scale
- Fix: Use `text-[11px]` (tiny token)
- Affects routes: /builder/:templateId

---

## Summary by Axis

| Axis | Findings | Status |
|------|----------|--------|
| A1 Token | 0 | ✅ Clean — no raw hex, rgba, hsla, or palette colors found |
| A2 Component | 20 | ⚠️ Raw `<button>` (15 instances across 7 routes), raw `<input>` (14 instances across 8 routes), raw `<table>` (2 instances) |
| A3 Spacing | 0 | ✅ Clean — no arbitrary spacing values found |
| A4 Typography | 18 | ⚠️ Non-token sizes: text-[10px] (most common), text-[12px], text-[9px], text-[8px] |
| A5 Motion | 0 | ✅ Clean — all 26 pages-next files import from @/lib/motion |
| A8 Depth | 0 | ✅ Clean — no raw box-shadow/shadow-[] with rgba found |

---

## Notes

- **A4 false-positive filter applied**: All `text-[14px]`, `text-[13px]`, `text-[11px]`, `text-[32px]`, `text-[20px]`, `text-[16px]`, `text-[40px]` usages are spec-compliant per design-system-apply-final §3.2 and are NOT reported.
- **A2 context**: Many raw `<button>` usages are for custom interactive elements (tabs, toggles, score buttons) where the shadcn `<Button>` component's styling may not be a direct fit. These are still violations of the component library principle but may need custom foundation components rather than direct `<Button>` replacement.
- **A8 note**: `shadow-[var(--glow-accent)]` in Kbd.tsx uses a CSS variable and is compliant.
- **A5 note**: All 26 page files in pages-next/ import from `@/lib/motion`. No inline transition patterns found.
- **Component-level findings** (F-A4-005 through F-A4-014) affect routes through composition. The fix should be applied at the component level.
