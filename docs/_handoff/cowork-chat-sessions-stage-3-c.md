# cowork-chat-sessions — Stage 3 C done (COWORK FE O-3: R-6, R-7, resume part of R-5)

> Reads `cowork-chat-sessions-stage-1-server.md`, `-stage-2-a.md`, `-stage-2-b.md`. Branch `feat/datnm11/cowork-chat-sessions`,
> worktree `wt-chat`. Not committed, not deployed, Tauri app not started. Did not touch `src-tauri/**`, `src/api.ts`,
> `conversationsTransport.ts`, server or contracts.
> Harness: Context (the chat state is rebuilt from the typed stored rows, never from HTML) + AgentOps (a stored run re-syncs
> through the one late-result path, no second client).

## UI structure

```
#app ─ header
     └ row: ConversationSidebar (left, w-64 | collapsed rail) · ChatPanel · ChatAsideSplitter · aside
                                                                          └ tabs: Hộp việc · Máy này · Dạy việc · Lượt chạy · Việc của tôi (new)
```

- **`ui/ConversationSidebar.tsx`** — `<nav aria-label="Hội thoại">`. Contents:
  - a toggle (`aria-expanded`, `aria-controls`, `aria-label` "Thu gọn / Mở danh sách hội thoại");
  - "Hội thoại mới";
  - a search box (debounced 300 ms, server `q`);
  - groups Hôm nay / 7 ngày qua / Cũ hơn, by `last_turn_at` and the local calendar day;
  - "Xem thêm hội thoại" (cursor paging);
  - a plain-Vietnamese empty state, with a separate "không khớp" copy when searching.
  - Default: open when `innerWidth ≥ 1280`, else collapsed. The person's toggle is saved in localStorage
    `cowork.sidebar.open` (`"1"`/`"0"`, wrapped in try/catch).
  - Collapsed, it is a rail with the toggle plus an icon-only "Hội thoại mới" (`aria-label`).
- **`ui/ConversationSidebarItem.tsx`** — one row: open button (`aria-current` when active) + "…" menu (`aria-haspopup`,
  `aria-expanded`, focus moves to the first item, Escape closes and returns focus) with **Đổi tên** (inline form, label,
  1..120 chars after whitespace collapse, inline error) and **Ẩn** (inline `alertdialog` "Ẩn hội thoại này khỏi danh sách?",
  focus on "Thôi"; on success the row is removed).
- **`ui/MyWorkPanel.tsx`** (+ `ui/myWorkModel.ts`) — tab "Việc của tôi":
  - filter chips Đang chạy / Cần tôi / Xong / Lỗi (`aria-pressed`; the chip is sent as the server `filter`; pressing it
    again shows everything);
  - each row shows `title`, a status chip, and "Lượt chạy|Dạy việc · Bắt đầu/Xong lúc HH:MM …";
  - row buttons:
    - "Xem lượt chạy" → the existing `openRun` (desktop only);
    - "Mở phiên dạy" → the existing teach-open request (`TeachPanel openRequest`, the same thing a deep link does;
      desktop only);
    - "Mở hội thoại" when `conversation_id` is set.
  - "Xem thêm" by cursor. No id is drawn anywhere.
- **`ui/LoginCard.tsx`** — `LoginCard` + `SIGNED_OUT` moved out of `CoworkApp.tsx` unchanged, so CoworkApp stays inside its
  300-LOC budget (231 now).
- Web bundle: the aside nav is now shown on the web too, with only the host-free tabs (`WEB_TABS = inbox, mine`), so
  Playwright reaches "Việc của tôi". Desktop is unchanged: all tabs, "Lượt chạy" only while a run is watched.

## State flow — resume (R-5)

1. Sidebar click / "Mở hội thoại" → `useConversationResume.open(id)` → `transport.conversation(id, {limit: 50})`.
   A ticket drops the answer to a superseded click.
2. → `chat.restore(id, turns, has_more)`. This does `clear(id)` and then `show(rows)`:
   - `clear` bumps `generation`, resets busy/sending, sets `conversation.current` + `activeConversation`.
   - A turn still streaming for the previous conversation keeps running on the server (switching never cancels a job), but
     its frames, notices and `finally` no longer touch the view: `current()` guard in `send`.
