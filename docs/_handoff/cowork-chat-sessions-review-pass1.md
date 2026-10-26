# cowork-chat-sessions — Senior review pass 1 (O-2 + O-3)

> Branch `feat/datnm11/cowork-chat-sessions` (worktree `wt-chat`, on `ci` d03bd6f0). Read: spec, the orchestrator
> prompt, and the stage 1 / 2-A / 2-B / 3-C handoffs. Reviewed the whole diff (`git diff origin/ci` plus untracked files).
> Not committed. **Redeployed** `api` + `worker` (`./scripts/deploy-fast.sh api worker`, exit 0) because the server code changed.

## Verdict: SẴN SÀNG for B's real-app test. 0 P0 and 0 P1 remain.

## Must-fix status

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Resume linked answers by guessing the text (`ANSWER_TEXTS`) | ✅ Fixed at the data layer | The new column `cowork_turns.answers_turn_id` comes from an idempotent `ALTER TABLE … ADD COLUMN IF NOT EXISTS` in `migrations/cowork_conversations.py`. `_cowork_transcript.answers_turn_id(message)` returns the `of_turn` of a `confirm`/`form` message, and `None` for chip/text. `record_exchange(answers_turn_id=…)` writes it on the user turn only. `turns_page` selects it. OpenAPI `CoworkTurn.answers_turn_id: [string, null]` is required, then `make contracts-gen` was run. `restoreTurns.ts` uses it and `ANSWER_TEXTS` is gone (grep: 0 hits). |
| 2 | `ipc.rs` packed rows under `#[rustfmt::skip]` to stay under its ceiling | ✅ Fixed | The 4 allowlists moved to the new `src-tauri/src/ipc_commands.rs` (144 code LOC, normal rustfmt). `ipc.rs` re-exports them (`pub use crate::ipc_commands::{…}`), so `cowork::ipc::*` and `cowork::IPC_COMMANDS` still resolve. `ipc.rs` is now **475** code LOC, under the 500 budget, so its row was removed from `scripts/.code-health-size-baseline.tsv`. `lib.rs` is 516, under its 520 ceiling. 0 `rustfmt::skip` left. |
| 3 | Spec "Technology verification" | ✅ | The section now says precisely: no new dependency (`git diff` of `package.json`/`Cargo.toml` is empty), plus the existing versions (react 19.3.0, tailwindcss 4.3.3, lucide-react 0.544.0, @tauri-apps/api 2.12.4, vite 8.3.4, tauri 2.12.4). It also corrects a false claim: Cowork does **not** use TanStack Query. Context7 is marked `unverified (no new dependency)` because the Context7 tool is not available in this session. Reviewer Log entry `Pass 1 — 2026-10-25` appended. |
| 4 | Ledger | ✅ | TD-1938 (`routes_chat_gateway.py` at 400 = budget), TD-1939 (no eslint config in `apps/cowork`, P2), TD-1940 (`ipc.ts` at 500 = budget), TD-1941 (`cowork.sidebar.open` key, same as TD-1937 in golden2), TD-1942 (raw `String(e)` in error copy), TD-1943 (my-work `NOW()` fallback makes an unstable cursor). |
| 5 | User guide | ✅ | VN `docs/guide/user-guide.html` and EN `agentops-user-guide.html` gained 3 sections: `#cowork-conversations` (new/search/reopen/rename/hide, kept until hidden, only you see it), `#cowork-task-blocks` (one block per task, "Xem chi tiết", "Tin mới ↓"), `#cowork-my-work`. Also fixed a doc bug: step 5 of `#cowork-chat-sheet` said the Cũ → Mới table is in the chat card. Since O-2 that table lives in "Lượt chạy" behind "Xem chi tiết". |

## Findings

