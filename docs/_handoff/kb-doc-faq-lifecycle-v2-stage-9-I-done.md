# kb-doc-faq-lifecycle v2 — Stage S9 · Agent I · T-22 done (Portal kill switch)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 — R-41 (+ R-40, D-18, OQ-20 / TD-2169). Reads S8 handoff
> (`kbChatSwitchApi.ts` / `kbChatSwitchTypes.ts`) and S7-C backend (`routes_kb_chat_switch.py`,
> `kb_answer_stages.kill_switch_gate`). **Not committed**; real git index untouched.

## Location (rules §13.1)
Harness component **Governance** (HITL kill switch, D-18) — FE surface only. Canonical paths: data via
`lib/kbChatSwitchApi.ts` + TanStack Query; permission via `useCanConfigure()` (`LifecycleConfigShared`, `kb.config`,
same `/auth/me` capabilities); dialogs via `components/sessions/Modal` (focus trap); semantic tokens only.
Templates: `LifecycleConfigTab` sections (read-only note / RefusedNote), `DocumentRetireDialog` (reason dialog + 409),
`QuarantineTab` / `useKbChat` (cursor `useInfiniteQuery`).

## Files
| File | Change | R-x |
|---|---|---|
| `services/ui-v2/src/components/kb/ChatSwitchPanel.tsx` | **new** — sub-tab "⏻ Kill switch": state card (badge, Tắt/Bật buttons only with `kb.config`, who/when/reason when off, not-seeded note), message form, log, 409 notice | R-41, R-40 |
| `components/kb/ChatSwitchDialogs.tsx` | **new** — `ChatSwitchDialog mode="off"\|"on"`: off = reason required + ack checkbox (blocked client-side, server 422 still applies), sends `{reason, confirm:true, row_version}`; on = optional note | R-40, R-41 |
| `components/kb/ChatSwitchMessageForm.tsx` | **new** — editable notice (required, ≤2000) + contact (≤500) + live preview; read-only without `kb.config`; 409 keeps the draft, reloads state, next save uses new `row_version` | R-40, R-41 |
| `components/kb/ChatSwitchLog.tsx` | **new** — log table (Thời điểm · Thao tác · Người thực hiện · Lý do / ghi chú), cursor paging "Xem thêm" (`next_cursor`) | R-40 #7 |
| `components/kb/ChatSwitchBanner.tsx` | **new** — red bar "⏻ Chatbot đang TẮT …" (by, at, reason); button "Mở Kill switch để bật lại" (`kb.config`) / "Xem chi tiết" (others); props `onOpen: () => void`, `enabled?: boolean`. Renders nothing when on / unreadable. **S10 mounts it in `KbAdmin`** above the tab strip and wires `onOpen` to Cấu hình → Kill switch | R-41 |
| `components/kb/ChatSwitchNotice.tsx` | **new** — employee chat banner from `GET /kb/chat-switch/notice` (message + contact) when `state="off"` | R-41 |
| `components/kb/ChatSwitchShared.ts` | **new** — `chatSwitchWriteError` (409 `STALE_VERSION` / `INVALID_TRANSITION` ⇒ conflict; message_vi first), `useChatSwitchRefresh` (setQueryData state + invalidate log + notice) | — |
| `components/kb/ChatBubble.tsx` | paused turn (`verdict="paused"` on `done`, or `verdict NULL` + `tier="paused"` on reopened rows) ⇒ "Chatbot tạm dừng" badge, muted text, contact (live turn), **no 👍/👎** | R-41, OQ-20, TD-2169 |
| `components/kb/useKbChat.ts` | paused `done` has `message_id: null` but the backend still stores the transcript row ⇒ the live turn is dropped once the transcript grew past the send-time count and ends with an assistant row of the same tier (before: the notice showed twice, forever). Notice query invalidated after every turn | R-41 |
| `pages/KbChat.tsx` | mounts `<ChatSwitchNotice />` at the top of the chat column | R-41 |
| tests: `ChatSwitchPanel.test.tsx` (new, 12), `pages/KbChat.paused.test.tsx` (new, 5), `ChatBubble.test.tsx` (+3) | | |

Not touched (no change needed): `ChatComposer.tsx`, `FeedbackButtons*.tsx`, `ConversationList*.tsx`, `useTranscriptScroll.ts`,
`KbChat.test.tsx` (at the 800-LOC test ceiling ⇒ new paused tests went to `KbChat.paused.test.tsx`; existing 33 tests still green).

