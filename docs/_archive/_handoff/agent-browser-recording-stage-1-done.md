# Agent Browser Recording — Stage 1 Done

> Completed: 2026-05-25
> Deliverables: D-1, D0.1, D0.2, D0.3

## Files Created/Modified

### Modified
- `services/runtime/session_vault.py` — tenant_id column, migration logic, tenant params on all methods
- `services/runtime/migrations.py` — tenant_id in sessions DDL, agent_recordings wiring
- `services/runtime/agent_types/__init__.py` — import _schemas, merge into fetch config_schema
- `services/api/app.py` — _vault_tenant helper, tenant filtering on all session endpoints

### Created
- `services/runtime/agent_types/_schemas.py` — RECORDED_STEP_SCHEMA, FETCH_RECORDED_CONFIG_SCHEMA
- `services/runtime/migrations/agent_recordings.py` — agent_recordings table DDL (PG + SQLite)
- `services/tests/test_session_vault_tenant.py` — 8 vault tenant isolation tests
- `services/tests/test_sessions_api_tenant.py` — 4 API cross-tenant tests
- `services/tests/test_agent_types_fetch_extended.py` — 11 schema validation tests
- `docs/design/agent-browser-recording.html` — SDD (Stage 1 section)

## Migration File Paths
- `services/runtime/migrations/agent_recordings.py` (new table)
- `services/runtime/migrations.py` (sessions tenant_id ALTER + index)
- `services/runtime/session_vault.py` (SQLite migration in __init__)

## Test Count
- Before: 1466 passed, 16 failed (pre-existing), 17 skipped
- After: 1489 passed, 16 failed (pre-existing), 17 skipped
- Delta: +23 new tests (8 vault + 4 API + 11 schema)

## Schema Field Reference (for Stage 2 import)

### RECORDED_STEP_SCHEMA properties
| Field | Type | Required | Notes |
|-------|------|----------|-------|
| seq | integer (min 0) | ✅ | Step sequence number |
| action | enum | ✅ | navigate, click, input, select, wait, download, wait_manual |
| selectors | array of {strategy, value} | | strategy: data-testid, aria-label, role-name, text, css, xpath |
| value | string\|null | | Input value (null for sensitive) |
| url | string | | For navigate action |
| filename_pattern | string | | For download action |
| timeout_seconds | integer (default 30) | | |
| dynamic | boolean (default false) | | Step has runtime-variable content |
| sensitive | boolean (default false) | | Value should be masked |
| description_auto | string | | Auto-generated description |
| description_user | string | | User-provided description |

### FETCH_RECORDED_CONFIG_SCHEMA properties
| Field | Type | Notes |
|-------|------|-------|
| access_method | enum: browser_recording, manual_steps, rest_api | |
| recording_id | string | References agent_recordings.id |
| dynamic_params | object (additionalProperties: string) | Runtime substitutions |
| session_phase_end | integer (min 0) | Skip steps before this seq during replay |
| output | object {type: file\|json, save_to: minio\|return} | |

## Confirmation
- tenant_id column populated for all rows via DEFAULT '__legacy__'
- New sessions created via API get tenant_id = caller's username (from Principal)
- Idempotent: migrations safe to run multiple times on existing DBs

## API Contract Changes

| Endpoint | Behavior Change |
|----------|----------------|
| POST /sessions/start | Now stores tenant_id from caller |
| POST /sessions/{id}/capture | Returns 404 if session belongs to different tenant |
| GET /sessions | Only returns sessions matching caller's tenant |
| GET /sessions/{id} | Returns 404 (not 403) for cross-tenant |
| POST /sessions/{id}/revoke | Returns 404 for cross-tenant |
| WS /sessions/{id}/browser | Closes 4004 for cross-tenant |

## Known Limitations / Deferred

- **browser_worker.py vault.get() not yet tenant-scoped** — The worker calls `vault.get()` without tenant_id (internal caller path). Stage 2 will plumb tenant_id through FetchJob when replay engine consumes recordings.
- **platform.admin cross-tenant access** — Plan says platform.admin can act cross-tenant, but Stage 1 uses simple per-tenant view (admin sees only their own tenant = "admin.platform"). Cross-tenant admin access is deferred to Stage 2/3 or a separate RBAC enhancement.
- **No backfill script for existing sessions** — Existing rows get '__legacy__' default. A backfill to assign real tenant_ids based on actor field is deferred (requires mapping actor → tenant which may need Keycloak lookup).

## Context7 Verified Versions
- psycopg: 3.2.10 (latest stable)
- jsonschema: 4.25.1 (latest stable)
