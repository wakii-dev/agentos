# Structured Error Contract - Slice 1 Handoff

> Plan/spec: `docs/specs/structured-error-contract-vertical-migration.html`
> Working log: `docs/reports/slice-1-ui-acceptance-findings.md`
> Date: 2026-07-19
> Status: implementation and deployed manual evidence complete; Gate S1 awaits the owner's explicit sign-off before Slice 2 begins.

## Read First

1. Read every file in `.kiro/steering/` and follow it without exception.
2. Read the plan/spec above, especially R-01 through R-16, Slice 1, Slice 2,
   Verification, and Reviewer Log Passes 5-7.
3. Do not deploy. The owner alone deploys and performs manual UI acceptance.
4. Do not start Slice 2 until the owner explicitly confirms Gate S1 acceptance
   and authorizes progression.
5. Preserve unrelated worktree changes. The Slice 1 candidate is staged but has
   not been committed by Codex.

## Objective

Establish the first production-reachable vertical proof of the structured error
contract. A user must see what failed, where it failed, the task being performed,
what to do next, and a safe reference/trace code. The proof uses the active
TeamCreation schedule editor, not the retired Builder UI.

## Slice 0 State

Slice 0 is complete and previously committed:

```text
34a38df chore(error-contract): [S0] inventory legacy errors and freeze v1 baseline
```

It delivered the frozen contract, registry/taxonomy, static inventory, baseline,
CI/pre-commit guard, and reports. Do not regenerate the baseline from the current
tree; it intentionally represents historical Slice 0 state.

## Slice 1 Delivered

### Shared foundation

- RFC 9457-compatible Pydantic problem model and canonical global handlers.
- Registry-governed `AppException`, canonical route markers, safe details,
  location/context/resolution, trace IDs, low-cardinality metrics, and safe
  malformed/legacy fallback behavior.
- Shared frontend normalizer, presenter, telemetry, `ErrorMessage`, and Hybrid
  EN/VI text handling.

### Active UI proof

The original `ScheduleSection` proof was only rendered by `BuilderCanvas`, while
`/builder` and `/builder/:templateId` redirect to `/teams`. This made the proof
unreachable despite component tests passing.

The active owner is now:

```text
services/ui/src/pages-next/teamCreation/ScheduleEditor.tsx
```

For an invalid natural-language schedule, for example `trời đẹp nhỉ`, the active
TeamCreation editor now:

- receives canonical `INVALID_SCHEDULE` with HTTP 422 and
  `application/problem+json`;
- keeps a persistent shared error message visible;
- shows configuration/step/task, error, text-only resolution, and Trace ID;
- sets `aria-invalid` and `aria-describedby` on the owner input;
- clears the visible error as the user edits the input;
- preserves existing valid schedule and manual-mode behavior.

### Trace correlation correction

Canonical errors now emit one redacted API log record containing only stable code,
status, normalized route, and trace ID. Do not add user schedule text, raw response
detail, SQL, secret, or resource-sensitive data to this log.

### Temporal false-success correction

Finding: manual -> automatic schedule creation sent unsupported keyword
`paused=False` to `temporalio.client.Client.create_schedule`. The old reconciliation
function swallowed the resulting exception, then reported HTTP 200 and UI success.

Fix:

- `paused` now belongs to shared `ScheduleState(paused=...)` in
  `services/runtime/temporal_schedule.py`.
- All affected schedule creation paths use the shared builder.
- Enabling auto mode fails loud with canonical, retryable
  `DEPENDENCY_UNAVAILABLE` if Temporal reconciliation fails, before DB/UI success.
- Disabling remains best-effort by intentional product behavior.

Local SDK inspection found Temporal Python SDK `1.29.0` and confirmed
`Client.create_schedule(id, schedule, ...)` has no `paused` keyword. Requirements
pin `temporalio==1.30`; inspect the installed deployment SDK before future API
changes and retain/update TD-0042 as applicable.

## Deployed Manual Evidence

Owner deployed API after the corrections and tested session:

```text
team session: ts_26bf3cbd75c2
workflow:     wf_220a51e06ab8
```

Verified:

- Invalid schedule returned 422 with a UI trace ID (redacted from committed
  documentation).
- The API log contained the exact trace ID, `INVALID_SCHEDULE`, status 422, and
  normalized route `/workflows/{wf_id}/schedule`.
- UI displayed automatic mode and next run `2026-07-20T04:00:00+07:00`.
- DB recorded cron `0 4 * * *`, timezone `Asia/Ho_Chi_Minh`, `enabled=true`, and
  `schedule_mode=auto`.
- Temporal schedule exists, is not paused, has timezone `Asia/Ho_Chi_Minh`, and
  normalizes the cron to daily hour 4. Its next action
  `2026-07-19 21:00:00+00:00` equals `2026-07-20 04:00:00+07:00`.
- Temporal action targets `ScheduledRunWorkflow` for this workflow.
- No `unexpected keyword argument 'paused'` warning appeared after redeploy.

Do not treat a UI 200 alone as schedule proof. For auto scheduling, verify UI, DB,
Temporal existence, and the Temporal next action when investigating a regression.

## Automated Verification

Passed during Slice 1:

```text
Backend contract/timezone focused suite: 26 passed
Temporal creation persistence regression: 1 passed
Invalid natural-language schedule route regression: 1 passed
Frontend parser/presenter/editor focused suite: 13 passed
TypeScript: pass
Targeted ESLint: pass
Ruff: pass
Token guard: pass
Production UI build: pass
Error-contract baseline guard: pass
Staged pre-commit: pass
```

Known test-harness caveat:

- Running multiple tests in `services/tests/test_teams_schedule_mode_e2e.py` in
  one invocation can fail after an earlier test with missing PostgreSQL relation
  `workflows`. Relevant tests pass independently. This is a pre-existing PG fixture
  isolation issue, not a Slice 1 product regression. It is documented in the
  working log; do not silently ignore it if test-harness work is in scope later.

Known non-blocking quality debt:

- `services/api/routes_workflows.py` is over the 400-LOC route-file budget and
  produces a pre-commit warning. TD-0041 already tracks it.
- Repo-wide `npm run check:fe` remains above its warning budget due to pre-existing
  warnings. Diff-scoped ESLint is clean; TD-0043 tracks this.

## Files Most Relevant to Slice 1

```text
services/api/error_models.py
services/api/error_registry.py
services/api/errors.py
services/api/error_handlers.py
services/api/routes_workflows.py
services/runtime/temporal_schedule.py
services/ui/src/lib/api-errors.ts
services/ui/src/components/composite/ErrorMessage.tsx
services/ui/src/pages-next/TeamCreation.tsx
services/ui/src/pages-next/teamCreation/ScheduleEditor.tsx
services/tests/test_error_contract_foundation.py
services/tests/test_schedule_timezone.py
services/tests/test_teams_schedule_mode_e2e.py
services/ui/src/__tests__/ScheduleEditor.test.tsx
docs/reports/slice-1-ui-acceptance-findings.md
```

## Current Git State

- All Slice 1 candidate changes and this handoff are staged.
- Nothing has been committed by Codex after Slice 0.
- Do not unstage/revert other staged files without owner instruction.
- Before committing, rerun the repo hook with Git Bash on this Windows host:

```powershell
& 'C:\Program Files\Git\bin\bash.exe' -lc 'export PATH=/usr/bin:/bin:$PATH; .githooks/pre-commit'
```

Suggested Slice 1 commit subject:

```text
feat(error-contract): [S1] ship active schedule error proof
```

## Next Action

Wait for the owner to say one of the following:

- Gate S1 accepted / allow Slice 2: then begin Slice 2 only after rereading the
  spec and completing its error matrix before implementation.
- Report a UI/runtime bug: append evidence to the working log, diagnose first, and
  change code only with authorization.
- Request a commit: inspect staged diff, rerun pre-commit, then commit the staged
  candidate. Do not deploy.