## Lib addition (orchestrator folds into shared lib after S9)
`services/ui-v2/src/lib/kbChatSwitchUi.ts` — `CHAT_SWITCH_KEYS` (`state` `["kb","chat-switch"]`, `log`, `notice`),
limits `CHAT_SWITCH_{REASON,MESSAGE,CONTACT}_MAX` (= server caps), `CHAT_SWITCH_STATE_LABEL`, `CHAT_SWITCH_LOG_ACTION_LABEL`,
`CHAT_SWITCH_COPY` (mockup copy; `subTab: "⏻ Kill switch"` for S10's sub-tab label), `isPausedTurn(verdict, tier)`,
`PAUSED_TURN_LABEL`. Suggested fold: `isPausedTurn` / `PAUSED_TURN_LABEL` into `kbLabels.ts` (then `verdictLabel` could
handle `verdict NULL + tier paused` itself), the rest into `kbLabels.ts` or keep as is.

## Exit gate (real output, 2026-10-28)
1. `npx tsc --noEmit -p .` — **0 errors in my files**; 7 errors in other S9 agents' in-flight files
   (`DictionaryImportDialog.test.tsx`, `DictionaryTab.tsx`, `DocumentsTab.tsx`, `lib/kbReadTabsUi.ts`). Before those agents
   started editing, tsc on my files was clean (first run after my edits: no output).
   `npx eslint --quiet` on my 14 files: **exit 0**.
2. `npx vitest run src/components/kb src/lib src/pages` → 102 files, **1013 passed / 30 failed**; all 30 reds are in
   `Dictionary*`, `DocumentsTab`, `FaqTab`, `QualityTab`, `QuarantineTab`, `UnansweredTab` tests (other S9 agents, in progress) —
   none imports a file of mine. Mine: `ChatSwitchPanel.test.tsx` 12/12, `KbChat.paused.test.tsx` 5/5, `ChatBubble.test.tsx` 6/6,
   `KbChat.test.tsx` 33/33, `FeedbackButtons.test.tsx` 6/6, `KbChatIntent.test.tsx` 2/2.
   Red-when-removed checked: disabling the paused live-turn cleanup in `useKbChat` turns `KbChat.paused.test.tsx` red (1 failed).
3. Behaviour tests: off dialog blocked w/o reason / w/o tick; payload `{reason (trimmed), confirm:true, row_version}`; badge flips
   immediately; on dialog `{note:null,row_version}`; 409 STALE ⇒ dialog closes, server message, state refetched; no `kb.config` ⇒ no
   buttons, inputs disabled; 403 read ⇒ refused note; preview live; empty notice blocked; save sends `row_version`; 409 keeps draft
   and next save uses the new version; log cursor paging; banner on/off, admin vs other label, `onOpen`; employee notice on/off;
   paused live turn (contact, no feedback, single copy after transcript reload); reopened paused row (badge, no feedback, answered row
   keeps feedback).
4. `lint-guardrails.sh --staged` on a throwaway index with my 14 files: **ALL CLEAN**; `secret-scan.sh --staged`: **CLEAN**
   (BLOCK=0 WARN=0 INFO=0). Largest `.tsx` 117 LOC.

## Findings / backend gaps (not fixed — not my files)
1. **P3** Reopened paused rows do not keep the contact (`kill_switch_gate` stores only `state.message` as content). The chat shows
   the *current* contact in the top notice instead; the historic row shows notice + badge only. If B wants the contact on the row,
   store `message + contact` (or a column) in `kill_switch_gate`.
2. **P3** `kbLabels.verdictLabel(null, "paused")` returns null (verdict-first guard), so any other surface rendering transcript rows
   (e.g. Cowork) must use `isPausedTurn` too — fold into `kbLabels` after S9 (see above).
3. Banner reads `GET /kb/chat-switch` (`kb.admin`); every KB admin user has `kb.admin`, so "Xem chi tiết" for Cấp 1/Cấp 2 opens the
   read-only panel (reads allowed, writes hidden) — matches the mockup ("Cấu hình: chỉ xem").

## Open questions
- OQ (S10): should the KB admin tab strip also show the banner while `capability.resolved && !allowed`? I made it `enabled`-gated so
  S10 can pass `enabled={capability.allowed}`.
- Employee chat: composer stays enabled while paused (backend answers every turn with the notice; switching on takes effect on the
  next turn). Not disabling it was a deliberate no-gold-plating choice.
