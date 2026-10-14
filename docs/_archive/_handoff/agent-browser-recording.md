# Agent Browser Recording — Execution Prompt

> Auto-generated from plan: `docs/plans/agent-browser-recording-plan.html`
> Stages: 3 | Phase A scope only (Phase B/C separate plans)
> Total deliverables: D-1, D0.1, D0.2, D0.3, D1, D2, D2.1, D2.2, D3, D6

## TASK

Implement Phase A of "Agent Training via Browser Recording" — let end-users teach fetch agents to scrape vendor portals (ALEPAY, MoMo, etc.) by demonstrating the flow once in a browser, system records → agent replays via Temporal schedule.

## WORKING DIR

`/path/to/workspace`

## CONTEXT (≤ 5 dòng)

- Browser worker pod (Playwright) đã có WebSocket screencast + input forwarding nhưng KHÔNG có recording
- Session vault có `source_system` label (cqt_portal, bi_report, einvoice) nhưng thiếu `tenant_id` column → security gap
- Agent Type `fetch` schema chỉ có `source_url, page_path, date_format, export_method, timeout_ms, output_format` — KHÔNG có `recorded_steps`
- Existing patterns to reuse: `_MinIOArtifactWriter` (file upload), `audit_events` table, OTel `span()` helper, Temporal schedule
- Vision: end-user tự onboard vendor mới = tạo Agent Instance + dạy bằng browser recording, không cần platform team viết code connector

## CONSTRAINTS

- Postgres only (no SQLite). Migrations idempotent, `IF NOT EXISTS`.
- Vietnamese-first UI strings (i18n via `vi.json`/`en.json`, không hardcode)
- Agent name convention: `An <ProperName>` (vision §3)
- All endpoints under `/v1/teams/...` or `/v1/agents/...` MUST register WITHOUT `/api/` prefix (ingress strips it)
- Tenant isolation: every query filters by tenant from JWT claim, không tin FE input
- Storage: agent config in DB (`agents.config_json`), recordings in separate `agent_recordings` table, files in MinIO
- Backward compatible: agents có manual fetch config cũ vẫn phải work

## EXECUTION — 3-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Security + Schema Prerequisites

**Sub-agents**: 1 sequential (deliverables liên quan chặt — schema + migration cùng commit)

- Agent 1 (backend engineer): D-1, D0.1, D0.2, D0.3 — tenant isolation + step schema + agent_recordings table + extend fetch type config_schema

**Context7 validation** (agent tự chạy trước khi code):
- `resolve-library-id` + `query-docs` cho `psycopg` (latest 3.x API), `jsonschema` (latest validation patterns)
- Verify Postgres `gen_random_uuid()` extension required → `CREATE EXTENSION IF NOT EXISTS pgcrypto`
- Ghi version + verified patterns vào SDD

**SDD**: Ghi design decisions vào `docs/design/agent-browser-recording.html` (Apple 2026 style, inline CSS, light/dark) — section "Stage 1: Schema + Tenant Isolation"

**Key files to read**:
- `services/runtime/session_vault.py` (current sessions table schema)
- `services/runtime/agent_types/__init__.py` (current fetch type registration)
- `services/api/app.py` (sessions endpoints, agents endpoints, tenant claim extraction from JWT)
- `migrations/` (existing migration pattern + how migrations are applied)
- `services/runtime/agent_types/registry.py` (Agent Type schema validation entry point)

**Implementation tasks**:
1. **D-1 (sessions tenant_id)**:
   - Migration: `ALTER TABLE sessions ADD COLUMN tenant_id TEXT; CREATE INDEX idx_sessions_tenant ON sessions(tenant_id, source_system);`
   - Backfill: existing rows → `tenant_id = derived from actor` (use a helper that maps username → tenant via Keycloak claims; nếu không xác định được, mark as `__legacy__` and log warning)
   - Update `session_vault.py`: `put()`, `get()`, `list_sessions()` accept `tenant_id` param và filter trong WHERE clause
   - Update `services/api/app.py` session endpoints: extract tenant from `principal.tenant_id`, pass to vault, return 403 nếu cross-tenant
   - Tests: cross-tenant access returns 403, same-tenant returns 200

