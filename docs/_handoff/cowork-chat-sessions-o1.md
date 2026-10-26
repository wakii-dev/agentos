# cowork-chat-sessions — O-1 / R-1 done (fixed layout + conditional stick-to-bottom)

> Spec: docs/specs/cowork-chat-sessions.html (B approved 2026-10-25) · Branch `fix/datnm11/cowork-chat-layout` (from `ci` cbe7ea42) · not committed, not deployed.

## Reproduction (rules §13.3) — `apps/cowork/e2e/layout.spec.ts`

What the test does: it runs the shipped web bundle (`vite preview`, same harness as golden2) and fakes the core at `/api` with `page.route`. That covers dev login plus real AI-SDK SSE frames, so cards go through `isChatCard` → `CardView`. It then drives 30 turns. Three of them carry a 200-row `sheet_preview` and three carry a 200-row `run_result` diff, with "Xem tất cả" expanded.

| Viewport | Before fix: `scrollingElement.scrollHeight` | Before: composer (top–bottom) | After fix: `scrollHeight` | After: composer | Feed scrollHeight / clientHeight (after) |
|---|---|---|---|---|---|
| 1280×800  | **31 920** (innerHeight 800)  | 567–633 | **800**  | 647–713 | 36 905 / 504 |
| 1920×1080 | **31 920** (innerHeight 1080) | 927–993 | **1080** | 927–993 | 36 905 / 784 |

Before the fix, the conditional-scroll test failed at both viewports: there was no "Tin mới" button, because the feed always auto-scrolled.

## Root cause (confirmed by measurement, not assumed)

- I ran a one-off diagnostic (since deleted) after 3 sheet_preview turns. The document was 11 057 px tall. The only elements below the viewport were the two `CAPTION.sr-only` (`position:absolute`), with bottoms at 4 985 and 10 331 px.
- Hiding `caption.sr-only` brought the document to 800 px. Making the feed `position:relative` also brought it to 800 px.
- Why: a `sr-only` caption has no positioned ancestor, so its containing block is the initial containing block. Its static position sits deep inside the scrolled feed, so it escapes the feed's `overflow-y-auto` and extends the document. Neither `#app` nor `body` clipped it.
  - Captions involved: `RunResultView.tsx:81`, `SheetPreviewView.tsx:52`, `WriteConfirmSummary.tsx:23`, `TestReplayResult.tsx:36`.
  - The scroller that had no containing block: `ChatPanel.tsx:83-84` (feed). The same gap existed on the aside at `CoworkApp.tsx:245`.
- Second defect: `ChatPanel.tsx:74-76` called `scrollTo(bottom)` unconditionally on every `turns`/`runs` change.

## Fix (at the root, Cowork-scoped; no shared ui-v2 / global CSS change)

- **`src/ui/ChatPanel.tsx`**
  - The feed is now `relative`, so it is the containing block for absolute descendants.
  - The feed sits in a `relative` wrapper that hosts the "Tin mới ↓" button.
  - The composer is now `shrink-0`.
  - The unconditional auto-scroll is replaced with `useStickToBottom([chat.turns, chat.runs])`.
  - Button details: the ui-v2 `Button` ghost variant (semantic tokens only), `aria-label="Tin mới — cuộn xuống tin mới nhất"`, `data-testid="feed-new-messages"`.
- **`src/ui/CoworkApp.tsx`**
  - `#app` is now `relative … overflow-hidden`: a clipped, positioned root.
  - The aside is now `relative`.
  - `html`/`body` are deliberately left alone. The approval window (`DecisionView`, `min-h-screen`) shares `theme.css` and must still be able to scroll.
- **`src/ui/useStickToBottom.ts`** (new). This is a port of the rules in the Portal's `useTranscriptScroll`: a `useLayoutEffect` jump before paint.
  - "At the bottom" is sampled on scroll (24 px threshold) before the next content arrives.
  - If the reader is pinned, the feed follows new content. Otherwise it keeps its position and sets `hasNew`.
  - `jumpToBottom` scrolls to the end and resumes following. Scrolling back to the bottom by hand also clears `hasNew`.
  - I did not import Portal code, for two reasons. The Portal hook has no "scrolled up" state. And the jump has to happen on content change, not on conversation change.
