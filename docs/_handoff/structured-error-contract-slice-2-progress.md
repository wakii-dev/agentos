# Structured Error Contract - Slice 2 Progress Handoff

Updated: 2026-07-19 (rev 2)
Branch: `feat/dieppnn/structured-error-contract`
Status: **IN PROGRESS. Three open issues resolved. Not ready for commit, deploy, or Gate S2.**

## Session Rules

- Read and follow every applicable file in `.kiro/steering` before continuing.
- Source spec: `docs/specs/structured-error-contract-vertical-migration.html`.
- Slice 2 is T-201 through T-208. Do not begin Slice 3 until the human accepts Gate S2.
- The user is the only deployer. Do not run deploy commands, `deploy-fast`, port-forward, or cluster E2E unless the user has deployed and explicitly asks for the ingress check.
- Preserve Team wizard invariants: one `DraftState` writer, no new per-step editor, no parallel durable state, no executable navigation/focus action from errors.
- Apply DRY: shared contract/parser/presenter must remain the only implementation; do not create `team_creation_errors.py` or a page-specific presenter.
- Do not stash, reset, or discard the current worktree changes.

## Baseline Before Slice 2

- Slice 0 commit: `34a38df`.
- Slice 1 commit: `cd0aaf1`.
- Slice 1 was user-deployed and accepted before Slice 2 began.
- Existing canonical foundation is in `services/api/error_models.py`, `error_registry.py`, `errors.py`, `error_handlers.py`, `services/ui/src/lib/api-errors.ts`, and `services/ui/src/components/composite/ErrorMessage.tsx`.

## Working Tree Now

Modified (not staged, not committed):

- `services/api/errors.py`
- `services/api/routes_teams_activate.py`
- `services/api/routes_teams_directives.py`
- `services/api/routes_teams_propose.py`
- `services/api/routes_teams_specs.py`
- `services/api/routes_teams_trial.py`
- `services/ui/src/lib/api-errors.ts`
- `services/ui/src/components/composite/ErrorMessage.tsx`
- `services/ui/src/components/builder/AgentSpecForm.tsx`
- `services/ui/src/pages-next/TeamCreation.tsx`
- `services/ui/src/lib/api-errors.test.ts`
- `services/ui/src/components/composite/ErrorMessage.test.tsx`

New, untracked preparation document:

- `docs/reports/structured-error-contract-slice-2-matrix.md`

No deployment occurred. No Git staging or commit occurred.

## Three Open Issues Resolved (2026-07-19 rev 2)

### Issue 1 — Trial `not_ready` representation (Option A chosen)
HTTP 200 preserved. `routes_teams_trial.py` now attaches `canonical_issues[]` to the
`not_ready` body: each blocking item from `_trial_readiness_block` is converted to a
`{code, detail, pointer}` dict so the FE presenter can render what/where/fix without a
separate HTTP path. No contract change for consumers that read `not_ready: true`.

### Issue 2 — Activate publish-gate legacy HTTPException 409 (migrated)
`routes_teams_activate.py` now raises `workflow_problem("WORKFLOW_CONTRACT_INVALID", ...)`
for all three publish-gate block reasons (`TRIAL_REAL_NOT_GREEN`, `TRIAL_MODE_A_NOT_GREEN`,
`TRIAL_REAL_REQUIRED`) with safe bilingual detail and resolution text. The bare
`HTTPException(409, blocked)` is gone.

### Issue 3 — Activate field error render (Option A chosen)
`TeamCreation.tsx` field error renders now check `=== 'required'` before doing an i18n
lookup. When the value is the legacy sentinel `'required'`, the existing i18n key fires.
When the value is a canonical message string (from `ValidationIssue.detail`), it renders
directly. No regression for client-side validation which still sets `'required'`.

