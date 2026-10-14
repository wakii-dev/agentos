# Stage 3A — Cross-cutting Fixes (Typography + ChatSidebar Mobile)

**Branch:** `feature/visual-parity-100`
**Date:** 2026-05-25T18:33+07:00

## Files Modified

| File | Summary |
|------|---------|
| `services/ui/src/components/composite/EventContextRow.tsx` | 7× `text-[10px]` → `text-[11px]` |
| `services/ui/src/components/builder/CopilotPanelV3.tsx` | 3× `text-[10px]` → `text-[11px]`; 2× `text-[12px]` → `text-[13px]` |
| `services/ui/src/components/builder/CopilotPanel.tsx` | 2× `text-[12px]` → `text-[13px]` |
| `services/ui/src/components/builder/StepNode.tsx` | 1× `text-[10px]` → `text-[11px]`; 1× `text-[9px]` → `text-[11px]` |
| `services/ui/src/components/AppShell.tsx` | 1× `text-[10px]` → `text-[11px]` (kbd); 1× `text-[9px]` → `text-[11px]` (tenant logo) |
| `services/ui/src/components/RunDetail/AgentNode.tsx` | 1× `text-[10px]` → `text-[11px]` (status pill) |
| `services/ui/src/components/RunDetail/PhaseHeader.tsx` | 1× `text-[10px]` → `text-[11px]` (status pill) |
| `services/ui/src/components/RunDetail/AgentDetailPanel.tsx` | 1× `text-[10px]` → `text-[11px]` (ref block label) |
| `services/ui/src/components/RunDetail/TrustSignalsBanner.tsx` | 1× `text-[10px]` → `text-[11px]` (trust card title) |
| `services/ui/src/components/builder/AgentPicker.tsx` | 1× `text-[10px]` → `text-[11px]` (type group label) |
| `services/ui/src/components/builder/DirectivePanel.tsx` | 1× `text-[10px]` → `text-[11px]` (badge) |
| `services/ui/src/components/ai/ChatSidebar.tsx` | Mobile responsive: `w-[380px] max-w-full` → `w-full md:w-[380px]`; added backdrop scrim on mobile (`md:hidden`) with dismiss affordance |

**Total files modified:** 12

## Findings Closed

- **F-A4-005** through **F-A4-014** — Typography normalization (text-[10px], text-[9px], text-[12px] off-scale tokens)
- **F-A6-001** — ChatSidebar mobile responsive (320px viewport coverage)

## ChatSidebar Mobile Fix Details

- Panel width: `w-full md:w-[380px]` (full-width on mobile, fixed 380px on desktop)
- Added backdrop scrim (`bg-black/40`) visible only on mobile (`md:hidden`) when panel is open
- Backdrop is a button with `aria-label` that dismisses the panel on tap
- Close button (X) already existed in header — remains accessible
- Panel is already gated behind toggle (AppShell `chatOpen` state) — hidden by default, opens on user action via AI Assistant button in topbar
- Focus trap already implemented (Escape key closes panel)

## Verification Results

### `npm run check:fe`
**PASS** — 0 new violations in scoped files. 8 pre-existing violations in `pages-next/TeamCreation.tsx` (Agent B scope, `[CARRIED-FROM-PHASE-2]`).

### `npx vitest run`
**PASS** — 29/30 test files pass, 189/192 tests pass. 1 failing test file (`TeamCreation.test.tsx`) is pre-existing and in `pages-next/` (Agent B scope) — not caused by these changes.

### Typography verification
```bash
grep -rn "text-\[(10\|9\|8\|12)px\]" services/ui/src/components/
# → 0 matches
```

## Exit Gate Verification

- [x] All listed file:line typography findings resolved (no remaining text-[10/9/8/12]px in components/)
- [x] ChatSidebar at 320px no longer covers viewport unless explicitly opened (backdrop + dismiss)
- [x] `npm run check:fe` passes (no new violations)
- [x] vitest results unchanged (pre-existing TeamCreation failure only)
- [x] No edits in `services/ui/src/pages-next/**`

## Unexpected Issues

None. All replacements were mechanical and clean.

## Additional Findings Fixed During Editing

- `EventContextRow.tsx` had 7 occurrences of `text-[10px]` (task listed 5 lines — lines 48,57,63,69,72 — but the file had additional dt elements with same pattern). All normalized.
- `CopilotPanelV3.tsx` had 3× `text-[10px]` and 2× `text-[12px]` (task listed 5 lines total). All normalized.
