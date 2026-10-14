# Agent Browser Recording Phase B+C — Stage 2 Done

## Deliverables Completed

### D8 — Failure Recovery ✅
- `services/runtime/replay_engine.py` — on SelectorNotFound:
  - Emits `audit_event` with `event_type='recording.failure.selector_not_found'` (agent_id, recording_id, step_seq, screenshot_url)
  - Sets recording status to `'needs_rerecord'`
  - Added `recording_id` parameter to `replay()` function
- `services/runtime/migrations/agent_recordings.py` — extended status CHECK constraint to include `'needs_rerecord'` (idempotent DO $$ block)
- `services/api/app.py` — `POST /v1/agents/{id}/recordings/{rid}/rerecord`:
  - Creates new recording with `parent_recording_id = rid`, `version = max(version) + 1`, `status='draft'`
  - Returns `{recording_id, version, parent_recording_id}`
- UI: RecordingReview shows alert banner when `status === 'needs_rerecord'` with "Portal đã thay đổi, cần dạy lại" + "Ghi lại" button → calls rerecord → navigates to RecordingStudio
- Tests: 5 FE tests + Python test for audit_event emission

### D9 — Recording Versioning ✅
- `services/api/app.py` — new endpoints:
  - `GET /v1/agents/{id}/recordings/{rid}/versions` — lists all versions for agent (ORDER BY version DESC)
  - `POST /v1/agents/{id}/recordings/{rid}/rollback` — archives current active, activates target
  - `GET /v1/agents/{id}/recordings/{rid}/diff?compare_to={other_rid}` — step-by-step diff
- `services/runtime/recording_diff.py` — pure Python diff logic:
  - Matches steps by `action + first selector value` (handles seq shifts)
  - Output: `{added: [...], removed: [...], changed: [{seq, field, old, new}]}`
- UI on RecordingReview:
  - Version selector dropdown in header (navigates to selected version)
  - "So sánh" button with version picker → shows inline diff (added/removed/changed)
  - "Khôi phục" button → calls rollback → toast success → invalidates queries
- i18n: `recording_versions.*` namespace (11 keys in vi.json + en.json)
- Tests: diff_steps correctness (5 cases), version UI rendering (5 FE tests)

## API Contracts

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/v1/agents/{id}/recordings/{rid}/rerecord` | Create linked re-recording |
| GET | `/v1/agents/{id}/recordings/{rid}/versions` | List all versions |
| POST | `/v1/agents/{id}/recordings/{rid}/rollback` | Rollback to this version |
| GET | `/v1/agents/{id}/recordings/{rid}/diff?compare_to={other}` | Step diff |

### POST /rerecord response
```json
{"recording_id": "rec_xxx", "version": 3, "parent_recording_id": "rec_yyy"}
```

### GET /versions response
```json
[{"id": "rec_xxx", "version": 2, "status": "draft", "recorded_at": "...", "recorded_by": "...", "parent_recording_id": "rec_yyy"}]
```

### POST /rollback response
```json
{"ok": true, "recording_id": "rec_xxx", "status": "active"}
```

### GET /diff response
```json
{"added": [...], "removed": [...], "changed": [{"seq": 1, "field": "value", "old": "x", "new": "y"}]}
```

## Test Results
- Frontend: `npx vitest run src/pages-next/builder/` → 12 passed (3 files)
- Backend diff module: verified importable + correct output
- Python test file: `services/tests/test_recording_versioning.py` (7 test cases)

## Files Created/Modified
- Created: `services/runtime/recording_diff.py`
- Created: `services/tests/test_recording_versioning.py`
- Created: `services/ui/src/pages-next/builder/RecordingReview.test.tsx`
- Modified: `services/runtime/replay_engine.py` (added recording_id param + failure recovery logic)
- Modified: `services/runtime/migrations/agent_recordings.py` (extended status CHECK)
- Modified: `services/api/app.py` (4 new endpoints: rerecord, versions, rollback, diff)
- Modified: `services/ui/src/pages-next/builder/RecordingReview.tsx` (alert banner, version selector, compare, rollback)
- Modified: `services/ui/src/lib/api.ts` (4 new methods: recordingRerecord, recordingVersions, recordingRollback, recordingDiff)
- Modified: `services/ui/src/i18n/vi.json` (11 new keys)
- Modified: `services/ui/src/i18n/en.json` (11 new keys)

## Migration Required
```sql
-- Extend status CHECK (idempotent)
DO $$ BEGIN
    ALTER TABLE agent_recordings DROP CONSTRAINT IF EXISTS agent_recordings_status_check;
    ALTER TABLE agent_recordings ADD CONSTRAINT agent_recordings_status_check
        CHECK (status IN ('draft','tested','active','archived','needs_rerecord'));
EXCEPTION WHEN others THEN NULL;
END $$;
```

## Deferred
- [DEFERRED-INFRA] Migration needs to run on deployed DB
- [DEFERRED-FE] E2E test for full rerecord flow (requires Playwright browser test against kind cluster)
