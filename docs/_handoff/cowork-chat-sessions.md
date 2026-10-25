# cowork-chat-sessions — Execution Prompt
> Plan: `docs/specs/cowork-chat-sessions.html` (B approved 2026-10-25; OQ-1..4 as proposed) · Outcomes O-1, O-2, O-3

## TASK
- O-1 (layout bug) ships as its own MR on `fix/datnm11/cowork-chat-layout` (worktree `../wt-layout`).
- O-2 (one block per task, one place for results, no leaked ids) and O-3 (conversations stored server-side,
  left list, "Việc của tôi") ship on THIS branch `feat/datnm11/cowork-chat-sessions`.
- O-2 front-end starts only after O-1 lands, to avoid conflicts in `apps/cowork/src/ui/ChatPanel.tsx`.

## WORKING DIR
Worktree `../wt-chat`, branch `feat/datnm11/cowork-chat-sessions` (from `ci` cbe7ea42).

## B DECISIONS
- OQ-1: the conversation list is a collapsible left sidebar (open by default ≥ 1280 px, collapsed when narrow).
- OQ-2: history is kept until the user hides it. Owner-only. Hide is a soft delete.
- OQ-3: store verbatim text (like KB). Text sent to the LLM is still PII-redacted as today.
- OQ-4: O-1 is a separate MR first.

## SHARED CONTRACT H1 — O-3 server (all agents follow; changes go through the orchestrator)
1. **Storage**, new idempotent migration in the existing registry:
   - `cowork_conversations`:
     - `conversation_id TEXT PK`: the client's `conv_` + 12 hex, validated by regex. A client cannot claim
       another owner's id; the same id with a different owner ⇒ 404.
     - `tenant_id`, `owner_id`, `title TEXT`, `title_source ('auto'|'user')`, `status ('active'|'hidden')`,
       `kb_conversation_id TEXT NULL`.
     - `created_at`, `updated_at`, `last_turn_at` (all TIMESTAMPTZ).
     - RLS by tenant (same pattern as `chat_attachments` / KB conversations).
   - `cowork_turns`:
     - `turn_id TEXT PK`, `conversation_id` FK, `seq INT` (monotonic per conversation),
       `role ('user'|'assistant'|'notice')`, `text TEXT`.
     - `cards JSONB` (array; each item must pass the existing chat-card validation; `thinking` is never stored),
       `created_at`.
   - `cowork_conversation_links (conversation_id, kind ('run'|'teach'|'confirm'), ref_id, turn_id, created_at)`,
     PK `(conversation_id, kind, ref_id)`.
2. **Write path**, inside the existing `POST /chat` gateway, best effort only after the reply is decided (a
   storage failure must not fail the chat turn; it is logged and counted with a metric):
   - persist the user turn and the assistant turn (final text plus non-thinking cards);
   - create the conversation on its first turn with an auto title: the first user message, whitespace collapsed,
     at most 60 characters, ending in `…` when cut; no LLM;
   - link every run_id or confirm/human_task the turn starts.
3. **KB:** KB turns inside one Cowork conversation reuse ONE `kb_conversation` (stored in `kb_conversation_id`)
   instead of creating a new one per question (`services/runtime/ai/surface_cowork.py:218-229`).
