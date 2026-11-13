# living-enterprise — Stage 4 (command: Executive God Mode, E3) — done

> App: `apps/living-enterprise`. No new dependencies, no git state changed (read-only `git status` once). Files stayed inside the command slice's list.
> Evidence: `npx tsc --noEmit` exit 0 · `npx eslint src --max-warnings=0` exit 0 · `npx vitest run` **58 files, 907 tests pass** · `npx playwright test e2e/command.spec.ts --workers=1` **4 passed, 1 skipped** (3.2 min, shared dev server on :5290, 2026-11-07 ≈10:40).

## What the executive now does

1. On `/office`, after the intro, a **"Giao nhiệm vụ"** pill floats low over the stage (mic badge, `/` and `⌘K` keys shown). The first time it carries a one-line hint for 12 s. `/` or Ctrl/⌘+K from anywhere (not inside a field) opens it; the attract loop keeps running until the executive acts.
2. The **composer** opens over the office (modal, focus trapped, Esc closes): type or speak (`useSpeechInput`, vi-VN, provider note), `scenarioMatch` says which script will run, sample chips fill the words, **"Giao cho đội ngũ"** (or ⌘Enter) hands it over.
3. `store.giveMission(missionId, prompt)` = the executive's start: `commission.phase = "briefing"`, `camera.preset = "follow-workflow"`, `panelOpen = false`, `autoPilot = false`, bar closed.
4. **AI Coordinator mobilisation** on the stage (`MobilisationSequence`): the executive's words → "Điều phối viên AI · <step-1 worker> đang tách việc…" with the plan appearing line by line (`revealedSteps` or a 650 ms cadence, whichever is further) → **roll call** (`RollCall`): each digital worker's chip lights as it is called, 500 ms apart, with their skill type (glossary) and the step they own; `commission.workerIds` fills in that order → `running`. Reduced motion: same phases, zero delays.
5. While `running` the sequence collapses into a **compact strip** low over the stage: status chip, "Camera đang theo luồng công việc", the words, who is on which step, **"Đang chờ anh/chị duyệt" + Duyệt** at the gate, "Chi tiết" → `/mission`. At the end: "Nhiệm vụ hoàn tất" / "Nhiệm vụ đã dừng" + "Giao nhiệm vụ mới". The value itself stays the shell's reveal (`playback === "finished"`, `commission.phase === "done"`).
6. **Mission Control** is the detail view (plan, trace, results): its primary button opens the same stage bar; the scenario list stays, and "Chạy kịch bản này" runs the selected script through the same commission.
7. **Presentation act 3** drives it: the bar opens with the hero's words typed out (32 cps), at 4.5 s the beat hands them over (mobilisation, follow camera, panel beside the stage), beats at 18 s / 32 s seek to the approval request and decision; act 4 takes over the reveal. Outside act 3 the stage shows no command surface.
8. **Live Mode**: the pill is disabled and reads "Chế độ trực tiếp chỉ đọc" with a one-line why; no overlay, strip or phase can appear.

## Store contract (owned here; shell and scene read with optional chaining)

```ts
commission: { phase: "idle" | "briefing" | "planning" | "mobilizing" | "running" | "done"; prompt: string; workerIds: string[]; startedAt: number | null }
commandBar: { open: boolean; draft: string; seq: number }
giveMission(missionId, prompt) · advanceCommission(phase) (forward only, never from idle) · summonWorker(id) (only while mobilizing, once each)
openCommandBar(draft?) · closeCommandBar()
canAdvanceCommission(from, to) · COMMISSION_PHASES · IDLE_COMMISSION
```
Leaves the commission (→ `idle`): `reset`, `selectMission`, `startMission` (a non-executive start), `autoAdvance` (attract loop), a **seek backwards**. Keeps it: `pause`/`resume`, a **seek forwards** (the show reaches its moments that way; at the end it becomes `done`). `tick` reaching the end → `done`. Every existing action keeps its behaviour; `approvalHold.test.ts`, `humans.test.ts`, `projection.test.ts` unchanged and green.