3. `restoreTurns(rows)` (pure, `ui/restoreTurns.ts`) builds the same shapes the live stream builds:
   - user / notice turns;
   - assistant turns with `at = Date.parse(created_at)`;
   - `run_status` cards go to `runs` (newest wins); the turn they first appear in becomes `runOrigin`. They are NOT
     turn cards, as live;
   - `thinking` and unknown kinds are dropped;
   - **`ofTurn`**: the server stores only the fixed words of a confirm/form message ("Đồng ý" / "Thôi" / "Gửi biểu mẫu",
     `_cowork_transcript.py`), not its `of_turn`. So the assistant turn after such a user turn gets
     `ofTurn = the latest answerable card` (work_plan `plan_id`, confirm/form `turn_id`), which is what the live
     `of_turn` was. This makes "Chạy" join the plan's block again (one block, not two);
   - `lastTurn` = the newest card `turn_id`, so a chip after a resume still has its `of_turn`.
4. `groupTasks` / `ChatPanel` are unchanged: they get turns/runs/runOrigin exactly as live, so the blocks anchor where their
   turn stands.
5. "Tải tin cũ hơn" (top of the feed, shown while `chat.hasOlder`) → `resume.loadOlder()` →
   `conversation(id, {before: chat.oldestSeq})` → `chat.prependOlder(rows, has_more)`.
   - The stored rows are kept in a ref. The merged list is restored whole, so an `ofTurn` across the page boundary still
     resolves. Live turns typed since the resume stay appended.
   - Runs: the current status wins. Origin: the earliest turn wins.
6. Scroll (`useStickToBottom(deps, {resetKey, anchorKey})`):
   - `resetKey = chat.activeConversation` changing ⇒ pin to the bottom (an opened conversation starts at its newest message).
   - `anchorKey = turns[0].id` changing while the reader is scrolled up ⇒ a prepend: `scrollTop += Δheight`, so the message
     on screen stays put, and "Tin mới" is NOT raised.
   - The O-1 rules (follow only at the bottom, "Tin mới ↓", own message jumps down) are untouched.
7. Late results:
   - A restored run that is not done mounts `LateRunWatch` (as live, desktop only) → `useRunLive` → `settleRun`.
   - New: a restored run whose stored status is `succeeded`/`degraded` but has no stored `run_result` (the result came
     after the turn was stored) also mounts it once, so the finished run shows its result (`TaskBlock.tsx`, `resultMissing`).
8. Sending continues the same `conversation_id`.
   - `useCoworkChat(transport, onApproval, onTurnDone)`: `onTurnDone` fires in `finally`.
   - CoworkApp bumps `turnsDone`, and the sidebar re-reads only the FIRST page and merges it on top. A new or continued
     conversation moves up.
9. 404 (unknown / hidden / foreign; on the desktop the host's error text `404` / `CONVERSATION_NOT_FOUND` /
   `invalid_request`) ⇒ `chat.reset()` (fresh id) + `NOT_FOUND_COPY` above the chat (`conversation-error`). Other errors keep
   the current conversation and say "thử lại sau".
10. Hiding the open conversation ⇒ `resume.startNew()` (a fresh conversation).

## Files

