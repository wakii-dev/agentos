# living-enterprise — Stage R3-2 surface done

> Brief: scratchpad `kiro/brief-surface.md`. Owner decision of 2026-11-08, 16:50: fewer features on the main screen, keep the code.
> Date: 2026-11-09. Machine: Mac, Apple M2, GPU lane ANGLE Metal. No git writes.

## Outcome

1. **Main screen.** It now has the 3-floor office, free walk, the "Giao việc" pill (one mission with human approval and its value result) and the intro. Six features moved into one header menu, **"Thêm" / "More"**, placed beside "Hiển thị" in the same pill style: Ask-and-fly, X-Ray, What-If + Two futures, Day in 60 s, the proposal (watch) card and the pulse HUD. All six are hidden by default, and each opens through its own existing entry point. One data-driven list, `src/ui/shell/moreFeatures.ts`, drives the menu.
2. **Day and watch specs.** `e2e/day.spec.ts` and `e2e/watch.spec.ts` are green (15/15), and every feature spec now opens its feature from the menu. No fix to SHOWCASE code was needed (see "Day / watch specs").
3. **Office life: someone away gets no background work.** The engine side is in place: `ambientAt(…, away)` plus a registered source (`engine/ambientAway.ts`) that `projectMission` reads. Activating it takes one registration line in office life's own layer, which is not my file (Request 1). I checked the result in the browser.
4. **Nameplates.** A tag, bubble or LED card is hidden when its head is past the stage edge or under the floating UI (`scene/NameplateStage.ts`, used by the projector). Probe on the hero mission: 2 detached tags before, 0 after.
   - The floor-0 bubble cut at the left edge did not reproduce: 0 issues over 41 times on floor-0 and the tower in section before the fix. The same rule covers it, since a bubble whose speaker is past the edge is no longer clamped onto the border.
   - Not converted: `whatif.spec`'s 45 fps test still opens the split through the store, because it is a measurement setup.

## G4.1 record

- **Location:** shell (`ui/shell/{MoreMenu.tsx,moreFeatures.ts,HeaderPopover.tsx,Header.tsx,DisplayMenu.tsx}`), command bar (`ui/mission/**`), mount gates (`ui/{watch,pulse}/index.tsx`), store (`commandBar.face`, `cards`), engine (`ambient.ts`, `ambientAway.ts`, `projection.ts`), projector (`scene/NameplateProjector.tsx`, `scene/NameplateStage.ts`).
- **Template:** `DisplayMenu.tsx` for the header popover pattern, `FigureMenu.tsx` for `role="menu"` keyboard handling, and `displayLayers.test.tsx` (the real App in jsdom) for the menu test.
- **Canonical paths reused:**
  - X-Ray `setXrayOn` / `useXrayKeys`, the day `startDayReplay` / `stopDayReplay` / `blockedReason`.
  - What-If `openWhatIf(startChange(readForecastContext(s, g)))`, the same call the section makes when a department is picked, then `navigate("/economy")`.
  - Ask through the command bar.
- **Boundary contracts:** see below. Both sides were changed and tested in this slice.

## Contracts

```ts
// engine/store.ts
type CommandFace = "work" | "ask";
CommandBar { open; draft; seq; heldPlayback; face: CommandFace }
openCommandBar(draft?: string, face: CommandFace = "work")   // "ask" only from the "Thêm" menu

// engine/storeRound3.ts — the two secondary cards that have no state of their own; off at start, session only
type SecondaryCard = "watch" | "pulse";
cards: Record<SecondaryCard, boolean>;  showCard(card, on)

// ui/shell/moreFeatures.ts — THE list of secondary features (order = menu order)
MORE_FEATURES: { id: "ask"|"xray"|"whatIf"|"day"|"watch"|"pulse"; icon; label; kind: "toggle"|"open";
                 hint(s); on(s); blocked(s): Message | null; run({ navigate }) }[]

// engine/ambient.ts
ambientAt(tMs, actors, busy, seed?, quiet?, away?: ((id) => boolean) | null)   // away ⇒ no WORKING, no link that frame; slots unchanged
// engine/ambientAway.ts
type AwaySource = (mission, tMs) => ((id) => boolean) | null
setAwaySource(src | null);  awayAt(mission, tMs)   // projectMission(…, { ambient: true }) asks once per frame

// scene/NameplateStage.ts
headOnStage(x, y, size, chromeRects): boolean
```

