# Agent Browser Recording Phase B+C — Execution Prompt

> Auto-generated from plan: `docs/plans/agent-browser-recording-plan.html`
> Phase A handoff: `docs/_handoff/agent-browser-recording-done.md`
> Stages: 4 | Total deliverables: 6 (D4, D5, D8, D9, D7, D10)

## TASK

Implement Phase B (production-ready: step editor, smart detection, failure recovery, versioning) + Phase C (OTP/human-in-loop platform primitive, multi-tab recording/replay) for Agent Browser Recording feature.

## WORKING DIR

`/path/to/workspace`

## CONTEXT (≤ 5 dòng)

- Phase A done: recording_engine.py (208 LoC), replay_engine.py (~210 LoC), _schemas.py, agent_recordings table (id/agent_id/tenant_id/version/recorded_steps/recorded_at/recorded_by/status/test_result/parent_recording_id), RecordingStudio.tsx + RecordingReview.tsx, 6 API endpoints + WS stream
- DB already has `parent_recording_id` FK self-ref + `version` column + UNIQUE(agent_id, version) — versioning schema ready
- Replay engine already raises `SelectorNotFound` with screenshot_url + writes to agent_invocations — failure path exists
- UI uses @tanstack/react-query v5, react-router-dom v6, lucide-react, sonner, react-intl, semantic design tokens
- Human Inbox currently only supports approval signal bus key `approval:{id}` — needs generic `task:{id}` primitive for OTP/human-in-loop

## CONSTRAINTS

- Postgres only. Migrations idempotent (`IF NOT EXISTS`).
- Vietnamese-first UI (i18n via vi.json/en.json, no hardcoded strings)
- All endpoints register WITHOUT `/api/` prefix (ingress strips it)
- Tenant isolation: every query filters by tenant from JWT claim
- Backward compatible: existing recordings + replay must still work
- FE: semantic design tokens only (no raw Tailwind palette), `useNavigate()` for routing, api methods in `lib/api.ts`
- Drag-reorder: use `@dnd-kit/react` (latest — `useSortable` hook with `id` + `index`)
- Multi-tab: use Playwright `context.on("page")` + `context.expect_page()` (v1.58+)
- State preservation: use `context.storage_state(indexed_db=True)` for pause/resume

## EXECUTION — 4-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Step Editor + Smart Detection (D4, D5)

**Sub-agents**: 2 parallel

- Agent 1 (frontend engineer): **D4 — Step Editor UI**
- Agent 2 (backend engineer): **D5 — Smart Detection Engine**

**Context7 validation** (mỗi agent tự chạy trước khi code):
- Agent 1: `resolve-library-id` + `query-docs` cho `@dnd-kit/react` (useSortable, latest API), `@tanstack/react-query` v5 (mutation patterns)
- Agent 2: `resolve-library-id` + `query-docs` cho `playwright` (page.on('download') event shape, locator patterns)

**SDD**: Ghi design decisions vào `docs/design/agent-browser-recording-phase-bc.html` (Apple 2026 style, inline CSS, light/dark) — section "Stage 1: Step Editor + Smart Detection"

**Key files to read** (agent tự đọc, không paste vào prompt):
- `services/ui/src/pages-next/builder/RecordingReview.tsx` (current review page — D4 extends this)
- `services/ui/src/lib/api.ts` (add new methods)
- `services/ui/src/types/api.ts` (Recording, RecordingStep types)
- `services/ui/src/i18n/vi.json` + `en.json`
- `services/runtime/recording_engine.py` (step capture — D5 analyzes output)
- `services/runtime/agent_types/_schemas.py` (step schema — D5 adds tags)
- `services/api/app.py` (recording endpoints — add PUT for step edit)

**Implementation tasks**:

**Agent 1 — D4 Step Editor UI**:
1. New page `StepEditor.tsx` (or extend RecordingReview with edit mode):
   - Sortable list of steps using `@dnd-kit/react` `useSortable` hook (id=step.seq, index)
   - Each step row: editable selector (inline edit), dynamic param toggle (checkbox → wraps value in `{{runtime.X}}`), delete button, wait condition dropdown
   - Drag handle for reorder → on drop, renumber `seq` values
   - "Login phase boundary" marker — draggable separator line between steps; steps above = login phase (session_phase_end)
   - Save button → `PUT /v1/agents/{id}/recordings/{rid}` with updated `recorded_steps` + `session_phase_end`
   - Cancel → discard changes, return to review
