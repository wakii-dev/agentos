# living-enterprise — Stage 1 panels — done (corrected 2026-11-07)

> **This replaces the 2026-11-06 21:15 version, which overstated the result.** That version reported a clean console run while every chart mark rendered black in the production build, and it predated the floating layout, the real roster and the owner's vision document. Everything below was re-run on the final tree on 2026-11-07 between 06:02 and 06:30.
>
> **One change came after the browser audit:** the forward-only guard on presentation beats (`seekAhead` in `script.ts`). `tsc`, eslint and vitest were re-run after it; the browser audit, build and Playwright lane were not.
>
> App: `apps/living-enterprise`. No dependency added. No commit.

## Evidence

| Check | Exactly what ran | Result |
|---|---|---|
| Types | `npx tsc --noEmit` | clean |
| Lint | `npx eslint src --max-warnings=0` | clean |
| Unit + component tests | `npx vitest run` (jsdom) | 40 files, **672 passed**; of which this stage owns 10 files, 109 tests |
| Production build | `npx vite build` | OK. `dist` CSS holds `--color-series-1`, `-2`, `-3` once each and no `-4` |
| Production browser audit | Throwaway Playwright script (not committed) driving `vite preview` of that build, headless Chromium with SwiftShader, 1440×900, real floating layout, real data (14 workers, 8 people, 5 missions) | **364 of 364 checks**, 0 page errors, 06:03–06:11. Only console error: the expected 404 on `/bff/api/workers` in the Live Mode step, with no BFF behind the preview |
| Microphone in real Chromium | Separate check on the same build | API present, 1 button, `aria-pressed=false`, provider note visible |
| Playwright lane | `npx playwright test` (other stages' specs) | 14 of 15 in the full run. `long worker names clip nothing` failed there; its owner edited the spec at 06:19, during the run. It **passes alone** by name (40.7 s). The full lane was not re-run |
| Visual review | Read-only sub-agents reading captures (G12): full pass on the build before the final copy fixes, targeted pass confirming those fixes | See "Known remaining" |
| Source guards | Scripted over all 75 owned files | No banned copy, raw palette, `Math.random`, `Date.now`, `any`; no `fmt.usd(` call; every `.tsx` ≤ 300 and `.ts` ≤ 500 LOC |

The audit asserted, in every panel, in vi and en: no black marks (computed `fill`/`stroke`), no horizontal overflow, no wrapped buttons or chips, no SVG text past the panel or overlapping, one number format, no raw ids (`w_`, `h_`, `m_`), no `NaN`/`undefined`/`{n}`, no nested scroll cutting content, and truncated text keeps its full form reachable.

## Black marks: root cause and production result

- **Symptom:** every chart mark and legend swatch was black in the production build.
- **Reproduced:** none of `--color-series-1..6` was in `dist/assets/*.css`.
- **Root cause:** `series()` built the name as `` `var(--color-series-${n})` ``. Tailwind v4 emits a `@theme` variable only when its full name appears in a scanned source, so the variable was purged, and an SVG `fill` with an undefined variable falls back to black.
- **Fix:** a literal table in `src/ui/charts/messages.ts`. No `styles.css` change was needed for this.
- **Guard:** `charts.test.tsx` reads the source; it was shown to go red when the computed form is put back.
- **Production result (`vite build` + `vite preview`):** 0 black marks across all panels, measured by computed style. Resolved hues in Economy: `rgb(47, 109, 184)`, `rgb(14, 168, 181)`, `rgb(138, 76, 245)`.

## Palette

`--color-series-1: #2f6db8` (blue) · `--color-series-2: #0ea8b5` (cyan) · `--color-series-3: #8a4cf5` (violet). Fixed order. The neutral `--color-line-strong` is used for "Other" and the flat platform fee.

**Three slots, not six.** Six on-identity hues could not stay distinguishable. A 4-slot option passed the requested command, but its slots 2 and 4 collapse under deuteranopia in all-pairs mode (ΔE 1.9), and those would have been the two largest salary segments. Past slot 3, entities fold into "Other".

```
validate_palette.js "#2f6db8,#0ea8b5,#8a4cf5" --mode dark --surface "#111c38"
  [PASS] Lightness band         all 3 inside L 0.48–0.67
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst adjacent #0ea8b5↔#2f6db8 ΔE 16.7 (deutan)
  [PASS] Normal-vision floor    worst adjacent #0ea8b5↔#2f6db8 ΔE 17.2 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1
  → ALL CHECKS PASS
same, --pairs all
  [PASS] Lightness band · [PASS] Chroma floor
  [PASS] CVD separation         worst all-pairs #8a4cf5↔#2f6db8 ΔE 9.2 (deutan)
  [PASS] Normal-vision floor    worst all-pairs #8a4cf5↔#2f6db8 ΔE 16.7 (normal)
  [PASS] Contrast vs surface
  → ALL CHECKS PASS
```

## Briefs: done or not done

**Original stage brief**

| Item | Status | Notes |
|---|---|---|
| Chart primitives + `scale.ts` tests | Done | Plus `Disclosure.tsx`, `Select.tsx`, `TooltipPortal.tsx`. Table view on every chart |
| Mission Control | Done, changed by later briefs | Playback controls removed as directed |
| Live Collaboration: DAG, Gantt, event log | Done | **Deviation:** depth maps to row, not column (a 6-column DAG does not fit 376 px) |
| Performance, Economy, Token Intelligence | Done | Economy and Tokens reworked as below |
| Time Travel, Settings | Done | |
| Presentation Mode | Done, changed by later briefs | **Deviation:** the top-left scene card merged into one bottom-docked block, because it collided with the HUD |

**Review findings brief**

| Item | Status | Notes |
|---|---|---|
| Fold, one key chart first, detail behind disclosure | Done | Key view whole above the fold in Collaboration, Performance, Economy, Tokens. The fold fade is the shell's `ScrollArea`; my own was removed so there is one mechanism |
| Economy: identity hues, values on bars, one number format | Done | Hues from the palette above, every bar labelled, ranked |
| One vi-VN number format via `fmt` | Done in panels | `usd()` in `charts/messages.ts` uses the active locale. `fmt.usd` itself is still en-US in `src/i18n` (not owned), though no non-test caller remains |
| Tokens: provenance on every metric, plain-language rules behind disclosure | Done | Asserted in the browser. Jargon glyphs removed |
| Performance: header wrap, kind as text | Done | "Tiết kiệm", kind in text with the full label on hover. Long names wrap to at most 3 lines |
| Mission: no duplicate playback | Done | Also removed from Collaboration; Time Travel keeps its transport |
| Time Travel: clipped state, cut result lines | Done | |
| Settings: restyled, keyboard accessible | Done | Real switches (`role=switch`, Space confirmed in the browser), segmented quality, even camera grid. Autopilot toggle kept |
| Collaboration: diagram fits | Done | Every mission measured: no overflow, not taller than the fold |
| ROI reading | Done | Mission results show the value/cost multiple with its cost base (`×523`, `trên $1,30`). The period panel keeps ROI as a percentage |
| Chrome with the full-viewport stage | Done | Clear of KPI, timeline, nav, panel and drawer in all scenes, measured on the real layout |

**FPT Retail direction**

| Item | Status | Notes |
|---|---|---|
| Captions for FPT Retail leadership | Done | |
| Published figures from `COMPANY`, kept separate | Done | Own box, own "Công bố" chip, `COMPANY_COPY.asOf`. A test proves no figure is retyped |
| Any number of missions | Done | Tested with injected extras; 5 in the data now |
| Source line in Settings | Done | Link to `COMPANY.sourceUrl`, marked as press |

**Self-hosted roster**

| Item | Status | Notes |
|---|---|---|
| $0 cost: tokens instead of empty charts, say why | Done | "mô hình tự vận hành, chi phí nằm ở hạ tầng". One model is a tile, never a lone ring. No divide-by-zero |
| Salary stacks, value per 1K for AI only | Done | Series that are all zero leave the stack and legend; colours stay with the entity |
| Long names | Done | Wrap, or full name on hover and in the accessible name |
| Scene 2 spotlight, no hard-coded mission ids | Done | `w_coordinator`; ids read from `s.missions` |
| Captions: platform facts vs simulated numbers | Done | |

**Owner vision document**

| Item | Status | Notes |
|---|---|---|
| Speech input | Done, **actual recognition not run** | See "Not run in a real browser" |
| Free text mapped honestly | Done | Keyword lookup that says "DEMO không hiểu câu này" and names the script. Pure, tested |
| Visible decomposition | Done | The plan reveals step by step while the first step runs, as a pure function of time |
| Every number traces back | Done | Value, hours, tokens and cost open their events, labelled simulated. Rows reconcile with the tile for every mission (test). Success rate shown alongside |
| Bottleneck and failure view | Done | "Tắc nghẽn ở đâu" and "Vì sao thất bại", computed from timings; selecting one seeks there. Real text on the failing run: step, worker, error, what stayed unfinished |
| What-if | Done | `economy/whatIf.ts`, pure, tested. Linear, capped at +50%, N/A not division by zero, formula and assumptions shown, labelled "Ước tính" and not a forecast |
| Five acts | Done | See below |

**Humans, approval hold, speed**

| Item | Status | Notes |
|---|---|---|
| People resolved everywhere, tagged, never counted | Done | One resolver (`collab/people.ts`). Own group in the state grid, people view, approver on the DAG gate. Economy, Tokens, Performance read `workers` only (test). Empty in Live Mode |
| Waiting at the approval gate | Done | `StepRow` says the mission stops until approved. Asserted in jsdom only |
| `DEFAULT_SPEED`, seek instead of a faster clock | Done | See below |

## How a failed mission displays

`findFailure` treats a step as failed only when its last word is `step.failed`; a failure later retried or completed has recovered.

- **Mission Control:** red banner naming the step and the error, then the script's outcome. Value, hours saved and value/cost show **N/A with no chip**. Tokens and cost still show, because they were spent. Success counts every step, so the percentage and its n/m agree (`67%`, `4/6 bước`).
- **Trace:** the value and hours traces say no value is recorded.
- **Time Travel:** "Thất bại" chip on the execution and in the transport; the failure card names the step, worker, error and what stayed unfinished.
- **Economics:** `missionEconomy` now also realises value only when every step completed (content stage), so both sides agree.

## Presentation at `DEFAULT_SPEED`

The script sets only `setSpeed(DEFAULT_SPEED)` (a test reads the source to enforce this). Moments are reached by `seek`, through timed beats, and only forward: if playback has already passed a moment the beat does nothing, so nobody teleports back. The hero's gate is about 60 s in, so at ×4 playback reaches it around +15 s and the +20 s beat then has nothing to do; the +34 s beat still jumps ahead if needed. The presenter's own speed returns on exit.

| # | Scene | Window | Route | What happens |
|---|---|---|---|---|
| 1 | The Living Headquarters | 0–30 s | `/office` | Replays the intro with its own captions; then published figures + caption |
| 2 | Meet Your Digital Colleagues | 30–60 s | `/colleagues` | Spotlights `w_coordinator`; ends the intro if skipped into |
| 3 | Give the Workforce a Mission | 60–105 s | `/mission` | Starts the hero (`missions[0]`). Beats: +20 s seek before the first approval request; +34 s seek before the decision |
| 4 | Watch Business Value Materialize | 105–140 s | `/economy` | Seeks the hero to its end |
| 5 | Rewind the Enterprise | 140–180 s | `/time-travel` | Selects the failed execution, opens at its bottleneck. Beat: +18 s seek before the failure |
| End | Tagline | | | Selects the hero's finished run; the tagline breaks between its two sentences |

Live Mode is suspended during the show and restored on exit. Esc works in the capture phase, because the drawer's focus trap stops it otherwise. The store owns the scene, so the header's Present button restarts a running show.

## Not run in a real browser

Stated plainly; each of these rests on jsdom tests or was not run at all.

| Behaviour | What was actually done |
|---|---|
| **Actual speech recognition** | **Never run.** No microphone or audio. Real Chromium confirms only the button, its off state and the note. Starting in `vi-VN` and filling the text use a fake recogniser in jsdom |
| **Any beat firing on the real timer** | jsdom and unit tests only. The browser saw the plan reach "Chờ duyệt" in scene 3, but normal playback at ×4 reaches it anyway, so that does not prove a beat fired. Nor was the forward-only guard run in a browser |
| Scene 5 opening at the bottleneck | jsdom. The browser confirmed the failed execution is selected |
| Whether walking looks right at `DEFAULT_SPEED` | Not judged; software rendering, and it belongs to the scene |
| Presenter's speed restored on exit; `←`, `→`, Space in presentation; Live Mode suspended and restored by the show; header's Present button restarting a running show | jsdom. Esc, Next and the 30-second auto-advance (measured 30.0 s) were confirmed in the browser |
| Approval-gate wording in the step row | jsdom. Not exercised with the shell's approve button |
| Handoff dash on the DAG | jsdom |
| Trace row click rewinding; what-if scope selector | jsdom. Opening traces and changing what-if capacity ran in the browser |
| Time Travel people group | jsdom with an injected person. The browser scanned for raw ids and a reviewer saw approvers by role |
| Live Mode with a real BFF | **Not run.** Only the failure path, with a 404 |
| Fullscreen button | Not run |
| Frame rate on a real GPU, and a human eye | Not run. SwiftShader; visual review was sub-agents reading stills |

## Known remaining (low, not fixed; no new features)

In my files: "Chạy lại nhiệm vụ" stays visible during a run (outlined, and it does restart). "0/8 bước xong" beside the planning heading can read oddly in the first seconds. Long SVG chart labels are cut, with the full name in the tooltip, accessible name and table. The amber approver label on the DAG is small with little clearance. Percent precision varies (`98%` beside `98,8%`). Sparklines have no axes. The price note says "list price" when the only row is a $0 self-hosted model. My local `initials()` gives different letters from the shell's avatar for the same worker ("AA" vs "ĐP"): the original brief told me not to import from the shell, so it needs a decision.

For other owners, seen in review and not touched:
- HUD: mid-animation frames overlap the timeline and clip at the viewport (`pres-3-gate`); count-up figures read below final values in stills.
- Worker drawer: faint text still ghosts through in scene 2, raw English skill chips, `$7.400` tagged "Mô phỏng" while Economy tags the same figure "Ước tính".
- A toast sits under the presentation card.
- Scene: a flat blue/black shape behind the panel, wall signs colliding with the rail, a bright floor patch, close-up avatar artefacts.
- "TỈ LỆ" vs "TỶ LỆ". Worker name "KênhTíchHợp" has no spaces. Pháp chế's 456K tokens equal one worker's total: worth a department mapping check.

## Decisions recorded

1. Three series slots, as above.
2. DAG depth maps to row.
3. Scene card merged into a bottom-docked block. It docks right so the HUD's preferred bottom-left slot stays free; the HUD dodges it, and the card deliberately does not dodge back, to avoid the two chasing each other.
4. `.glass-strong` raised to 97 % opacity and `--color-card` to 86 % in `styles.css`, to stop text ghosting over a live 3D scene. `--color-dept-marketing` remains beside `--color-dept-hr` and can go once nothing uses it.
5. Success rate counts every step of the mission, not only attempted ones.
6. Mission and Rewind reach their moments by seeking. Failure and hero are derived from the script (`missions[0]`, last word on a step), not hard-coded ids.

## Files (75 files, 5842 LOC including tests)

| Area | Files (LOC) |
|---|---|
| Chart primitives (`src/ui/charts/`) | `BarChart.tsx` 173 · `ChartFrame.tsx` 106 · `Disclosure.tsx` 22 · `Donut.tsx` 107 · `LineChart.tsx` 112 · `Select.tsx` 17 · `Sparkline.tsx` 60 · `StackedBar.tsx` 107 · `TooltipPortal.tsx` 29 · `charts.test.tsx` 171 · `index.ts` 12 · `messages.ts` 60 · `panels.test.tsx` 652 · `scale.test.ts` 90 · `scale.ts` 133 · `useTooltip.ts` 75 |
| Mission Control | `MissionControlPanel.tsx` 33 · `MissionComposer.tsx` 98 · `PlanView.tsx` 71 · `ResultsView.tsx` 141 · `StepRow.tsx` 80 · `TraceView.tsx` 66 · `messages.ts` 74 · `mission-logic.test.ts` 84 · `planReveal.ts` 14 · `scenarioMatch.ts` 41 · `trace.ts` 65 · `useDiscreteSnapshot.ts` 13 · `useSpeechInput.ts` 63 |
| Live Collaboration + shared event/people logic (`src/ui/collab/`) | `CollaborationPanel.tsx` 66 · `EventList.tsx` 56 · `GanttTimeline.tsx` 113 · `HandoffList.tsx` 53 · `HumanTag.tsx` 13 · `InsightCards.tsx` 47 · `Transport.tsx` 76 · `WorkflowDag.tsx` 97 · `dagLayout.test.ts` 33 · `dagLayout.ts` 95 · `eventIcons.tsx` 76 · `insights.test.ts` 44 · `insights.ts` 77 · `messages.ts` 88 · `people.test.ts` 32 · `people.ts` 52 |
| Performance + Economy | `PerformancePanel.tsx` 124 · `EconomyPanel.tsx` 53 · `LiveNotice.tsx` 49 · `SalarySections.tsx` 80 · `TrendMultiples.tsx` 43 · `TrustSections.tsx` 70 · `WhatIfSection.tsx` 55 · `messages.ts` 92 · `seeded.ts` 91 · `useWorkforceEconomy.ts` 52 · `whatIf.test.ts` 29 · `whatIf.ts` 61 |
| Token Intelligence | `TokenIntelligencePanel.tsx` 30 · `MissionView.tsx` 72 · `ModelBreakdown.tsx` 34 · `PeriodView.tsx` 59 · `RulesPanel.tsx` 50 · `messages.ts` 49 · `series.ts` 68 |
| Time Travel | `TimeTravelPanel.tsx` 215 |
| Settings | `SettingsPanel.tsx` 157 |
| Presentation | `PresentationMode.tsx` 149 · `PublishedFacts.tsx` 33 · `chromeRect.test.ts` 24 · `chromeRect.ts` 21 · `messages.ts` 18 · `script.ts` 141 · `useChromeRect.ts` 46 · `usePresentationClock.test.ts` 36 · `usePresentationClock.ts` 54 |

Also edited: `src/styles.css` (palette, panel opacity, `color-scheme`) and `src/ui/labels.ts` (`hr`, since finalised by the content stage).

## Polish round and team rollup (2026-11-07, wrapped up early on the owner's instruction)

- **Changed:** Rewind puts the failure and bottleneck cards first and has no scrubber of its own, keeping event jumps. Economy has one provenance statement with exceptions tagged, shows the success rate once, uses one axis format and shows hours × implied rate. Tokens explains $0 per token. Mission Control keeps the instruction in view with the plan at the centre. Chips no longer wrap inside the pill.
- **Owner decision:** teams come from `Worker.supervisorId` at runtime: `economy-teams` rollup, `collab-teams` grouping, and scene 2 and 3 captions. No scene names a person.
- **Last full browser audit:** 602 of 602 on SwiftShader, on a build from before the last two rounds of small fixes. A rerun was stopped on the owner's instruction, so the later fixes have no browser audit.
- **Not checked visually:** the instruction and plan gap fix (`m-0` removed), the rollup header `nowrap`, the longer multiple hint, any real GPU.
- **Not done:** the dangling handoff arrow. Tokens and Mission results keep per-metric pills, pending a decision.
