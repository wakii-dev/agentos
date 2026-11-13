# living-enterprise — Stage 6A UI done (stabilise before building more)

Agent: ui · Reads: `living-enterprise.md` §Stage 6A, `/tmp/le-common.md`, `/tmp/le-s6a-ui.md` · No git state changes, no commit.

## Files changed (all under `apps/living-enterprise/`)

| File | LOC now | Change |
|---|---|---|
| `src/ui/WorkerProfilePanel.tsx` | 140 | new `DrawerFrame` (AnimatePresence child) uses `useIsPresent`: a leaving drawer is `aria-hidden` + `inert` + `data-closing` |
| `src/ui/profile/drawerClose.test.tsx` | 45 (new) | jsdom: Escape ⇒ no `role=dialog` while the drawer is still mounted and sliding out; switching person keeps it a dialog |
| `src/ui/mission/CommandComposer.tsx` | 155 | `typedLength(elapsedMs, len, cps)` (pure, exported); `useTypewriter` types by wall-clock time instead of +1 char per tick |
| `src/ui/mission/typewriter.test.tsx` | 55 (new) | fake timers: one late tick after 2 s catches up (≥ 56 chars), steady ticks finish then stop, non-animated = whole text |
| `src/ui/AppShell.tsx` | 84 | invisible full-width `data-testid="top-band"` (header row + KPI row, `MARGIN`…`TOP_BAND_BOTTOM`), pointer-events-none, aria-hidden, inside `chrome-dimmable` |
| `src/ui/shell/topBand.test.tsx` | 31 (new) | jsdom: geometry from `layout.ts`, no pointer, dimmable |
| `e2e/helpers/shell.ts` | 115 (new) | shared: `VIEWPORTS`, `Box`, `collectErrors`, `enter`, `money`, `box`, `overlaps`, `expectNotClipped`, `expectKpisFit`, `dismissReveal`, `stoppedMissionId`, new `switchToLiveMode`, `expectNothingSimulated` |
| `e2e/smoke.spec.ts` | 905 → 428 | office, full-bleed layout, long names, HUD, approval gate, rail + presentation |
| `e2e/smoke-reveal.spec.ts` | 304 (new) | Value Reveal tests (moved verbatim) |
| `e2e/smoke-people.spec.ts` | 113 (new) | legend/team chips (+ real Live Mode switch), people in roster, one person leads many |
| `e2e/command.spec.ts` | 340 → 320 | uses `VIEWPORTS`/`Box`/`collectErrors`/`enter` from the helpers (the local copies were identical) |

The split moved test bodies verbatim: a sorted line diff of the old file (lines 92–905) against the three new files shows only the new headers/imports and the Live Mode lines. 21 smoke tests before, 21 after, same names. No timeout changed, no assertion loosened.

## Tasks

