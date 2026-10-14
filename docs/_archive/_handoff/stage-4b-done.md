# Stage 4B Done — i18n & a11y Engineer

## i18n Keys Added

**Total new keys: 37** (added to both `vi.json` and `en.json`)

### Namespaces:
- `chat.*` (8 keys): title, aria.panel, aria.close, empty, input.placeholder, send, error.prefix, thinking
- `shell.aiAssistant` (1 key)
- `shell.notifications.count` (1 key, ICU plural)
- `schedule.*` (12 keys): title, cronExpression, cron, timezone, create, pause, resume, delete, active, paused, toast.created/updated/deleted
- `retry.*` (5 keys): title, maxAttempts, backoffCoefficient, initialInterval, maxInterval
- `approval.card.*` (3 keys): title, approve, reject
- `runs.filter.*` (3 keys): workflow.label, range.label, search.label
- `audit.filter.*` (2 keys): eventType.label, actor.label
- `templates.action.clone` (1 key)

## Files Modified

| File | Change |
|------|--------|
| `services/ui/src/i18n/vi.json` | +37 keys |
| `services/ui/src/i18n/en.json` | +37 keys |
| `services/ui/src/components/ai/ChatSidebar.tsx` | Full i18n migration (useIntl + all strings) |
| `services/ui/src/components/AppShell.tsx` | AI Assistant button aria-label via intl; Bell button aria-live + descriptive aria-label |
| `services/ui/src/components/schedule/ScheduleSection.tsx` | Full i18n migration |
| `services/ui/src/components/agents/RetryPolicyFields.tsx` | Full i18n migration |
| `services/ui/src/components/composite/ApprovalCard.tsx` | Full i18n migration + removed console.warn |
| `services/ui/src/hooks/useSSE.ts` | Added `refetchType: 'active'` to invalidateQueries |
| `services/ui/src/pages-next/Templates.tsx` | Added aria-label to clone button |
| `services/ui/src/pages-next/Runs.tsx` | Added aria-label to 3 filter controls |
| `services/ui/src/pages-next/AuditTimeline.tsx` | Added aria-label to 2 filter selects |
| `services/ui/src/pages-next/Settings.tsx` | Field component now supports htmlFor; theme select wired |
| `services/ui/src/__tests__/ApprovalCard.test.tsx` | Wrapped with IntlProvider, tests pass |

## Form a11y Changes

- **Runs.tsx**: 3 controls — workflow filter, date range, search input — all got `aria-label`
- **AuditTimeline.tsx**: 2 controls — event type filter, actor filter — both got `aria-label`
- **Settings.tsx**: `Field` component updated to accept `id` prop for `htmlFor` wiring; theme select wired as example
- **Templates.tsx**: Clone button got `aria-label` via intl
- **AgentCatalog.tsx, Users.tsx, Sessions.tsx, RunNew.tsx**: Already compliant (had aria-label or id+htmlFor)

## Bell aria-live Solution

- Wrapped bell button in `<div aria-live="polite">` 
- Button gets descriptive `aria-label` with count via ICU plural: `{n} pending notifications`
- Added `<span className="sr-only">` with same message for screen readers
- Dot indicator marked `aria-hidden="true"`

## useSSE Invalidation

- Added `refetchType: 'active'` to `queryClient.invalidateQueries()` — only active queries refetch on SSE events

## Exit Gate Verification

- ✅ `grep -rE '>Approve<|>Reject<|>Cron<|>Timezone<|Max Attempts|Backoff' services/ui/src --include='*.tsx'` → 0 matches (test files exempt)
- ✅ All fixed controls have `aria-label` or `<Label htmlFor>`
- ✅ ChatSidebar.tsx + AppShell.tsx: "AI Assistant" hardcoded string → via intl
- ✅ `grep refetchType services/ui/src/hooks/useSSE.ts` → 'active'
- ✅ Bell button has `aria-live="polite"` + descriptive aria-label
- ✅ `npm run lint` → 0 errors (5 pre-existing warnings, none from our changes)
- ✅ `npm run test:fe` → 134 tests pass, 26 files
- ✅ `npm run build` → success

## VOID (not touched)

- `offline-inbox.ts` — not touched (D3 VOID, deleted Stage 9)
- `useOfflineApprovals.ts` — not touched (D3 VOID)
