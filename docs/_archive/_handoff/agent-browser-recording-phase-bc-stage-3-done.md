# Agent Browser Recording Phase B+C — Stage 3 Done

> Completed: 2026-05-26T10:41:00+07:00
> Branch: `feature/agent-browser-recording-phase-b`

## Deliverables

### D7 — Human-in-loop Primitive ✅
- `services/runtime/human_inbox.py` — create_task, wait_for_task, complete_task
- `services/runtime/migrations/human_tasks.py` — idempotent DDL (Postgres + SQLite)
- Migration wired into `services/runtime/migrations.py` apply() chain
- API endpoints in `services/api/app.py`:
  - `GET /v1/tasks/pending` — tenant-scoped pending tasks
  - `GET /v1/tasks/{task_id}` — task detail
  - `POST /v1/tasks/{task_id}/complete` — submit response_data
- Replay engine wired: `wait_manual` action → creates human task → waits → resumes
- Timeout: task expires, replay step fails gracefully
- UI: `services/ui/src/pages-next/HumanTasks.tsx` at `/tasks` route
- i18n: `human_tasks.*` keys in vi.json + en.json
- FE API: `api.tasksPending()`, `api.taskGet()`, `api.taskComplete()` in lib/api.ts

### D10 — Multi-tab/popup Recording + Replay ✅
- Schema: `new_page`, `close_page` added to action enum; `page_index` field (default 0)
- Recording engine: `context.on("page", handler)` tracks new tabs, records new_page/close_page steps with page_index
- Replay engine: maintains `pages` dict, resolves target page per step's page_index
- Backward compat: old recordings without page_index default to page 0
- UI: page_index badge shown on steps targeting non-main page in StepEditor

## Files Created/Modified

### Created
- `services/runtime/human_inbox.py`
- `services/runtime/migrations/human_tasks.py`
- `services/tests/test_human_inbox_multitab.py`
- `services/ui/src/pages-next/HumanTasks.tsx`

### Modified
- `services/runtime/replay_engine.py` — multi-tab + wait_manual integration
- `services/runtime/recording_engine.py` — multi-tab recording
- `services/runtime/agent_types/_schemas.py` — new_page, close_page, page_index
- `services/runtime/migrations.py` — wire human_tasks migration
- `services/api/app.py` — 3 new task endpoints
- `services/ui/src/lib/api.ts` — 3 new API methods
- `services/ui/src/App.tsx` — /tasks route + HumanTasks lazy import
- `services/ui/src/pages-next/builder/StepEditor.tsx` — page_index badge
- `services/ui/src/i18n/vi.json` — human_tasks.* + step_editor.page_index
- `services/ui/src/i18n/en.json` — same

## Test Results
- `services/tests/test_human_inbox_multitab.py`: 8 passed
- `services/tests/test_recording_engine.py`: 9 passed (existing, no regression)
- `services/tests/test_recording_versioning.py`: 8 passed (existing, no regression)
- `services/ui/src/pages-next/builder/`: 12 passed (3 test files)
- `ruff check`: All checks passed

## Context7 Verification
- Playwright `context.on("page", handler)` — confirmed v1.51+ Python async API
- Pattern: `context.expect_page()` for waiting, `context.on("page", fn)` for capturing all new pages
- Used in recording_engine.py and replay_engine.py

## Exit Gate Verification
1. ✅ Human task: create_task + wait_for_task + complete_task works (test_create_and_complete_task)
2. ✅ Replay pauses at wait_manual → creates task → complete_task resumes (test_replay_wait_manual_creates_task_and_resumes)
3. ✅ Timeout: task expires, replay step fails gracefully (test_replay_wait_manual_timeout_fails_gracefully)
4. ✅ Tasks API: GET pending, POST complete, GET detail — all tenant-scoped
5. ✅ Multi-tab recording: new_page + close_page captured with page_index (test_schema_accepts_new_page_close_page)
6. ✅ Multi-tab replay: opens new page, executes on correct page, closes (test_replay_multitab)
7. ✅ Backward compat: old recordings still replay on page 0 (test_replay_backward_compat_no_page_index)
8. ✅ All FE tests pass: 12 passed
9. ✅ This handoff document

## Deferred
- [DEFERRED-INFRA] SSE push notification when new human task created (requires SSE bus topic)
- [DEFERRED-FE] Nav sidebar link to /tasks page (minor, can add in next pass)