2. **D0.1 (step schema)**:
   - Create `services/runtime/agent_types/_schemas.py` (new file)
   - Define `RECORDED_STEP_SCHEMA` (per plan §3.2) and `FETCH_RECORDED_CONFIG_SCHEMA`
   - Export both as JSON Schema dicts ready for `jsonschema.validate`

3. **D0.2 (agent_recordings table)**:
   - Migration: `CREATE TABLE agent_recordings (...)` per plan §3.3
   - Columns: `id UUID PK, agent_id UUID FK, tenant_id TEXT NOT NULL, version INT, recorded_steps JSONB, recorded_at TIMESTAMPTZ, recorded_by TEXT, status TEXT CHECK (...), test_result JSONB, parent_recording_id UUID FK self`
   - Indexes: `(agent_id, status)`, `(tenant_id)`
   - UNIQUE `(agent_id, version)`

4. **D0.3 (extend fetch type)**:
   - Modify fetch type registration in `services/runtime/agent_types/__init__.py`: merge `FETCH_RECORDED_CONFIG_SCHEMA` properties into existing schema (additive, không break old configs)
   - Backward compat: `access_method` defaults to `manual_steps` for old configs (or just optional)

**Exit gate** (verify ALL trước khi sang stage sau):
- [ ] Migrations apply cleanly to fresh DB and to existing DB (test with `kubectl exec deployment/agentops-api -- python -c "..."`)
- [ ] `pytest services/tests/test_session_vault.py services/tests/test_agent_types.py -x` passes
- [ ] Cross-tenant test: `pytest -k cross_tenant` passes (new test added)
- [ ] Old fetch agent config still validates against new schema (backward compat test)
- [ ] Schema completeness: mọi field trong `RECORDED_STEP_SCHEMA` được export
- [ ] All tests pass: `LLM_MOCK=1 pytest services/tests/ -x -q`

**Handoff**: Ghi vào `docs/_handoff/agent-browser-recording-stage-1-done.md`:
- Files created/modified (list paths)
- Migration file paths
- Test count delta
- Schema field reference (cho Stage 2 import)
- Confirmation: tenant_id column populated for all existing sessions

---

### Stage 2: Recording + Replay Engines

**Reads**: `docs/_handoff/agent-browser-recording-stage-1-done.md`

**Assumes done** (không re-implement):
- `agent_recordings` table exists, can INSERT/SELECT
- `RECORDED_STEP_SCHEMA` available for validation
- Sessions filter by tenant_id

**Sub-agents**: 2 parallel (independent components, communicate via shared schema only)

- Agent 1 (browser/playwright engineer): **D1 — Recording Engine**
- Agent 2 (browser/playwright engineer): **D2 — Replay Engine**

**Context7 validation** (mỗi agent tự chạy):
- `resolve-library-id` + `query-docs` cho `playwright` (latest stable, especially `page.on('download')`, `page.addInitScript`, locator strategies)
- Verify: `download.path()` API, multi-strategy locator pattern, `page.expose_function()` for JS→Python event bridge
- Ghi version + verified API patterns vào SDD

**SDD**: Cùng file `docs/design/agent-browser-recording.html` — sections "Stage 2: Recording Engine" và "Stage 2: Replay Engine" (mỗi agent ghi section riêng)

**Key files to read**:
- `services/runtime/browser_session.py` (existing screencast + input forwarding pattern)
- `services/runtime/browser_worker.py` (existing fetch_real method)
- `services/runtime/session_vault.py` (cookie injection pattern for replay)
- `services/runtime/observability.py` (span helper)
- `services/api/app.py` (existing `/sessions/start`, `/sessions/{id}/capture` for reference; new endpoints `/agents/{id}/recordings/start|stop|list`)

**Implementation tasks per agent**:

**Agent 1 — D1 Recording Engine**:
1. Add new module `services/runtime/recording_engine.py`:
   - Class `BrowserRecorder(page: Page)` — wraps Playwright Page
   - `await recorder.start()` → registers `page.on('framenavigated')`, `page.on('download')`, injects JS via `page.addInitScript()` for click/input/select capture
   - JS injection records DOM-level events with multi-strategy selectors (data-testid, aria-label, role+name, text, css)
   - `await recorder.stop()` → returns `recorded_steps[]` validated against `RECORDED_STEP_SCHEMA`
   - Auto-mask: input on fields with `type=password` or `autocomplete*=password` → `value: null, sensitive: true`
   - Filter noise: drop hover, scroll, focus events; keep only click, input, navigate, download, select, wait
2. Add API endpoints in `services/api/app.py` (or new `routes_recordings.py`):
   - `POST /v1/agents/{id}/recordings/start` → creates browser session, starts recording, returns `recording_id` + WebSocket URL for screencast
   - `POST /v1/agents/{id}/recordings/{rid}/stop` → stops recorder, persists `recorded_steps` to `agent_recordings` table with status='draft'
   - `GET /v1/agents/{id}/recordings` → list recordings (tenant-scoped, RBAC per plan §10)
   - `GET /v1/agents/{id}/recordings/{rid}` → fetch single recording
3. Tests: `services/tests/test_recording_engine.py` — record a synthetic flow on a local test HTML page (use `aiohttp` or fixture HTML), verify steps captured correctly, password masked

**Agent 2 — D2 Replay Engine**:
1. Add new module `services/runtime/replay_engine.py`:
   - Function `async def replay(recorded_steps, session_cookies, dynamic_params, page) -> ReplayResult`
   - Inject session cookies before first step (skip steps with seq < session_phase_end)
   - For each step: replace `{{runtime.*}}` and `{{credentials.*}}` placeholders, execute action
   - Multi-strategy selector: try strategies in priority order (data-testid → aria-label → role-name → text → css), stop on first match
   - On selector_not_found: take screenshot, upload to MinIO, raise `SelectorNotFound` with screenshot URL
   - On `download` action: `page.expect_download()` → save to MinIO under `recordings/{recording_id}/runs/{run_id}/{filename}`
   - Return `ReplayResult{status, steps_completed, downloads, screenshots, duration_ms}`
2. Add internal API for triggering replay (used by Temporal worker + test_run endpoint):
   - `POST /v1/agents/{id}/recordings/{rid}/test-run` → loads recording, starts replay, returns result (sync, max 60s timeout)
3. Wire into Temporal worker: when scheduled fetch agent runs and `access_method=browser_recording`, load recording → call replay()
4. Tests: `services/tests/test_replay_engine.py` — replay a known-good fixture, verify file downloaded, screenshots on failure path

**Exit gate**:
- [ ] Recorder captures all 7 action types (navigate, click, input, select, wait, download, wait_manual) — unit tests pass
- [ ] Password fields auto-masked (no value in recorded_steps)
- [ ] Replay engine executes recorded fixture end-to-end, downloads file to MinIO
- [ ] Multi-strategy selector falls back correctly when primary missing
- [ ] OTel spans emitted per step (verifiable in test by capturing span exporter)
- [ ] All tests pass: `LLM_MOCK=1 pytest services/tests/ -x -q`
- [ ] Schema validation: every recorded_steps blob passes `jsonschema.validate(steps, RECORDED_STEP_SCHEMA)` before INSERT
- [ ] Tenant scope: replay only loads recordings of caller's tenant (verified by test)

**Handoff**: `docs/_handoff/agent-browser-recording-stage-2-done.md`:
- Recording API endpoints contract (paths + request/response shapes)
- Replay engine entry point signature
- WebSocket URL pattern for screencast
- Recording fixture for FE testing
- Known limitations (e.g., single-tab only, no popup support)

---

### Stage 3: UI + Test Run + Senior Review + Security Scan

**Reads**: `docs/_handoff/agent-browser-recording-stage-2-done.md`

**Assumes done**:
- Recording/Replay APIs callable
- WebSocket screencast endpoint exists
- Recordings stored in DB