4. **API** (no `/api` prefix in decorators; owner-only; 404 for a missing or foreign id; cursor paging like
   `GET /kb/conversations`):
   - `GET /cowork/conversations?limit&cursor&q` → `{conversations:[{conversation_id,title,updated_at,last_turn_at}], next_cursor, has_more}`.
     Active only, newest first. `q` searches title and turn text (ILIKE, bounded).
   - `GET /cowork/conversations/{id}?limit&before` → `{conversation:{…}, turns:[{turn_id,seq,role,text,cards,created_at}], has_more}`.
     Returns the newest page, in ascending order inside the page.
   - `PATCH /cowork/conversations/{id}` `{title}` (1..120 characters) ⇒ `title_source='user'`.
   - `POST /cowork/conversations/{id}/hide` ⇒ `status='hidden'` (idempotent).
   - `GET /cowork/my-work?filter=running|needs_me|done|failed&limit&cursor` merges the user's runs (as
     `GET /runs` scopes them) and teach sessions (`/teach?mine=1`) into
     `{items:[{kind:'run'|'teach', id, title, status, started_at, finished_at, conversation_id|null}], next_cursor, has_more}`.
     `title` is human-readable (workflow/skill display name or teach title), never a raw id.
   - Declare the routes in the OpenAPI contract the repo uses (`contracts/openapi/*.yaml`, then `make contracts-gen`).
5. **Tests:** pytest PG for the migration run twice, RLS/owner isolation (404 for others), the write path (turns +
   links persisted, thinking never stored, storage failure does not break the chat), KB conversation reuse, the API
   shapes, and the my-work merge/filters.

## STAGES
- Stage 1 (now, parallel with O-1): **SERVER** H1 §1–5. Files: `services/runtime/migrations/*` (new module),
  a new store module, `services/api/routes_cowork_conversations.py` (new) + app wiring, `_chat_dispatch.py` /
  `routes_chat_gateway.py` / `surface_cowork.py` (write path + KB reuse), `contracts/openapi/*`,
  `contracts/generated/**`, `services/tests/*` (new test files).
- Stage 2 (after O-1 merges): **HOST IPC** (conversations_list/get/rename/hide, my_work_list) + **COWORK FE O-3**
  (left sidebar, resume a conversation, "Việc của tôi" tab).
- Stage 3: **COWORK FE O-2** (task block grouping, one place for results, no ids, late results), TD-1934.
- Final: deploy api/worker, E2E via ingress + Cowork Playwright, B tests the real app, senior review, tracker/guide,
  commit after B confirms.

## CONSTRAINTS
- Rules §0, §3.7, §5.3 (idempotent migration, TIMESTAMPTZ, soft delete), §6 (budgets, no `os.getenv`), §13.
- Keep every existing Cowork tab. Cards are not redesigned (O-2 groups existing views). No commit inside stages.

## STAGE PLAN UPDATE (2026-10-25, after O-1 merged into ci d03bd6f0)
- Stage 1 SERVER: done. See `cowork-chat-sessions-stage-1-server.md`.
  - Orchestrator decision: a new turn sent to a hidden conversation un-hides it. Stage 3 FE relies on this; the
    server change is folded into Stage 2 A.
- Stage 2 (parallel, no shared files):
  - **A HOST+CLIENT**:
    - `apps/cowork/src-tauri/**`: IPC commands `cowork_conversations_list/get/rename/hide`, `cowork_my_work_list`,
      the same bearer/http pattern as `teach_sessions_mine`, and the allow-list in `ipc.rs`.
    - `apps/cowork/src/api.ts`: typed wrappers only, no UI.
    - The un-hide server tweak in `services/runtime/cowork_conversation_store.py` plus its test.
  - **B COWORK FE O-2** (R-2/R-3/R-4, TD-1934): `apps/cowork/src/ui/{ChatPanel,CardView,RunResultView,RunLivePanel}.tsx`,
    `useCoworkChat.ts`, new `ui/TaskBlock*.tsx`, and their tests.
- Stage 3:
  - **C COWORK FE O-3** (R-6/R-7): left sidebar `ui/ConversationSidebar*.tsx`, "Việc của tôi" tab `ui/MyWork*.tsx`,
    `CoworkApp.tsx`, and resuming a stored conversation through `useCoworkChat.ts` (after B).
- Final: deploy api/worker; E2E (only the related scenarios) through ingress plus Cowork Playwright; B tests the
  real app; senior review; tracker/guide; commit after B confirms.
- Tests: ONLY the files and scenarios related to the change (B's rule).
