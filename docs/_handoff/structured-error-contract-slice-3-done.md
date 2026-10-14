# Structured Error Contract - Slice 3 Handoff

Updated: 2026-07-19
Branch: `feat/dieppnn/structured-error-contract`
Status: **Implementation complete. Awaiting owner deploy and Gate S3 UI acceptance.**

## Session Rules
- Read `.kiro/steering/` before continuing.
- Slice 3 is T-301 through T-304. Do not begin Slice 4 until owner accepts Gate S3.
- Do not deploy. Do not run deploy-fast or E2E.

## Slice 3 Delivered

### T-301 — Domain matrix
7 new registry codes covering run start/cancel/session/schedule:
- `SESSION_EXPIRED` (409, conflict, not retryable)
- `SESSION_REQUIRED` (409, configuration, not retryable)
- `RUN_NOT_RUNNABLE` (422, workflow_contract, not retryable)
- `INVALID_DATE_RANGE` (422, validation, not retryable)
- `CANCEL_INVALID_STATE` (409, conflict, not retryable)
- `INVALID_TIMEZONE` (422, validation, not retryable)
- `SCHEDULE_CONFLICT` (409, conflict, not retryable)

### T-302 — BE migration
- `routes_runs.py`: `NOT_RUNNABLE`, `INVALID_DATE_RANGE`, `SESSION_EXPIRED`, `SESSION_REQUIRED`,
  `CANCEL_INVALID_STATE`, Temporal unavailable (start + cancel) all migrated.
- `routes_workflows.py` schedule routes: `SCHEDULE_CONFLICT`, `INVALID_TIMEZONE`, `INVALID_SCHEDULE`
  (preview cron), Temporal unavailable (create/update/delete schedule) all migrated.
- `_schedule_engine_unavailable_error()` factory reused for all three Temporal unavailable sites.

### T-303 — FE migration
- `RunNew.tsx`: `startRunMutation.onError` now sets `runError` state → persistent `ErrorMessage`
  banner. `formatApiError` still fires secondary toast. `ApiError` + `ErrorMessage` imported.
- `RunDetail.tsx`: `cancelMutation.onError` now sets `actionError` state → persistent `ErrorMessage`
  banner.
- `Sessions.tsx`: `transferMutation.onError` migrated from `String(e)` to `formatApiError`.
- `ERROR_CODE_TO_I18N` updated with all 7 new codes (EN + VI balanced, 2099 keys each).

### T-304 (cluster E2E)
Deferred to owner deploy. E2E via kind ingress only after owner confirms ready.

### Tests
- `services/tests/test_error_contract_slice3.py`: 11 backend contract tests (no PG required).
- All Slice 2 tests still pass (16).
- Combined: 27 backend tests pass.
- FE: 14 tests pass (api-errors + TeamCreationErrors).
- Ruff: pass. TypeScript: pass. i18n: EN=VI=2099.

## Owner Deploy + Test Instructions

Deploy API + UI:
```bash
./scripts/deploy-fast.sh api ui
```

Test scenarios for Gate S3:

1. **Run — NOT_RUNNABLE**: Start a run on a legacy workflow with no steps.
   Expect: `ErrorMessage` banner with `RUN_NOT_RUNNABLE`, resolution "tạo lại đội", trace ID.

2. **Run — INVALID_DATE_RANGE**: Submit run with end date before start date.
   Expect: `ErrorMessage` banner with `INVALID_DATE_RANGE`, detail shows which dates, trace ID.

3. **Run — SESSION_EXPIRED**: Start a run when the portal session has expired.
   Expect: `ErrorMessage` banner with `SESSION_EXPIRED`, resolution "đăng nhập lại", trace ID.

4. **Run — SESSION_REQUIRED**: Start a portal-requiring run without a session.
   Expect: `ErrorMessage` banner with `SESSION_REQUIRED`, trace ID.

5. **Run — CANCEL_INVALID_STATE**: Cancel a succeeded/failed run.
   Expect: `ErrorMessage` banner with `CANCEL_INVALID_STATE`, resolution lists valid states.

6. **Schedule — SCHEDULE_CONFLICT**: Create a second schedule on a workflow that already has one.
   Expect: `application/problem+json` with `SCHEDULE_CONFLICT` in DevTools response.

7. **Schedule — INVALID_TIMEZONE**: POST a schedule preview with invalid timezone.
   Expect: canonical 422 `INVALID_TIMEZONE` in DevTools.

Log correlation: API pod logs should contain canonical lines for each:
```
Canonical API error code=<CODE> status=<N> route=<route> trace_id=<id>
```

## Files Changed
- `services/api/error_registry.py` (7 new codes)
- `services/api/routes_runs.py` (5 branches migrated)
- `services/api/routes_workflows.py` (5 branches migrated)
- `services/ui/src/lib/api-errors.ts` (7 new i18n keys)
- `services/ui/src/i18n/en.json` + `vi.json` (7 new keys each)
- `services/ui/src/pages-next/RunNew.tsx` (persistent error banner)
- `services/ui/src/pages-next/RunDetail.tsx` (persistent error banner)
- `services/ui/src/pages-next/Sessions.tsx` (formatApiError migration)
- `services/tests/test_error_contract_slice3.py` (new)