- **Table cards**
  - `RunResultView.tsx` diff and `WriteConfirmSummary.tsx`: gained a `relative overflow-x-auto` wrapper (they had none).
  - `SheetPreviewView.tsx` and `TestReplayResult.tsx`: their existing overflow wrapper is now `relative`.
  - This keeps each caption contained by its own card as well.
- **`playwright.config.ts`**: added a `layout` project (`testMatch: /layout\.spec\.ts/`) with a one-line comment. This file is outside the "may write" list but is needed for the spec to run; the existing `cowork` project is unchanged.

## Red-when-removed

- Reverting the 6 source files (spec kept) and rebuilding gives **4/4 layout tests failing**, with scrollHeight back at 31 920.
- Restoring the source gives **4/4 passing**.
- Note: the card-level `relative` and the feed/#app containment are each sufficient on their own. The e2e goes red only when the containment is missing at every level, which is the original state.

## Tests run (narrow, per B's 2026-10-25 instruction)

| Command | Why | Result |
|---|---|---|
| `npx tsc --noEmit -p .` (+ `tsc -p tsconfig.e2e.json`) | type gate for src + e2e | OK |
| `npx vitest run src/ui/useStickToBottom.test.tsx src/ui/{coworkAppLinks,RunResultView,rowEnrichCards,ChatAttach,teachLinks,writeConfirm,liveViews}.test.tsx` | new hook test + the direct tests of every touched component (CoworkApp, ChatPanel, RunResultView, SheetPreviewView, WriteConfirmSummary, TestReplayResult) | **8 files, 74/74 passed** (new hook test: 4) |
| `npx playwright test` (both projects, once) | layout spec + golden2, since ChatPanel/CoworkApp layout changed | layout **4/4 passed**; golden2 **5/6 passed**, including b1–b4, b5–b8 and b12–b13 run live against the cluster |

**Pre-existing red, not caused by this branch:** `golden2 › shell › writes no token to browser storage` fails because localStorage contains `cowork.asideWidth`.
- `ChatAsideSplitter.tsx`, cowork-teach-ux R-1, persists the aside width there.
- Proof: it failed identically on clean `ci` cbe7ea42 before any change (first run in this session).
- Not fixed here (out of scope). **Ledger it**: the test should allow non-secret UI-preference keys, or assert that no token-shaped values are stored.

## Environment notes

- The worktree had no `services/ui-v2/node_modules`, so the build could not resolve `react-router-dom`. I added an untracked symlink, `services/ui-v2/node_modules -> ../../../agentos/services/ui-v2/node_modules`, the same way `apps/cowork/node_modules` is already linked.
  - It shows as `??` because `.gitignore`'s `node_modules/` does not match symlinks. **Do not commit it.**
- Playwright 1.64.1 with the already-installed chromium; no install was needed.

## Files changed

`apps/cowork/src/ui/{ChatPanel,CoworkApp,RunResultView,SheetPreviewView,TestReplayResult,WriteConfirmSummary}.tsx`, new `apps/cowork/src/ui/useStickToBottom.ts` + `useStickToBottom.test.tsx`, new `apps/cowork/e2e/layout.spec.ts`, `apps/cowork/playwright.config.ts`. LOC: ChatPanel 133, CoworkApp 266 (≤ 300).

## Open for orchestrator

- Spec housekeeping: §Tasks O-1 → Done with this evidence; the Reviewer Log entry ("Lỗi / Gốc / Vì sao lần trước không bắt được: there was no window-level layout assertion; unit tests run in jsdom, which has no layout"); a TECHDEBT line for the golden2 storage test.
- B still has to test the real Tauri/WKWebView app (O-1 exit). The fix is engine-agnostic CSS (containing block plus clip), but it has not been verified in WKWebView.
- UX choice (Autonomous Decision): when the reader is scrolled up and sends their own message, the feed still does not jump. Per R-1 it stays put and shows "Tin mới ↓". If B wants "my own message always jumps", that is a one-line change in `useStickToBottom`'s caller.
