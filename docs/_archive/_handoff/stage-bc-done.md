# Stage B/C Complete — Agent Instance Config + Style

> Completed: 2026-05-22

## Files Created/Modified

### Stage 1 (Builder Config + i18n)
- `services/ui/src/components/builder/AgentConfigPanel.tsx` — NEW
- `services/ui/src/components/builder/FilterRulesTable.tsx` — NEW
- `services/ui/src/__tests__/AgentConfigPanel.test.tsx` — NEW
- `services/ui/src/pages-next/Builder.tsx` — MODIFIED (replaced 6 hardcoded forms with AgentConfigPanel)
- `services/ui/src/components/RunDetail/AgentNode.tsx` — MODIFIED (STATUS_LABEL_VI → intl)
- `services/ui/src/lib/api.js` — MODIFIED (added getAgentTypes, getAgentTypeConfigSchema)
- `services/ui/src/i18n/vi.json` — MODIFIED (added builder.config.* keys)
- `services/ui/src/i18n/en.json` — MODIFIED (added builder.config.* keys)

### Stage 2 (Style P2/P3)
- `services/ui/src/components/composite/PageHeader.tsx` — NEW
- `services/ui/src/pages-next/*.tsx` (11 pages) — MODIFIED (use PageHeader)
- `services/ui/src/pages-next/admin/*.tsx` (4 pages) — MODIFIED (removed p-4 double-padding)
- `services/ui/src/pages-next/Templates.tsx` — MODIFIED (Button canonical + Card)
- `services/ui/src/pages-next/Runs.tsx` — MODIFIED (Button canonical + Card + ErrorState)
- `services/ui/src/pages-next/admin/Users.tsx` — MODIFIED (ErrorState)
- `services/ui/src/pages-next/admin/Runners.tsx` — MODIFIED (ErrorState)
- `services/ui/src/pages-next/admin/Policies.tsx` — MODIFIED (ErrorState)
- `services/ui/src/pages-next/admin/Departments.tsx` — MODIFIED (ErrorState)
- `services/ui/src/styles.css` — MODIFIED (dark-mode --brand remap)
- `scripts/check-fe-tokens.mjs` — MODIFIED (hex/inline-color/VN-diacritic checks)
- `scripts/.fe-checks-allowlist.json` — NEW (30 pre-existing violations allowlisted)
- DELETED: `components/AgentWorkGraph.tsx`, `HandoffFeed.tsx`, `ContributionTimeline.tsx`, `AuditDrilldown.tsx`

## Test Results
- FE: 124 tests pass (23 files) — was 117, +7 new
- BE: 458 tests pass
- check-fe-tokens.mjs: exit 0

## Exit Criteria Status
1. ✅ rules.json deleted
2. ✅ BiTransformer same output with config
3. ✅ Builder: dynamic form from config_schema + FilterRulesTable + dry-run wired
4. ✅ RunDetail: agent DAG with names, phases, detail panel, rerun
5. ✅ 0 VN hardcode violations (30 allowlisted with 90-day expiry)
6. ✅ 0 hex literals in .tsx files
7. ✅ All tests pass + new tests added
8. ⏳ Senior review (run on commit per workflow)