### Test ids

- Menu: `more-button`, `more-menu`, `more-item-<id>`. Toggles are `menuitemcheckbox` with `aria-checked` and `data-on`. A blocked item is `aria-disabled` and shows its reason as the second line.
- Removed from the header: `xray-toggle` and `day-button`. The `XrayToggle` and `DayButton` components are kept, unmounted.

## Decisions (autonomous, minor)

- **Command bar faces:**
  - The pill, `/`, ⌘K, the figure menu and Mission Control open the **work** face:
    - copy "Giao việc" / "Give work";
    - the text is always routed as a mission;
    - no quick questions;
    - mission placeholder and label.
  - The menu's "Hỏi là bay tới" opens the **ask** face, which is the old composer: question or mission, quick questions, starting empty.
  - The mobilisation card's header now reads "Giao việc".
- **Live Mode shows no pill**, because it cannot give work. Asking in Live opens from the menu, whose item says why (`COMMAND.liveWhy`). `/` still opens the composer in Live, and Live always asks. The `liveReadOnly` message and the pill's Live note were removed: nothing rendered them any more.
- **Shortcuts:** the X / Esc keys for X-Ray stay, now mounted by the menu.
- **What-If from the menu:** if no What-If is open, it opens one on today's team of the first department, which is what picking it in the section does. The section then opens and scrolls into view.
- **Header popovers render through `HeaderPopover`:** a portal at the document root on the drawer layer (z-30), for both "Hiển thị" and "Thêm".
  - Cause: inside the header they sat in the chrome layer (z-10). The KPI strip and team strip, and the mission card (HUD z-20), painted over them and took their clicks.
  - Found by `xray.spec` timing out on a covered item, and confirmed with `elementFromPoint`.
  - Regression test: `command.spec` "the header's 'Thêm' menu stands over the KPI and team strips". It was red before the fix ("more-item-xray under mission-hud") and is green now at 1440 and 1280.

## Office life: engine side (task 3)

- The registration is **not wired**.
- **Why:** wiring it in `App.tsx` turns `scene/officeLife/officeLife.test.ts:310` red, a guard that says only the scene's poses import office life. Going through `poseNow` instead would plan every floor inside the store tick. I measured one floor's plan at 6–80 ms, so all floors at once would cause a hitch.
- **What exists:** the source answers only for floors already planned, which is why it belongs in office life itself (Request 1).
- **Checked in the running app on the M2:**
  - I registered that exact source in-page, using the app's own module instances.
  - Over the hero mission, 355 samples of a digital worker away from their desk: 197 had background WORKING without the source, 0 with it.
  - 0 other workers changed state.

## Day / watch specs (task 2)

- **First run (baseline) was not usable.**
  - `day.spec` test 1 timed out waiting for the counters, and `watch.spec` test 1 found no card.
  - Both runs overlapped my own edits: store HMR reloads, and the card gating going live mid-run. They do not show a SHOWCASE defect.
- **On the final code:** 15/15 green, unchanged except that each spec opens its feature from the menu.
  - `day.spec` test 1 now turns the watch card on first, so "the proposal card steps aside while the day plays" still tests something.

## Gate (final code, run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | exit 0, 0 errors |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` (whole suite) | 177 files / 2650 tests passed |
| vitest on my files (`ui/{shell,mission,watch,pulse,day,xray}`, `engine/{ambient,ambientQuiet,ambientAway,projection,commission,feed}.test`, `scene/{NameplateStage,nameplateRules,nameplateLayout}.test`, `codeHealth.test`) | 42 files / 470 tests passed |
| `e2e/ask.spec.ts e2e/command.spec.ts` (lock) | **12/12** in 2.8 min (incl. the 2 new menu-stacking tests) |
| `e2e/xray.spec.ts e2e/whatif.spec.ts e2e/life.spec.ts` (lock) | **14/14** in 3.0 min. Two futures: 151 → 226 draw calls, 150 after close, Smooth split 60.1 fps |
| `e2e/day.spec.ts e2e/watch.spec.ts` (lock) | **15/15** in 3.6 min |
| `e2e/smoke-display.spec.ts` (lock; not mine, run because `DisplayMenu` changed) | 5/5 |
| Global setup renderer | `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`, Chromium 156 |