**Sub-agents**: 2 parallel + 1 senior reviewer at end

- Agent 1 (frontend engineer): **D3 — Recording UI** + **D6 — Test Run UI**
- Agent 2 (backend engineer): **D2.1 — Selector resilience tests** + **D2.2 — Observability completeness**

**Context7 validation**:
- Agent 1: `resolve-library-id` + `query-docs` cho `react-router-dom` (v6 patterns), `@tanstack/react-query` (v5 mutation patterns), WebSocket usage in React 18
- Agent 2: `resolve-library-id` + `query-docs` cho `opentelemetry-python` (latest span attributes API)

**SDD**: Cùng file `docs/design/agent-browser-recording.html` — section "Stage 3: UI + Hardening"

**Key files to read**:
- `services/ui/src/pages-next/Builder.tsx` (existing browser session WebSocket integration pattern)
- `services/ui/src/components/builder/AgentProfilePanel.tsx` (where "Dạy agent" button goes)
- `services/ui/src/lib/api.ts` (add new methods: `recordingStart`, `recordingStop`, `recordingList`, `recordingTestRun`)
- `services/ui/src/i18n/vi.json` and `en.json` (add new keys, no hardcoded strings)
- `services/runtime/observability.py` (span helper API)

**Implementation tasks per agent**:

**Agent 1 — D3 Recording UI + D6 Test Run**:
1. Add "Dạy agent" button to `AgentProfilePanel` (only show if agent type = `fetch`)
2. New page/modal `RecordingStudio.tsx`:
   - Layout: left = WebSocket screencast (reuse browser session viewer), right = live steps list
   - Subscribe to SSE/WS for step events as user records
   - "Stop" button → stops recording, shows review step list
3. New page `RecordingReview.tsx`:
   - Read-only step list with descriptions in Vietnamese (auto-generated from action+selector)
   - "Test Run" button → calls `/recordings/{rid}/test-run` → shows pass/fail + download link
   - "Activate" button → marks recording status='active', wires into agent config (sets `recording_id`)
4. i18n: all strings via `intl.formatMessage`, keys in `team_creation.recording.*` namespace
5. Vitest: `RecordingStudio.test.tsx`, `RecordingReview.test.tsx` — mock API, verify state transitions

**Agent 2 — D2.1 Resilience + D2.2 Observability**:
1. **D2.1**: Add tests for selector fallback in `test_replay_engine.py`:
   - Fixture HTML where data-testid is removed but aria-label exists → replay should still succeed
   - Fixture where all known selectors fail → replay raises SelectorNotFound with screenshot
   - Document priority order in module docstring
2. **D2.2**: Audit replay_engine.py for OTel coverage:
   - Verify span per step with attrs: `step.seq, step.action, step.selector_strategy_used, step.duration_ms, step.success`
   - Add `agent_invocations` row insertion: `replay_id, recording_id, agent_id, status, screenshot_url, started_at, completed_at, duration_ms`
   - Add metrics: counter `replay_total{status,agent_id}`, histogram `replay_duration_seconds{action}`
3. Tests: verify spans exported (use OTel test exporter), verify agent_invocations row created per replay

**Senior Review** (bắt buộc — spawn riêng 1 sub-agent ở cuối Stage 3):
```
TASK: Senior review + patch + scope completeness + technology freshness
ROLE: Senior architect / code reviewer
FILES TO REVIEW: All files changed across Stages 1-3 (use git diff main..HEAD)
PLAN DOCUMENT: docs/plans/agent-browser-recording-plan.html
SDD: docs/design/agent-browser-recording.html
WORKING DIR: /path/to/workspace
REQUIREMENTS:
1. Read PLAN — list every Phase A deliverable (D-1, D0.1-3, D1, D2, D2.1, D2.2, D3, D6)
2. For each: verify code exists + wired + has test + user-facing flow works
3. Check tenant isolation across all new code paths
4. Check credentials masking — NO password values in any recorded_steps in any test
5. Check Vietnamese i18n — no hardcoded UI strings
6. Identify bugs, edge cases, error handling gaps. Tag [P0]–[P3]
7. Context7: verify Playwright API used is current (page.expose_function, locator strategies, download API)
8. Run tests: pytest backend + vitest UI; if code changed → rerun review (loop until 0 P0–P1)
9. Report: scope checklist, tech freshness table, issues+severity, fixes, test results
DO NOT: Add features beyond plan scope, refactor beyond scope
```