2. Add `api.recordingUpdate(agentId, recordingId, body)` method in `lib/api.ts`
3. Add route `/builder/agents/:agentId/recordings/:recordingId/edit` → StepEditor
4. Add "Chỉnh sửa" button on RecordingReview page → navigates to editor
5. i18n: all strings via `intl.formatMessage`, keys in `step_editor.*` namespace
6. Vitest: StepEditor.test.tsx — mock API, verify reorder updates seq, verify delete removes step

**Agent 2 — D5 Smart Detection Engine**:
1. New module `services/runtime/smart_detection.py`:
   - Function `detect_phases(steps: list[dict]) -> list[dict]` — returns steps with added `tags` field
   - Detection rules:
     - **Login boundary**: first `navigate` after an `input[sensitive=true]` step → insert `__login_phase_end` marker at that seq
     - **OTP step**: `input` with `sensitive=true` AND selector contains "otp"/"mã"/"pin"/"code" (case-insensitive) → tag `otp`
     - **Download step**: action=`download` → tag `download` (already explicit, but also detect click on elements with text matching "xuất"/"export"/"tải"/"download" → tag `likely_download`)
     - **Date field**: `input` where value matches date pattern (`\d{1,2}[/-]\d{1,2}[/-]\d{2,4}` or `\d{4}[/-]\d{2}[/-]\d{2}`) → tag `date_field`, set `dynamic=true`
   - Function `suggest_dynamic_params(steps: list[dict]) -> list[dict]` — for steps tagged `date_field`, suggest `{{runtime.report_date}}` replacement
2. Wire into recording stop flow: after `BrowserRecorder.stop()`, call `detect_phases(steps)` to auto-tag
3. Add API endpoint `POST /v1/agents/{id}/recordings/{rid}/detect` — re-run detection on existing recording (for manual trigger from UI)
4. Tests: `services/tests/test_smart_detection.py` — fixtures with login+OTP+date+download patterns, verify correct tags

**Exit gate**:
- [ ] Step Editor: user can reorder steps (drag), delete step, edit selector, mark dynamic param, set login boundary
- [ ] `PUT /v1/agents/{id}/recordings/{rid}` persists changes, re-validates schema
- [ ] Smart detection correctly tags: login boundary, OTP, date fields, download
- [ ] Detection runs automatically on recording stop
- [ ] All tests pass: `LLM_MOCK=1 pytest services/tests/ -x -q` + `cd services/ui && npx vitest run`
- [ ] Scope completeness: D4 + D5 fully wired (UI → API → engine)

**Handoff**: Ghi vào `docs/_handoff/agent-browser-recording-phase-bc-stage-1-done.md`:
- Files created/modified
- New API endpoint (PUT recording + POST detect)
- Step schema changes (tags field added)
- Test count delta
- Context7 versions verified

---

### Stage 2: Failure Recovery + Versioning (D8, D9)

**Reads**: `docs/_handoff/agent-browser-recording-phase-bc-stage-1-done.md`

**Assumes done** (không re-implement):
- Step Editor UI functional (D4)
- Smart detection engine exists (D5)
- `PUT /v1/agents/{id}/recordings/{rid}` endpoint exists

**Sub-agents**: 2 parallel

- Agent 1 (backend engineer): **D8 — Failure Recovery**
- Agent 2 (fullstack engineer): **D9 — Recording Versioning**

**Context7 validation**:
- Agent 1: verify OTel alerting patterns, audit_events table schema
- Agent 2: verify JSON diff libraries (Python `deepdiff` or `jsondiff` for step comparison)

**SDD**: Cùng file `docs/design/agent-browser-recording-phase-bc.html` — section "Stage 2: Failure Recovery + Versioning"

**Key files to read**:
- `services/runtime/replay_engine.py` (SelectorNotFound path — D8 extends)
- `services/runtime/observability.py` (span + metrics helpers)
- `services/api/app.py` (recording endpoints — D9 adds version list/rollback)
- `services/runtime/migrations/agent_recordings.py` (existing schema)
- `services/ui/src/pages-next/builder/RecordingReview.tsx` (D9 adds version selector)

**Implementation tasks**:

**Agent 1 — D8 Failure Recovery**:
1. Extend `replay_engine.py` — on `SelectorNotFound`:
   - Emit audit_event: `INSERT INTO audit_events (event_type, payload_json, ...) VALUES ('recording.failure.selector_not_found', {...})` with agent_id, recording_id, step_seq, screenshot_url
   - Emit SSE/bus event `recording:failure:{agent_id}` with payload for real-time UI notification
   - Set recording status to `needs_rerecord` (add to CHECK constraint via migration)
