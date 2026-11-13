# living-enterprise — Stage R3-2 "life" done (T-15: Văn phòng sống R-22, Công việc có nhịp đập R-23, front desk and lobby visitors)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md
> Reads: living-enterprise-stage-r3-0-done.md, -r3-1-core/-demo/-live/-perf-done.md, -r3-2-ask-done.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 (GPU lane, ANGLE D3D11) · No commit, no push.

Harness component (G0): Observability, made visible. Every light, screen, step and beat comes from the one `WorkFeed` through `selectFeed` / `signalsOf`; nothing is random, nothing is made up. Live is read-only (GET only) and says "Chưa đủ dữ liệu" where it has nothing.

## What an executive sees (UX flow, one glance)

1. **The sky and the light tell the time.** Open the app and the window shows Saigon at the hour of the scene: Demo follows the script's clock (the hero mission 16:30 is exactly the dusk the office has always had; the vaccination mission 07:30 is a cool morning; the finance mission 10:15 is bright noon), Live follows the Vietnam wall clock (at night: dark sky, stars, a weak cool light, many windows lit). Changing mission is a short time-lapse (0.7 s time constant, the short way round the dial), not a cut; with reduced motion it is a cut. "Một ngày trong 60 giây" (T-17) drives the same sky through `activeReplayHour`.
2. **Desks show the work.** A screen is bright while somebody works (WORKING, COLLABORATING, WAITING_APPROVAL), dark when the desk has nothing to do (IDLE, OFFLINE).
3. **A quiet office is still.** No real work for two minutes ⇒ the desk light pools and the pod rims dim to 45 %, and the heartbeat rests.
4. **Heartbeat HUD, bottom-left.** Card "Nhịp làm việc": the status in words (Khoẻ / Chậm / Bất thường / Đang nghỉ / Chưa đủ dữ liệu) with a colour dot, an ECG-style line that scrolls at the pace of the work, "n việc/phút" and the scope ("Cả công ty"). Hover or select a person: "Đội <chức danh>" (Demo, pods); Live: focus a department: "Khối <tên>". The card steps up when the approval/cost card takes the same corner (they never overlap, e2e).
5. **The pods beat.** Each pod's rim light blinks in its own team's rhythm in the status colour (green healthy, amber slow, red unusual); the company's beat is in `SHARED_UNIFORMS.uPulse` for the building crown (T-14 wires the crown).
6. **The lobby has people.** The front desk ("Lễ tân FPT Shop") sits at the reception counter; customers and staff walk in through the entrance on the mission clock, stand at the counter, speak (bubble), the front desk answers, and staff with papers walk on to the Legal & Labour lead and hand them over, then leave. Everyone follows `lobbyAt(mission, tMs)`, so replay and scrubbing show the same lobby.

## Files

