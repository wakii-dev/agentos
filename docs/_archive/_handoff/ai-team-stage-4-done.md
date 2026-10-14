# AI-Native Workflow Creation — Stage 4 DONE

**Date:** 2026-05-24 | **Branch:** `feature/ai-native-workflow-creation` | **Stage:** 4 / 6

## Scope completed
- **TeamCreation page** — `services/ui/src/pages-next/TeamCreation.tsx`. 6-phase wizard: recruit → propose → orchestrate → train → trial → activate. Phase indicator, back nav, SSE progress sidebar, A9 manual-mode fallback when confidence < 0.6. Mounted at `/teams/new`.
- **DirectivePanel** — `services/ui/src/components/builder/DirectivePanel.tsx`. Textarea + suggestion chips + preview-changes list + Approve/Undo/Discard buttons. role=region with aria-label. Toast errors via sonner.
- **AgentProfilePanel** — `services/ui/src/components/builder/AgentProfilePanel.tsx`. Side sheet (Radix) with 4 tabs (Mission / Config / KPIs / Retry). Edits route through directive engine — no direct PATCH. Radix focus-trap + Esc close.
- **Routing** — `services/ui/src/App.tsx` — added lazy import + `/teams/new` route under `<Protected>` + `<AppShell>`.
- **Nav** — `services/ui/src/components/AppShell.tsx` — added "Team Creation" link in ADVANCED section.
- **API client** — `services/ui/src/lib/api.ts` extended with 7 typed methods: `teamFromRequirement`, `teamPropose`, `teamDirective`, `teamDirectiveApprove`, `teamDirectiveUndo`, `teamTrial`, `teamActivate`.
- **i18n** — 50+ keys added to `services/ui/src/i18n/en.json` + `vi.json` (phase names, upload UI, panel labels, table headers, form fields).

## Files created (4)
- `services/ui/src/pages-next/TeamCreation.tsx`
- `services/ui/src/components/builder/DirectivePanel.tsx`
- `services/ui/src/components/builder/AgentProfilePanel.tsx`
- `services/ui/src/__tests__/TeamCreation.test.tsx`

## Files modified (4)
- `services/ui/src/lib/api.ts`
- `services/ui/src/App.tsx`
- `services/ui/src/components/AppShell.tsx`
- `services/ui/src/i18n/en.json`, `services/ui/src/i18n/vi.json`

## Exit-gate verification
| Check | Command | Result |
|---|---|---|
| Vitest | `npx vitest run` | **141 passed (25 files), 0 failed** (8 new in TeamCreation.test) |
| Lint Stage 4 files only | `npx eslint TeamCreation.tsx DirectivePanel.tsx AgentProfilePanel.tsx TeamCreation.test.tsx` | **exit=0, zero errors/warnings** |
| Route resolves | component test render | pass |
| DirectivePanel essentials | renders textarea + send + chips | pass |
| AgentProfilePanel | opens on node click, closes on Esc | pass |

## Known baseline lint debt (NOT a Stage 4 regression)
`npm run check:fe` calls `npm run lint` which surfaces 3 ESLint errors and 17 warnings in pre-existing files **not** modified by this stage:
- `services/ui/src/pages-next/RunNew.v2.tsx` (2 `no-explicit-any` errors)
- `services/ui/src/pages-next/diagnostic/Diagnostic.tsx` (2 hooks deps warnings)
- `services/ui/src/pages-next/onboarding/OnboardingReviewQueue.tsx` (2 unused-vars)
- `services/ui/src/pages-next/onboarding/OnboardingWizard.tsx` (9 unused-vars)
- 1 more error in similar pre-existing files

These were already on `main` before this branch was created. Zero of our 4 new files appear in the lint output. Recommend addressing in a separate cleanup MR; not blocking this feature.

## Deviations
- **Orchestration graph** rendered via simple inline SVG, not full ReactFlow `useBuilderGraph` integration — that hook is tightly coupled to template-based Builder page. SVG is sufficient for the team-creation flow and avoids circular provider context.
- **KPIs / Retry tabs** show placeholder text — Stage 5 will populate with real trial data.
- **Department scope** dropdown is a simple multi-select with stub options — Stage 5 / future iteration to fetch real departments.

## Ready for Stage 5 — Trial + Activate + E2E + Comprehensive Tests (G7, G8, E2E)
APIs available downstream:
- Frontend page `/teams/new` ready to drive E2E tests
- `services/ui/e2e/flows/` is the existing flow-tests folder where `team-creation.spec.ts` should land
- `services/ui/e2e/comprehensive/` is where `ai-native-workflow.spec.ts` should land
- Backend `/trial` and `/activate` endpoints are stubs awaiting Stage 5 real impl + audit_events table migration
