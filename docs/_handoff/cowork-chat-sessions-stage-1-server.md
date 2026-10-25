# cowork-chat-sessions — Stage 1 (SERVER) done

> Contract H1 §1–§5 (`docs/_handoff/cowork-chat-sessions.md`). Branch `feat/datnm11/cowork-chat-sessions`,
> worktree `wt-chat`. Not committed, not deployed. Harness: Context (thread rebuilt from typed rows,
> one KB conversation per thread) · Security (owner-only, 404) · Observability (write metric).

## Files

| File | Change |
|---|---|
| `services/runtime/migrations/cowork_conversations.py` | NEW — 3 tables + indexes + tenant RLS |
| `services/runtime/migrations/_status_vocab.py` | + vocab `cowork_conversations.{title_source,status}`, `cowork_turns.role`, `cowork_conversation_links.kind` |
| `services/runtime/migrations/_steps_platform.py` | + `_apply_cowork_chat_sessions_postgres`, called last in `_apply_device_layer_postgres` |
| `services/runtime/cowork_conversation_store.py` | NEW — the only reader/writer of the tables (write path, KB reuse, list/get/rename/hide, links) |
| `services/runtime/cowork_my_work.py` | NEW — "Việc của tôi" merge (runs + teach), buckets, title rule |
| `services/api/_cowork_transcript.py` | NEW — `record_turn`: wraps the `/chat` stream, stores the exchange after it |
| `services/api/routes_cowork_conversations.py` | NEW — the 5 endpoints |
| `services/api/_app_bootstrap.py` | registers the router next to `routes_chat_gateway` (:328, :357) |
| `services/api/routes_chat_gateway.py` | :51 import; :259 passes `conversation_id` to `run_turn`; :395 wraps the stream in `record_turn` (still 400 LOC) |
| `services/runtime/ai/surface_cowork.py` | `run_turn(conversation_id=…)` → `_kb_answer(cowork_conversation_id=…)` (:207, :233, :377) |
| `services/runtime/ai/chat_attachment_turn.py` | :216 passes the attachment's conversation id to `run_turn` |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` | 4 paths / 5 operations, tag `cowork`, 10 `Cowork*` schemas; `make contracts-gen` ok |
| `services/tests/test_cowork_conversations_migration.py`, `test_cowork_conversation_store.py`, `test_cowork_conversation_routes.py` | NEW — 13 + 15 + 27 tests |

## Schema (DDL summary)

- `cowork_conversations`: `conversation_id TEXT PK` (`^conv_[0-9a-f]{12}$`, checked in the store before any SQL), `tenant_id`, `owner_id`,
  `title TEXT ''`, `title_source auto|user`, `status active|hidden` (soft delete), `kb_conversation_id TEXT NULL`,
  `created_at/updated_at/last_turn_at TIMESTAMPTZ`. Index `(tenant_id, owner_id, status, last_turn_at DESC)`.
- `cowork_turns`: `turn_id TEXT PK` (`ctu_` + 16 hex, server-minted), `conversation_id` FK, `tenant_id`, `seq INT` UNIQUE per conversation
  (assigned under `SELECT … FOR UPDATE` on the conversation row), `role user|assistant|notice`, `text`, `cards JSONB` (CHECK array), `created_at`.
- `cowork_conversation_links`: PK `(conversation_id, kind, ref_id)`, `kind run|teach|confirm`, `turn_id` FK (assistant turn), `tenant_id`, `created_at`.
  Index `(tenant_id, kind, ref_id)`.
- All three: `ENABLE ROW LEVEL SECURITY` + `<table>_tenant` policy (declarative, same as `chat_attachments`; every query also filters tenant + owner).

## Write path (H1 §2)

`routes_chat_gateway.chat` → `StreamingResponse(record_turn(stream, …))` for EVERY turn kind (text/chip/form/confirm/attachment/sheet).
`record_turn` relays frames unchanged and observes them: `text-delta` → assistant text, `data-chat_card` → cards, `error` → a `notice` turn.
In `finally` (shielded, `asyncio.to_thread`, own pooled connection) it calls `cowork_conversation_store.record_exchange`:
creates the thread on first write (`INSERT … ON CONFLICT DO NOTHING`, auto title = first user text, whitespace collapsed, ≤60 chars, `…` when cut),
appends user turn + assistant turn (+ notice), re-validates cards with `validate_card`, drops `thinking`, inserts links:

- `run` ← `run_id` of `run_status` / `run_result` / `error_recovery` / `approval` cards;
- `confirm` ← `turn_id` of a `confirm` card (the key of its `human_tasks` row, `chat_confirm`);
- `teach` ← session id of a `next_steps` link `/workflows/new/<id>` (`chat_kinds.TEACH_PATH`).

User text for non-text messages (never an id): chip "Chọn một gợi ý", form "Gửi biểu mẫu", attachment without a sentence "Gửi tệp đính kèm",
confirm "Đồng ý"/"Thôi". A thread whose first turn was a click gets the first typed text as its title later.
Not stored: malformed id (outcome `invalid_id`), a thread owned by someone else (`foreign`). Any exception → logged +
`agentos_cowork_transcript_write_total{outcome="failed"}`; the turn's frames are already delivered. A client that disconnects mid-stream
still gets what it received stored (the `finally`).

## KB reuse (H1 §3)

`surface_cowork._kb_answer` now: `kb_conversation_for(thread)` → reuse when it is still the caller's ACTIVE `kb_conversation`;
else `create_conversation` + `bind_kb_conversation` (creates the Cowork row if it does not exist yet, sets `kb_conversation_id`;
never rolls back, no row lock — it runs on the KB turn's connection). No/invalid/foreign thread id ⇒ a fresh KB conversation as before.
Archived in Portal ⇒ a new one is made and re-bound.

## API (H1 §4) — permission `intent.route` (same as `POST /chat`), no `/api` prefix in decorators

Errors: foreign / unknown / hidden / malformed id → `404 {"detail":{"error":"CONVERSATION_NOT_FOUND"}}` (KB envelope);
`?page|offset|per_page` → `400 OFFSET_PAGINATION_UNSUPPORTED`; foreign cursor → `400 INVALID_CURSOR`; bad body / filter → `422`.

```http
GET /api/cowork/conversations?limit=50&cursor=<next_cursor>&q=tiktok
200 {"conversations":[{"conversation_id":"conv_0123456789ab","title":"Cập nhật 5 link TikTok",
      "updated_at":"2026-10-25T11:02:03.120000+00:00","last_turn_at":"2026-10-25T11:02:03.120000+00:00"}],
     "next_cursor":null,"has_more":false}
```
Active only, ordered `(last_turn_at DESC, conversation_id DESC)`, `limit` clamped 1–200, `q` ≤100 chars, title OR any turn text, diacritic-insensitive (`kb_unaccent`), no wildcards.

```http
GET /api/cowork/conversations/conv_0123456789ab?limit=50&before=3
200 {"conversation":{"conversation_id":"conv_0123456789ab","title":"Cập nhật 5 link TikTok","updated_at":"…",
      "last_turn_at":"…","title_source":"auto","created_at":"…"},
     "turns":[{"turn_id":"ctu_9f…","seq":1,"role":"user","text":"Cập nhật 5 link TikTok","cards":[],"created_at":"…"},
              {"turn_id":"ctu_a0…","seq":2,"role":"assistant","text":"Dạ, em làm.","cards":[{"card":"run_status","run_id":"run_abc123",…}],"created_at":"…"}],
     "has_more":false}
```
Newest `limit` turns (1–200), ascending inside the page. **`before` = the `seq` of the oldest turn in hand** (integer, ≥1) — no opaque cursor needed.

```http
PATCH /api/cowork/conversations/conv_0123456789ab   {"title":"Việc TikTok"}
200 {"conversation":{"conversation_id":"conv_0123456789ab","title":"Việc TikTok","updated_at":"…","last_turn_at":"…","title_source":"user"}}

POST /api/cowork/conversations/conv_0123456789ab/hide
200 {"conversation_id":"conv_0123456789ab","status":"hidden","changed":true}      # again → "changed":false
```
Title 1..120 chars, whitespace collapsed, blank → 422. `extra` body fields → 422.

```http
GET /api/cowork/my-work?filter=running|needs_me|done|failed&limit=50&cursor=<next_cursor>
200 {"items":[{"kind":"run","id":"run_a","title":"Cập nhật chỉ số – links","status":"running",
               "started_at":"2026-10-25T10:00:00+00:00","finished_at":null,"conversation_id":"conv_0123456789ab"},
              {"kind":"teach","id":"ts_1","title":"Dạy việc đối soát","status":"needs_me",
               "started_at":"…","finished_at":null,"conversation_id":null}],
     "next_cursor":"…","has_more":true}
```
- Runs scoped like `GET /runs` for a non-admin (tenant incl. legacy blank tenant; started by me, or unattended runs of workflows I own); admins NOT widened.
  Teach = `team_sessions` with `data->>'owner' = me` (as `/teach?mine=1`). Ordered `(started_at DESC, kind:id DESC)`.
- `status` is the BUCKET: run `pending|running`→running, `awaiting_approval|awaiting_login`→needs_me, `succeeded|partially_failed|degraded`→done,
  `failed|cancelled`→failed; teach `draft|analyzed|proposed` (and unknown)→needs_me, `activated|deactivated`→done, `failed`→failed.
  Teach `finished_at` = `updated_at` when done/failed.
- `conversation_id` = the caller's ACTIVE thread linked to the item (from `cowork_conversation_links`), else null.

### Title rule for my-work (`cowork_my_work.display_title`, documented in the module)
1. run → `workflows.name`; teach → name of the non-archived workflow the session activated (`workflows.activated_by_session`), else `data->>'name'`;
2. a candidate that looks like an id (`looks_like_id`: no space and `xx_…<token with a digit>`, bare hex ≥8, or uuid) is rejected;
3. fallback built from the row: `"Việc đã chạy lúc HH:MM ngày dd/mm"` / `"Phiên dạy việc lúc HH:MM ngày dd/mm"` (tenant time zone, `config.tenant_timezone`).

## Tests (real PG, `-n 0`)

New: `test_cowork_conversations_migration.py` 13 · `test_cowork_conversation_store.py` 15 · `test_cowork_conversation_routes.py` 27 = **55 passed**
(migration applied twice; RLS/owner 404; write path turns+links, thinking never stored, storage failure keeps the turn + metric; KB reuse
same/other thread/archived/foreign; API bodies validated against the OpenAPI schemas; my-work merge, filters, paging, titles).
Existing tests of touched modules — 21 files, **310 passed**: `test_chat_attachments, test_chat_gateway_routes, test_chat_page_read_turn,
test_cowork_sheet_row_enrich_migrations, test_guard_surfaces, test_intent_chat_kinds, test_kb_governance_boot_wiring, test_mcp_chat_tool,
test_migration_registry_split, test_page_read_chat_integration, test_s26a_migrations_pg, test_skills_type_persist, test_surface_cowork_definition,
test_tb_perm_members_api, test_teach_recorded_migrations, test_workforce_org_seed, test_migration_index_status_logic, test_migration_pg_integration,
test_workforce_contract, test_api_route_prefixes, test_kb_openapi_route_coverage`.
ruff clean; `lint-guardrails.sh` no BLOCK on these files; error-contract baseline guard passed.

## For Stage 2 (host IPC + Cowork FE)

- Keep sending `conversation_id = conv_ + 12 hex` (`apps/cowork/src/api.ts:96`); any other shape is chatted with but NOT stored.
- Resume = `GET /cowork/conversations/{id}` → render `turns[].text` + `turns[].cards` through the existing card registry; older page with `before=<turns[0].seq>`.
  A `notice` turn = an in-stream error text. Cards are exactly the streamed ones minus `thinking`.
- After a `POST /chat` finishes, the thread exists server-side (first turn creates it); refresh the sidebar then. Storage is best effort — the FE must not
  assume a turn is stored if the stream was cut very early.
- Hidden threads 404 on GET; a new turn posted to a hidden id is NOT re-activated (rows are still appended — see open point).
- my-work `id` is a raw id for navigation only — show `title`; open a run via the existing Runs tab by `id`; "Mở hội thoại" when `conversation_id` ≠ null.
- Generated types: `contracts/generated/ts/openapi.ts` (`CoworkConversationPage`, `CoworkConversationDetail`, `CoworkMyWorkPage`, …).

## Autonomous decisions / open points (for the orchestrator)

- Permission for all 5 routes = `intent.route` (whoever may chat in Cowork). No new permission key.
- `before` on the transcript is the integer `seq` (H1 lists only `has_more`, so no extra cursor field was added).
- List order = `last_turn_at` (renaming does not reorder the sidebar); `updated_at` still returned.
- A turn posted to a HIDDEN thread is still appended (owner matches) but the thread stays hidden. If B wants "posting un-hides", it is a one-line change in `record_exchange`.
- `generated/python/openapi_models.py` renumbers anonymous enums (`Status16`…); nothing imports those names (grepped).
