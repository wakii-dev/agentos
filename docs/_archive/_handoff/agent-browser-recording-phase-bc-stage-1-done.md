# Agent Browser Recording Phase B+C — Stage 1 Done

## Deliverables Completed

### D4 — Step Editor UI ✅
- `services/ui/src/pages-next/builder/StepEditor.tsx` — sortable list (dnd-kit), inline selector edit, dynamic toggle, login boundary marker, save/cancel
- `services/ui/src/lib/api.ts` — added `recordingUpdate()` and `recordingDetect()` methods
- `services/ui/src/App.tsx` — route `/builder/agents/:agentId/recordings/:recordingId/edit`
- `services/ui/src/pages-next/builder/RecordingReview.tsx` — added "Chỉnh sửa" button
- `services/ui/src/i18n/vi.json` + `en.json` — `step_editor.*` namespace (13 keys)
- `services/ui/src/pages-next/builder/StepEditor.test.tsx` — 5 tests passing

### D5 — Smart Detection Engine ✅
- `services/runtime/smart_detection.py` — `detect_phases()` + `suggest_dynamic_params()`
  - Login boundary: first navigate after sensitive input → inserts `__login_phase_end` marker
  - OTP: sensitive input + selector contains otp/mã/pin/code/xác nhận → tag 'otp'
  - Date field: input value matches date pattern → tag 'date_field', dynamic=true
  - Download: action=download OR click text matches xuất/export/tải/download → tag 'likely_download'
- `services/api/app.py` — wired `detect_phases()` into `recording_stop`
- `services/api/app.py` — `PUT /v1/agents/{id}/recordings/{rid}` (step editor save)
- `services/api/app.py` — `POST /v1/agents/{id}/recordings/{rid}/detect` (re-run detection)
- `services/runtime/migrations/agent_recordings.py` — added `session_phase_end INTEGER` column (idempotent)
- `services/tests/test_smart_detection.py` — 17 tests passing

## API Contracts

| Method | Path | Purpose |
|--------|------|---------|
| PUT | `/v1/agents/{id}/recordings/{rid}` | Update recorded_steps + session_phase_end |
| POST | `/v1/agents/{id}/recordings/{rid}/detect` | Re-run smart detection, returns tagged steps + suggestions |

### PUT body
```json
{
  "recorded_steps": [...],
  "session_phase_end": 3
}
```

### POST /detect response
```json
{
  "steps": [...],
  "suggestions": [{"seq": 5, "field": "value", "current": "15/03/2024", "suggested": "{{runtime.report_date}}", "reason": "date_field"}]
}
```

## Test Results
- Backend: `python -m pytest services/tests/test_smart_detection.py -xvs` → 17 passed
- Frontend: `npx vitest run src/pages-next/builder/StepEditor.test.tsx` → 5 passed
- Full FE suite: 27 passed, 4 pre-existing failures (AgentNode, auth-expiry, pages-v2, stage6-pwa-tenant — all unrelated)

## Context7 Versions Verified
- `@dnd-kit/sortable` ^8.0.0 — classic React API (useSortable + CSS.Transform)
- `@tanstack/react-query` v5 — useMutation + invalidateQueries({ queryKey }) pattern

## Files Created/Modified
- Created: `services/runtime/smart_detection.py`
- Created: `services/ui/src/pages-next/builder/StepEditor.tsx`
- Created: `services/ui/src/pages-next/builder/StepEditor.test.tsx`
- Created: `services/tests/test_smart_detection.py`
- Created: `docs/design/agent-browser-recording-phase-bc.html`
- Modified: `services/api/app.py` (3 additions: PUT endpoint, detect endpoint, wire into stop)
- Modified: `services/runtime/migrations/agent_recordings.py` (session_phase_end column)
- Modified: `services/ui/src/lib/api.ts` (recordingUpdate + recordingDetect)
- Modified: `services/ui/src/App.tsx` (StepEditor route + import)
- Modified: `services/ui/src/pages-next/builder/RecordingReview.tsx` (Edit button)
- Modified: `services/ui/src/i18n/vi.json` (step_editor.* keys)
- Modified: `services/ui/src/i18n/en.json` (step_editor.* keys)

## Deferred
- [DEFERRED-FE] Step Editor drag-and-drop E2E test (requires Playwright browser test, not unit test)
- [DEFERRED-INFRA] session_phase_end column migration needs to run on deployed DB (`ALTER TABLE agent_recordings ADD COLUMN IF NOT EXISTS session_phase_end INTEGER`)
