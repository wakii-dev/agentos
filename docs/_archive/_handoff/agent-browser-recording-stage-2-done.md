# Agent Browser Recording — Stage 2 Done

> Completed: 2026-05-25
> Deliverables: D1 (Recording Engine), D2 (Replay Engine)

## Files Created/Modified

### Created
- `services/runtime/recording_engine.py` — BrowserRecorder class (208 LoC)
- `services/runtime/replay_engine.py` — replay() function, ReplayResult, SelectorNotFound (182 LoC)
- `services/tests/test_recording_engine.py` — 11 tests
- `services/tests/test_replay_engine.py` — 10 tests

### Modified
- `services/api/app.py` — Added 6 recording endpoints (start, stop, list, get, test-run, stream WS)
- `services/runtime/browser_worker.py` — Extended FetchJob with tenant_id/access_method/recording_id/dynamic_params; added `_fetch_via_recording` method; updated `_handle` to route recording-based jobs
- `docs/design/agent-browser-recording.html` — Appended Stage 2 sections

## API Endpoint Contracts

### POST /v1/agents/{agent_id}/recordings/start
- **Auth**: require_role('finance.tax_lead', 'platform.admin')
- **Request**: `{target_url: str, success_pattern: str | null}`
- **Response**: `{recording_id: str, session_id: str, ws_url: str}`
- **Status codes**: 200 OK, 404 agent not found, 401/403 auth
- **Tenant scope**: recording tagged with caller's tenant_id

### POST /v1/agents/{agent_id}/recordings/{recording_id}/stop
- **Auth**: require_role('finance.tax_lead', 'platform.admin')
- **Request**: (empty body)
- **Response**: `{recording_id: str, version: int, step_count: int, status: 'draft'}`
- **Status codes**: 200 OK, 404 recording not found or cross-tenant
- **Tenant scope**: only stops recordings belonging to caller's tenant

### GET /v1/agents/{agent_id}/recordings
- **Auth**: require_role('finance.tax_lead', 'platform.admin')
- **Response**: `[{id, version, status, recorded_at, recorded_by, step_count}]`
- **Tenant scope**: only returns recordings matching caller's tenant_id

### GET /v1/agents/{agent_id}/recordings/{recording_id}
- **Auth**: require_role('finance.tax_lead', 'platform.admin')
- **Response**: Full recording row including recorded_steps array
- **Status codes**: 200 OK, 404 not found or cross-tenant

### POST /v1/agents/{agent_id}/recordings/{recording_id}/test-run
- **Auth**: require_role('finance.tax_lead', 'platform.admin')
- **Request**: `{dynamic_params: dict[str, str], session_id: str | null}`
- **Response**: `{status, steps_completed, total_steps, downloads, screenshots, error, failed_step_seq, duration_ms}`
- **Status codes**: 200 OK, 404 recording not found or cross-tenant

### WebSocket /v1/agents/{agent_id}/recordings/{recording_id}/stream
- **Auth**: ?token query param (JWT)
- **Tenant scope**: closes 4003 if recording doesn't belong to caller's tenant
- **Messages**:
  - Server → Client: binary frames (JPEG screencast)
  - Server → Client: JSON `{type: 'step', step: {...}}` (live step capture events)
  - Client → Server: JSON input events (click, type, keydown, scroll, mousemove)

## Replay Engine Entry Point

```python
async def replay(
    page,                                    # Playwright Page
    recorded_steps: list[dict],
    *,
    session_cookies: list[dict] | None = None,
    dynamic_params: dict[str, str] | None = None,
    session_phase_end: int = 0,
    minio_writer=None,
    invocation_id: str | None = None,
) -> ReplayResult
```

## Recording Fixture for FE Testing

```json
{
  "recording_id": "rec_sample12345",
  "agent_id": "agent_abc123",
  "version": 1,
  "status": "draft",
  "recorded_steps": [
    {"seq": 0, "action": "navigate", "selectors": [], "url": "https://portal.example.com/login", "value": null, "timeout_seconds": 30, "dynamic": false, "sensitive": false, "description_auto": "Chuyển hướng tới portal.example.com"},
    {"seq": 1, "action": "input", "selectors": [{"strategy": "data-testid", "value": "username"}, {"strategy": "aria-label", "value": "Tên đăng nhập"}, {"strategy": "css", "value": "#username"}], "value": "admin", "timeout_seconds": 30, "dynamic": false, "sensitive": false, "description_auto": "Nhập vào trường \"Tên đăng nhập\""},
    {"seq": 2, "action": "input", "selectors": [{"strategy": "data-testid", "value": "password"}, {"strategy": "aria-label", "value": "Mật khẩu"}, {"strategy": "css", "value": "#password"}], "value": null, "timeout_seconds": 30, "dynamic": false, "sensitive": true, "description_auto": "Nhập vào trường \"Mật khẩu\""},
    {"seq": 3, "action": "click", "selectors": [{"strategy": "data-testid", "value": "login-btn"}, {"strategy": "text", "value": "Đăng nhập"}, {"strategy": "css", "value": "button.btn-primary"}], "value": null, "timeout_seconds": 30, "dynamic": false, "sensitive": false, "description_auto": "Click nút \"Đăng nhập\""},
    {"seq": 4, "action": "download", "selectors": [{"strategy": "text", "value": "Tải hóa đơn"}], "value": null, "filename_pattern": "invoice_*.pdf", "timeout_seconds": 60, "dynamic": false, "sensitive": false, "description_auto": "Tải xuống tệp \"invoice_*.pdf\""}
  ]
}
```

## Known Limitations

- **wait_manual**: Deferred to Phase C — skipped during replay
- **credentials.* substitution**: Raises ValueError in Phase A — Phase B/C will plumb secret vault
- **Single-tab only**: No popup/new-tab support; recording captures main frame only
- **No iframe support**: Cross-origin iframes not captured by injected JS
- **platform.admin cross-tenant**: Admin sees only own tenant recordings (same as Stage 1 limitation)
- **No recording edit/merge**: Steps are immutable once stopped; re-record to change

## Test Count

- Before (Stage 1 baseline): 1489 passed, 16 failed (pre-existing), 17 skipped
- After: 1510 passed, 16 failed (pre-existing), 17 skipped
- Delta: +21 new tests (11 recording + 10 replay)

## Context7 Verified

- **Playwright Python**: 1.52+ (latest stable)
  - `page.add_init_script(script=...)` — injects JS before page scripts
  - `page.expose_function(name, callback)` — JS→Python bridge, persists across navigations
  - `page.on('framenavigated', handler)` — frame navigation events
  - `page.on('download', handler)` — download events
  - `page.expect_download()` — async context manager for download capture
  - `download.path()` / `download.save_as()` — file access
  - `page.get_by_test_id()`, `get_by_role()`, `get_by_label()`, `get_by_text()`, `page.locator()` — locator strategies
  - `locator.first` — first match
  - `locator.wait_for(state='visible')` — visibility wait
  - `context.add_cookies()` — cookie injection

## Deviations from Plan

| Item | Deviation | Reason |
|------|-----------|--------|
| agent_invocations row in test-run | Not created | test-run is ephemeral; invocation tracking deferred to production replay via Temporal worker path |
| _MinIOArtifactWriter import in app.py | Imported from browser_worker | Reuse as specified; no duplication |