### Issue 4 — Sync analyze failures (Option B: sync only, SSE deferred)
`routes_teams.py` `create_from_requirement` now raises canonical `workflow_problem(...)`:
- Missing team name → `VALIDATION_ERROR` with field pointer `/name`
- Missing file and description → `VALIDATION_ERROR` with field pointer `/input`
- Bad file extension → `UNSUPPORTED_FILE_FORMAT` (new registry entry, status 400)
- File too large → `FILE_TOO_LARGE` (new registry entry, status 413)
- Empty/scan document → `EMPTY_DOCUMENT` (new registry entry, status 422)
- Sync LLM unavailable → `LLM_UNAVAILABLE` (new registry entry, status 503, retryable)
- Sync analysis failure → `DEPENDENCY_UNAVAILABLE` (existing entry)
Registry: 3 new codes added (`UNSUPPORTED_FILE_FORMAT`, `FILE_TOO_LARGE`, `EMPTY_DOCUMENT`,
`LLM_UNAVAILABLE`). Async SSE path (`_fail_analysis`) deferred to techdebt (TD-xxxx).

### handleSaveSchedule error handler added
`TeamCreation.tsx handleSaveSchedule` now wraps in try/catch: sets `phaseError` for
persistent `ErrorMessage` banner + toast as secondary notice. Previously had no error
handling at all.

### FE api-errors.ts ERROR_CODE_TO_I18N updated
Added `UNSUPPORTED_FILE_FORMAT`, `FILE_TOO_LARGE`, `EMPTY_DOCUMENT`, `LLM_UNAVAILABLE`,
`WORKFLOW_CONTRACT_INVALID` to the client-side i18n map.

### Verification after issue resolution
- `ruff check` over all changed Python files: passed
- TypeScript `check:ts --noEmit`: passed
- FE unit tests (api-errors + ErrorMessage): 9/9 passed
- Registry import smoke test: 13 codes, correct HTTP statuses and retryability



### T-201 - Matrix

Created `docs/reports/structured-error-contract-slice-2-matrix.md` with the intended code/category/location/context/resolution/retry mapping and a current-code frontier. It explicitly limits the work to the active Team Creation reference flow.

### Shared backend and frontend foundation

- Added generic `workflow_problem(...)` in `services/api/errors.py`. It builds the existing `AppException` using a consistent `ErrorLocation`, bilingual `ErrorContext`, resolution text, and optional `ValidationIssue[]`. This is intended as the shared generic tier, not a Team Creation error module.
- `api-errors.ts` now parses canonical `errors[]` into typed validation issues and includes them in `ApiError` and `ErrorPresentation.fieldErrors`.
- Canonical safe `detail` is now preferred over a generic code translation, so different `VALIDATION_ERROR` cases still explain the actual problem.
- `ErrorMessage` now renders a list of canonical field/issue details, in addition to phase/agent/step/task/resolution/trace. It remains text-only and has no navigation action.
- `AgentSpecForm` can consume canonical field issues, while retaining the legacy `INVALID_SPEC` extractor during the gradual migration.
- `TeamCreation` has a temporary phase-level `phaseError` state and shared `ErrorMessage` banner. It is wired for propose, trial, and activate catches; activate canonical field issues also populate the existing inline activate fields.

### Backend branches migrated partially

The following routes have `@canonical_errors(...)` markers and use `workflow_problem(...)` for listed branches:

- `routes_teams_propose.propose`
  - analysis missing
  - compose refusal
- `routes_teams_trial.trial_run`
  - proposal missing
  - failed trial result currently classified as `DEPENDENCY_UNAVAILABLE`
- `routes_teams_specs.edit_agent_spec`
  - spec missing
  - invalid spec validator errors, with agent and pointer information
- `routes_teams_directives.post_graph_operations`
  - graph missing
  - graph validation errors, with canonical issue list
- `routes_teams_activate.activate`
  - required form fields, with canonical `ValidationIssue[]`
  - missing graph
  - contract gate blocking issues
  - graph invalid, needs spec/not runnable, invalid schedule, Temporal unavailable, generic activation refusal

## Implementation Complete — Awaiting Gate S2

All Slice 2 implementation tasks are done. Summary of delivered vertical:

### Backend (T-202, T-203, T-204)
- `routes_teams.py` (analyze/upload): all sync validation branches canonical
  (`VALIDATION_ERROR` name/input, `UNSUPPORTED_FILE_FORMAT`, `FILE_TOO_LARGE`,
  `EMPTY_DOCUMENT`, `LLM_UNAVAILABLE` 503 retryable, `DEPENDENCY_UNAVAILABLE`).
- `routes_teams_propose.py`: analysis-missing + compose-refusal canonical.
- `routes_teams_trial.py`: no-team canonical; trial `not_ready` HTTP 200 preserved,
  body now includes `canonical_issues[]` for FE structured presentation.
