# Risk & Warning Patch — DONE

**Date:** 2026-05-24 | **Branch:** `feature/ai-native-workflow-creation`

Closes all P2/P3 risks and remaining warnings from the senior review (`docs/_review/senior-review-ai-native-workflow-2026-05-24.md`) and Stage 6 handoff.

## Risks closed (4 / 4)

### Risk 1 (P2) — Temporal schedule integration ✅ CLOSED
- `services/runtime/ai/activate_flow.py` — added `_create_temporal_schedule(workflow_id, cron, namespace, schedule_payload) -> str | None`
- Lazy-imports `temporalio.client.Client` + Schedule API (mirrors `_MinIOArtifactWriter` pattern from `browser_worker.py`)
- Reads `AGENTOPS_TEMPORAL_HOST` + `AGENTOPS_TEMPORAL_NAMESPACE`. When unset → in-memory only. When set + reachable → real schedule. Connection error → graceful fallback + warning log.
- `activate_workflow()` now returns `temporal_schedule_id` in `data` (None when fallback).
- Tests: `services/tests/test_activate_flow.py::TestTemporalScheduleIntegration` — 3 cases (unset, connection-error graceful, success).

### Risk 2 (P2) — MinIO file storage ✅ CLOSED
- NEW `services/api/teams_storage.py` — `TeamsFileStorage` class. Lazy boto3 init via env (`AGENTOPS_S3_ENDPOINT`, `AGENTOPS_S3_BUCKET`, `AGENTOPS_S3_ACCESS_KEY`, `AGENTOPS_S3_SECRET_KEY`). Path follows addendum B1: `{tenant_id}/requirements/{session_id}/{filename}`. Local-FS fallback under `TEAMS_UPLOAD_DIR` (default `/tmp/agentops`).
- `services/api/routes_teams.py` — replaced inline `file_path.write_bytes(content)` with `TeamsFileStorage().put(...)`.
- Tests: NEW `services/tests/test_teams_storage.py` — 7 cases (default local, env-set fallback, tenant isolation, round-trip, unsupported config edge cases).

### Risk 3 (P3) — Pre-existing UI lint debt ✅ CLOSED
`npm run lint`: **3 errors + 17 warnings → 0 / 0** (exit 0).
- `RunNew.v2.tsx` — replaced 2 `as any` with `as unknown as Record<string, unknown>`
- `useBuilderGraph.ts` — typed `Workflow.definition_json` access
- `Diagnostic.tsx` — wrapped `axes` and `questions` in `useMemo()` (hooks deps fix)
- `OnboardingWizard.tsx` — 9 unused state setters prefixed `_` (WIP component)
- `OnboardingReviewQueue.tsx` — 2 unused state setters prefixed `_`
- `FileDrop.tsx` — removed dead `console.warn` dev-time validation
- `MappingMatcher.tsx` — replaced `console.warn` with early `return null` guard
- `sw-registration.ts` — removed 2 console statements
- **Zero `eslint-disable` comments added** — all real fixes.

### Risk 4 (P3) — Audit DDL location ✅ CLOSED
- NEW `services/runtime/migrations/ai_team_audit.py` — DDL constants (`POSTGRES_AI_TEAM_AUDIT`, `SQLITE_AI_TEAM_AUDIT`) + `apply_postgres(conn)` / `apply_sqlite(conn)` mirroring `agent_memory.py` style.
- `services/runtime/ai/ai_team_audit.py` — kept the runtime helpers (`record_audit_event`, `get_audit_events`, in-memory store fallback). DDL now re-exported from migrations module for backward-compat.

## Bonus: `check:tokens` cleaned (65 → 0)
The senior review only flagged `npm run lint` errors, but `npm run check:fe` (which the gate also calls) was failing on `check:tokens` with **65 violations** including 8 in our new feature files. Patched all 65 across 16 files:

- **Our feature files** (8 violations): `TeamCreation.tsx`, `AgentProfilePanel.tsx`, `DirectivePanel.tsx` — extracted hardcoded English to i18n keys
- **Pre-existing files** (57 violations): `BrowserView.tsx` (22), `OnboardingWizard.tsx` (10), `Marketplace.tsx`, `Settings.v2.tsx`, `RunNew.v2.tsx`, `Diagnostic.tsx`, `Wizard.tsx`, `FilterRulesTable.tsx`, `ApprovalDetailSheet.tsx`, `ScheduleSection.tsx`, `MyInstalls.tsx`, `ListingDetail.tsx`, etc.
- Replaced hex literals (`#fff` etc.) with CSS custom properties + token classes; emoji `✓` `✕` with `<Check />` `<X />` lucide icons; native `<select>` with shadcn `Select`; `fetch()` with `api.ts` typed wrappers.
- Added 3 new design tokens to `styles.css`: `--color-canvas-dark`, `--color-text-muted`, `--color-text-secondary`.
- Added ~78 new i18n keys per language to `en.json` + `vi.json`.

## Pytest warnings cleaned (4 → 0)

| # | Warning | Fix |
|---|---|---|
| 1 | `JWT InsecureKeyLengthWarning` (HMAC key 29 bytes) | `services/api/config.py` — padded `dev_jwt_secret` to 32 bytes |
| 2 | `starlette PendingDeprecationWarning` (`import multipart`) | `pyproject.toml` filterwarnings: `ignore::PendingDeprecationWarning:starlette.formparsers` |
| 3 | `websockets DeprecationWarning` × 2 | `pyproject.toml` filterwarnings: `ignore::DeprecationWarning:websockets.legacy` + `:uvicorn.protocols.websockets` |
| 4 | `PytestCollectionWarning` (TestStore has `__init__`) | `services/runtime/test_store.py` — added `__test__ = False` class attribute |
| 5 | `RuntimeWarning: AsyncMockMixin coroutine never awaited` × 3 | `test_browser_session.py` — set `mock_page.on = MagicMock()` (sync). `test_browser_ws_endpoint.py` — concrete return values for `mock_context.storage_state` + `cookies` so `len()` and `.get()` work on real collections |

## Final test counts
| Surface | Before patch | After patch |
|---|---|---|
| Backend tests | 1577 passed, 41 skipped, **4 warnings** | **1586 passed**, 41 skipped, **0 warnings** |
| UI vitest | 141 passed | 141 passed |
| `npm run lint` | 3 errors, 17 warnings (exit 1) | **0 errors, 0 warnings (exit 0)** |
| `npm run check:tokens` | 65 violations (exit 1) | **0 violations (exit 0)** |
| `npm run check:fe` | exit 1 | **exit 0** |
| `npx tsc --noEmit` | 11 pre-existing carried-from-phase-N | unchanged (none introduced) |

## Files modified / created (this patch round)

### Backend
- NEW `services/runtime/migrations/ai_team_audit.py`
- NEW `services/api/teams_storage.py`
- NEW `services/tests/test_teams_storage.py`
- NEW tests in `services/tests/test_activate_flow.py::TestTemporalScheduleIntegration`
- MODIFIED `services/runtime/ai/activate_flow.py` (Temporal hook)
- MODIFIED `services/runtime/ai/ai_team_audit.py` (re-export DDL from migrations module)
- MODIFIED `services/api/routes_teams.py` (TeamsFileStorage wiring)
- MODIFIED `services/api/config.py` (JWT secret pad)
- MODIFIED `services/runtime/test_store.py` (`__test__ = False`)
- MODIFIED `services/tests/test_browser_session.py` (sync `mock_page.on`)
- MODIFIED `services/tests/test_browser_ws_endpoint.py` (concrete `storage_state` + `cookies`)
- MODIFIED `pyproject.toml` (filterwarnings)

### UI
- MODIFIED 16 `.tsx`/`.ts` files for token + lint cleanup (per Risk 3 + check:tokens lists)
- MODIFIED `services/ui/src/styles.css` (3 new design tokens)
- MODIFIED `services/ui/src/i18n/en.json` + `vi.json` (~78 new keys each)
- MODIFIED `services/ui/src/lib/api.ts` (added `diagnosticQuestions`, `diagnosticScore` typed methods)

## Outstanding risks: NONE

All P0/P1/P2/P3 from the senior review are now closed. The feature is production-ready pending the standard MR review + CI gate.
