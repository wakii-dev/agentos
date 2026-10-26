# cowork-sheet-row-enrich — Stage 1 · D1 done (H8 server: chat attachments)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` · reads `…-stage-0-done.md` (DDL `chat_attachments`, used as-is).
> Date 2026-10-25 · no commit / push / stash · no port-forward opened.
> Harness components: **Security** (ownership before the stream, Cowork input guard on filename + sentence) · **Context** (the row grounds a turn on the MinIO object) · **Orchestration** (one frame sequencer).

## 1. Files changed

| File | Change |
|---|---|
| `services/runtime/chat_attachments_store.py` | **new** — `create(conn, *, tenant_id, user_sub, conversation_id, object_key, filename, size_bytes, sha256) -> "att_"+16hex`; `get_owned(conn, *, tenant_id, user_sub, conversation_id, attachment_id) -> dict \| None` (`status='active'` only; every refusal is the same `None`). Parameterised SQL, explicit `tenant_id` filter (RLS = backstop, same as `workflow_param_sets_store`). Takes a `dict_row` psycopg conn (the `Store._conn` door). Exports `ATTACHMENT_ID_PATTERN = ^att_[0-9a-f]{16}$`. |
| `services/api/routes_uploads.py` | new form field `conversation_id`; new helper `_upload_chat_attachment` (+ `_object_store_unavailable`, `CHAT_ATTACHMENT_SUFFIXES`, `MAX_CONVERSATION_ID_CHARS = 64`). Branch taken only when `conversation_id` is sent; other branches untouched byte-for-byte (diff only adds lines). 259 → 327 LOC (budget 400). |
| `services/api/routes_chat_gateway.py` | `AttachmentMessage` added to the `ChatMessage` discriminated union; `elif message.kind == "attachment": stream = await open_turn(p, tenant_id, body, connection=_connection())`; `__all__`. 395 → **399** LOC (budget 400, not in the ratchet baseline). |
| `services/runtime/ai/chat_attachment_turn.py` | **new** — `AttachmentMessage` model, `resolve`, `open_turn` (404 before the stream), `handle` (**Stage-1 stub**, contract documented in the module docstring), `_guard`. |
| `services/tests/test_chat_attachments.py` | **new** — 38 tests (PG). |
| **outside my list** `services/api/error_registry.py` | +5 lines: `ErrorDefinition("ATTACHMENT_NOT_FOUND", "attachment-not-found", VALIDATION, 404, …)` next to the `CHAT_CONFIRMATION_*` codes. See §5. |

## 2. Contract for the Cowork agent (D2) — exact shapes

### 2.1 `POST /api/uploads` (multipart) — chat attachment branch
Request form fields: `file` (required), `conversation_id` (required for this branch; the SAME string later sent as `ChatBody.conversation_id`). Do **not** send `session_id` with it.

`200`:
```json
{"upload_id": "up_<16hex>", "filename": "<sanitised name>", "path": "",
 "key": "tenants/<tenant>/uploads/<upload_id>/<filename>", "size": <int bytes>,
 "attachment_id": "att_<16hex>"}
```
Errors (legacy `HTTPException` shapes, same as the rest of `/uploads`):
| status | body (`detail`) | when |
|---|---|---|
| 400 | `{"error": "SAMPLE_UNSUPPORTED_FORMAT"}` | suffix not `.xlsx/.xls/.csv` (case-insensitive) — nothing stored |
| 400 | `"invalid conversation_id"` | blank or > 64 chars |
| 400 | `"conversation_id and session_id are exclusive"` | both sent |
| 400 | `"invalid filename"` / `"filename is required"` | existing filename sanitise |
| 403 | `{"error": "NO_TENANT", …}` | identity without tenant (fail-closed `tenant_of`) |
| 413 | `{"error": "FILE_TOO_LARGE", "detail": …}` | > `SAMPLE_MAX_FILE_SIZE` (64 MiB, `read_bounded`) |
| 502 | `{"error": "OBJECT_STORE_UNAVAILABLE", "detail": "Không lưu được tệp lên kho lưu trữ — vui lòng thử tải lại. (…)"}` | MinIO write failed **or object storage not configured**; no record written, no local file |

Permission: `uploads.create` (unchanged). The record is written only after the object exists; `upload.created` audit gains `attachment_id` + `conversation_id`.

### 2.2 `POST /api/chat` — `kind: "attachment"`
```json
{"surface": "cowork", "conversation_id": "<same as upload>", "turn_id": "<optional>",
 "message": {"kind": "attachment", "attachment_id": "att_<16hex>", "text": "<optional, ≤ 4000 chars>"}}
```
- `attachment_id` must match `^att_[0-9a-f]{16}$`; unknown keys refused → `422` (body validation, like the other kinds).
- Not the caller's / another conversation / unknown / `removed` ⇒ **before any frame**: `404 application/problem+json`, `type: "/problems/attachment-not-found"`, `reason: "attachment_not_found"` (one answer for all — existence never leaks).
- Owned ⇒ SSE stream (same wire as text turns): `start` → `text-start`/`text-delta`/`text-end` with **"Em đã nhận file <filename>, đang chuẩn bị kế hoạch…"** → `finish` → `[DONE]`. Guard refusal or guard fault (fail-closed) ⇒ one `data-chat_card` `{"card": "held", "reason": "guard_blocked", "text": <Tím refusal>}` instead of the text. In-stream failure ⇒ `error` part then `finish`.
- Stage 2 (agent H) replaces the reply with a `work_plan` card (H10); the request shape stays.