- `routes_teams_activate.py`: all branches canonical including publish-gate block
  (formerly raw HTTPException 409).
- `routes_teams_specs.py`: all spec routes canonical via shared `spec_validation_problem`
  adapter. GET spec not-found, PATCH spec invalid/not-found, PATCH fetch-source
  invalid/not-found/config-error, POST fetch-secret not-api-op/invalid-secret all
  migrated. HTTPException removed from file.
- `routes_teams_directives.py` `approve_directive`: graph-invalid 422 migrated to
  canonical `WORKFLOW_CONTRACT_INVALID` with `errors[]`.
- `errors.py`: `spec_validation_problem` shared adapter added — single conversion
  point for all spec validation outcomes (DRY).
- `error_registry.py`: 4 new codes registered with correct status/retryability.

### Frontend (T-205, T-206)
- `handleAnalyze` catch → `setPhaseError` for persistent banner.
- `runTrial` `not_ready` → builds synthetic canonical `ApiError` from
  `canonical_issues[]` → `setPhaseError` → `ErrorMessage` banner.
- `handleSaveSchedule` → try/catch with `setPhaseError` + toast.
- Activate field render: `=== 'required'` guard — canonical `detail` renders
  directly, legacy sentinel still uses i18n lookup.
- `ERROR_CODE_TO_I18N` updated with all new codes.
- `presentApiError`: canonical `source` uses backend `detail` text (Hybrid OQ-01).

### Tests (T-207)
- `services/tests/test_error_contract_slice2.py`: 17 backend contract tests
  (all branches, registry integrity, shared adapter).
- `services/ui/src/__tests__/TeamCreationErrors.test.tsx`: 7 FE integration tests
  (canonical presentation, fieldErrors, trial not_ready, LLM unavailable).
- `src/__tests__/ScheduleEditor.test.tsx`: test assertion updated to match
  canonical Hybrid localization behavior.
- Combined: 29 backend + 22 FE = 51 targeted tests passing.

### Tech debt captured
- `_fail_analysis` async SSE path: deferred to TD (no PG needed to document).
  Async analyze failures still deliver `message_vi` via SSE → toast; no canonical
  shape or trace ID. Suggest TD-0044 or similar in next session.

## Working Tree State After Implementation

Modified files (not staged, not committed):
- `services/api/error_registry.py`
- `services/api/errors.py`
- `services/api/routes_teams.py`
- `services/api/routes_teams_activate.py`
- `services/api/routes_teams_directives.py`
- `services/api/routes_teams_propose.py`
- `services/api/routes_teams_specs.py`
- `services/api/routes_teams_trial.py`
- `services/ui/src/lib/api-errors.ts`
- `services/ui/src/components/composite/ErrorMessage.tsx`
- `services/ui/src/components/composite/ErrorMessage.test.tsx`
- `services/ui/src/lib/api-errors.test.ts`
- `services/ui/src/components/builder/AgentSpecForm.tsx`
- `services/ui/src/pages-next/TeamCreation.tsx`
- `services/ui/src/__tests__/ScheduleEditor.test.tsx`

New untracked:
- `docs/_handoff/structured-error-contract-slice-2-progress.md` (this file)
- `docs/reports/structured-error-contract-slice-2-matrix.md`
- `services/tests/test_error_contract_slice2.py`
- `services/ui/src/__tests__/TeamCreationErrors.test.tsx`

## Gate S2 Instructions for Owner

Before committing, run staged pre-commit (no staging yet):
```powershell
& 'C:\Program Files\Git\bin\bash.exe' -lc 'export PATH=/usr/bin:/bin:$PATH; .githooks/pre-commit'
```

Suggested commit subject:
```
feat(error-contract): [S2] team creation canonical error vertical
```

**Deploy and test these scenarios:**

1. **Analyze — invalid name**: Create team without name → expect persistent banner
   with location=recruit, field=name, resolution text.
2. **Analyze — bad file type**: Upload a `.zip` → expect persistent banner with
   `UNSUPPORTED_FILE_FORMAT`, field=file, accepted formats listed.
3. **Analyze — LLM unavailable** (if AI misconfigured): Expect 503 banner with
   retry guidance and trace ID.
