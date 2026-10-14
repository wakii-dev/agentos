# Slice 1 UI Acceptance Findings

## Purpose

Working log for Gate S1 manual UI acceptance. Record all findings first, then
implement fixes together only after the owner explicitly approves the fix pass.

Constraints:

- The owner deploys and performs manual UI acceptance.
- Codex must not deploy.
- Do not change implementation while the test pass is in progress.
- Gate S1 remains open until the owner accepts the deployed UI behavior.

## Test environment

- Date: 2026-07-19
- Team session: `ts_26bf3cbd75c2`
- Workflow: `wf_220a51e06ab8`
- Deployment: owner-managed local kind environment

## TC-S1-UI-01: Invalid schedule from the team completion screen

### User path

1. Complete team creation and reach the success card.
2. Select automatic scheduled execution.
3. Open **Edit schedule**.
4. Enter the natural-language value `trời đẹp thế`.
5. Save the schedule.

### Observed result

- UI shows a transient error toast:
  `Lịch chạy không hợp lệ. Vui lòng nhập rõ thời gian (vd. 'mỗi ngày lúc 8h').`
- The message has no trace ID.
- The field is not linked to a persistent structured error message.
- DevTools request payload contains:

```json
{
  "schedule_mode": "auto",
  "schedule": "trời đẹp thế",
  "default_inputs": {}
}
```

### Runtime trace evidence

API access logs contain two matching requests:

```text
PUT /workflows/wf_220a51e06ab8/schedule -> 422 Unprocessable Entity
PUT /workflows/wf_220a51e06ab8/schedule -> 422 Unprocessable Entity
```

The request reached the expected workflow and was rejected as invalid input. No
unexpected exception was observed.

### Root cause

The live team-completion surface sends the natural-language `schedule` field.
`update_schedule()` parses it with `parse_schedule()` and raises the legacy shape
when parsing fails:

```python
raise HTTPException(422, {"error": "INVALID_SCHEDULE"})
```

The frontend catches that legacy response in `TeamCreation.handleSaveSchedule()`
and renders it through `formatApiError()` as a toast. This branch therefore does
not produce the canonical problem payload, trace ID, location, context, or
resolution metadata introduced by Slice 1.

The Slice 1 proof migrated only the sibling `cron_expression` validation branch,
which raises `INVALID_CRON_EXPRESSION` through `_invalid_schedule_error()`.

### Acceptance verdict

- Invalid data is rejected: **PASS**
- HTTP status is 422: **PASS**
- User receives a basic explanation: **PASS**
- Canonical structured error contract: **FAIL**
- Persistent what/where/fix presentation: **FAIL**
- Trace ID visible to the user: **FAIL**
- Gate S1 proof reachable from the production UI: **FAIL**

### Integration-surface finding

`ScheduleSection`, the owning UI component used by the Slice 1 proof, is rendered
only by `BuilderCanvas`. The application has retired `/builder` and
`/builder/:templateId`; both routes redirect to `/teams`. No other active route
renders `ScheduleSection`.

Consequently, the automated component test passes against an unreachable UI
surface. A user cannot execute the intended Slice 1 proof through the deployed
application. The original manual-test guidance was therefore incorrect; the user
did not test the wrong place.

## Proposed fix for the consolidated fix pass

Preferred vertical correction:

1. Make the active team-completion schedule editor the Slice 1 owning surface.
2. Migrate the natural-language parse failure from legacy `INVALID_SCHEDULE` to a
   registered canonical expected error. Preserve the current 422 behavior and
   schedule parsing rules.
3. Include safe `location`, `context`, and text-only `resolution` metadata for the
   schedule field and the schedule-configuration task.
4. Normalize the response through the shared `normalizeApiError()` path and render
   it with the shared `ErrorMessage` presenter instead of `formatApiError()` plus a
   transient toast.
5. Link the natural-language schedule input to the persistent error using
   `aria-invalid` and `aria-describedby`.
6. Display the trace ID from the canonical payload.
7. Add an owning integration test through `ScheduleEditor` or the relevant
   `TeamCreation` flow, covering backend payload -> typed client -> presenter ->
   visible message.
8. Retain success-flow behavior for valid natural-language schedules and manual
   mode.
9. Decide whether the unreachable `ScheduleSection` proof should be removed or
   retained for a future reachable owner; do not count it as Gate S1 UI evidence.

### DRY requirements for the fix

- Reuse the shared backend registry, `AppException`, handlers, normalizer,
  presenter, and `ErrorMessage` component.
- Do not add a TeamCreation-specific error parser or presenter.
- Reuse one schedule-error factory only where the semantic error code and
  resolution are genuinely the same; keep natural-language parse failure distinct
  from raw cron validation when user guidance differs.