2. Add migration: `ALTER TABLE agent_recordings DROP CONSTRAINT ...; ADD CONSTRAINT ... CHECK (status IN ('draft','tested','active','archived','needs_rerecord'))` (idempotent pattern)
3. New API endpoint `POST /v1/agents/{id}/recordings/{rid}/rerecord`:
   - Creates new recording with `parent_recording_id = rid`, version = max(version) + 1
   - Returns new recording_id + starts browser session (same as /start but linked)
4. UI: on RecordingReview, if `status === 'needs_rerecord'`, show alert banner "Portal đã thay đổi, cần dạy lại" + "Ghi lại" button → calls rerecord endpoint
5. Tests: test failure path emits audit_event, test rerecord creates linked recording

**Agent 2 — D9 Recording Versioning**:
1. New API endpoints:
   - `GET /v1/agents/{id}/recordings/{rid}/versions` — list all versions (follow parent_recording_id chain + same agent_id ORDER BY version DESC)
   - `POST /v1/agents/{id}/recordings/{rid}/rollback` — set target version's status='active', current active → 'archived'
   - `GET /v1/agents/{id}/recordings/{rid}/diff?compare_to={other_rid}` — return step-by-step diff (added/removed/changed steps)
2. Diff logic in `services/runtime/recording_diff.py`:
   - Compare two `recorded_steps[]` arrays by matching on selector similarity (not seq — seq may shift after reorder)
   - Output: `{added: [...], removed: [...], changed: [{seq, field, old, new}]}`
3. UI: Version selector dropdown on RecordingReview header (shows v1, v2, v3...)
   - Select version → loads that recording
   - "So sánh" button → shows diff view (side-by-side or inline, steps highlighted green/red/yellow)
   - "Khôi phục" button → calls rollback endpoint → toast success
4. i18n keys: `recording_versions.*`
5. Tests: test version list, test rollback changes status, test diff output

**Exit gate**:
- [ ] Replay failure → audit_event emitted + recording status = 'needs_rerecord' + UI shows alert
- [ ] Rerecord creates linked recording with parent_recording_id
- [ ] Version list shows all versions for an agent's recording
- [ ] Rollback switches active version
- [ ] Diff shows meaningful step comparison between versions
- [ ] All tests pass
- [ ] Scope completeness: D8 + D9 fully wired

**Handoff**: `docs/_handoff/agent-browser-recording-phase-bc-stage-2-done.md`

---

### Stage 3: OTP/Human-in-loop + Multi-tab (D7, D10)

**Reads**: `docs/_handoff/agent-browser-recording-phase-bc-stage-2-done.md`

**Assumes done**:
- Step Editor, Smart Detection, Failure Recovery, Versioning all working
- `wait_manual` action type exists in schema but skipped during replay

**Sub-agents**: 2 sequential (D7 is a platform primitive that D10 may reference for pause/resume)

- Agent 1 (platform engineer): **D7 — OTP / Generic Human-in-loop Primitive**
- Agent 2 (browser engineer): **D10 — Multi-tab/popup Recording + Replay**

**Context7 validation**:
- Agent 1: verify Playwright `context.storage_state(indexed_db=True)` for state preservation during pause
- Agent 2: verify Playwright `context.on("page")` + `context.expect_page()` for new tab/popup detection

**SDD**: Cùng file — section "Stage 3: Human-in-loop + Multi-tab"

**Key files to read**:
- `services/runtime/bus.py` (existing signal bus — extend for generic task signals)
- `services/api/app.py` (existing approval endpoints pattern — reuse for generic tasks)
- `services/runtime/replay_engine.py` (handle `wait_manual` action — currently skipped)
- `services/runtime/recording_engine.py` (currently single-page — extend for multi-tab)
- `services/runtime/browser_session.py` (existing browser context management)
- `services/ui/src/pages-next/approvals/` (existing approval UI pattern — reuse for generic tasks)

**Implementation tasks**:

**Agent 1 — D7 OTP / Generic Human-in-loop**:
1. New platform primitive — `services/runtime/human_inbox.py`:
   - `async def create_task(task_type, title, description, input_fields, timeout_seconds, tenant_id, agent_id) -> task_id`
     - task_type: "otp_input" | "captcha_solve" | "manual_data_entry" | "confirmation"
     - input_fields: `[{name, label, type: "text"|"password"|"number", required}]`
     - Inserts into new `human_tasks` table (id, task_type, title, description, input_fields, status, response_data, tenant_id, agent_id, created_at, expires_at, completed_at, completed_by)
   - `async def wait_for_task(task_id, timeout_seconds) -> response_data`
     - Subscribes to bus signal `task:{task_id}` with timeout
     - Returns response_data dict when human completes
   - `async def complete_task(task_id, response_data, completed_by)`
     - Updates human_tasks row, emits bus signal `task:{task_id}`