### 1. `smoke.spec.ts:92` (now `smoke.spec.ts:12`): Escape does not close the profile dialog: PASS
- **Reproduced** alone: `npx playwright test e2e/smoke.spec.ts:92 --workers=1` failed at `toBeHidden()` (dialog `w_coordinator` visible for 5 s).
- **Collected (instrumented diagnostic spec, deleted afterwards):** focus was inside the dialog (on "Tập trung camera"). The Escape keydown reached the focus trap (`src/ui/shell/useFocusTrap.ts:28`), and the store went `w_coordinator → null` 1 ms after the key press. No listener swallowed it: the command-bar shortcut (`src/ui/mission/useCommandShortcut.ts`) ignores Escape, and the presentation listener is off outside the show. The dialog node was removed only about 5.3 s later. A rAF counter measured **1 frame per 500 ms** under SwiftShader while the autopilot mission ran.
- **Root cause (by layer):** `src/ui/WorkerProfilePanel.tsx` (the old `motion.aside` under `AnimatePresence`). After the selection cleared, the leaving drawer still exposed `role="dialog"` + `aria-modal` and still took clicks for its whole 280 ms exit tween. motion advances that tween per rendered frame, so at ≤ 1 fps it lasts seconds. So this is two things. The slowness is a frame-rate symptom (PERF's area). The UI defect is real and has its own cause: a closed dialog stayed in the accessibility tree and stayed interactive. This was not caught before because at 60 fps the window is only 280 ms.
- **Fix (one place, generic):** `DrawerFrame` reads `useIsPresent()`. While it leaves, the surface is `aria-hidden` and `inert`, so every surface that closes the drawer (Escape, the close button, a selection cleared elsewhere) gets the same behaviour. The slide-out animation is unchanged.
- **Test:** `src/ui/profile/drawerClose.test.tsx`. It is red with the fix reverted (`useIsPresent() || true` ⇒ "is no longer a dialog…" fails) and green with it.
- **Re-measured:** the e2e passed 2/2 alone (`--repeat-each=2`) and in the final run.

### 2. `smoke.spec.ts:140` (now `smoke.spec.ts:60`): nav tooltip opacity stays 0: PASS (not reproduced; frame-rate symptom)
- Alone, both viewports **passed** 3 times (`/tmp/le6a-ui-repro-140.log`, `/tmp/le6a-ui-run2.log`) and in the final run. The original failure happened in a full-suite run.
- **Checked the suspected causes in the browser at 1440×900:** the rail link is not inside `[inert]` (`data-dimmed="false"`). `matches(':hover')` is true after `hover()`. `elementFromPoint` hits the rail's own icon. `(hover: hover)` matches. The tooltip's `transition: opacity 0.15s` was `running` and reached `opacity: 1` within one diagnostic round at 1–2 frames per 500 ms. So `chrome-dimmable` / `inert` / `pointer-events` do not swallow the hover.
- **Root cause:** Chromium advances a CSS transition only on rendered frames. When frames take seconds (full suite, CPU shared with other runs), 150 ms of opacity can exceed the 5 s `toHaveCSS` wait. That is PERF's frame-rate budget, not a UI bug. No UI change made, and the timeout was not raised.

### 3. Presentation typing (`command.spec.ts:286`, now `:266`): PASS for the UI part
- `useTypewriter` (`src/ui/mission/CommandComposer.tsx`) advanced **one character per `setInterval` tick**. A main thread that delivers a tick once a second turned a ~3 s prompt into minutes.
- **Fix:** characters = `floor(elapsed × TYPEWRITER_CPS)`, capped at the text (`typedLength`). A late tick catches up. The rate is unchanged (28 cps).
- **Test:** `src/ui/mission/typewriter.test.tsx`. It is red with the per-tick logic restored ("expected 1 to be ≥ 56") and green with the fix.
- **e2e:** `command.spec.ts:266` passed at both sizes alone (5.2 min run with `:57`). In the final full run, the 1440 case got past the typed-text assertion and then hit the 240 s test timeout at `expectRollCallInView` (`mobilisation` gone by then). The whole run was slow (see E2E below).

### 4. `smoke.spec.ts` 905 LOC > 800: PASS
Split into `smoke.spec.ts` (428), `smoke-reveal.spec.ts` (304), `smoke-people.spec.ts` (113), with helpers in `e2e/helpers/shell.ts`. All are under the 800 test budget. `tsc --noEmit` covers `e2e/` and is green.

### 5. The "Live Mode" test that never switched (`smoke.spec.ts:735/787`, now `smoke-people.spec.ts:9`): PASS
- The legend test now calls `setMode("live")` on the real page (`switchToLiveMode`). It asserts that no `pageerror` fires and the app stays mounted. It then runs `expectNothingSimulated`: `humans = 0`, `snapshot.links = 0`, `ambientWorkerIds = 0`, no `pod-strip`/`pod-legend`, no `pod-banner-*`/`pod-leader-*`, no `speech-*` bubbles, all five KPI values `N/A`. After that it switches back to Demo Mode and asserts that the legend and chips return.
- It **passed** in the final run. The Stage 5 crash ("who is not on the floor") and the packet/bubble leak did not appear at that moment. Note: the moment tested is right after a team chip click, with the autopilot mission's state at that time. A Live switch during a running handoff is not covered here. That is PERF's P1, and `command.spec.ts` "Live Mode: … nothing simulated appears" also covers it.
- The only test that named Live Mode is this one: line 787 was the comment inside it.

### 6. Pod banner overlapping the header: PARTIAL (measured, contract exposed; the banner file is PERF's)
Measured with `enter()`, playback paused, after 6 s, preset `executive-overview` (two samples 3 s apart, identical):

| Rect | 1440×900 | 1280×720 |
|---|---|---|
| `header` (full-width row) | 12,12 1416×40 (bottom 52) | 12,12 1256×40 (bottom 52) |
| `kpi-bar` (the pill only) | 12,60 712×52 (right 724, bottom 112) | same |
| `panel-toggle` | 1314,72 114×32 | 1154,72 114×32 |
| `pod-strip` (full width) | 12,112 1416×72 (bottom 184) | 12,112 1256×72 (bottom 184) |
| `nav-rail` | 12,290 50×386 | 12,200 50×386 |
| **`pod-banner-h_hr_director`** | **924,60 335×46 (bottom 106)** | **770,60 335×46 (bottom 106)** |
| `pod-banner-h_ams_lead` (topmost of the rest) | 180,190 337×46 | 175,190 337×46 |
| `pod-banner-h_fptshop_lead` | 1022,196 340×64 | 913,192 340×64 |

**Cause:** the banner sits in the KPI row, to the right of the KPI pill (right edge 724) and under the header row (bottom 52). That gap is the stage between the pills, and no chrome rect the projector reads covers it. `panel-toggle` is not in `CHROME_TEST_IDS` either. Every individual rect was complete; the band as a whole was not described.

**Done here:** `data-testid="top-band"` in `AppShell` describes the band as a whole: x 12…W−12, y 12…112 (`MARGIN`…`TOP_BAND_BOTTOM`). With `pod-strip` (112…184) right under it, the chrome now describes one contiguous no-label band from 12 to 184.

## Requests to PERF (owner of `src/scene/**`)
1. Add `"top-band"` (and `"panel-toggle"`) to `CHROME_TEST_IDS` in `src/scene/NameplateProjector.tsx:44`, and to whatever list the banner layout (`src/scene/PodBanner.tsx` `projectBanners`) reads. Then `pod-banner-h_hr_director` cannot land at y = 60. Suggested e2e: no visible `pod-banner-*` rect intersects `top-band` at the default camera at 1440 and 1280.
2. Frame rate: under SwiftShader with the autopilot running I measured **1–2 rAF frames per 500 ms** (≈ 2–4 fps) and one `page.evaluate` that took ~5 s to return. Both the dialog exit and the tooltip transition depend on frames, and so do Playwright screenshots (`command.spec.ts:57` 1440 timed out in `page.screenshot` after 300 s in the full run).
3. A Live Mode switch *during a running handoff* (packets/bubbles) is your P1. `expectNothingSimulated` in `e2e/helpers/shell.ts` is reusable for that test.

## Note for every agent: Playwright wipes `test-results/`
Every `playwright test` run empties `outputDir` (`test-results/`), and that includes other agents' captures. My first repro run did this at 18:18 and removed `test-results/{scene,command,shell-round,…}`. I then ran with `--output=test-results/stage-6a-ui/pw`, so Playwright only cleans that subfolder. A run without `--output` (another agent's `command.spec.ts:266` at 19:03) still empties the whole folder. `command.spec.ts` already mirrors its captures to `tmp/le-hero-r2/command`. Recommendation for the orchestrator: set a per-agent `--output` or a `PW_OUTPUT` env in `playwright.config.ts` (my files do not include the config).

