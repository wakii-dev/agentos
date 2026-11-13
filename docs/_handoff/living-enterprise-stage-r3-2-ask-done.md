# living-enterprise — Stage R3-2 "ask" done (T-13: Hỏi là bay tới, R-19)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md
> Reads: living-enterprise-stage-r3-0-done.md, -r3-1-core-done.md, -r3-1-demo-done.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 (GPU lane, ANGLE D3D11) · No commit, no push.

Harness component (G0): Context (every number from the one `WorkFeed` through `selectFeed` and the one signal layer) and Validation (answers are deterministic functions; no model writes words or numbers, §Design autonomous decision 2). Governance: waiting for an approver is shown as a control step, never as an error. Nothing is written to the platform; Live stays GET-only.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | **121 files / 1905 tests passed** (full suite, other R3-2 rows running; no ambient timeout this run) |
| `npx playwright test e2e/ask.spec.ts --workers=1` (GPU lane) | **3/3 passed** (39–45 s), two runs in a row on the final code (an earlier run failed once in the warm-up helper reading `__le_scene` before the scene mounted; fixed with `?.`). Flight to Finance: 1016 ms and 1246 ms (limit 1600 ms; the GPU lane draws few frames, so the camera lands in one or two frames — the margin is thin on this machine under load) |

New tests: `src/engine/ask/route.test.ts` 35 · `answer.test.ts` 20 · `answerLive.test.ts` 17 · `src/ui/mission/askAnswer.test.tsx` 8 = **80 new**. `commandBar.test.tsx` stays at 19 (the Live test rewritten for R-19, the pill text updated).

## UX flow (one glance for an executive)

1. **Pill** low over the office: Demo "Hỏi hoặc giao việc", Live "Hỏi" (enabled now; the note under it: "Chế độ dữ liệu thật chỉ hỏi được…"). `/` or ⌘K opens it in both modes.
2. **Composer** (same modal, focus trap, Esc): one field for a question or a mission, mic when the browser has speech. Under the field a line says what will happen: "Câu hỏi · camera sẽ bay tới chỗ có câu trả lời." or the existing scenario mapping (Demo) or "Ở chế độ dữ liệu thật chỉ hỏi được, không giao việc." (Live). **Hỏi nhanh**: 6 one-click questions. Mission templates stay (Demo only). The button reads "Hỏi" for a question, "Giao cho đội ngũ" for a mission. Enter submits (Shift+Enter = new line), ⌘Enter as before.
3. **Answer**: the bar closes, the camera flies (department fit / worker close-up / overview), the target is marked with the existing markers (worker: its lit name card through `hoveredWorkerId`, no profile opens; department: `focusedDepartment`, the chip shows pressed). The **answer card** replaces the pill in the dock: the question in italics, one big figure + label, 1–2 sentences with the numbers, "Nguồn: … · số liệu lúc HH:mm" (title: "Tính bằng phép tính trên dữ liệu, không do mô hình viết."), two "Hỏi tiếp" questions (one click). Tag: DEMO badge (R6-6 switch), "theo giả định · bản n · ngày" (always on), "Đo được" only when a measured number is shown, otherwise "Trực tiếp".
4. **Not understood**: "Chưa trả lời được câu này…", three suggestions, no figure, camera does not move.
5. Esc or × closes the card and lifts the marker; the camera stays where the answer put it. Giving a mission clears the card. Switching mode clears an answer from the other mode (a Demo figure never stays in Live, R-28).

## Files (only the T-13 FILES TO WRITE: `src/engine/ask/**`, `src/ui/mission/**`, `e2e/ask.spec.ts`)

