# E2E Stage 2 Done — API Contract Tests (P0)

> Completed: 2026-05-23

## Files created/modified

- `services/ui/e2e/api/index.ts` — Full API Object Models (AuthApi, WorkflowsApi, RunsApi, ApprovalsApi, UploadsApi)
- `services/ui/e2e/contracts/auth-rbac.spec.ts` — RBAC: 4 roles × permissions, 401/403 tests
- `services/ui/e2e/contracts/workflow-crud.spec.ts` — CRUD lifecycle: create → list → get → update → delete → 404
- `services/ui/e2e/contracts/run-lifecycle.spec.ts` — create → poll → terminal/cancel → artifacts
- `services/ui/e2e/contracts/file-upload.spec.ts` — multipart upload → verify → download
- `services/ui/e2e/contracts/approval-flow.spec.ts` — list → decide → unauth 401

## API endpoints covered
- POST /api/auth/login, GET /api/auth/me
- GET/POST/PUT/DELETE /api/workflows, /api/workflows/{id}
- GET/POST /api/runs, GET /api/runs/{id}, POST /api/runs/{id}/cancel
- GET /api/runs/{id}/artifacts
- POST /api/uploads (multipart)
- GET /api/approvals, POST /api/approvals/{id}/decide

## Patterns used
- `request` fixture for API calls (no browser)
- Multi-role: separate request contexts with different storageStates
- Graceful skip when data not available (test.skip)
- TypeScript strict compilation verified