## Tasks

| # | Task | Status | Evidence |
|---|---|---|---|
| 1 | Command moment on the stage (pill, `/`, ⌘K, mic, composer over the office, phases, follow camera, panel closed, autopilot off, chips, first-time hint, attract loop otherwise) | **PASS** | e2e "the executive gives the hero mission" ×2 viewports: `/` opens, `follow-workflow`, `panelOpen=false`, `autoPilot=false`; jsdom `commandBar.test.tsx` "the pill" (4), "the composer" (4). Hint: wall-clock 12 s, asserted in jsdom; in e2e checked only if still showing (SwiftShader can take longer than that to show the pill) |
| 2 | Mobilisation sequence: decomposition line by line, roll call 400–600 ms apart, instant under reduced motion, collapses into a strip, scene reads `workerIds` | **PASS** | jsdom "the mobilisation" (3) on fake timers: phases `["briefing","planning","mobilizing","running"]`, names called at 0/500/… ms, reduced motion passes every phase at 0 ms; e2e asserts `data-phase="mobilizing"`, ≥2 lit chips, then the strip. Captures `command-roll-call-{1440,1280}.png` |
| 3 | Observe inside the office: panel closed by default, approval surfaces, strip shows "Đang chờ anh/chị duyệt", `done` on finish | **PASS** | e2e: `right-panel` hidden while running; at the gate `command-status` = "Đang chờ anh/chị duyệt", shell's `approve-step` visible, clock held at `decided.t − 1` for 1.5 s, `command-approve` continues it; `seek(end)` → `playback=finished`, `phase=done`. Phases recorded via `window.__livingEnterpriseStore.subscribe`: `["briefing","planning","mobilizing","running","done"]`. The pending approval is read through `selectApprovalGate` (a selector on the store), not a copied field |
| 4 | Mission Control = detail view; its button opens the stage bar | **PASS, with one decision** | e2e "Mission Control opens the same stage bar": `open-command-bar` → composer; no `mission-composer` textarea in the panel. `start-mission` ("Chạy kịch bản này") kept, see Decisions |
| 5 | Presentation follows the five acts; act 3 = command bar → mobilisation → follow camera → approval; `useChromeRect` with the new overlays | **PASS** | e2e "Presentation act 3": composer visible, `command-input` typed to the hero prompt, mobilisation, `follow-workflow`, `mission-progress` visible, presentation card overlaps none of `kpi-bar, timeline-bar, right-panel, nav-rail, command-stage` (poll), strip appears, act 4 hides every command surface, Esc closes the bar. `useChromeRect` OBSTACLES += `command-stage`, `command-bar`. jsdom: beats `[giveMission@4.5s, gate@18s, decision@32s]` asserted; `scriptSource` guards (no retyped figures, no cast ids) still pass. Capture `command-presentation-1440.png` |
| 6 | Time Travel with `commission`: scrub back shows the recorded run, no re-trigger | **PASS** | store test "a forward seek keeps…; a seek back leaves it"; jsdom "a scrub back shows the recorded phases"; e2e: `seek(30 s)` after `done` → `idle`, mobilisation and strip hidden, pill back, phases end `…,"done","idle"` |
| 7 | Live Mode: bar disabled with a plain explanation, nothing simulated | **PASS in jsdom · SKIPPED in e2e** | jsdom "is off in Live Mode" (aria-disabled, "Chế độ trực tiếp chỉ đọc", `/` ignored, no composer/strip). e2e skips itself with the reason: `setMode("live")` crashes the whole app in `src/demo/pods.ts:28` ("pods: worker "w_coordinator" is supervised by "h_ams_lead", who is not on the floor") — not this slice's file, see Requests |
| 8 | Tests: store phase machine, roll-call component, `e2e/command.spec.ts` with DEV-hook phases, captures at 1440 and 1280 | **PASS** | `src/engine/commission.test.ts` (14), `src/ui/mission/commandBar.test.tsx` (17), `panels.test.tsx` updated (40); e2e 4 passed / 1 skipped; captures listed below |