## 3. Stage-2 seam (`ai/chat_attachment_turn.py::handle`)
```
handle(principal, tenant_id, body, attachment_row, *, connection) -> AsyncIterator[str]
```
- `body`: validated `ChatBody` (`body.message: AttachmentMessage`, `.text` may be `None`).
- `attachment_row`: `{attachment_id, tenant_id, user_sub, conversation_id, object_key, filename, bytes, sha256, created_at, status}`.
- `connection`: the route's `_connection()` factory (`with connection() as conn:` → `dict_row` conn; tests point it at a real PG conn).
- Deviation from the brief's signature: the extra keyword-only `connection` — the guard (and Stage 2's DB work) needs one, and taking it from the route keeps the test seam the gateway already uses.
- Guard: `_guard` calls `surface_cowork.guard_form_values(conn, values={"filename", "text"}, fields=(), …)` — the surface's existing fail-closed, metered door for free text outside S0 (rules §4.5). Stage 2 should keep that call before any planning.

## 4. Autonomous decisions
- **No object storage ⇒ 502** (not a local fallback) — H8 says MinIO-only; a local path would be unreadable by the worker.
- Object key reuses the existing upload layout `tenants/<tenant>/uploads/<upload_id>/<name>`, so the run-side upload bridge (`specs/upload_data`) can read it as a run input unchanged.
- `user_sub` = `principal.username` (same identity `chat_confirm` stores as `principal_sub`).
- `conversation_id` bounded to 64 (= `ChatBody.conversation_id` max) so a record is always addressable from `/chat`.
- `AttachmentMessage` lives in `chat_attachment_turn.py` (imported into the route) to keep `routes_chat_gateway.py` ≤ 400 LOC; it imports `MAX_TEXT_CHARS` from `routes_intent` (the same constant `TextMessage` uses).
- Empty (0-byte) spreadsheet is accepted (`bytes >= 0` in DDL); Stage 2's reader reports it.
- The stub reply is platform-templated text (no model output) ⇒ no `check_output` call, same as the templated `READ_KINDS` replies in `surface_cowork.run_turn`.

## 5. Deviations / requests for the orchestrator
1. **`services/api/error_registry.py`** (+5 lines, outside my list): `workflow_problem` raises `ValueError("unregistered error code")` for an unknown code, and H8 names `ATTACHMENT_NOT_FOUND` exactly. No other Stage-1 agent lists this file.
2. **OpenAPI not updated** (`contracts/openapi/agentos-core.yaml` belongs to E): the `/chat` request union (`ChatTextMessage`…`ChatConfirmMessage`, ~line 8145) lacks `ChatAttachmentMessage`; the `/chat` description's error list (~line 3822) lacks `404 ATTACHMENT_NOT_FOUND`; `/uploads` lacks the `conversation_id` form field + `attachment_id` response member. Then `make contracts-gen`. No test currently pins `ChatBody` ↔ OpenAPI (grep), so nothing is red.

## 6. Exit gate — real output
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_chat_attachments.py \
    services/tests/test_chat_gateway_routes.py services/tests/test_upload_bounded_read.py \
    services/tests/test_upload_data.py services/tests/test_kb_chat_disconnect.py \
    services/tests/test_guard_surfaces.py services/tests/test_error_registry_definitions.py \
    services/tests/test_error_contract_foundation.py -q -n 0
145 passed, 1 warning in 66.13s
```
(two earlier attempts ended in `psycopg.OperationalError … port 5433 … Connection refused` fixture errors — the port-forward dropping; rerun green with no code change.)
New file alone: `38 passed`.
```
$ .venv/bin/ruff check <the 6 changed .py files>        → All checks passed!
$ bash scripts/lint-guardrails.sh | grep <my files>       → (no findings)
$ bash scripts/secret-scan.sh <the 6 changed files>       → BLOCK=0 WARN=0 INFO=0 CLEAN
$ wc -l services/api/routes_chat_gateway.py services/api/routes_uploads.py
     399 services/api/routes_chat_gateway.py      (route budget 400; not in baseline)
     327 services/api/routes_uploads.py           (route budget 400)
```

## 7. Tests (38, `services/tests/test_chat_attachments.py`)
Store ×12 (create/read · 4 refusal variants → `None` · removed → `None` · 6 empty-field refusals) · Upload ×14 (record + tenant key + MinIO-only + sha256 + no local file · 4 non-spreadsheet refusals · 3 accepted suffixes · write-failure 502 no row · not-configured 502 · 3 bad conversation_id / mixed branch · plain branch keeps old shape + local write) · Chat ×12 (stub reply + guard sees filename + sentence + turn_id · filename-only guarded · block / fault ⇒ held ×2 · other user 404 no guard · other conversation 404 · unknown 404 · 5 malformed bodies 422).
