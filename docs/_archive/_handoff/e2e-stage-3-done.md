# E2E Stage 3 Done — E2E UI Flows (P0)

> Completed: 2026-05-23

## Files created/modified

### Page Objects (enhanced)
- `e2e/pages/base.page.ts` — `page` changed to `public readonly` for spec access
- `e2e/pages/dashboard.page.ts` — goto(), getRunCount(), getRecentRuns()
- `e2e/pages/runs.page.ts` — goto(), getRunList(), getFilterInput(), clickRun()
- `e2e/pages/templates.page.ts` — goto(), getTemplateList(), selectTemplate()
- `e2e/pages/approvals.page.ts` — goto(), getApprovalList(), getApproveButton(), getRejectButton()
- `e2e/pages/builder.page.ts` — goto(templateId?), getSaveButton(), getValidateButton(), getPublishButton(), getStepNodes()

### Flow specs
- `e2e/flows/run-lifecycle.spec.ts` — API create run → UI verify in list
- `e2e/flows/runs-list.spec.ts` — loads list, shows data/empty state
- `e2e/flows/approval-flow.spec.ts` — page load (fixme B1) + API contract
- `e2e/flows/builder-publish.spec.ts` — entry loads + template render (fixme B2)

## Known bugs marked as test.fixme()
- B1: Approvals pageerror (payload_json as React child)
- B2: Builder pageerror on render

## Patterns
- Mixed API+UI: API setup → UI verify
- POM: no raw selectors in spec files
- Custom `test` from fixtures/base.fixture.ts
