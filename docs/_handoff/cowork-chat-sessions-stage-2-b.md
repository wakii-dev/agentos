# cowork-chat-sessions — Stage 2 B done (COWORK FE O-2: R-2, R-3, R-4, TD-1934)

Branch `feat/datnm11/cowork-chat-sessions` (worktree `wt-chat`). No commit, no deploy, Tauri app not started.

## TaskBlock design
- **Grouping** (pure): `apps/cowork/src/ui/TaskBlockGroups.ts::groupTasks(turns, runs, runOrigin, late)` returns
  `{blocks, anchoredAt: turnId → blockKeys[], trailing}`.
  - Task cards are `sheet_preview, work_plan, permission_request, run_result, error_recovery`, plus the run's
    `run_status`.
  - **Group key** is `run:<run_id>` when the turn carries a run, else `turn:<assistant turn id>`.
  - A later turn joins a block in one of two ways:
    - (a) it carries the same run;
    - (b) it answers a card of that block: a `confirm` / `form` message sets the turn's `ofTurn` to the plan's
      `plan_id` or to a card's `turn_id`.
  - A block holds one run. A retry chip that starts a 2nd run gets a new block.
  - A status turn that lists N runs makes N blocks.
  - A run that no turn started (one resumed from Hộp việc) goes in `trailing`, after the last turn.
- **Placement**: `ChatPanel` draws each block right after the answer bubble of its anchor turn. Run cards are no longer
  pinned under all turns (the old `ChatPanel.tsx:125` loop is gone).
- **Block UI**: `apps/cowork/src/ui/TaskBlock.tsx`.
  - It wraps the existing views (`CardView`, `RunStatusView`); no card was redrawn and no contract changed.
  - Header: a plain title (file name · N dòng, else "Ca làm") · HH:MM, plus a compact status chip.
  - Stages (`taskStage`): `understood → plan → permission → running|waiting → done`.
  - Parts already done fold into a one-line `<details>` ("Đã xem file …", "Kế hoạch · N bước", "Đã xin phép mở …")
    that can be expanded.
  - The current part is shown open. When done, the result summary is the main content.
  - A parked run shows `parkedNotice(phase)` once, in place (`task-block-notice`).
  - The run id is shown only under the block's "Chi tiết" (`task-block-details`).
- **Late results** (R-3): `apps/cowork/src/ui/TaskBlockLate.tsx::LateRunWatch`.
  - It reuses `useRunLive(runId)` (`runs_subscribe` + `run_summary_get`) and is mounted only while the block has a run
    that is not done, no turn of the block is still streaming, and the app runs on the desktop host.
  - It reports through the new `chat.settleRun` into `chat.late`. `groupTasks` folds `late` in (phase override,
    result, recovery), and `useStickToBottom` deps include `chat.late`.
- **Chat state** (`useCoworkChat.ts`):
  - assistant turns gained `ofTurn?` and `at?`;
  - `CoworkChat` gained `runOrigin`, `late`, `settleRun`;
  - `absorb(card, turnId)` records where a run's first status arrived;
  - **the per-frame parked notice turn was removed**: the block owns that message now;
  - `reset()` clears the new state.

## What moved where
- **R-3, one place for results:**
  - `RunResultView` gained `variant: "full" | "summary"` and `onOpenDetail`.
  - The chat (`CardView` run_result) uses `summary`: numbers, download, and "Xem chi tiết" (`run-result-open`), which
    calls `onOpenRun`, the existing "Lượt chạy" opener.
  - Without a host (plain web) the chat shows a hint instead of the button.
  - The cell table is drawn only in `full`, i.e. in `RunLivePanel` and in TeachConversation (unchanged).
- **R-4, no ids on the main surface:**
  - Removed: "Ca làm {run_id}" (RunStatusView), the run_id in the RunResultView header, "Lượt chạy {runId}" (RunLivePanel
    heading), `{stepId}` on map step labels (now "Bước k").
  - RunLivePanel gained a "Chi tiết" disclosure holding the run id and step ids.
  - Added `COUNT_LABEL` entries `result_rows`/`unclassified`, mirroring the server's `run_summary.COUNT_LABELS_VI`,
    because `result_rows` used to leak as a raw key.
- **TD-1934:**
  - "Dòng" now shows `excelRowOf(row_key)` (`r3` → `3`, else "—"), and "Cột" shows `label`; `field` is kept only on
    `data-field`.
  - Ledger row marked Done with evidence.

## Files
- **New:** `apps/cowork/src/ui/{TaskBlock.tsx (120), TaskBlockGroups.ts (225), TaskBlockLate.tsx (25), TaskBlock.test.tsx (250)}`.
- **Modified:**
  - `apps/cowork/src/ui/{ChatPanel.tsx (152), CardView.tsx, RunResultView.tsx (254), RunLivePanel.tsx, useCoworkChat.ts}`;
  - fake chats in `{liveViews,rowEnrichCards,teachLinks,views}.test.tsx` (+3 members each);
  - `apps/cowork/e2e/layout.spec.ts`;
  - `docs/techdebt/TECHDEBT.md` (TD-1934).
- **Layout spec changes:**
  - It no longer expands the in-chat diff, because the diff is no longer in the chat. It now asserts 3 sheet previews,
    3 result summaries, and 0 in-feed diffs.
  - The fake result now uses one run id per result turn. With the same id, the 3 turns are rightly ONE block.
- **Not touched:** `src-tauri/**`, `src/api.ts`, `src/ipc.ts`, `cards.ts`, `useRunLive.ts`.

## Tests run
- `npx tsc --noEmit -p .`: clean. `-p tsconfig.e2e.json`: clean.
- vitest, related files only: 10 files, **93/93 pass**. Files: TaskBlock (new, 9), liveViews, rowEnrichCards,
  teachLinks, views, RunResultView, ChatAttach, useStickToBottom, TeachConversation, runStatus.
- New tests (TaskBlock.test.tsx):
  - grouping order and placement (block before the "Xác nhận." turn; no run_status outside it);
  - N runs → N blocks, plus trailing;
  - a retry run gets its own block;
  - notice dedupe (3 awaiting_login frames → 1 notice, 0 notice turns);
  - the chat shows the summary, no diff, and "Xem chi tiết" → onOpenRun;
  - no `/run_|ej_|conv_|result_rows/` outside "Chi tiết" (feed, run status, result card, RunLivePanel);
  - Dòng from row_key;
  - a late run flips its block to done via runs_subscribe + run_summary_get.
- **Red-when-removed** (checked by mutating the code back, one test fails each time):
  - pinning blocks at the bottom fails the placement test;
  - putting `run_id` back on RunStatusView fails the id test;
  - restoring the old "Dòng" cell fails the TD-1934 test.
- `npx vite build` passes, then `npx playwright test e2e/layout.spec.ts`: **6/6 pass** at 1280×800 and 1920×1080.
- golden2 was not run. It needs the live cluster. Its selectors (`card-run_status` visible, `data-phase`) still exist:
  the card is drawn inside the block while the run is running or parked.

## Notes / for the orchestrator
- In the plain web bundle there is no late-result follow-up and no "Xem chi tiết" button: both need the desktop host,
  just as "Lượt chạy" does.
- A run that ends late as `failed` with no summary keeps the server's last `status_text` under the new phase chip.
  This is cosmetic.
- Stage 3 C (resuming a conversation): restored assistant turns should set `at` from `created_at`. They should also
  rebuild `runOrigin` from the `run_status` cards that were stored, or from `cowork_conversation_links.turn_id`, so the
  blocks anchor correctly.