| File | Change |
|---|---|
| `apps/cowork/src/ui/ConversationSidebar.tsx` | NEW (126) |
| `apps/cowork/src/ui/ConversationSidebarItem.tsx` | NEW (126) |
| `apps/cowork/src/ui/conversationGroups.ts` | NEW: groups, width default + localStorage, title rule |
| `apps/cowork/src/ui/useConversationList.ts` | NEW: list/paging/search/refresh-first-page/rename/hide |
| `apps/cowork/src/ui/useConversationResume.ts` | NEW: open / loadOlder / startNew, 404 rule |
| `apps/cowork/src/ui/restoreTurns.ts` | NEW: stored rows → chat state (pure) |
| `apps/cowork/src/ui/MyWorkPanel.tsx`, `myWorkModel.ts` | NEW |
| `apps/cowork/src/ui/LoginCard.tsx` | NEW (moved from CoworkApp, unchanged) |
| `apps/cowork/src/ui/CoworkApp.tsx` | sidebar + resume wiring, `mine` tab in `ASIDE_TABS`, `WEB_TABS`, `openTeach`, `turnsDone` |
| `apps/cowork/src/ui/useCoworkChat.ts` | `activeConversation`, `hasOlder`, `oldestSeq`, `restore`, `prependOlder`, `onTurnDone`, generation guard; `reset` = `clear(newId)` (351 LOC, budget 500) |
| `apps/cowork/src/ui/useStickToBottom.ts` | optional `{resetKey, anchorKey}` (old call sites unchanged) |
| `apps/cowork/src/ui/ChatPanel.tsx` | passes the scroll options; "Tải tin cũ hơn" button (`onLoadOlder`, `loadingOlder`) |
| `apps/cowork/src/ui/TaskBlock.tsx` | `resultMissing` ⇒ the late watch also reads a finished run's missing result |
| `apps/cowork/src/ui/{TaskBlock,liveViews,rowEnrichCards,teachLinks,views}.test.tsx` | fake `CoworkChat` + 5 new members |
| `apps/cowork/src/ui/sessions.test.tsx` | NEW, 13 tests |
| `apps/cowork/e2e/sessions.spec.ts` | NEW, 6 tests; `playwright.config.ts` + project `sessions` |

## Tests run (only related, per B)

- `npx tsc --noEmit -p .` clean; `npx tsc --noEmit -p tsconfig.e2e.json` clean.
- vitest, **11 files, 131/131 pass**: sessions (new, 13), TaskBlock, useStickToBottom, liveViews, rowEnrichCards, teachLinks,
  views, coworkAppLinks, ChatAttach, panels, conversations.
- `npx vite build` passes, then `npx playwright test e2e/sessions.spec.ts e2e/layout.spec.ts`: **12/12 pass** (layout 6 at
  1280×800 and 1920×1080 with the sidebar open by default; sessions 6). The sessions tests cover:
  - group headers;
  - rename (PATCH body);
  - search (`q=`);
  - hide (confirm, then POST `/hide`, row gone);
  - opening a stored conversation of 60 turns: newest 50 shown, ONE task block containing `card-sheet_preview`, active row
    marked, feed at the bottom;
  - "Tải tin cũ hơn" (`before=11`, reader's message moves < 60 px, no "Tin mới");
  - sending continues `conversation_id`;
  - a new conversation appears on top after its first turn;
  - my-work filters (`filter=failed`, `running`), no ids, "Mở hội thoại";
  - 404 → friendly copy, back to an empty new conversation;
  - narrow 1100 px collapsed by default, toggle opens, the choice is remembered over a reload.
- **Red-when-removed** (mutated, one or more tests fail each time, then restored):
  - no `runOrigin` rebuild → 3 fail (block trails the last turn);
  - no `ofTurn` inference → 3 fail (two blocks);
  - hide not removing the row → 1 fail;
  - sidebar always open → 2 fail (width default);
  - no `resultMissing` → 1 fail;
  - no prepend scroll shift in `useStickToBottom` → Playwright "mở lại" fails (Δ 784 px).
- `scripts/secret-scan.sh` on the new files: CLEAN. No raw palette in the new components. All `.tsx` ≤ 300 LOC.

## For B / orchestrator

- **Web shows a tab bar now.** "Hộp việc" and "Việc của tôi" are both host-free. Before this change the web bundle showed
  only the inbox with no nav. On the web, "Xem lượt chạy" / "Mở phiên dạy" are hidden, because those surfaces need the
  host; "Mở hội thoại" works.
- **`ofTurn` on resume is inferred** from the server's fixed user words for confirm/form. If those strings change in
  `_cowork_transcript.py`, `restoreTurns.ANSWER_TEXTS` must change with them. A sturdier contract would store `of_turn` on
  the user turn, which is a server/contract change (not done; candidate OQ).
- Teach items in my-work open "Dạy việc" through the same `openRequest` a `rai-cowork://teach` link uses. That is not
  literally `TeachSessionList`'s `onOpen`, which is internal to TeachPanel, but it is the same session-open path.
- Not run: golden2 (needs the cluster), Tauri app, ingress E2E. User guide: the repo rule targets `services/ui-v2`
  screens, so no guide change was made for Cowork. Flag if B wants the Cowork guide updated.