## Exit gate
- `npm run check` (eslint + tsc + vitest): **green**, 75 files / 1100 tests (`/tmp/le6a-ui-check.log`). An earlier run was red only because of PERF's transient `src/scene/packets/_diag.test.ts`, which was gone at the rerun.
- `npm run build`: **green** (`/tmp/le6a-build.log`).
- `npx playwright test e2e/smoke.spec.ts e2e/smoke-reveal.spec.ts e2e/smoke-people.spec.ts e2e/command.spec.ts --workers=1 --output=test-results/stage-6a-ui/pw`: **26 passed, 2 failed** in 25.0 min (`/tmp/le6a-ui-e2e.log`). Failed:
  - `command.spec.ts:57` "the executive gives the hero mission from the stage at 1440×900": test timeout 300 s inside `page.screenshot` (main thread stalled).
  - `command.spec.ts:266` Presentation act 3 at 1440×900: test timeout 240 s at `expectRollCallInView` (`mobilisation` boundingBox), after the typing assertion had passed.
  - Rerun of just those two specs at both sizes: **4 passed** (5.2 min, `/tmp/le6a-ui-e2e-cmd.log`). Another agent's run of `:266` at the same time also passed 2/2 (`/tmp/le-cmd-e2e.log`).
- The three originally failing tests: smoke "a worker can be selected" **passed**; smoke tooltip (both sizes) **passed**; Presentation act 3 **passed alone at both sizes, and failed at 1440 in the full run on the test timeout** (load-dependent; see request 2).

## Decisions made alone
- Drawer: the fix is accessibility state (aria-hidden + inert while leaving), not a shorter or removed exit animation. The look is unchanged, and the closed state follows the store immediately.
- Tooltip: no UI change, because the hover reaches the link and the transition completes. Changing the transition only to suit a slow renderer would hide the frame-rate problem.
- `top-band` is a new invisible element and not a widened `kpi-bar`: the e2e "KPI strip under the toggle" checks need `kpi-bar` to stay the pill.
- `command.spec.ts` imports the shared helpers (its copies of `enter`/`collectErrors`/`VIEWPORTS`/`Box` were identical). Its `shot()`/`within()` stay local.

## Chưa kiểm (not checked)
- The pod banner no longer overlapping the header: it depends on PERF using `top-band` (request 1). I only measured the overlap.
- Live Mode switched while a mission handoff is in flight (packets/bubbles), and Live Mode against a real BFF.
- The full `npm run e2e` (`scene.spec.ts` included): I did not run it.
- The FPS numbers on Metal: I only measured the rAF rate under SwiftShader inside my diagnostics.
- Screenshots: I saved `test-results/stage-6a-ui/banner-rects-{1440,1280}.png` but did not open them, and any later run without `--output` may have deleted them.
- The README/user guide: not updated. No user-visible change, and the README is not in my file list.
