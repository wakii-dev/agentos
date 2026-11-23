# portal-shell-layout — Stage 2 · T-7 KB chat history (2026-11-20)

Spec: `docs/specs/portal-shell-layout.html` R-4, §5, §6.3. Not committed.

## Files changed (all under `services/ui-v2/src`)
- `pages/KbChat.tsx` (267 lines): `useStoredFlag(KB_HISTORY_HIDDEN_KEY, false)`. Shown: grid `grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]` (as before). Hidden: `grid-cols-[minmax(0,1fr)] gap-6`, no `ConversationList`, `HistoryToggleBar` is the first child of the content `<section>`. Same flag and two buttons at every width (OQ-1 A).
- `components/kb/HistoryToggleBar.tsx` (new, 30 lines): `{ onShow, onCreate }`; `flex gap-2` row, `Button variant="ghost"` "Lịch sử" (History icon, `aria-expanded="false"`) and "Câu hỏi mới" (Plus icon). The page passes `onCreate={() => navigate("/kb-chat")}`.
- `components/SearchBox.tsx` (69): optional `labelAction?: ReactNode`; when set, label and action share a `flex items-center justify-between` row; without it the markup is unchanged.
- `components/kb/ConversationList.tsx` (201): required `onHide: () => void`; hide button (PanelLeftClose, `aria-label`+`title` "Ẩn lịch sử hội thoại") passed as `labelAction`; title `line-clamp-2 min-w-0 break-words` (was `truncate`); scope line `truncate text-xs text-muted` only when `scope_label` is non-empty, on its own line; time on the next line; list button `title` = full title (native tooltip only).
- Tests: `components/kb/ConversationList.test.tsx` (240; `onHide` in `renderList` + 4 new tests), `pages/KbChat.layout.test.tsx` (58; `truncate` ⇒ `line-clamp-2` + `break-words` + not `truncate`, 16rem class asserted, `localStorage.clear()`; #1637 guards kept), `pages/KbChat.history.test.tsx` (new, 124; `describe.each([false,true])` with `matchMedia` stubbed false/true, 4 tests each = 8 runs).

## New i18n ids (vi defaultMessage). en/vi json NOT edited (T-8)
- `kb.conversation-list.hide` — "Ẩn lịch sử hội thoại"
- `kb.history-toggle.history` — "Lịch sử"
- `kb.history-toggle.new` — "Câu hỏi mới" (same text as the existing `kb.conversation-list.new`)

## Verification (from `services/ui-v2`)
- `npx vitest run src/components/kb src/pages/KbChat src/components/SearchBox --testTimeout=20000` ⇒ 63 files, 581 tests passed, exit 0. With the default 5 s timeout, 1 or 2 unrelated tests (`FaqAddDialog`, `FaqTab`, run under heavy load) timed out in the full-folder run; they pass alone and with the larger timeout.
- `npm run check:ts` exit 0; `npm run check:tokens` exit 0 (violations=0); `npx eslint --quiet` on the 7 touched files exit 0.
- Mutation check (each made the targeted tests red, exit 1, then reverted): `line-clamp-2 … break-words`→`truncate`; scope line always rendered; button `title` removed; hidden grid keeps `lg:grid-cols-[16rem…]`; ConversationList always rendered.

## Deferred
- Date line `dd/mm/yyyy · hh:mm` (`fmtConversationTime`, `src/lib/format.ts`, spec date assertions): deferred to #2310. `ConversationList` still uses `fmtDateTime(c.updated_at)`; this branch adds no `fmtConversationTime`.

## Not verified
- No browser check (layout, tooltip on hover, mobile width); jsdom has no layout.
- `matchMedia` is stubbed in tests, but the component does not read it (same flag at every width), so true/false runs are the same code path by design.
- Mutation check run for the listed rules only; the `aria-expanded="false"`, `justify-between` and flag-persistence assertions were not individually mutated.
- User guides (`docs/guide/*`) not updated here (outside this task's file list).