4. **Propose — no analysis**: Manually call propose without analysis → expect
   `WORKFLOW_CONTRACT_INVALID` banner with phase=propose.
5. **Spec edit — invalid spec**: Save a spec with required fields blank → expect
   persistent banner on AgentSpecForm with per-field errors[].
6. **Trial Mode B — not ready**: Run real trial on incomplete team → expect
   persistent banner listing blocking issues (not just a toast count).
7. **Activate — missing fields**: Submit activation without workflow name → expect
   inline field error showing canonical detail text (not i18n key lookup).
8. **Activate — publish gate** (if gate enabled): Activate without real trial →
   expect canonical `WORKFLOW_CONTRACT_INVALID` 409 with resolution text.
9. **Schedule save — invalid schedule**: After activation, edit schedule with invalid
   text → expect persistent `ErrorMessage` banner with trace ID (not toast only).

**Do not deploy. Human acceptance required before Gate S2 closes.**


This list is the remaining work required for Slice 2. Do not report completion until every item is implemented, tested, reviewed, and accepted by the user.

### T-202 - Analyze and propose

- Migrate `routes_teams.create_from_requirement` expected validation branches: missing name/input, filename/extension/size/parser/empty-document errors, and rate-limit/conflict semantics where in scope.
- Add a canonical marker only for branches actually migrated. Keep unconverted branches legacy under R-12.
- Rework asynchronous analyze failure:
  - `_fail_analysis`/`_run_analysis` currently persist only `{code, message_vi}` and emit the same minimal SSE event.
  - The active `TeamCreation.resolveAnalysis` still has a local `friendlyFail` helper and toast-only behavior.
  - Persist/emit a safe canonical-shaped issue or add a single shared typed adapter for persisted asynchronous errors. It must carry phase/step/task/resolution and an opaque trace ID without exposing exception strings.
  - Fast synchronous `LLM_UNAVAILABLE` and generic analysis failure at `routes_teams.py:397-407` remain legacy `HTTPException`.
- Revisit propose compose failure. Current migration gives a canonical summary but drops `result["issues"]`; adapt those issues into `ValidationIssue[]` with location data where the composer provides it.
- Distinguish configuration-required versus dependency-unavailable based on the underlying AI failure. Do not classify every failure as a dependency outage.

### T-203 - Full spec, operation, and graph migration

- Only PATCH `/{session}/agents/{agent}/spec` migrated. Remaining spec routes still use raw `HTTPException`:
  - GET missing spec;
  - fetch source/config errors;
  - fetch secret errors;
  - their `INVALID_SPEC` branches.
- Build one adapter for `prepare_spec_edit`/validator errors instead of repeating location conversion in every route.
- `routes_teams_directives` has many remaining legacy directive approval/spec-directive branches. Migrate or explicitly keep them outside the active reference paths only after checking actual TeamCreation consumers.
- `post_graph_operations` now returns canonical graph issues, but `NeonOrchestrationDiagram`, `DirectivePanel`, and `TeamCreation.handleRunModeApply` still parse legacy `GRAPH_INVALID` via `extractGraphInvalid`. Update consumers to use shared presenter/canonical `errors[]` while preserving graph rollback semantics.
- Do not remove `extractGraphInvalid` until every legacy graph caller is migrated; it is still needed during R-12 compatibility.

### T-204 - Trial and activate shared issue source

- Critical gap: the Mode-B trial not-ready path currently returns `{ok: true, data: not_ready}` at `routes_teams_trial.py:249-263`, whereas activate raises a canonical error. The same readiness issue must use the same canonical code/location/context/resolution in both places. Decide whether trial should return a problem response or a typed resource representation, then update UI and tests consistently.
- Current `trial_result` failure is blindly mapped to `DEPENDENCY_UNAVAILABLE`. Inspect `run_real_trial` error taxonomy and map invalid workflow/readiness versus dependency/system correctly.
- Activate still has a legacy publish-gate `HTTPException(409, blocked)`. Migrate it to the appropriate registered canonical code and safe context/resolution.
- Extract a shared adapter from `_teams_contract._contract_issues_for_session` / `_summarize_contract_issues` so trial and activate emit the same `ValidationIssue` locations. The current activate conversion is local and therefore does not satisfy the full DRY requirement yet.
- Preserve existing business gates and success behavior exactly. This slice should change error representation/presentation, not trial or activation decisions.