| File | Change |
|---|---|
| `src/engine/daylight.ts` + `daylight.test.ts` (29) | new: `daylight(hour)` four landmarks (morning 08, noon 12, dusk held 16–18 = today's look, night 20–04:30), `dayPhase`, `hourOfFeed`, `vnHour`, `mixLook`, `DUSK_LOOK` |
| `src/engine/pulse.ts` + `pulse.test.ts` (57) | new: `pulseOf`, `pulseFrameOf`, `pulseNow(state, wallMs)`, `podGroups` / `departmentGroups`, `medianGapMs`, `baselinePerHour`, `beatAt` / `beatPhase` / `IRREGULAR_PATTERN` |
| `src/engine/ambient.ts` + `ambientQuiet.test.ts` (13) | add `QUIET_MS`, `isQuiet(feed, now)`, `ambientAt(..., quiet)` (default false: unchanged) |
| `src/scene/Lighting.tsx` | sun, sky fill, face fill and environment follow `LIFE.look` (no light added) |
| `src/scene/WorldBackdrop.tsx` | sky palette, glow, stars, fog, street lights follow the look (`applySkyLook`); `SKY_MAT` exported for the test |
| `src/scene/cityMaterial.ts` | facades, office glass, ground register and follow the look (`applyCityLook`, `tunedCount`); no shader change |
| `src/scene/WorkstationScreens.tsx` | screen brightness by `screenLevel`, pools × calm, dev `sceneDebug.screens` (cleaned when a floor leaves) |
| `src/scene/Workstation.tsx` | no second desk for the front desk (the counter is hers); meshes named `desk-<part>`; no chair for automation seats (KINDS request, `scene/chairs.ts`) |
| `src/scene/PodMarkers.tsx` | pod rims drawn with the heartbeat material, tint per pod each frame (same one mesh per floor) |
| `src/scene/life/{index,lifeState,lifeDebug,podGlow,screenLevel,lobbyPose,LobbyVisitors,motionCause}` + tests (screenLevel 9, lobbyPose 7, lifeState 12, motionCause 7) | new |
| `src/ui/pulse/{index,PulseCard,usePulseView,ecg,messages}` + `ecg.test.ts` (8) | new |
| `e2e/life.spec.ts` | new, 7 tests |
| `src/demo/layout.ts` (`RECEPTION_SEAT`), `src/demo/lobby.ts` (uses it; `seatRole: "reception"`), `src/engine/store.ts` (`humans` = leads + front desk, 4 lines), `src/engine/humans.test.ts` (+1 test, 1 updated), `src/domain/types.ts` (optional `HumanColleague.seatRole`) | the delegated wiring |

Beyond the T-15 row, with approval (messages in the dispatch): `src/scene/departmentFrame.test.ts` (excludes `seatRole: "reception"` seats, reason in a comment; `departmentBox` is unchanged and still frames the department's pods), `src/ui/shell/SmoothHint.tsx` (the toast sat under the header, half hidden; now below the top band), `e2e/scene.spec.ts` and `e2e/smoke-people.spec.ts` (pod/lead counts count people who lead a team: the front desk leads nobody), `src/scene/chairs.ts` + test (KINDS).

## Contracts

```ts
// engine/daylight.ts — pure
daylight(hour): DayLook   // sky, glow, stars, fog, sun colour+intensity, hemi, front, env, glass/water reflections, litWindows, streetLights
dayPhase(hour): "morning" | "noon" | "dusk" | "night"      // < 06:15 night · < 10 morning · < 14 noon · < 19 dusk · else night
hourOfFeed(feed, wallMs): number   // Demo vnHour(feed.asOf) (dusk before anything is read) · Live vnHour(wallMs)
// engine/pulse.ts — pure
pulseOf(PulseInput): { status: PulseStatus; bpm; amplitude; rhythm: "regular"|"irregular"; perMinute: number|null; wip }
pulseNow(state, wallMs): PulseFrame { at; company: Pulse; groups: Record<podLeadId | departmentId, Pulse> }   // memoised on feed + step
beatAt(pulse, seconds): 0..1
// engine/ambient.ts
isQuiet(feed, now): boolean   // runs read, no real work open and none finished for 2 min; ambient work never counts
// scene/life/lifeState.ts — the one writer is LifeLayer: LIFE { look, version, hour, calm, quiet, pulses }
// window.__le_life (dev): hour, targetHour, phase, sunIntensity, litWindows, calm, quiet, company, groups, uPulse, lobby.visitors, frame
// window.__le_scene.screens (dev, R3-0 slot): worker id → 0..1, only for desks drawn
SHARED_UNIFORMS.uDayHour = the hour drawn · SHARED_UNIFORMS.uPulse = the company's beat 0..1 (0 with reduced motion)
```

Pulse formulas are §Design's: r = μ/60; bpm = 0 at rest else clamp(48 + 12r, 48, 132); amplitude = 0.3 + 0.7·min(1, (wip+queue)/max(1, capacity)); errors = ≥ 3 failed and rate ≥ 0.2; slow = μ < 0.5 × the usual μ; unknown = < 30 min of history, runs not read, or the live stream lost. Worked example (unit test): Finance finishes 3 jobs in the 55 min the Live history covers ⇒ r = 3 / (55/60) / 60 = 0.0545 jobs/min, bpm 48.65, healthy.

## Bug found and fixed (G4.3): the literal stall rule flagged healthy scripted pods

- **Failure:** running the five scripted missions through §Design's stall rule (`wip > 0` and silent for `max(3 × median gap in W, 5 min)`) gave "abnormal" for 20+ samples of pods whose work was fine, e.g. the AMS lead pod in the hero mission 10–50 s in.
- **Groups and root:** (1) background desk work (`ambient`) counts in `wip` but never finishes, so any pod with it and sparse real completions looked stalled — layer: the stall judged `wip`, not real work; (2) a pod's flow is bursty (round-robin assignment in demo/backlog), W (10 min) holds < 2 completions so the gap fell back to the 5-min floor — layer: cadence taken from W only; (3) silence was judged without asking how long the running work itself has run, so work that started a moment ago "stalled".
- **Fix once, in `pulseOf`:** stall needs real work running (`workRunning`, ambient left out), a known cadence (median gap over all the history held, not only W; unknown cadence cannot stall), and the oldest running real item has itself run longer than the limit. Red-without-fix tests: "background desk work … never a stall", "work that started a moment ago has not stalled", "a group whose cadence is not known cannot stall". Re-measured over every 10 s of the five missions: no pod and not the company is abnormal or unknown (test); a few pods show "Chậm" for 10–60 s (real: three completions against a higher usual rate).
- **Why not caught before:** CORE/DEMO only unit-tested the signals; nobody had fed the scripted day through the pulse.

## Verification

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | 142 files / 2232 tests: 2231 passed, 1 red = `src/ui/shell/rosterRenders.test.tsx` "does not regroup…", a render-count test that times out (5–7 s) when the machine is busy; it passes alone (1/1) and in the earlier full run. Not from this row. My 12 files: 177 tests |
| `npx playwright test e2e/life.spec.ts --workers=1` (GPU lane) | **7/7** (2.4 min), three runs |
| `e2e/budget.spec.ts` | 2/2: default view **174 draw calls** (was 173; the front desk's figure and chair; limit 250), five X-Ray lenses, Two futures, day, walk all within target, `budget-exceptions.json` still empty; **Smooth 53.1 fps** (≥ 45) |
| `e2e/floors.spec.ts` | 1/1, 0 violations in all 8 views; `life.spec` lobby test also runs `__le_floorCheck` with a visitor on the floor |
| `e2e/ask.spec.ts` 3/3 · `command.spec.ts` 7/7 · `smoke.spec` · `smoke-display` · `smoke-reveal` · `smoke-people` · `look` · `walk` · `scene` · `watch` · `day` | green on the last runs (scene's and smoke-people's pod counts fixed for the front desk) |

e2e states in `life.spec.ts`: dusk hero 16:30 equals today's look; morning (07:30), noon (10:15), switch back is exact; screens bright/dark by state and follow one worker idle→working; HUD words, line moving, hover scope, no overlap with the approval card; reduced motion (no `animateTransform`, `uPulse` 0, cut not time-lapse); **Live N/A** on the fake-BFF pattern of `live-feed.spec.ts` (empty platform at a pinned 21:30 Vietnam time: night look from the wall clock, quiet, nobody moves, no packets, no visitors, "Chưa đủ dữ liệu", dashed flat line, GET only); Live with history (healthy / unusual / waiting-for-approver is never unusual / resting / stream lost ⇒ unknown); the lobby (front desk at `0.9,0,15.45`, one desk top per ground-floor person except her, visitor speaks, front desk answers, floors clean, visitors leave with the floor).

Captures (`agentos/tmp/r3/life/`, 1440×900, calm "watch" display as a visitor first sees it): `1-dusk-hero` · `2-morning` · `3-noon` · `4-screens` · `5-pulse-demo` + `5b-pulse-card` · `6-pulse-beside-approval` · `7-reduced-motion` · `8-live-night-quiet` · `9-live-healthy` · `10-live-unusual` · `11-live-stream-lost` · `12-lobby-visitor-speaks` · `13-lobby-desk-answers`.

## Autonomous decisions (G1; for §Design "Quyết định tự chủ")

1. **Sun direction is fixed; only colour and strength change.** Moving the sun would refit and re-render the shadow map and defeat the converge-and-freeze (GPU cost). The dusk look is held 16:00–18:00 so the hero view is exactly unchanged.
2. **Hour eased around the dial** (0.7 s), look rewritten only every 0.004 h (about 14 s of the clock), so a playing mission costs one rewrite every few seconds.
3. **Pod rims pulse in the vertex shader** (a pod is found by its footprint in a 12-entry uniform array): no new mesh, no buffer upload. More than 12 pods would simply not pulse.
4. **Demo pulse groups are pods, Live groups are departments** (as §Design); a pod's pulse is the signal layer run on the items of its department done by its people (no second formula).
5. **Quiet gate:** `ambientAt(…, quiet)` exists and is unit-tested, but the store's projection does not pass it (see below). Quiet today dims the lights and rests the beat in both modes; Live never had background work.
6. **A pod's "usual rate" and cadence come from the history held** (Demo 30 min, Live what was read), unknown ⇒ not slow / not stalled, never guessed.
7. **Lobby visitors are drawn only with the rig** (no model or a software renderer ⇒ no visitors, one console warning), never as a wrong figure.
8. **`HumanColleague.seatRole?: "reception"`** (optional field, as the R3-0 contract allows) marks a lobby seat; `departmentBox` frames pods.

## Cross-row needs / left

| Need | Where | Owner |
|---|---|---|
| The Demo projection never asks `ambientAt` to be quiet (`project()` in `engine/store.ts` calls `projectMission(..., { ambient: true })`). Demo's feed always has scripted queues from 07:30 to 18:00, so it is never quiet in any reachable state; if a future script has a quiet stretch, pass `isQuiet(feed, clock)` there (one line). Live has no ambient work. | `engine/store.ts`, `engine/projection.ts` | orchestrator |
| The building crown's light: `SHARED_UNIFORMS.uPulse` is written every frame (company beat, 0 with reduced motion); the crown mesh must read it | `scene/building/**` (X-Ray row) | T-14 |
| The proposal card of the coordinator (T-17) overflows the right edge: "Vận hành chuỗi (2 nhân viên số…" is cut at 1440 px (captures `1-dusk-hero`, `12-lobby-visitor-speaks`) | `ui/watch/ProposalCard.tsx` | T-17 |
| Pods and department tags still share the name `Pod` in Demo/Live copy ("Đội" vs "Khối"); fine today | — | note |
| The pulse HUD has no display-layer switch (always on after the intro, hidden in Presentation); adding one needs `engine/display.ts` | `engine/display.ts` | orchestrator, if wanted |
| `rosterRenders.test.tsx` is load-sensitive (render-count test, 5–7 s under load) | `ui/shell` | G10 note |
| e2e runs of several workers share port 5290: one worker's run stops the dev server of another (ERR_CONNECTION_REFUSED mid-run). I ran on a private port with a temporary config, since deleted | `playwright.config.ts` | orchestrator |

## Freshness (G3)
No library added or upgraded (three 0.187.0, R3F 9.8.2, drei 10.7.9 as in the R3-0 table). APIs used: `onBeforeCompile` on `MeshBasicMaterial` with uniform arrays and `customProgramCacheKey`, `scene.environmentIntensity`, drei `Html`, SVG `animateTransform`, Playwright `page.clock.setFixedTime` (1.64.1).