## Captures (viewport-size PNGs)

Written twice, because Playwright empties `test-results/` at the start of every run and other slices run their specs at the same time (my first run's `command-approval-wait-1440.png` vanished that way):
`apps/living-enterprise/test-results/command/` and **`tmp/le-captures/command/`** (repo root, gitignored):
`command-pill-{1440,1280}.png` · `command-bar-{1440,1280}.png` · `command-roll-call-{1440,1280}.png` · `command-approval-wait-{1440,1280}.png` · `command-presentation-1440.png`.

Read by me (image tool): `command-bar-1440` (composer centred over the office, words + scenario line + chips + "Giao cho đội ngũ"), `command-roll-call-1440` (plan of 8 lines, roll call 3/6 lit), `command-roll-call-1280` (card bounded to the stage, roll call scrolls inside), `command-approval-wait-1440` (strip "Đang chờ anh/chị duyệt · Camera đang theo luồng công việc · Duyệt · Chi tiết" beside the shell's approval card bottom-left; two Duyệt buttons on screen), `command-presentation-1440` (mobilisation docked left, presentation card bottom-centre, detail panel right; 3D speech bubbles of the scene overlap my card — projected labels, not placeable from here), `command-pill-1280` (pill + hint low centre). **Not read:** `command-pill-1440`, `command-bar-1280`, `command-approval-wait-1280`.

## Files changed (+LOC)

| File | LOC | Change |
|---|---|---|
| `src/engine/store.ts` | 360 | `Commission`, `CommandBar`, phase guard, 5 actions, idle/done rules in `selectMission/startMission/reset/seek/tick/autoAdvance` |
| `src/engine/commission.test.ts` | 162 | new |
| `src/App.tsx` | 91 | mounts `CommandBar` |
| `src/ui/mission/CommandBar.tsx` | 126 | new host: pill/hint, composer, mobilisation, strip, geometry, show gating |
| `src/ui/mission/CommandComposer.tsx` | 143 | new (typed/spoken/chips, typewriter for the show) |
| `src/ui/mission/MobilisationSequence.tsx` | 93 | new |
| `src/ui/mission/RollCall.tsx` | 64 | new |
| `src/ui/mission/CommissionStrip.tsx` | 83 | new |
| `src/ui/mission/commissionSequence.ts` | 81 | new, pure (order, pacing) |
| `src/ui/mission/useCommissionSequence.ts` | 52 | new (phase timers, `useElapsed`, `useReduced`) |
| `src/ui/mission/useCommandShortcut.ts` | 31 | new |
| `src/ui/mission/MissionComposer.tsx` | 116 | rewritten as the detail-view frame |
| `src/ui/mission/messages.ts` | 115 | `COMMAND` copy (vi + en) |
| `src/ui/mission/commandBar.test.tsx` | 295 | new |
| `src/ui/MissionControlPanel.tsx` | 34 | subtitle, doc |
| `src/ui/PresentationMode.tsx` | 151 | exit closes the bar |
| `src/ui/presentation/script.ts` | 156 | act 3 rewritten, `COMMAND_AT_SEC`, `COMMAND_SCENE` |
| `src/ui/presentation/useChromeRect.ts` | 48 | two obstacles |
| `src/ui/charts/panels.test.tsx` | 685 | Mission Control + presentation tests follow the new flow; speech tests moved to `commandBar.test.tsx` |
| `e2e/command.spec.ts` | 240 | new |
| `src/styles.css`, `src/ui/labels.ts` | — | untouched |

Every `.tsx` ≤ 300 LOC (largest component 143). Semantic tokens only; every string via `defineMessages` vi + en; no "agent/archetype/op-chain" in copy (asserted in jsdom for the mobilisation card).

## Decisions made alone

- **Mission Control keeps a direct run button** (`start-mission`, "Chạy kịch bản này", under "Kịch bản có sẵn"). The task said the panel's start opens the stage bar; the shell's `e2e/smoke.spec.ts` ("mission runs deterministically…", "an executive-started mission stops at the approval gate…") clicks `start-mission` on `/mission` and expects the run to begin and `mission-progress` to be visible. So: the primary button `open-command-bar` opens the stage bar (task 4), and the secondary one runs the selected script through **the same** `giveMission` (same mobilisation on stage) and re-opens the panel the reader is looking at. Nothing else starts a mission.
- Action named `giveMission` (the field is `commission`; TypeScript cannot hold both under one name).
- **Seek semantics**: backwards → `idle` (task 2/6); forwards → kept (the show's `seekAhead` beats and an executive skipping ahead would otherwise lose the commission). Reaching the end → `done`.
- **Roll call excludes the coordinator** (step-1 worker): they are the caller. `commission.workerIds` therefore has 6 ids for the hero, not 7.
- **Planning pace** is `max(revealedSteps(script), 650 ms per line)` + 700 ms hold: at ×4 the hero's step 1 takes 13 s, too slow for a stage beat; the plan still never shows less than the script has revealed. Whole sequence ≈ 1.4 + 5.2 + 3.5 s.
- **Act 3 keeps the detail panel open** (route `/mission`): App's route effect opens it anyway, and the smoke spec's presentation test needs `mission-progress`. In the show my overlays dock left (480 px) so `freeRect` gives the presentation card the right; interactively they are centred (640 px) and the pill/strip sit low centre.
- The strip has its own **Duyệt** (`command-approve`); the shell's `approve-step` stays on the HUD card, so there are two approve buttons at the gate. Different test ids, no strict-locator clash.
- Hint = 12 s of wall clock from the first pill after the intro, or until the bar opens.
- Dropped `AnimatePresence`/exit animations on these four components: `mode="wait"` never resolved in jsdom and delayed the strip after the pill.
- `openCommandBar()` with no draft means "the selected scenario's words" (draft `""`); a non-empty draft is typed out only during the show.

## Requests to other agents

- **scene** — `src/demo/pods.ts:28` throws when `store.humans` is empty, which is every Live Mode (`setMode("live")`), unmounting the whole app. My Live e2e skips with that message until it is fixed (jsdom covers Live Mode for my slice). Also: the brief says you pan across `commission.workerIds` during `mobilizing` and implement the `follow-workflow` rig; the ids arrive 500 ms apart (400–600 as asked) and the preset is set at `giveMission`.
- **shell** — (a) `shell/MissionBeat.tsx` fires at every mission start and repeats the words my mobilisation card shows for 3.5 s; please skip it when `useStore.getState().commission?.phase !== "idle"`. (b) `shell/useHudSlot.ts` `FLOATING` and `calmObstacles` do not know `[data-testid="command-bar"]` (strip, low centre) and `[data-testid="command-stage"]` (composer/mobilisation); the HUD and the value spotlight can land under them. (c) Not re-run by me: `e2e/smoke.spec.ts` after this change (see Chưa kiểm).

## Chưa kiểm

- Chưa kiểm: `e2e/smoke.spec.ts` and `e2e/scene*.spec.ts` against this code — the orchestrator runs the full suite; I reasoned about the two smoke tests that click `start-mission` and the presentation one, but did not run them.
- Chưa kiểm: Live Mode in a real browser (the app crashes in `src/demo/pods.ts` before my pill can show); only jsdom.
- Chưa kiểm: feel and timing on a real GPU (typewriter 32 cps, roll-call cadence, follow camera) — all browser evidence is SwiftShader, where frames take seconds.
- Chưa kiểm: a real microphone (speech is covered by a fake `webkitSpeechRecognition` in jsdom).
- Chưa kiểm: `command-pill-1440`, `command-bar-1280`, `command-approval-wait-1280` captures not read; no blind visual review of any capture.
- Chưa kiểm: how the shell's Value Reveal and my `done` strip sit together at the end of a commissioned run (the strip says "Nhiệm vụ hoàn tất" and offers a new mission; placement relative to the reveal unseen).
- Chưa kiểm: deploy, senior review (G8), pre-commit secret scan — nothing committed.

---

## Round 2 — blind-review defects C1–C6 (2026-11-07, afternoon)

> Same file ownership as round 1. No dependency, no git state changed. Shared dev server on :5290 reused.
> Evidence: `npx tsc --noEmit` exit 0 · `npx eslint src --max-warnings=0` exit 0 · `npx vitest run` **60 files, 929 tests pass** · `npx playwright test e2e/command.spec.ts --workers=1` **7 passed in one run (4.8 min)** — the Live Mode test that skipped in round 1 now passes (the `src/demo/pods.ts` crash is gone on the current tree).

### Tasks

| # | Defect | Status | What changed · evidence |
|---|---|---|---|
| C1 | Mobilisation panel overflows 720 px (roll-call row half-hidden) | **PASS** | Measured before the fix at 1280×720: card content 523 px in a 400 px scroll box, so the roll call sat below the fold right above the timeline. Fix at the component: once the plan is complete (`mobilizing`) the plan lines **fold into one row of numbered step marks** (`mobilisation-plan-folded`, `plan-mark` ×8, owner's colour, `title`/sr-only name) and the roll call takes the room; `scrollIntoView({block:"nearest"})` on the roll call as a belt-and-braces. e2e `expectRollCallInView` at both viewports: roll call inside the card's visible box, card bottom ≤ timeline top, card inside the viewport. Blind re-read of `command-roll-call-1280.png`: six rows whole, card bottom ≈585 vs timeline ≈610 |
| C2 | Two scenarios at once (timeline "Đang chạy" while the leader composes) | **PASS (store + scrim + chip; timeline copy = request to shell)** | Store: `openCommandBar` under the attract loop (`mode==="demo" && autoPilot && playback!=="paused" && !presentation.active`) sets `playback:"paused"` and remembers `commandBar.heldPlayback` (running / idle / finished — all three states of the loop); `closeCommandBar` restores it only if `autoPilot` still holds and playback is still paused (any take-over clears it); `giveMission` replaces it. UI: a **scrim** (`command-scrim`, `bg-bg/55` + 1.5 px blur, z-25, click closes) dims the office and its chrome behind the composer — not in the show. The composer header carries the chip **"Văn phòng tạm dừng · Đang chờ nhiệm vụ mới"** (`command-hold`) while held. Store tests ×4 (hold/resume, idle+finished round-trip, take-over not undone, no hold when the executive drives / in the show); jsdom "dims the office…"; e2e "opening the composer holds the attract loop": `timeline-status` no longer says Đang chạy, `tMs` frozen 1.5 s, Esc and scrim-click both resume `running` with `autoPilot` kept. Capture `command-attract-held-1440.png` (blind read: dimmed/blurred office, chip visible, timeline chip "Tạm dừng"). The timeline's own status copy is the shell's — see Requests |
| C3 | Roll-call text truncated mid-word | **PASS** | `RollCall.tsx`: no `truncate`; name and "skill · Bước n: step" wrap (`[overflow-wrap:anywhere] [text-wrap:pretty]`, `items-start`). Plan lines in `MobilisationSequence` wrap too. jsdom asserts zero `.truncate/.line-clamp-*` in the roll call; e2e asserts zero `.truncate` in `roll-call`. Blind read of both roll-call captures: the only "…" is the deliberate progress ellipsis in "đang huy động đội ngũ…" |
| C4 | Follow status card truncated | **PASS** | `CommissionStrip.tsx`: prompt and current step wrap whole (no `truncate`), actions wrap on the right. e2e asserts zero `.truncate` on the strip at `done`; blind read of `command-approval-wait-{1440,1280}` and `command-done-1440`: full sentence on two lines, Duyệt/Chi tiết/Giao nhiệm vụ mới visible, strip above the timeline |
| C5 | Done strip fights the shell's reveal | **PASS — one truth, no new flag** | The shell published a contract while round 2 ran (`src/ui/shell/reveal/revealStore.ts`: `useReveal` + `selectRevealOpen`, "the reveal is on the stage while `selectRevealOpen` is true, exactly when `[data-testid="value-reveal"]` is in the DOM"). `CommandBar` reads **that** store: while the reveal is open, neither the strip nor the pill is drawn; the strip's "Nhiệm vụ hoàn tất" face appears when the executive continues. I first added `revealOpen`/`setRevealOpen` on the main store, then removed it in favour of the shell's store (two truths would drift). jsdom ×2 (hidden under an open reveal, back after `dismiss()`, not hidden while the office still runs); e2e drives the real thing: `value-reveal` visible → strip + pill hidden → `reveal-continue` → strip visible. Captures `command-done-under-reveal-{1440,1280}` (blind read: no strip, no pill) and `command-done-{1440,1280}` |
| C6 | Presentation act 3 at 1280×720 | **PASS** | Presentation e2e now runs at both viewports (1280 stops after the roll-call capture); asserts the presentation card is inside the viewport, overlaps none of `kpi-bar/timeline-bar/right-panel/nav-rail/command-stage`, and the whole roll call is in view above the timeline. Found and fixed one overflow of mine: the act-3 **title** was `truncate` ("Giao n…") — `PresentationMode.tsx` now wraps it. Capture `command-presentation-1280.png` (blind read: title whole on three lines, mobilisation card 185–595 above the timeline at 612, nothing cut by the viewport) |
| + | Composer itself overflowed 720 px (found in the round-2 blind read of `command-bar-1280`: card bottom ≈645 over the timeline at 610) | **PASS** | While the scrim is on, the composer may start right under the KPI strip (`stageTop = TOP_BAND_BOTTOM + 10`; the legend band is dimmed anyway) → 480 px of room at 720; `min-h-0 overflow-y-auto` as a last resort for shorter viewports. e2e asserts composer bottom ≤ timeline top and inside the viewport at both sizes; also waits for the scrim's computed opacity to reach 1 before the capture (the first 1280 capture was shot mid-fade and read as "not dimmed"). Blind read after: card ends ≈580, timeline ≈615, dimmed |

### Captures (round 2)

`tmp/le-hero-r2/command/` (repo root, gitignored) and `apps/living-enterprise/test-results/command/`:
`command-pill-{1440,1280}` · `command-bar-{1440,1280}` · `command-roll-call-{1440,1280}` · `command-approval-wait-{1440,1280}` · `command-done-under-reveal-{1440,1280}` · `command-done-{1440,1280}` · `command-attract-held-1440` · `command-presentation-{1440,1280}`.
Read (via a sub-agent, text only): `command-roll-call-{1440,1280}`, `command-bar-{1440,1280}`, `command-attract-held-1440`, `command-approval-wait-{1440,1280}`, `command-done-1440`, `command-done-under-reveal-1440`, `command-presentation-1280`. **Not read:** `command-pill-*`, `command-done-1280`, `command-done-under-reveal-1280`, `command-presentation-1440`.

### Files changed (round 2, LOC after)

| File | LOC | Change |
|---|---|---|
| `src/engine/store.ts` | 379 | `CommandBar.heldPlayback`; `openCommandBar` holds the attract loop, `closeCommandBar` resumes it, `giveMission` clears it |
| `src/engine/commission.test.ts` | 227 | +4 hold/resume tests; bar shape updated |
| `src/ui/mission/CommandBar.tsx` | 147 | scrim; `stageTop` under the scrim; reads `useReveal(selectRevealOpen)` for the done face |
| `src/ui/mission/CommandComposer.tsx` | 146 | hold chip; `min-h-0 overflow-y-auto` |
| `src/ui/mission/MobilisationSequence.tsx` | 116 | folded plan during the roll call; wrapped plan lines; scrollIntoView |
| `src/ui/mission/RollCall.tsx` | 65 | wrap, never cut |
| `src/ui/mission/CommissionStrip.tsx` | 84 | wrap, never cut; actions wrap |
| `src/ui/mission/messages.ts` | 118 | `planFolded`, `holdNote`, `awaitingNewMission` (vi + en; `awaitingNewMission` is for the shell's timeline chip, unused by me) |
| `src/ui/mission/commandBar.test.tsx` | 338 | scrim/hold test; folded-plan asserts; no-truncation asserts; reveal via `useReveal` |
| `src/ui/PresentationMode.tsx` | 151 | title wraps instead of truncating |
| `e2e/command.spec.ts` | 340 | geometry helpers (`within`, `expectRollCallInView`), scrim/hold test, presentation at both viewports, real reveal integration, captures to `tmp/le-hero-r2/command` |

Every `.tsx` ≤ 300 LOC; semantic tokens only; new strings via `defineMessages` vi + en.

### Decisions made alone

- **C5 via the shell's `useReveal` store, not a flag on the main store.** The brief offered a store flag the shell would set; the shell meanwhile published `revealStore.ts` as "one truth… contract for other slices". Reading it directly means no handshake and no drift. If the shell renames/moves it, `CommandBar.tsx` is the one importer on my side.
- **Scrim z-25**: above the chrome (z-10) and the HUD (z-20), below the profile drawer and my stage (z-30) and the presentation (z-40). No scrim in the show (the presentation card and the open detail panel must stay readable in act 3).
- **Hold covers all three loop states** (`running`, `idle` before the 4.5 s start, `finished` during the 9 s hold) by parking playback in `paused` and restoring the exact previous value; `autoPilot` stays true so the loop's timer re-arms on close. I did not touch `src/engine/autopilot.ts` (not mine); the restore works through its existing playback subscription.
- **Folded plan** rather than a 3-column roll call: the plan was read line by line a moment earlier; during the roll call it is context, not content.
- Composer starts under the KPI strip only while the scrim is on (the legend band is dimmed there); the mobilisation keeps the lower top.

### Requests to other agents

- **shell** — (a) C2's timeline copy: while `commandBar.open && commandBar.heldPlayback !== null`, the Transport status chip could read `COMMAND.awaitingNewMission` ("Đang chờ nhiệm vụ mới", exported from `src/ui/mission/messages.ts`) instead of "Tạm dừng". The store part and the composer's own chip are done; the timeline chip is yours. (b) Unchanged from round 1: `useHudSlot` `FLOATING` now lists my test ids — thank you; `MissionBeat` still fires on `giveMission`.
- **scene** — the Nameplate occlusion list has `command-stage`/`mobilisation`, but in `command-presentation-1280.png` a nameplate ("Giám đốc Tài chính · phụ trách 2 nhân viên số") is still drawn across the mobilisation card's header (docked left in the show). Possibly the occlusion test uses the plate's anchor, not its box.

### Chưa kiểm (round 2)

- Chưa kiểm: `e2e/smoke.spec.ts` and `e2e/scene.spec.ts` against this code (orchestrator runs the full suite). Two behaviours they might notice: opening the composer now pauses the attract loop; the done strip waits for the reveal to be dismissed.
- Chưa kiểm: the timeline chip saying "Đang chờ nhiệm vụ mới" — not implemented on my side (shell's file); the timeline currently shows "Tạm dừng" under the scrim.
- Chưa kiểm: captures `command-pill-*`, `command-done-1280`, `command-done-under-reveal-1280`, `command-presentation-1440` not read by anyone this round.
- Chưa kiểm: feel of the scrim fade / hold on a real GPU; all browser evidence is SwiftShader.
- Chưa kiểm: the reveal integration against the shell's final code — the shell was mid-edit during this round (tsc errors in `src/ui/shell/reveal/*` for a few minutes; green at my last run).
- Chưa kiểm: deploy, senior review (G8), pre-commit secret scan — nothing committed.