## Status

- Finding recorded.
- Consolidated fix authorized on 2026-07-19 and implemented locally.
- The active TeamCreation schedule editor now owns the canonical error presentation.
- Automated verification is recorded before owner deployment and UI re-acceptance.
- Focused verification after the fix:
  - Backend contract foundation: `11 passed`.
  - Route-level invalid natural-language schedule regression: `1 passed`.
  - Existing valid natural-language schedule update: passed when run independently.
  - Frontend parser/presenter/editor: `13 passed` across 3 test files.
  - TypeScript, targeted ESLint, and Ruff: passed.
- PG harness note: running multiple schedule-mode route tests in one invocation can
  fail after the first test because the next fixture reports PostgreSQL relation
  `workflows` missing. Each relevant test passes independently. This is test DB
  isolation/setup behavior, not a failure in the schedule error branch.
- Further test findings must be appended to this file before the consolidated fix
  pass.
- Deployment and manual UI re-acceptance remain owner-controlled.

## TC-S1-UI-01 retest after active-surface correction

### Evidence

- Session: `ts_26bf3cbd75c2`
- Workflow: `wf_220a51e06ab8`
- UI reference code: `e991ade1a1cc40e5b3faf8d4615d3960`
- API access log: `PUT /workflows/wf_220a51e06ab8/schedule -> 422`

### UI verdict

- Persistent message on the active TeamCreation schedule editor: **PASS**
- What/where/fix text: **PASS**
- Trace/reference ID displayed: **PASS**
- Owning field remains available for correction: **PASS**

### Finding F-02: response trace ID is not searchable in API logs

The reference code displayed by the UI does not appear in the API pod logs for
the expected-error request. The access log confirms the matching workflow and
422 response, but support cannot search the displayed code to find that request.
This leaves the response-to-log correlation acceptance criterion incomplete.

Proposed consolidated fix: emit one structured, redacted log record for canonical
expected errors containing stable code, status, normalized route and trace ID. Do
not log user-entered schedule text, response detail or resource-sensitive data.

Resolution status: **fixed locally, deployment verification pending**. The shared
canonical handler now emits the stable code, status, normalized route and trace ID.
A regression test verifies the response trace is searchable and user detail is not
logged.

### Finding F-03: valid update reports success after Temporal reconciliation fails

The later valid schedule request returned HTTP 200, while the API log recorded:

```text
Temporal reconcile for schedule wfs_f8b476ddb2c7 failed (mode change):
Client.create_schedule() got an unexpected keyword argument 'paused'
```

The current reconciliation function catches the Temporal exception and continues,
so the UI can report a successful automatic schedule even when the runtime
schedule was not created. This is separate from the structured-error presentation
change and may cause a schedule that looks active but never fires.

Proposed consolidated fix: verify the installed Temporal client signature, call
the supported API shape, and fail loud before reporting success when an auto
schedule cannot be created. Add a regression test proving both database state and
Temporal schedule existence agree. Do not change this runtime behavior until the
owner explicitly approves the additional fix.

Resolution status: **fixed locally, deployment verification pending**. Temporal
SDK 1.29 exposes pause state through `ScheduleState(paused=...)`; `paused` is not a
`Client.create_schedule()` keyword. The shared schedule builder now owns initial
pause state, every creation call uses that builder, and enabling an automatic
schedule raises canonical `DEPENDENCY_UNAVAILABLE` instead of returning success
when reconciliation fails. Focused verification: `26 passed` plus two isolated
route regressions (`1 passed` each).

### Deployment re-acceptance evidence

After API redeploy, session `ts_26bf3cbd75c2` verified the correction on workflow
`wf_220a51e06ab8`:

- UI displays automatic mode and next run `2026-07-20T04:00:00+07:00`.
- Invalid natural-language input returned 422 with a reference code (redacted
  from committed documentation).
- API log contains the same redacted trace ID, canonical code `INVALID_SCHEDULE`, status 422
  and normalized route `/workflows/{wf_id}/schedule`.
- Database records `0 4 * * *`, `Asia/Ho_Chi_Minh`, `enabled=true`, `mode=auto`.
- Temporal records the same timezone, is not paused, normalizes the cron to a daily
  calendar hour of 4, and reports next action `2026-07-19 21:00:00+00:00`, which is
  `2026-07-20 04:00:00+07:00`.
- Temporal schedule action targets `ScheduledRunWorkflow` with workflow
  `wf_220a51e06ab8`.

No `unexpected keyword argument 'paused'` warning appeared after redeploy.