- Not checked: `npm run build`, the full `npm run e2e`, the fps probe, `e2e/office-life.spec.ts` (office-life code was not changed).
- An earlier full vitest run had 1 red: the office-life guard, from my first `App.tsx` wiring, which I then removed. It is green now.

New tests:
- `ui/shell/moreMenu.test.tsx` (6)
- `engine/ambientAway.test.ts` (3); both sweeps were confirmed red under mutation: the WORKING filter removed, and the link filter removed
- `scene/NameplateStage.test.ts` (3)
- one case each in `commission.test`, `askAnswer.test` (work face) and `watchCard.test` (hidden until turned on)

## Captures (1440×900, Metal) in `tmp/le-surface/`

- `01-main-screen.png`: default "watch" display, attract loop running.
- `02-more-menu-open.png`: the menu open.
- Logs and probe output (`probe-before.txt` / `probe-final.txt`: 2 → 0 detached tags) are in the same folder.

Blind review by a sub-agent:
- **UI layer:** clearly cleaner than the bar `01-office-default.png`. Nothing is clipped, overlapping or detached.
- **Menu:** six legible rows; chevrons on the features that open, checkboxes on the toggles; no description wraps.
- **Scene against the bar:** the reviewer rates it equal to slightly worse. The people are smaller, the lighting is flatter, the foreground floor is empty, and the left desk cluster is cropped under the rail. These come from the camera, lighting and layout slices, not from this one.

## What is left

- Request 1, so that task 3 takes effect.
- After a seek while paused, a floor planned in the next frame keeps that frame's states until the next projection. It is a single frozen frame, and goes away once the office runs.
- The first-time command hint (12 s) can show while the menu is open.

## Requests to orchestrator

1. **`scene/officeLife/**` (office life): register the away source.** Two pieces:
   - Export the function below from `scene/officeLife/index.ts`. It reads only the plan of floors already planned.
   - In `OfficeLifeLayer`, register it on mount: `useEffect(() => { setAwaySource(awayOnOfficeLife); return () => setAwaySource(null); }, [])`.

   No guard change is needed, since no new module imports office life. After that, office life may drop its "no outing across a background handoff" rule.

   ```ts
   export function awayOnOfficeLife(mission: Mission, tMs: number): AwayAt | null {
     const s = useStore.getState();
     if (s.mode !== "demo" || s.reducedMotion || LIFE.quiet || selectMission(s) !== mission) return null;
     const schedule = scheduleOf(s);
     const life = schedule ? officeLifeOf(s, schedule) : null;
     const planned = life?.planned() ?? [];
     if (!life || planned.length === 0) return null;
     return (id) => { const f = life.floorOf.get(id); return f !== undefined && planned.includes(f) && (life.floor(f).byWorker.get(id) ?? []).some((o) => awayAt(o, tMs)); };
   }
   ```
2. **`e2e/helpers/shell.ts`:** move `openFromMore(page, id)` into the shared helper. It is currently repeated in the 6 feature specs, because the helper is not my file.
3. **`README.md`:** line 35 lists X-Ray and the 60-second day among the views. They are now opened from "Thêm", so the README should describe the menu.
4. **Observed, not mine (CameraRig):**
   - On the M2, the ask flight to Finance lands in one frame: 10.23 m in 39 ms, which is a cut rather than a flight.
   - The spec allows up to 1600 ms, so it passes; the Windows run measured 1016–1246 ms.
5. **Observed, not mine (scene/look):** the review's scene points above (people size, flat light, empty foreground, left cluster under the rail).