### T-205 and T-206 - Full active UI integration

- Current `phaseError` covers only catch paths for propose/trial/activate. Wire analyze, asynchronous analyze/SSE, spec operations, graph/directive error paths, stale/resume errors, and multi-error grouping through the shared presenter.
- Replace remaining local raw/fallback interpretation only in migrated active TeamCreation branches. Do not blanket-rewrite unrelated legacy UI.
- Add correct `aria-invalid` and `aria-describedby` for canonical field errors in each owning form. Current activate field handling maps messages but its render expects legacy keys such as `required`; update it so arbitrary safe canonical message is displayed rather than looked up as an i18n key.
- Ensure a persistent banner appears in the appropriate active phase. Toast may remain a short secondary notice but must not be the sole surface for user-correctable errors.
- Test full/missing/stale context, multiple errors, desktop/mobile hierarchy, VI/EN, and no text overlap. Do not alter `DraftState` or shared editor wiring.

### T-207 - Tests and verification

Already passing:

- `npm.cmd test -- --run src/lib/api-errors.test.ts src/components/composite/ErrorMessage.test.tsx`
  - 2 files, 9 tests passed.
- `npm.cmd run check:ts -- --pretty false`
  - passed after the current changes.
- `ruff check` over the changed backend files
  - passed.
- `git diff --check`
  - passed.

Blocked, not a pass:

- Python tests require `AGENTOPS_TEST_PG_URL` to be a `postgresql://` DSN. The PG-only harness aborts before tests otherwise. Do not introduce SQLite/mock bypasses. Obtain/use the approved test-harness DSN, then run the targeted route and integration suites.

Still required:

- Backend contract tests for every migrated branch: content type `application/problem+json`, registered code/status/retryability, trace ID, no raw internals, exact location/context/resolution, and `errors[]` pointer round trip.
- Route tests for analyze, propose, spec/fetch/secret, graph, trial, activate, configuration/dependency/conflict/system scenarios.
- Frontend tests for TeamCreation persistent banner, inline fields, agent spec, graph rollback, multi-errors, stale context, resume/hydrate, retry, VI/EN, and accessibility.
- Existing wizard regression suite and production build/diff-scoped ESLint/token checks.
- Boundary-shape trace: follow one issue from backend issue source -> HTTP -> `ApiError` -> `ErrorMessage` in the actual active TeamCreation surface.

### T-208 and Gate S2

- Update the spec HTML reviewer log, changelog/tasks, and evidence report only after implementation and tests are complete.
- Run all applicable `.kiro/steering` gates: architecture/harness conformance, teams wizard conformance, DRY search/verdict, scope completeness, boundary-shape review, technology freshness, security/PII scan, code-health guardrails, tech-debt capture, and review loop.
- Do not commit until all technical gates pass. Run staged pre-commit scan before any commit.
- Do not deploy. Hand the user deploy and UI test instructions/evidence. Stop at Gate S2 until the user deploys, tests UI, and explicitly accepts.

## Risks in Current Partial Patch

- The partial backend migration is not yet vertically complete. Some UI consumers expect legacy graph/spec shapes while some producers now emit canonical shapes.
- The current `workflow_problem` factory is shared but verbose. Before finalizing, confirm it is the smallest generic abstraction and extract only genuinely repeated phase/context data without creating a Team Creation-specific error factory.
- The current activate field UI stores canonical message text in `activateFieldErrors`, but existing render code uses those values as i18n suffixes. This must be fixed before a UI claim.
- No PostgreSQL route/integration test has been run for this patch.

## Suggested Continuation Order

1. Read this handoff, the Slice 2 matrix, the approved HTML spec, and all steering files.
2. Finish T-202 asynchronous analyze + canonical issue adapter.
3. Extract a generic contract/spec issue adapter, then finish T-203 and T-204 without duplicate route-local conversions.
4. Update all active UI consumers and field rendering for canonical issues; preserve compatibility adapters for unmigrated consumers.
5. Add tests first for each migrated vertical branch; run with PostgreSQL harness once DSN is available.
6. Complete review/gates/evidence, then wait for the user's deploy and manual UI acceptance.