2. Migration: `CREATE TABLE human_tasks (...)` — idempotent
3. API endpoints:
   - `GET /v1/tasks/pending` — list pending tasks for current tenant (for Human Inbox UI)
   - `POST /v1/tasks/{id}/complete` — submit response (OTP value, etc.)
   - `GET /v1/tasks/{id}` — get task details + input fields
4. Wire into replay_engine.py — handle `wait_manual` action:
   - Save browser state: `state = await context.storage_state(indexed_db=True)`
   - Create human task: `task_id = await create_task("otp_input", ...)`
   - Wait: `response = await wait_for_task(task_id, timeout_seconds=step.timeout_seconds)`
   - Resume: restore state if needed, fill OTP value from response into the input field
   - Continue replay from next step
5. UI: Add "Nhiệm vụ chờ" section to existing Human Inbox / Approvals page:
   - List pending tasks with input form
   - Submit → calls `POST /v1/tasks/{id}/complete`
   - Real-time update via SSE when new task arrives
6. Tests: test create_task + wait_for_task + complete_task flow, test replay pauses and resumes after human input

**Agent 2 — D10 Multi-tab/popup Recording + Replay**:
1. Extend `recording_engine.py`:
   - Track multiple pages via `context.on("page", handler)`
   - Each step gets new field `page_index: int` (0 = main, 1+ = popups/new tabs in order of appearance)
   - On new page detected: record step `{action: "new_page", page_index: N, url: ...}`
   - Inject recorder JS into each new page automatically
   - On page close: record step `{action: "close_page", page_index: N}`
2. Extend `_schemas.py`:
   - Add `"new_page"` and `"close_page"` to action enum
   - Add `page_index` field (integer, default 0) to step schema
3. Extend `replay_engine.py`:
   - Maintain `pages: dict[int, Page]` mapping
   - On `new_page` action: `async with context.expect_page() as new_page_info:` → execute trigger action → `pages[N] = await new_page_info.value`
   - On `close_page` action: `await pages[N].close()`
   - For other actions: resolve page from `step.page_index`, then execute on that page
4. Update Step Editor UI: show page_index badge on steps that target non-main page
5. Tests: test recording captures new tab event, test replay opens and interacts with popup

**Exit gate**:
- [ ] Human-in-loop: replay pauses at `wait_manual` step → creates task in Human Inbox → human submits OTP → replay resumes and fills value → continues
- [ ] Human tasks API: create/list/complete endpoints work with tenant isolation
- [ ] Multi-tab recording: new tab/popup captured as `new_page` step with page_index
- [ ] Multi-tab replay: opens new page, executes steps on correct page, closes page
- [ ] State preservation: browser state saved before pause, restored after resume
- [ ] All tests pass
- [ ] Scope completeness: D7 + D10 fully wired

**Handoff**: `docs/_handoff/agent-browser-recording-phase-bc-stage-3-done.md`

---

### Stage 4: Integration + Senior Review + Security Scan

**Reads**: `docs/_handoff/agent-browser-recording-phase-bc-stage-3-done.md`

**Assumes done**: All D4–D10 implemented

**Sub-agents**: 1 integration engineer + 1 senior reviewer

- Agent 1 (integration engineer): E2E wiring verification + missing edge cases
- Agent 2 (senior reviewer): Full review + patch

**Implementation tasks — Agent 1**:
1. Verify full E2E flow: Record → Smart Detect → Edit Steps → Test Run → Activate → Scheduled Replay → Failure → Alert → Rerecord → Version Diff → Rollback
2. Verify OTP flow: Record with `wait_manual` → Replay pauses → Human submits OTP → Replay resumes
3. Verify multi-tab: Record popup flow → Replay opens popup → Interacts → Closes
4. Fix any wiring gaps between stages (API not called from UI, missing route registration, etc.)
5. Run full test suite, fix failures
6. Update i18n: ensure all new strings have vi + en translations
7. Deploy to local k8s: `./scripts/deploy-fast.sh api ui` → verify endpoints reachable

