# Stage 2 Done — Schedule + Retry

## Files Modified
- `services/api/app.py` — added GET/POST/PUT/DELETE /workflows/{wf_id}/schedule endpoints
- `services/runtime/workflow.py` — `_retry_policy_for` now accepts agent_retry dict, wired in RunWorkflow
- `services/ui/src/lib/api.js` — added getSchedule, createSchedule, updateSchedule, deleteSchedule
- `services/ui/src/components/schedule/ScheduleSection.tsx` — schedule management UI
- `services/ui/src/components/agents/RetryPolicyFields.tsx` — retry policy form fields
- `services/ui/src/pages-next/AgentCatalog.tsx` — integrated RetryPolicyFields
- `services/tests/test_schedule_api.py` — 3 tests for schedule CRUD

## API Contracts
- GET /workflows/{id}/schedule → { schedule: {...} | null }
- POST /workflows/{id}/schedule → { id, workflow_id, cron_expression, timezone, enabled, temporal_schedule_id }
- PUT /workflows/{id}/schedule → { id, status: "updated" }
- DELETE /workflows/{id}/schedule → { deleted: true, id }

## Test Count
- BE: 475 passed (2 pre-existing BiTransformer failures, 2 test-ordering UAT issues)
- FE: 128 passed ✅
