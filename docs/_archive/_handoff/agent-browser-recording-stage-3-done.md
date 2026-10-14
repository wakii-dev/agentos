# Agent Browser Recording — Stage 3 Done

> Completed: 2026-05-25
> Deliverables: D3 (Recording UI), D6 (Test Run UI), D2.1 (Selector Resilience), D2.2 (Replay Observability)

## Files Created/Modified

### Created
- `services/ui/src/pages-next/builder/RecordingStudio.tsx` — Recording Studio page (167 LoC)
- `services/ui/src/pages-next/builder/RecordingReview.tsx` — Recording Review + Test Run page (191 LoC)
- `services/ui/src/pages-next/builder/RecordingStudio.test.tsx` — 2 vitest tests
- `services/ui/src/pages-next/builder/RecordingReview.test.tsx` — 3 vitest tests

### Modified
- `services/ui/src/components/builder/AgentProfilePanel.tsx` — Added "Dạy agent" button for fetch archetype
- `services/ui/src/App.tsx` — Added 2 route registrations + lazy imports
- `services/ui/src/lib/api.ts` — Added 5 recording API methods
- `services/ui/src/types/api.ts` — Added Recording types (63 lines)
- `services/ui/src/i18n/vi.json` — +25 i18n keys
- `services/ui/src/i18n/en.json` — +25 i18n keys
- `services/runtime/replay_engine.py` — Added observability (metrics, agent_invocations, strategy_used tracking), updated docstring
- `services/runtime/observability.py` — Added `get_meter()` helper
- `services/tests/test_replay_engine.py` — +8 tests (5 selector resilience + 3 observability)
- `docs/design/agent-browser-recording.html` — Appended Stage 3 sections (4 subsections)

## New Routes Registered

| Path | Component |
|------|-----------|
| `/builder/agents/:agentId/recording-studio` | `RecordingStudio` |
| `/builder/agents/:agentId/recordings/:recordingId/review` | `RecordingReview` |

## New api.* Methods

```typescript
recordingStart(agentId, body: { target_url, success_pattern? }) → POST /v1/agents/{id}/recordings/start
recordingStop(agentId, recordingId) → POST /v1/agents/{id}/recordings/{rid}/stop
recordingList(agentId) → GET /v1/agents/{id}/recordings
recordingGet(agentId, recordingId) → GET /v1/agents/{id}/recordings/{rid}
recordingTestRun(agentId, recordingId, body: { dynamic_params, session_id? }) → POST /v1/agents/{id}/recordings/{rid}/test-run
```

## New i18n Keys

- 25 keys added to both vi.json and en.json
- Prefixes: `agent_profile.teach.*`, `recording_studio.*`, `recording_review.*`

## New Backend Tests

- +5 tests: `TestSelectorResilience` (data-testid fallback, aria-label fallback, role-name, text, css, all-fail)
- +3 tests: `TestReplayObservability` (OTel spans, agent_invocations row, metrics)
- Total delta: +8 new backend tests (1510 → 1518 passed)

## New Frontend Tests

- +2 tests: RecordingStudio (step events render, stop navigates)
- +3 tests: RecordingReview (renders steps, sensitive masked, test run works)
- Total: 5 new vitest tests

## Context7 Verified Versions

| Library | Version | Status |
|---------|---------|--------|
| @tanstack/react-query | v5.60.5 | OK — useMutation object signature, isPending |
| react-router-dom | v6.30.3 | OK — useNavigate(), useParams<T>() |
| opentelemetry-python | SDK latest | OK — get_meter_provider().get_meter(), create_counter(), create_histogram() |

## Deviations from Plan

| Item | Deviation | Reason |
|------|-----------|--------|
| BrowserView reuse | Extracted WS pattern inline instead of shared component | BrowserView is tightly coupled to session capture (different message types, capture button). Shared component would need too many props/callbacks for minimal code savings. |
| RecordingReview type cast | Uses `as unknown as Promise<Recording>` | api.recordingGet returns inline type; cast needed for useQuery generic. No `(api as any)` used. |
| replay() signature | Added `store` and `agent_id` optional params | Needed for D2.2 agent_invocations. Backward compatible — existing callers unaffected. |

## Demo Script (End-to-End UI Flow)

1. Open Builder → select a fetch-type agent → Agent Profile Panel opens
2. Click **"Dạy agent"** button → navigates to `/builder/agents/{id}/recording-studio`
3. Recording Studio loads → starts recording session via API → WebSocket connects
4. Interact with browser (click, type, navigate) → steps appear in right panel in real-time
5. Click **"Dừng ghi"** (or press Escape) → recording stops → navigates to Review page
6. Review page shows all recorded steps with descriptions
7. Expand a step → see selectors in priority order + value (masked if sensitive)
8. Click **"Test Run"** → replay executes → shows success/failure + duration
9. Click **"Kích hoạt"** → recording becomes active → navigates back to Builder with toast
10. Return to Agent Profile → button now shows **"Xem bản ghi"** → links to review page