**Senior Review** (bắt buộc — spawn riêng 1 sub-agent):
```
TASK: Senior review + patch + scope completeness + technology freshness
ROLE: Senior architect / code reviewer
FILES TO REVIEW: All files changed across Stages 1-4 (use git diff against Phase A state)
PLAN DOCUMENT: docs/plans/agent-browser-recording-plan.html
SDD: docs/design/agent-browser-recording-phase-bc.html
WORKING DIR: /path/to/workspace
REQUIREMENTS:
1. Read PLAN — list every Phase B+C deliverable (D4, D5, D8, D9, D7, D10)
2. For each: verify code exists, is wired, has test, user can use it
3. Check tenant isolation across all new code paths
4. Check backward compat: existing Phase A recordings still replay correctly
5. Check @dnd-kit/react usage is latest API (useSortable with id+index, not legacy)
6. Check Playwright APIs: context.expect_page(), storage_state(indexed_db=True) — not deprecated
7. Identify bugs, edge cases, error handling gaps. Tag [P0]–[P3]
8. Fix each issue directly. If code changed → rerun tests → rerun review (loop)
9. Report: scope checklist, tech freshness table, issues+severity, fixes, test results
DO NOT: Add features beyond plan scope, refactor beyond scope
```

**Security Scan** (bắt buộc trước commit):
- Scan toàn bộ diff (all stages combined) cho secrets/PII/credentials
- Pattern-based + semantic-based detection
- Especially check: human_tasks table (may store OTP values — verify they're not logged/exposed)
- [BLOCK] → không commit, báo user. [WARN] → confirm. [INFO] → proceed

**Exit gate**:
- [ ] Full E2E flow works end-to-end (record → edit → test → activate → replay → fail → rerecord → version → rollback)
- [ ] OTP human-in-loop flow works (pause → task → submit → resume)
- [ ] Multi-tab flow works (record popup → replay popup)
- [ ] All tests pass after senior review patches
- [ ] Senior review: 0 P0–P1 findings remaining
- [ ] Tech freshness: @dnd-kit/react latest, Playwright v1.58+ APIs, no deprecated patterns
- [ ] Security scan: CLEAN (no [BLOCK])
- [ ] SDD complete at `docs/design/agent-browser-recording-phase-bc.html`
- [ ] Backward compat: Phase A recordings still replay (regression test)

---

## ORCHESTRATOR INSTRUCTIONS

1. **Đọc lại plan document** (`docs/plans/agent-browser-recording-plan.html`) + Phase A handoff (`docs/_handoff/agent-browser-recording-done.md`) trước khi bắt đầu (W6 — stay on track)
2. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: `kiro_default`)
   - Sub-agent prompt PHẢI include: "Dùng Context7 (resolve-library-id + query-docs) verify dependencies trước khi code"
3. Verify exit gate (chạy tests, grep for new endpoints, verify UI route) + scope completeness (W3)
4. PASS → ghi handoff file → proceed Stage 2
5. FAIL → fix trong context, re-verify, KHÔNG skip
6. Lặp Stage 2, Stage 3, Stage 4
7. Stage 4: senior review sub-agent (W4) + security scan (W5) trước commit
8. Final: commit + push (sau khi security scan CLEAN)

## ERROR RECOVERY

- Sub-agent fail / partial → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- Context7 unavailable → proceed với best-known version, flag in SDD as "unverified"
- Senior review finds P0/P1 → fix immediately, rerun tests, rerun review (loop)
- D7 human_tasks table conflict with existing approval flow → keep separate tables, share bus pattern only
- Multi-tab recording breaks single-tab recordings → page_index defaults to 0, backward compat maintained

## FINAL EXIT CRITERIA

(From plan — Phase B + C acceptance)

- [ ] D4: User can reorder steps (drag), delete, edit selector, mark dynamic param, set login phase boundary, save
- [ ] D5: Auto-detection correctly tags login boundary, OTP steps, date fields, download triggers on recording stop
- [ ] D8: Replay failure → screenshot + audit_event + status='needs_rerecord' + UI alert + rerecord creates linked version
- [ ] D9: Version list shows history, rollback switches active, diff view shows step changes between versions
- [ ] D7: Replay pauses at wait_manual → human task created → human submits response → replay resumes with value → continues to completion
- [ ] D10: Record captures new tab/popup with page_index → replay opens correct page → executes steps on it → closes

**Workflow gates (bắt buộc):**
- [ ] SDD exists at `docs/design/agent-browser-recording-phase-bc.html` — complete, not placeholder
- [ ] Context7 tech freshness verified — @dnd-kit/react latest, Playwright v1.58+, no deprecated APIs
- [ ] Senior review verdict: APPROVED (0 P0–P1, scope 100%)
- [ ] Security scan: CLEAN (no [BLOCK] findings in final diff)
- [ ] All tests pass after senior review patches
- [ ] Backward compat: Phase A recordings still work (existing test suite green)
- [ ] Vietnamese i18n complete (no hardcoded UI strings — grep audit)