**Security Scan** (bắt buộc trước commit per `pre-commit-security.md`):
- Scan diff cho secrets/credentials/PII (especially recorded_steps fixtures)
- Pattern-based + semantic-based
- [BLOCK] → không commit. [WARN] → confirm. [INFO] → proceed

**Exit gate**:
- [ ] User can: open Agent Profile → click "Dạy agent" → see live screencast → record 5-step flow → see steps appear → stop → review → test run → file downloaded
- [ ] All Phase A deliverables ✅ (per plan §11 acceptance criteria)
- [ ] Backend tests pass + UI vitest passes
- [ ] Senior review: 0 P0–P1 findings remaining
- [ ] Tech freshness: no deprecated Playwright APIs (check against Context7 latest)
- [ ] Security scan: CLEAN (no [BLOCK])
- [ ] SDD complete at `docs/design/agent-browser-recording.html` (3 sections + Verification)
- [ ] Final E2E: deploy to local k8s (`./scripts/deploy-fast.sh`), run record + replay flow against a test HTML page, file ends up in MinIO

**Handoff**: `docs/_handoff/agent-browser-recording-done.md` (final):
- All deliverable checkboxes ✅
- API endpoints final list
- DB schema changes summary
- Known limitations (deferred to Phase B/C)
- Demo script for stakeholders

---

## ORCHESTRATOR INSTRUCTIONS

(Variant A — Kiro CLI with subagent tool)

1. Đọc lại `docs/plans/agent-browser-recording-plan.html` trước khi bắt đầu (W6 — stay on track)
2. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: `kiro_default`)
   - Sub-agent prompt PHẢI include: "Dùng Context7 (resolve-library-id + query-docs) verify dependencies trước khi code"
3. Verify exit gate (chạy migrations, test cross-tenant) + scope completeness (W3)
4. PASS → ghi handoff file → proceed Stage 2
5. FAIL → fix trong context, re-verify, KHÔNG skip
6. Lặp Stage 2, Stage 3
7. Stage 3: senior review sub-agent (W4) + security scan (W5) trước commit
8. Final: commit + push (sau khi security scan CLEAN)

## ERROR RECOVERY

- Sub-agent fail / partial → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- Context7 unavailable → proceed với best-known version, flag in SDD as "unverified"
- Senior review finds P0/P1 → fix immediately, rerun tests, rerun review (loop)
- Migration rollback needed → document rollback SQL in handoff, không destructive auto-rollback

## FINAL EXIT CRITERIA

(Copy from plan §11 — Phase A acceptance criteria)

- [ ] D-1: All session API endpoints reject cross-tenant access (E2E verified)
- [ ] D0: Fetch type schema validates sample recorded config; old configs still work
- [ ] D1: Record 5-step flow on test portal — all 5 steps captured, multi-strategy selectors, password masked
- [ ] D2: Replay → file in MinIO, duration < 60s
- [ ] D2.1: Selector fallback works (primary missing → secondary succeeds)
- [ ] D2.2: OTel spans visible, `agent_invocations` row per replay
- [ ] D3: User flow E2E: button → screencast → record → stop → review → test → activate
- [ ] D6: Test run shows pass/fail + screenshot on failure

**Workflow gates (bắt buộc thêm):**
- [ ] SDD exists at `docs/design/agent-browser-recording.html` — complete, not placeholder
- [ ] Context7 tech freshness: no deprecated Playwright APIs in new code
- [ ] Senior review verdict: APPROVED (0 P0–P1, scope 100%)
- [ ] Security scan: CLEAN (no [BLOCK] in final diff)
- [ ] All tests pass after senior review patches
- [ ] Vietnamese i18n complete (no hardcoded UI strings — grep audit)
