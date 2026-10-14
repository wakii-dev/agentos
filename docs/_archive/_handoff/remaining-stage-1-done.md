# Stage 1 Done — Legacy Code Removal

## Files Modified
- `services/runtime/session_vault.py` — PostgreSQL primary, SQLite for tests only
- `services/api/app.py` — removed TEMPLATE_DIR file reads in clone_workflow + start_run, fixed parse_workflow to use definition_json
- `services/api/routes_notification.py` — migrated from sqlite3 to psycopg/PostgreSQL
- `services/notifications/recipients.py` — migrated from sqlite3 to psycopg/PostgreSQL
- `services/api/repos/workflow_drafts.py` — removed sqlite dialect branch
- `services/api/config.py` — removed DB_PATH constant
- `services/ui/src/lib/api.js` — added 7 Builder draft methods
- `services/ui/src/pages-next/Builder.tsx` — replaced all apiCall with api.* methods
- `services/ui/package.json` — removed react-hook-form

## Exit Gate Results
- `grep -rn "sqlite" services/api/ --include="*.py"` → 0 matches ✅
- `grep -rn "sqlite" services/notifications/ --include="*.py"` → 0 matches ✅
- `grep -rn "TEMPLATE_DIR.*glob" services/api/app.py` → 0 matches ✅
- `grep "react-hook-form" services/ui/package.json` → 0 matches ✅
- `grep -c "apiCall" services/ui/src/pages-next/Builder.tsx` → 0 ✅
- BE tests: 474 passed, 2 failed (pre-existing BiTransformer config issue)
- FE tests: 128 passed ✅

## Known Gaps
- `services/runtime/agents/db.py` + migration files still have sqlite for test infrastructure
- These are migration utilities used by test suite; removing requires PostgreSQL test DB setup

## API Contracts (Builder drafts)
- `api.listDrafts(templateId)` → GET /templates/{id}/drafts
- `api.getDraft(templateId, draftId)` → GET /templates/{id}/drafts/{did}
- `api.createDraft(templateId, body)` → POST /templates/{id}/drafts
- `api.updateDraft(templateId, draftId, body)` → PUT /templates/{id}/drafts/{did}
- `api.publishDraft(templateId, draftId)` → POST /templates/{id}/drafts/{did}/publish
- `api.validateWorkflow(templateId, body)` → POST /templates/{id}/validate
- `api.dryRunWorkflow(templateId, body)` → POST /templates/{id}/dry-run

## Test Count
- BE: 474 passed (baseline was 477 — 2 pre-existing failures + 1 e2e excluded)
- FE: 128 passed ✅