| Sev | file:line | Finding | Action |
|---|---|---|---|
| P1 | `apps/cowork/src/ui/restoreTurns.ts` (old :24,:58,:76) | The answer link was guessed from the words. A typed "Đồng ý" was wrongly joined to the plan's block, and changing the server copy would break it silently (§0 silent-wrong) | Fixed (must-fix 1). Red-when-removed: FE 4 tests fail when `answers_turn_id` is ignored; server `test_a_form_answer_stores_the_card_it_answers_and_get_returns_it` fails when `_persist` stops passing it |
| P1 | `apps/cowork/src-tauri/src/ipc.rs:42,101` | `#[rustfmt::skip]` packed rows to game the §6 size ratchet | Fixed (must-fix 2) |
| P2 | `apps/cowork/src/ui/CoworkApp.tsx` (signOut) | Owner isolation on a shared machine: an open (`GET /cowork/conversations/{id}`) still in flight when user A signs out landed after it. When B then signed in (no reload), B saw A's transcript. A username change through auth events was not handled either | Fixed: sign-out uses `resume.startNew()` (invalidates the open ticket), and a username change starts a new conversation. New Playwright test "đăng xuất khi hội thoại đang mở dở…" is red with both guards removed |
| P2 | `apps/cowork/src/ui/ConversationSidebar.tsx:90`, `useConversationList.ts` | Search had no length bound. On the desktop the host refuses `q` over 100 chars, which showed the error `invalid_request:q` | Fixed: `maxLength={SEARCH_MAX}` plus `search()` clips to 100 (the server's `MAX_QUERY_CHARS`). Vitest is red without the clip |
| P2 | `apps/cowork` | No eslint, so the FE lint gate does not cover Cowork | TD-1939 |
| P3 | `services/api/routes_chat_gateway.py` | Exactly 400 LOC | TD-1938 |
| P3 | `apps/cowork/src/ipc.ts` | Exactly 500 LOC | TD-1940 |
| P3 | new tabs' error copy | `String(e)` shown to the user | TD-1942 |
| P3 | `services/runtime/cowork_my_work.py:86` | `COALESCE(…, NOW())` gives a cursor that shifts between reads | TD-1943 |
| P3 | data | Threads stored on the local cluster BEFORE this pass have `answers_turn_id = NULL`. On reopen, the confirm's run shows as its own block (2 blocks instead of 1). Local data only; nothing has shipped | No action |

Checked with no finding:
- Owner isolation on every read and edit: SQL filters tenant + owner, and foreign / unknown / hidden ids get one 404. `conversations_of` returns only the caller's active threads. KB reuse requires `user_sub = owner` and `status = active`.
- Id validation on both sides: the store regex runs before SQL, and the host validates `conv_` + 12 hex.
- Cursor and `before=seq` paging; un-hide on a new turn; hidden threads excluded from list/get/my-work.
- Switching conversations does not cancel a job: only the generation guard stops listening, and the server's `finally` still stores the turn.
- Logs carry only the opaque conversation id and the card kind. No PII.
- my-work run scope is identical to `Store.list_runs` (initiator + idle-owner).

## Boundary table (field by field)

| Contract | Producer | Consumer | Match |
|---|---|---|---|
| `CoworkTurn` | `turns_page` SELECT `turn_id, seq, role, text, cards, answers_turn_id, created_at`; route `_iso(created_at)` | OpenAPI required set incl. `answers_turn_id: [string,'null']` → generated TS `answers_turn_id: string \| null` → `restoreTurns` (`row.answers_turn_id ?? null`) | ✅ Route test validates the body against `CoworkConversationDetail`. Traced through the **ingress** on kind: `POST /api/chat` form `of_turn=turn_review_e2e` → `GET /api/cowork/conversations/{id}` → `[('user','Gửi biểu mẫu','turn_review_e2e'), ('assistant','',None)]` (test thread hidden afterwards) |
| `of_turn` meaning | FE `send()` sets live `ofTurn` only for confirm/form = `message.of_turn` | Server `answers_turn_id()` uses the same two kinds | ✅ Same rule, so a resumed thread groups like the live one |
| Host args | TS `{conversationId, limit, before, cursor, q, filter, title}` | Rust `conversation_id, limit, before, cursor, q, filter, title` (Tauri 2 camelCase→snake_case) | ✅ |
| IPC allowlists | `ipc_commands.rs` | `build.rs`, `capabilities/main.json`, `ipc.ts`, `tests/ipc_surface.rs` | ✅ ipc_surface 21/21 |
| DB ↔ query | migration `answers_turn_id TEXT` (ALTER, idempotent) | `_append` INSERT, `turns_page` SELECT | ✅ Migration test signature updated; on the cluster, `information_schema` shows the column after the redeploy |

## Scope R-2..R-7

| R | Status | Note |
|---|---|---|
| R-2 one block per task | ✅ | TaskBlock tests; resumed threads now group from data |
| R-3 one place for results + late results | ✅ | summary + "Xem chi tiết"; LateRunWatch |
| R-4 no ids on the main surface | ✅ | id test + my-work e2e `not.toContainText(/run_|ts_1|conv_/)` |
| R-5 server storage + resume | ✅ | 59 cowork pytest; ingress trace above |
| R-6 sidebar | ✅ | sessions e2e 7/7 (incl. the new sign-out test) |
| R-7 Việc của tôi | ✅ | e2e filters + "Mở hội thoại" |

Not run (needs B): the real Tauri app, and golden2 (cluster plus a real LLM).

## §13 answers

- (a) Symptom patching or special cases? Yes, one: `ANSWER_TEXTS`, the case list from must-fix 1. Fixed at the data layer; no case list remains.
- (b) Drift? Every changed file traces to R-2..R-7 or to must-fix 1–5. New files: `ipc_commands.rs` (must-fix 2) and this handoff.
- (c) Unverified symbols? None. `of_turn` (`routes_chat_gateway.py:100,109,117`), `kb_unaccent`, `NON_PERSON_INITIATORS`, and the Tauri arg rename were all grepped or read.
- (d) Canonical path and pattern? Yes. The migration is in the existing module and registry; the store is still the only SQL owner; `contracts-gen` regenerated the clients; tests sit beside the module's existing tests.

## Tests (real output, related only)

- `pytest test_cowork_conversation_store.py test_cowork_conversation_routes.py test_cowork_conversations_migration.py test_chat_gateway_routes.py test_kb_openapi_route_coverage.py test_migration_registry_split.py -n 0`: **108 passed**. 3 tests are new. The cowork trio is 59 (was 56).
- `ruff`: clean. `lint-guardrails.sh` (whole repo): PASSED WITH WARNINGS, none on touched files. `secret-scan.sh` on touched files: BLOCK=0 WARN=0 → CLEAN.
- `cargo test --lib ipc`: **69 passed**. `cargo test --test ipc_surface`: **21 passed**. `cargo clippy --all-targets -- -D warnings`: clean. `rustfmt --check` on `ipc.rs`, `ipc_commands.rs`, `lib.rs`: clean.
- `tsc --noEmit -p .` and `-p tsconfig.e2e.json`: clean.
- vitest, 10 files: **99 passed**. Files: sessions (15; 2 new), TaskBlock, conversations, coworkAppLinks, useStickToBottom, liveViews, views, rowEnrichCards, teachLinks, api.
- `npx vite build`: ok.
- `npx playwright test e2e/sessions.spec.ts e2e/layout.spec.ts`: **13 passed** (sessions 7 incl. 1 new; layout 6, so O-1 did not regress).
  - Note: the `~/Library/Caches/ms-playwright` cache vanished mid-session (not by this review). I reinstalled it with `npx playwright install chromium` and reran.

## Redeploy

`./scripts/deploy-fast.sh api worker` → all pods Running. `cowork_turns.answers_turn_id` exists in the cluster DB. `GET /api/cowork/conversations` returns 401 unauthenticated (the route is reachable). API logs have no errors.