| File | Change |
|---|---|
| `src/engine/ask/normalize.ts` | new: `normalizeText` (moved here, one fold), `wordLine`, `hasPhrase` |
| `src/engine/ask/catalog.ts` | new: 10 intents (§Design table) with folded keywords, sample vi/en, 2 follow-ups; `QUESTION_WORDS`, `UNKNOWN_SUGGESTIONS`, `QUICK_QUESTIONS`, tie order `ASK_INTENTS` |
| `src/engine/ask/route.ts` | new: `isQuestion`, `routeText`, `intentScore`, `bestIntent`, `namedWorker` |
| `src/engine/ask/answer.ts` | new: `answerQuestion`, `intentOf`, `sampleQuestion`, `unknownAnswer`, `askAnswerOf` |
| `src/engine/ask/answerWork.ts` | new: slow, longest-approval, busiest, failures, worker-status |
| `src/engine/ask/answerValue.ts` | new: done-today, hours-saved, cost, sla-risk, waiting-cost; `slaContextOf`, `DEMO_SLA_TARGETS` |
| `src/engine/ask/session.ts` | new: store side — `ask`, `askOnlyHere`, `showAnswer`, `closeAnswer`, `flyTo`, `routeOf`, `askContextOf`, `askNow`, `targetKey` |
| `src/engine/ask/{types,common,format,messages,provenance,index}.ts` | new: shapes, shared helpers, bilingual number/USD/duration/VN-time formatting (USD through `fmt.usd` only), copy vi+en, the assumption source/tag from `ui/common/provenanceLabels.ts` |
| `src/engine/ask/{route,answer,answerLive}.test.ts` | new, 72 tests |
| `src/ui/mission/AskAnswer.tsx` | new: `AskAnswerCard`, `useShownAnswer` (105 lines) |
| `src/ui/mission/AskQuick.tsx` | new: quick questions (31) |
| `src/ui/mission/CommandBar.tsx` | pill copy + Live enabled, answer face in the dock, stale-mode clear, scrim without backdrop blur (164) |
| `src/ui/mission/CommandComposer.tsx` | route (question / mission / Live ask-only), Ask button, quick questions, Live copy, Enter submits (189) |
| `src/ui/mission/messages.ts` | COMMAND pill/composer copy for R-19, new `ASK_UI` |
| `src/ui/mission/useCommandShortcut.ts` | `/` and ⌘K also in Live |
| `src/ui/mission/scenarioMatch.ts` | `normalizeText` re-exported from `engine/ask/normalize.ts` (one fold) |
| `src/ui/mission/commandBar.test.tsx`, new `askAnswer.test.tsx` | see test counts |
| `e2e/ask.spec.ts` | new, 3 tests, captures to `tmp/r3/ask/` |
| `e2e/command.spec.ts` | outside the row, coordinator approved: pill text (line 66) and the Live test rewritten for R-19 (see Cross-row) |

All tsx ≤ 300 lines; every .ts ≤ 200. No store, labels, styles, App, Header or scene file touched.

## Contracts

```ts
// src/engine/ask — pure
answerQuestion(text, feed: WorkFeed, roster: readonly Worker[], now: number, ctx: AskContext): AskAnswer
  // now: Demo feed.asOf (the script's clock), Live Date.now() (askNow)
interface AskContext { mission: Mission | null; summary: LiveSummary | null; states: Record<id, WorkerState>; humans; departments }
interface AskAnswer extends Answer {           // stored through setAnswer as Answer; askAnswerOf(a) reads it back
  mode: "demo" | "live"; figure: Message | null; figureLabel: Message | null;
  numbers: Record<string, number | null>;      // every number the text shows (tests compare them)
  assumption: { version; savedAt } | null }    // set when provenance "assumed"
routeText(text, roster, templates) → { kind: "question"; intent: AskIntent | null; workerId } | { kind: "mission" }
  // question ⇔ ends with "?" | a question word | ≥ 2 keywords of one intent (a phrase inside a longer matched one counts once);
  // a scripted prompt typed exactly is a mission. A named worker ⇒ worker-status; else most keyword hits, ties by ASK_INTENTS.
// session (store side, existing actions only)
ask(text, wallMs?) → AskAnswer      // selectFeed → answerQuestion → setAskText + setAnswer → flyTo
flyTo(target): worker ⇒ followWorker(id) + hoverWorker(id) · department ⇒ focusDepartment(id) · overview ⇒ focusDepartment(null) · null ⇒ nothing
closeAnswer() · askOnlyHere(text) (Live, not a question) · targetKey(target) → "department:finance" | "worker:<id>" | "overview" | "none"
// DOM: [data-testid=ask-answer][data-ask-target][data-ask-kind][data-provenance] · ask-figure · ask-text · ask-source ·
//      ask-follow-ups / ask-suggestions (buttons data-testid=ask-follow) · ask-quick-<intent> · command-composer[data-route]
```

## What each answer reads (every number from the signal layer or src/domain)

