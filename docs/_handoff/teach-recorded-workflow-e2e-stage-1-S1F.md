# teach-recorded-workflow-e2e — Stage 1 · S1-F (T-6: R-1, R-16 core side)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted)

## Harness location (§13.1)
Orchestration + Observability. The **generic write doors** of a teach session now emit the events: `TeamsSessionStore.update` + `LockedSession.merge` (every draft write), `TeamsChatStore.append_message` (every chat row), and `step_recordings.bind` (every step↔recording binding). No per-route emit calls, so a new write route gets events for free. The live wake-up uses the existing `sse_bus` (local + Redis fan-out). Postgres rows are the source of truth, so no second bus was added.

## Files changed
| File | Change |
|---|---|
| `services/runtime/teach_events.py` | **new** — `KINDS`, `DOORS`, `append_in_tx(conn, …)`, `append(dsn, …)`, `publish(event)`, `list_since`, `purge_expired` + CLI `python -m services.runtime.teach_events [--days 30]`, door contextvar `set_door`/`current_door`, identity redaction of `content`/`card` |
| `services/api/routes_teach_events.py` | stub → `GET /teach/{session_id}/events` (SSE) + `bind_teach_door` dependency + gauge `agentos_teach_events_subscribers{door}` |
| `services/runtime/migrations/teach_session_events.py` | + `teach_session_events.door TEXT NULL`; + `team_sessions.draft_version`, `team_sessions.last_event_seq` (BIGINT NOT NULL DEFAULT 0), all `ADD COLUMN IF NOT EXISTS` |
| `services/api/routes_streams.py` | + `publish_run_frame(run_id, kind, data, *, tenant=None)`, `RunFrameInvalid`, `RUN_FRAME_KEYS` |
| **claimed** `services/api/teams_session_store.py` | `update(…, expect_version=None) -> int`: bumps `draft_version` and appends `draft_patch` in the same transaction, then publishes after commit. Also adds `sync_state()` and `draft_version()`. `locked_session` publishes merge events after commit. |
| **claimed** `services/api/_teams_session_locked.py` | `merge` bumps `draft_version` and appends `draft_patch`. Adds `claim_event_seq()` (the only new `team_sessions` SQL, kept in the owner's file per the dsn_guard inventory) and `DraftVersionStale`. |
| **claimed** `services/api/teams_chat_store.py` | the PG `append_message` appends a `chat_turn` event in the row's transaction |
| **claimed** `services/api/routes_teams_drafts.py` | `GET /teach?mine=1`; GET detail adds `draft_version` + `last_event_seq`; PATCH accepts `draft_version` and returns 409 `draft_version_stale`; router dependency `bind_teach_door` |
| **claimed** `services/api/routes_teams_chat.py` | router dependency `bind_teach_door` (still 400 LOC: one docstring line merged) |
| **claimed** `services/runtime/devices/step_recordings.py` | `bind` appends `recording.saved` |
| `services/tests/test_teach_rec_events.py`, `test_teach_rec_events_routes.py` | **new** (9 + 17 tests) |
| existing test edited: `services/tests/test_teams_session_store_pg_compat.py` | The pinned `team_sessions` column set now includes `draft_version` and `last_event_seq`. Trial keys are still not columns. |

## Contracts / shapes (Stage 2 Portal reducer + Cowork consume these)
**`GET /teach/{session_id}/events`**
- Owner-only: same tenant, and owner unless it is a legacy session without an owner. Any other caller gets **404**, including admins, because the contract says "owner only".
- Header `Last-Event-ID: <seq>` sets the resume point. If it is missing or unreadable, the stream replays from 0, i.e. the whole 30-day window.
- Frames look like `id: <seq>`, `event: <kind>`, `data: {"seq","kind","at","door","payload"}`, plus `: ping` every 25 s.
- Optional header `X-AgentOS-Door: portal|cowork` labels the gauge. Without it the label is `unknown`.

Events, with their kind, payload and door:

| `kind` | `payload` | `door` |
|---|---|---|
| `chat_turn` | `{turn_id, role: user\|assistant, content (identity-redacted), phase}` | user turn: the request's door; assistant turn: `server` |
| `draft_patch` | `{draft_version, changed: [patch keys]}` | the request's door, or `null` (background / unknown) |
| `recording.saved` | `{recording_id, version, step_key}` | the request's door, or `null` |
| `test_replay.started` / `test_replay.done` | `{test_replay_id, step_key, verdict}` | emitted by T-4 (see requests) |

- `changed` holds the raw top-level blob keys. For trial transitions these include internal keys such as `active_trial_run_id` and `trial_generation`. The client reloads `GET /teach/{id}` either way.
- The reducer must de-duplicate. `GET` reads the counters *before* the blob, so replaying from `last_event_seq` can repeat an event but never skip one. De-duplicate chat turns by `turn_id` + `role`.

**Write side**
- `GET /teach/{id}` adds `draft_version` and `last_event_seq` (ints ≥ 0).
- `PATCH /teach/{id}` with a `draft_version` that differs from the current one returns **409** with `{"detail":"draft_version_stale"}` and writes nothing. This also applies to a version-only body.
- If `draft_version` is omitted, the write is unchecked.
- The 200 response is `data: {session_id, draft_version, …changed}`.

**`GET /teach?mine=1`** filters to the caller's own sessions, even for an admin. The default is 0, which keeps the old behaviour.

**Run stream**
- `/runs/{run_id}/events` is kind-agnostic. It had no whitelist, so new kinds already pass through.
- Emitters **must** call `services.api.routes_streams.publish_run_frame(run_id, kind, data, tenant=…)`. It checks the closed shapes from the OpenAPI schemas and raises `RunFrameInvalid` on a bad shape:
  - **`map_item`**: required `{step_id, index (0 ≤ index < total), total, status ∈ pending|running|ok|failed|awaiting_login|account_mismatch}`; optional `child_step_id`, `row_label`.
  - **`awaiting_login`**: required `{step_id, origin, profile_mode}`; optional `job_id`, `row_label`, `profile_key`.
    - `profile_mode=isolated` requires a 64-hex `profile_key`.
    - `profile_mode=default` requires that it is absent or null.
  - **`run_result`**: `{run_id (= the run), narrative_status ∈ verified|held|none}`.
- Seq and resume behave as before: the bus keeps a per-pod monotonic id and `Last-Event-ID` replays from the 128-entry ring.

## Decisions (autonomous, for §D-19)
- **AD-S1F-1 Ordering.** `seq` comes from `team_sessions.last_event_seq` (UPDATE … RETURNING) inside the writer's transaction.
  - The row lock serialises writers, so the sequence is gapless and race-safe. There is no `max+1` and no retry loop.
  - The PK `(teach_session_id, seq)` is the backstop.
  - The 30-day purge never reuses a seq.
- **AD-S1F-2 Delivery.** The stream reads Postgres, both for replay and on each wake-up.
  - The `sse_bus` topic `teach_events:{id}` is only a wake-up.
  - A wake-up for a row that is not yet committed triggers a re-read every 0.25 s for up to 3 s, with a 5 s safety poll.
  - So a lost or early publish costs latency only.
  - `recording.saved` is published before its caller commits (`bind` does not own the transaction) and relies on this.
- **AD-S1F-3 Generic tier.** Events are emitted in the store/write doors, not per route. Every draft mutation increments `draft_version`, including background ones such as analysis and trial transitions.
- **AD-S1F-4 Door.** The door comes from header `X-AgentOS-Door` and is set per request through the async router dependency `bind_teach_door` (a contextvar). It is wired only on the drafts and chat routers. Directive/spec/recording routes write `door=null`.
- **AD-S1F-5 Status codes.** `GET`/`PATCH /teach/{id}` keep **403** for a non-owner, which is the existing behaviour pinned by `test_tenant_isolation.py` (×6) and `test_routes_teams_drafts.py`, even though the contract text says 404. The new events route returns 404.
- **AD-S1F-6 Redaction.** Chat `content` is identity-masked (regex layer, no NER) in the event payload. The transcript in `GET /teach/{id}` (`chat_history`) stays raw, so the other door may show masked tokens for CCCD/MST-like numbers. If redaction fails, the text is dropped rather than stored raw.

## Tests (PG 5434, `-n 0`, worker `teach_s1f`)
- New: `test_teach_rec_events.py` + `test_teach_rec_events_routes.py` → **26 passed**.
- What they cover:
  - seq is gapless under 8×10 concurrent appends;
  - Last-Event-ID replay, then live tail within 2 s;
  - a lost wake-up is recovered by the poll;
  - owner-only 404;
  - 409 on a stale `draft_version`;
  - the sync counters on GET;
  - `mine=1`;
  - the chat route emits both turns with doors;
  - locked transitions emit `draft_patch`;
  - redaction;
  - `recording.saved`;
  - purge;
  - 1 valid and 9 malformed run frames.
- **Red-when-removed** was verified by mutation for 13 fixes, and each test failed. The fixes were:
  - owner check;
  - `mine`;
  - `expect_version`;
  - chat door dependency;
  - frame validation;
  - redaction;
  - wake-up;
  - chat event;
  - merge event;
  - bind event;
  - sync counters;
  - 409 mapping;
  - row-lock seq.
- Regression set: `test_routes_teach*`, `test_routes_teams*`, `test_teams_*`, `test_sse_*`, `test_tenant_isolation`, `test_device_recordings_teach_binding`, `test_teach_recorded_migrations`, `test_teach_device_steps`, `test_chat_undo_full_snapshot`, `test_v2_setup*`, `test_mcp_teach_proposal`. Result: **644 passed, 3 failed** on the first run.
  - 2 of the failures were mine (`test_teams_session_store_dsn_guard` inventory/class pins). Fixed by moving the new `team_sessions` SQL and `DraftVersionStale` into `_teams_session_locked.py`; the rerun of the affected files gave 97 passed.
  - 1 is pre-existing: `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes` is **red on clean HEAD** (proved in a detached worktree; the facade signature takes `source_key` before the principal).
- `ruff` is clean on every touched file. `scripts/lint-guardrails.sh` (whole repo) gives PASSED WITH WARNINGS, and none of the warnings point at my files.
- LOC: routes_teach_events 168, routes_streams 160, routes_teams_drafts 387, routes_teams_chat 400, teams_session_store 485, teach_events 219.

## Versions (Context7)
- sse-starlette 2.4.1: `EventSourceResponse(ping=, ping_message_factory=)` and `ServerSentEvent(data, event, id, comment)` are current per Context7 `/sysid/sse-starlette`.
- psycopg 3.3.6 and prometheus_client 0.26.0: existing repo patterns, nothing new introduced.

## REQUESTS TO OTHER OWNERS
1. **T-4 (S1-D)** — emit `test_replay.started` when the replay is created and `test_replay.done` when the verdict lands. Use `teach_events.append_in_tx(conn, session_id=teach_session_id, kind="test_replay.started"|"test_replay.done", tenant_id=…, payload={"test_replay_id", "step_key", "verdict"})`, call `teach_events.publish(event)` after commit, or use `teach_events.append(dsn, …)` for a standalone write.
2. **T-3 / T-4 / T-5 emitters** — publish `map_item`, `awaiting_login` and `run_result` only through `routes_streams.publish_run_frame`, not through raw `sse_bus.publish_sync`.
3. **Orchestrator / contracts:**
   - Add header parameter `X-AgentOS-Door: portal|cowork` to the teach write routes and to `/teach/{id}/events` in `agentos-core.yaml`.
   - Decide whether `GET`/`PATCH /teach/{id}` should change from 403 to 404 for a non-owner (AD-S1F-5). Changing it means editing about 8 pinned assertions in `test_tenant_isolation.py` and `test_routes_teams_drafts.py`.
   - `GET /teach` gains query `mine` in code; the contract already has it.
4. **BFF owner** — stamp `X-AgentOS-Door: portal` on proxied `/teach/*` requests, or forward the header. **T-10 Cowork** — send `X-AgentOS-Door: cowork`.
5. **T-9 / T-10 (Stage 2):**
   - The reducer applies `chat_turn` (de-duplicated by `turn_id` + `role`).
   - On `draft_patch` / `recording.saved` / `test_replay.*`, reload with `GET /teach/{id}`.
   - On a 409 `draft_version_stale`, reload.
   - Subscribe with `Last-Event-ID = last_event_seq` from the GET.
6. **v2 facade** (`routes_v2_setup.v2_patch_draft`, not mine) — after the engine PATCH it calls a second `store.update` for the schedule fields, so the returned `draft_version` is one behind. Return `store.draft_version(sid)` there.

## Debt (for the orchestrator to ledger)
- P2: the retention purge (`python -m services.runtime.teach_events`) has no scheduler. The repo has no periodic cleanup job; `memory.maintenance` has none either. Wire a k8s CronJob or Temporal schedule.
- P3: the door is only bound on the drafts and chat routers, so directive/spec/recording-binding events carry `door=null` (AD-S1F-4).
- P3: `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes` is red on clean HEAD.
- P3: `routes_teams_chat.py` is at exactly 400 LOC (the budget).
- Incident note: the session scratchpad is shared. A mutation-test backup named `mut.bak` collided with another agent's file of the same name, and my `routes_teach_events.py` was briefly overwritten with the content of `routes_recording_versions.py`.
  - I restored it, verified it, and deleted `mut.bak`.
  - The other agent's `routes_recording_versions.py` is byte-identical to its own backup, so it was not damaged.
  - Agents should use unique scratch names.