| Intent | Demo | Live | Camera |
|---|---|---|---|
| slow | (now − startedAt) / median(done finishedAt − startedAt, same workflowId), non-background items | same from `/v2/runs`; `runs` missing ⇒ N/A | its worker |
| longest-approval | `waitsOf` approval, earliest; approver by `HumanColleague.role` | `/approvals`; role null ⇒ "Người duyệt"; missing ⇒ N/A | Demo approver · Live the waiting work |
| busiest | `signalsOf` max wip + queue, overload (≥ 2 ⇒ "gấp x lần sức chứa") | same; runs missing ⇒ N/A | department |
| done-today | `demoDayCountersAt(now).tasks` (R-20) | `tasksDoneToday`; read not reaching 00:00 ⇒ "≥ n" | overview |
| hours-saved | `demoDayCountersAt(now)` hours, usd | `liveSummary.hoursSaved` + window; null ⇒ N/A | overview |
| failures | failed items, latest; reason `findFailure(mission)` | reason N/A (RunBrief has none) | its worker |
| cost | `workforceKpis(computeWorkforce(roster))` totalCostUsd, period | `liveSummary.costUsd` + window | overview |
| sla-risk | `detectRisks(signalsOf, DEMO_SLA_TARGETS, now, slaContextOf)` | targets only from the table; none ⇒ "Chưa có mục tiêu SLA…"; q, A unknown ⇒ N/A, "assumed" | risky department |
| waiting-cost | Σ `groupDelayUsd(wait hours, delayRateOf(feed, g, scripted))`, "≥" when items N/A | rates only from the table ⇒ "assumed"; none ⇒ N/A | department with most hours |
| worker-status | state (snapshot), items of the worker | `liveStates`; runs missing ⇒ counts N/A | worker |

Worked example (Demo `m_today` at 60 s, 16:31): "Có việc nào sắp trễ hạn không?" ⇒ **17:41** · "Tài chính & Đối soát có nguy cơ trễ hạn 17:30: còn 1.973 hoá đơn, xử lý 1.800 mỗi giờ trong khi 120 mỗi giờ mới đến, dự kiến xong lúc 17:41. Cần thêm 2 nhân viên số." — the same numbers as the R-27 proposal card of T-17 on the same screen (capture 2).

## Captures (`agentos/tmp/r3/ask/`, 1440×900, GPU lane)

1-composer-question · 2-answer-department (Finance, SLA risk) · 3-answer-approver (camera on the Operations Director, lit card, no profile) · 4-unknown (three suggestions, camera unmoved) · 5-live-na (fake BFF 503: N/A, tag "Trực tiếp") · 6-live-ask-only.

## Bugs found while testing (G4.3)

1. **Failure:** the camera "arrived" 1.8–5 s after the question. **Groups:** (a) the first 15–20 s after load draw 1–5 frames a second (shader compile and upload); (b) after warm-up, closing the composer stalled the canvas ~2 s. **Root (b), my layer:** the scrim's `backdrop-blur-[1.5px]` over the WebGL canvas (`CommandBar.tsx`): with it the office drew 1.7 frames a second while the composer was open; without it, 31 (measured in a throwaway probe). **Fix once:** the scrim dims only (`bg-bg/60`), no backdrop filter — also a frame-rate gain for every composer use. **(a)** is load time, not the camera: the spec waits until the scene draws ≥ 10 frames a second before timing (`warm`), the 1.6 s limit unchanged. **Why not caught before:** no test timed a camera move after the composer. **Re-measured:** 971 / 1016 / 1246 ms (was 1826 / 3632 ms).
2. The answer card was captured mid fade-in: captures wait for opacity 1.
3. A Live answer that is all N/A was tagged "Đo được": the tag now says "Đo được" only next to a measured number, else "Trực tiếp" (R-32 spirit: never call nothing "measured").

## Cross-row needs (files not mine — orchestrator)

| Need | Where | Why |
|---|---|---|
| **`e2e/command.spec.ts` updated with the coordinator's approval (msg_47eba3057e0a):** line 66 now expects "Hỏi hoặc giao việc"; the Live test is now "Live Mode: the bar only asks (R-19), says giving work is off, and nothing is written or simulated": pill "Hỏi" not disabled, the note and the composer lead say Live is read-only ("chỉ đọc: hỏi được, không giao việc"), no templates, a mission text gives the ask-only answer, commission and playback stay idle, and `page.on("request")` sees no write for the whole test (only GET to the BFF; HEAD/OPTIONS asset probes allowed). `npx playwright test e2e/command.spec.ts --workers=1`: **7 passed (3.7 m)**. One earlier full run had the 1440 Presentation act 3 time out while the typewriter lagged under machine load; it passed alone and in the full rerun | `e2e/command.spec.ts` | done |
| `MissionBeat` keeps playing a Demo mission's beat for ~4 s after a switch to Live (capture of an earlier run: "LÃNH ĐẠO GIAO VIỆC … nhận nhiệm vụ" over the Live office) — R-28 says Live shows nothing simulated. It should drop the run when `mode` becomes "live" | `src/ui/shell/MissionBeat.tsx` | pre-existing, seen while capturing |
| The department fit (`focusDepartment("finance")`) frames an empty meeting area of the Finance zone, not its desks (capture 2): the answer is right, the picture is weak for an executive | `src/scene/CameraRig.tsx` / `anchors.departmentBox` (T-16 owns CameraRig*) | the zone box, not the people |
| `slaContextOf` (Demo scripted c0/q/A, Live c0 from the roster, q/A null) is built here; `engine/watch.ts` (T-17) needs the same context — fold into one helper (e.g. `domain/forecast.ts`) at R3-3 so the proposal card and the answer can never disagree | `src/engine/ask/answerValue.ts` ↔ `src/engine/watch.ts` | DRY across rows |
| `engine/ask` imports two existing pure functions from `ui/`: `findFailure` (`ui/collab/insights.ts`) and `computeWorkforce` (`ui/economy/useWorkforceEconomy.ts`, T-16's folder). Reused rather than copied so the answer equals the panels; moving them to `src/domain` would fix the layering | — | note |

## Autonomous decisions

1. `Answer.text` is a `Message`, so answers are built in both languages at once; numbers are written per language (2.000 / 2,000), USD by `fmt.usd` (cents below $1,000).
2. The card shows one big figure; it lives on `AskAnswer` (a subtype of `Answer`), not in `domain/types.ts`, so no shared type changed.
3. The marker is the existing one: a worker's lit name card (`hoveredWorkerId`) and the pressed department chip; `focusWorker` was not used because it opens the profile dialog over the answer.
4. Demo "now" is the script's clock (`feed.asOf`), so an answer and the Day replay agree; Live "now" is the wall clock.
5. The scripted prompts typed exactly stay missions, even the ones that read like a question.
6. A worker-status answer names the worker's first run when the name is the base name of parallel runs.
7. Closing the answer leaves the camera where it is (the executive may keep looking); "overview" answers go back to the overview.

## Freshness (G3)

No library added or upgraded. APIs: `Intl.NumberFormat`, `Intl.DateTimeFormat` with `timeZone: "Asia/Ho_Chi_Minh"`, `String.prototype.normalize("NFD")` with `\p{M}` (ES2018), lucide-react `MessageCircleQuestionMark` (checked in the installed typings). No scene object added: draw calls +0.

## Follow-up (P1, R-28): Demo mission beat lingering in Live — fixed

- **Failure:** after a switch to Live mid-beat, "LÃNH ĐẠO GIAO VIỆC … nhận nhiệm vụ" stayed on screen ~3–4 s. Reproduced by the extended e2e with the fix reverted: "the Demo beat was still on screen 3199 ms after Live started".
- **Root:** `src/ui/shell/MissionBeat.tsx` showed the beat from timer state only (started in Demo, hidden by its own 3.5 s timer, with a 300 ms exit fade); the mode was never read. Same pattern for the Value Reveal (exit fade in an `AnimatePresence` that stayed mounted in Live) and, through React's late commit, the Demo HUD card in `src/ui/MissionHud.tsx`.
- **Fix (one rule, both files):** the beat is derived from the mode (`if (!demo) return null`, outside `AnimatePresence`, no exit fade; leaving Demo resets its run so pending timers cannot bring it back), and `useHideOutsideDemo` (exported from `MissionBeat.tsx`) hides the beat host and a `display: contents` host around the Demo HUD card and the Value Reveal in the store write itself, before React re-renders the Live office.
- **Tests:** `src/ui/shell/missionStatus.test.tsx` +4: "leaves in the same render when Live Mode starts mid-beat, and never comes back" ×2 (reduced motion off/on, red before the fix), "hidden by the store write that switches to Live, before React re-renders" (red with the hide disabled), Value Reveal leaves on the switch (guard). `e2e/command.spec.ts` Live test extended: a Demo beat on screen, switch to Live, no beat/reveal or beat words visible within 100 ms (measured 2–3 ms after the store write).
- **Gates:** `npx tsc --noEmit` 0 · `npx eslint src --max-warnings=0` 0 · `npx vitest run` 123 files / 1948 passed · `npx playwright test e2e/command.spec.ts --workers=1` 7 passed (3.7 m).
