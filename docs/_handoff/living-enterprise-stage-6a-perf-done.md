# living-enterprise — Stage 6A · perf — done

> Plan: `docs/specs/living-enterprise.html` · orchestrator `docs/_handoff/living-enterprise.md` §Stage 6A (row "perf") · brief `/tmp/le-s6a-perf.md`
> Branch `feat/living-enterprise`, everything untracked, **no commit, no push**. Dev server on 127.0.0.1:5290 was already running (reused, not started or stopped by me).

## Exit gate (run from `apps/living-enterprise`, final state)

| Command | Result |
|---|---|
| `npm run check` (eslint + tsc + vitest) | green: 77 files, 1116 tests. One earlier run (of 7) had 1 failed test; I did not capture which one. I then replaced the only timing-based assertion I had added (`route.test.ts`, "< 1 ms") with a counter, and the 6 runs after that were green. |
| `npm run build` | green (`✓ built`) |
| `npx playwright test e2e/scene.spec.ts --workers=1` | **13 passed** (7.3 min): the 11 existing tests plus 2 new banner tests |
| `npx playwright test e2e/command.spec.ts:266 --workers=1` | **2 passed** (1.7 min), Presentation act 3 at 1440×900 and 1280×720, with no timeout changed. The brief's `:286` is now at line 266 because the UI agent edited the file. Typing timeout is still `30_000` (line 284), test timeout `240_000` (line 267). |

## FPS (probe `tmp/fps-probe.cjs`, 10 s window after 5 s settle, intro skipped through the store)

How it works: the probe counts `requestAnimationFrame` callbacks in the page. "GL draws" comes from wrapping `drawElements/drawArrays(+Instanced)` with an init script (every pass, postprocessing included). In the *before* run that column used three's `info.render.calls`, which only shows the last composer pass on the full tier (shown as "1"). SwiftShader census numbers come from `tmp/le-scene-inspect.cjs`, through three's `info.render`.

**The machine was shared.** Other agents' headless Chromium runs used up to 7 of 8 cores during the SwiftShader runs (load average 9–14). The SwiftShader fps figures are therefore noisy. The draw and triangle counts do not depend on load.

### Before (any change)

| profile | size | scenario | fps | p95 ms | worst ms | tier | three calls | three tris |
|---|---|---|---|---|---|---|---|---|
| metal | 1440×900 | idle (attract loop) | 47.3 | 50 | 117 | full | – | – |
| metal | 1440×900 | follow-workflow mission | **37.6** | 50 | 250 | full | – | – |
| metal | 1280×720 | idle | 45.4 | 50 | 68 | full | – | – |
| metal | 1280×720 | follow | 48.4 | 49 | 84 | full | – | – |
| metal | 1280×720 | Presentation act 3 | 49.9 | 33 | 200 | full | – | – |
| swiftshader | 1440×900 | idle | 1.4 | 700 | 700 | degraded | 1434 | 1 429 006 |
| swiftshader | 1440×900 | follow | 2.2 | 633 | 683 | degraded | 812 | 1 029 208 |
| swiftshader | 1280×720 | idle | 1.6 | 733 | 733 | degraded | 1437 | 1 428 698 |
| swiftshader | 1280×720 | follow | 2.2 | 667 | 733 | degraded | 819 | 1 034 696 |
| swiftshader | 1280×720 | Presentation act 3 | 1.2 | 1433 | 1433 | degraded | 1262 | 1 316 759 |

### After (final code; Metal rerun 19:35 at load 4, SwiftShader 19:06–19:10 at load 4.5→13)

| profile | size | scenario | fps | p95 ms | worst ms | tier | GL draws/frame | three tris | typing (open → full sentence) |
|---|---|---|---|---|---|---|---|---|---|
| metal | 1440×900 | idle | **52.9** | 33 | 67 | full | 1353 | – | |
| metal | 1440×900 | follow | **55.5** | 33 | 65 | full | 607 | – | |
| metal | 1280×720 | idle | 54.9 | 33 | 66 | full | 1356 | – | |
| metal | 1280×720 | follow | 56.3 | 31 | 52 | full | 628 | – | |
| metal | 1280×720 | Presentation act 3 | 56.9 | 31 | 35 | full | 1084 | – | 3.2 s |
| swiftshader | 1440×900 | idle | 1.6 | 683 | 683 | degraded | 990 | 969 649 | |
| swiftshader | 1440×900 | follow | 2.0 | 800 | 933 | degraded | 323 | 571 987 | |
| swiftshader | 1280×720 | idle | 1.0 | 1033 | 1033 | degraded | 1016 | 969 989 | |
| swiftshader | 1280×720 | follow | 1.4 | 3417 | 3417 | degraded | 366 | 591 546 | |
| swiftshader | 1280×720 | Presentation act 3 | 0.8 | 1950 | 1950 | degraded | 1061 | 892 843 | 3.2 s |

- **Budget, Metal ≥ 45 fps at 1440×900 in every scenario: PASS.** The lowest result was 52.9 (idle); before it was 37.6 (follow). At 1440×900 the full tier holds (`data-render-tier="full"`), and the adaptive monitor (decline below 40) does not trip.
- **Budget, SwiftShader on a stable degraded tier, and Presentation typing completes: PASS.** The software renderer starts degraded and stays there (`adaptiveQuality.initialAdaptive`). The sentence (92 characters) is fully typed 3.2 s after the composer opens, and the e2e passes. SwiftShader fps did not measurably improve (still 1–2 fps, under contention). What fell is the work per frame:
  - Idle census: 1434 → 942 three calls, 1.43 M → 0.97 M triangles. Shadow casters went from 533 meshes / 667 k triangles to 36 / 208 k.
  - Follow: GL draws went from about 812 to 323–366.
- JSON: `tmp/fps-probe-before.json`, `tmp/fps-probe-after.json`, `tmp/fps-probe-after-final.json` (Metal), plus intermediate runs `fps-probe-mid1/mid2.json`.

## Root cause of the slow presentation e2e (by layer)

Measured with `tmp/le-cpu-profile.cjs` (CDP sampling profiler) and the census. Not assumed.

1. **SwiftShader (the e2e lane):** the main thread sat **blocked in GL calls**. Over 8 s of act 3: `uniformMatrix4fv` 21 %, `uniformMatrix3fv` 9 %, `drawElements` 9 %, idle 53 %, and almost no JS of ours. The cause is the number of draws: 1434 per frame, 533 of them shadow-pass draws of the ~70 simple figures, at 7 shadow-casting parts each (`WorkerAvatar.tsx`, `castShadow` on every limb). The degraded tier changed neither the figures nor their shadows.
   - **Fix:** on the degraded and low tiers, draw lite figures with no body shadows, plus one instanced blob per person (`Workstation.tsx`, `WorkerAvatar.tsx`, `PersonFigure.tsx`, new `BlobShadows.tsx`, `Office3D.tsx`).
   - **Typing:** the typewriter counted `setInterval` ticks, and a starved main thread delivered about 1 a second. The UI agent has already made it wall-clock (`src/ui/mission/CommandComposer.tsx::typedLength`), so the e2e no longer depends on the frame rate. Not my file. I verified it reads `Date.now()`.
2. **Metal (the 45 fps budget):** the main thread was **about 100 % busy in JS**:
   - `updateMatrixWorld` + `multiplyMatrices` ≈ 21 % self time. three.js recomputes every world matrix every frame, including 71 rigged figures × 53 bones (3763 bones in a 5510-node graph).
   - `driveFigure` ≈ 10 % (mixer + IK for every figure).
   - Skinning, palette upload and the shadow pass for all 71 skinned bodies.
   - Under the follow camera most of these figures are off screen.

   **Fix, at the figure tier (generic, every rigged figure):** new `scene/viewCull.ts`, wired in `PersonFigure.tsx`:
   - One shared frustum per frame. A figure out of view (2.4 m sphere) is not animated, skinned, drawn or shadowed, and its subtree's world matrices are skipped (`hideWhenCulled`).
   - A far seated figure already skipped 3 of 4 animation frames (`humanRig.driveFigure`). Those frames now also skip its matrix and bone-palette recompute (`Figure.frozen` + `freezeSkeleton`).
   - On the first frame back in view the figure always gets a full update.
   - In follow, 14–56 of 71 figures are culled. Head bones stay within 0.30 m of the figure's mover in every state (`tmp/le-rig-check.cjs`). That 0.29 m is the seated-forward offset `SEAT_Z`. No stale matrices.
3. **Neither cause:** the review's guesses about the links array and string churn were real but small. `ambientAt` took 47 µs per call and the projection 54 µs, about 0.3 % of a frame. They are fixed below; they were not the cause.

## Findings: status + the test that proves it

| # | Finding | Status | Fix (file) | Proof |
|---|---|---|---|---|
| P1 | Packets and handoff bubbles ignore `mode`; Demo→Live keeps scripted packets | **PASS** | `packets/timeline.ts` `compute`: nothing outside Demo Mode. `speech.ts` goes through it. `engine/store.ts` `setMode("live")`: playback idle, tMs 0, approvals and commission cleared, re-projected. `project()` drops `links` in Live Mode. | `src/scene/packets/liveMode.test.ts` (3 tests): after `setMode("live")`, no packet, no handoff speech, `snapshot.links` empty, still empty after `tick`; a live-mode state with links still yields none. Reverting the gate turns 2 of the 3 red (checked). |
| P1 | `followCamera.ts` reads `missionPacketsOf`, so the display toggle moves the camera | **PASS** | `followKey` settle loop and `travellingPacket` read `missionHandoffsOf` (whatever the toggle) | `liveMode.test.ts` "names the same shot with packets shown and hidden" (in flight and after docking). Red when reverted (checked). |
| P2 | Ambient: new links array every tick; ~50 strings per frame | **PARTIAL** (decision below) | `engine/ambient.ts`: numeric hashing (per-actor hash and phase computed once per plan), each slot decided once and memoised with its label and stepId allocated once. 47 → 2 µs per `ambientAt`, 54 → 10 µs per `projectMission`+ambient (vitest micro-bench, 20 000 calls). | `ambient.test.ts` (31 tests, all the old guarantees kept). |
| P2 | Ambient blocked slot pops in mid-aisle | **PASS** | `ambient.ts` `decide`: a slot is dropped for its whole life when an earlier, still-live slot holds either end; decided from earlier slots only, independent of `tMs` | `ambient.test.ts` "shows each handoff from its start or not at all" (full roster + a 3-worker pod where blocking really happens). Red with the old window-based skip (checked). |
| P2 | Routes: 40 % direct allowed; A* inside useFrame | **PASS** | `floorplan.ts`: bucket index for `blockedAt` and a binary heap for A* (same pops, ties broken by push order). **Byte-identical routes** on 552 pairs, `blockedAt` identical on a 0.13 m grid × 6 inflations, **16.9 → 2.0 ms per pair**. `packets/route.ts`: `routePairs` (every scripted digital handoff, then every pod pair) and `warmPacketRoutes` (idle-callback chunks of 6 ms), started by `CollaborationLinks.tsx` whatever the toggle. `routeStats.inFrame` counts in-frame planning; shown in DEV as `__le_scene.packets.routesInFrame`. | `route.test.ts`: every pod pair has an aisle route (direct = 0, >300 pairs). The sampled cross-pod pairs: direct = 0. All 4 970 ordered pairs measured once: **0 direct**. Warm-up covers every mission handoff and leaves no in-frame planning. |
| P2 | Two `POD_REACH_M` (8.5 vs 6) | **PASS** | One value, `demo/pods.ts` = 6 m (the farthest formation seat is 5.7 m); `scene/pods.ts` re-exports it | `demo/pods.test.ts`, `scene/pods.test.ts`, `scene.spec.ts` "one pod per person…" (green) |
| P2 | ~70 figures × ~10 shadow meshes; lite figures only on `low` | **PASS** | Degraded or low ⇒ lite figure, no body shadows, one instanced blob per person (`BlobShadows.tsx`). `setFigureKind` follows the drawn figure, so markers sit on the lite head too. | Census: casters 533 → 36; three calls 1434 → 942; triangles 1.43 M → 0.97 M. `scene.spec.ts` marker-on-owner (1007 checks) and hidden-figure checks green on the degraded tier. |
| P3 | Dead `streamsOf` / `travellingStream` | **PASS** | Removed from `scene/streams.ts` (`inStream`/`landingAt` remain in use) | tsc + eslint clean |
| P3 | `as unknown as` in `followCamera.ts` | **PASS** | Reads `s.commission` typed (`Commission` from the store); `commissionOf` (unused elsewhere) removed | tsc clean |
| P3 | `encounters.ts` 504 LOC | **PASS** | Split: `encounterPose.ts` (types, in-person timing, the pure `poseAt`/`encounterAt`, 247 LOC) and `encounters.ts` (planning + store accessors, 271 LOC, re-exports everything so callers are unchanged) | encounters + encounterSequence + humanDigital tests: 99 green |
| P3 | Ambient packets frozen under the Value Reveal | **PASS** | `packetsOf`: mission packets only once `playback === "finished"` | `timeline.test.ts` "no background packet once the mission has finished" |
| open | Ceiling lights laid out for 46×32 m | **PASS** | New `ceilingPlan.ts` builds strips from `demo/layout.ts` (over the head desk and between the member rows of each pod row, above each pod column and the centre aisle, plus front of house). The 4 point lights sit on the column lines between the rows. `OfficeBuilding.tsx`, `Lighting.tsx` read it. | `ceilingPlan.test.ts`: every desk within 2 m of a strip, every desk within 11 m of a point light, back and front rows covered, nothing over the meeting room. The old slots fail the front-row check. |
| open | 8/60 desk pairs without an aisle route | **PASS** | Already 0 on the Stage 5 floor; now asserted | `route.test.ts` (see the routes row) |
| open | Pod banner overlaps the header | **PASS** | Root cause 1: `NameplateProjector` measured `header` and `kpi-bar` only, so the right half of the header band (`top-band`, which the UI agent added for this) looked free, and a banner hung at y 60–105. It now measures `top-band` and `panel-toggle` too. Root cause 2: the floating UI was re-measured every 15th frame, which is 15 s at 1 fps; it is now every 250 ms of wall clock (`nameplateLayout.chromeDue`). | New `scene.spec.ts` "at 1440×900 / 1280×720 no pod banner sits on the header band…" (green). With the old list it fails on both Metal and SwiftShader: `pod-banner-h_hr_director on top-band` (checked with `tmp/le-banner-check.cjs`). Plus `podBanner.test.ts` for the layout and the refresh policy. |

## Decisions I made alone

- **P2 link identity, partly declined.** The review proposed keeping one `snapshot.links` array identity, with `progress` mutated in place. I did not do that: `ui/collab/WorkflowDag.tsx:47` (UI agent's file) React-selects `snapshot.links` and renders `progress`, so in-place mutation would freeze its animation, and immutable snapshots are the store's contract. The waste the review measured (strings and labels per frame) is gone. Link objects stay immutable, one per live link per tick (≤ 4 ambient + mission).
- **Culling margin 2.4 m, frozen frames only for far seated figures.** A figure just outside the view does not cast its shadow into it while culled. This is not visible at the margin, but I state it.
- **Degraded tier = lite figures + no body shadows** (spec item), plus blob shadows. Static furniture keeps its shadows: they are 36 instanced casters, which is cheap.
- **One `POD_REACH_M` = 6 m in `demo/pods.ts`.** The layout satisfies it and the roster test already asserts it.
- **Route warm-up order:** mission handoffs first, then pod pairs. Cross-pod pairs that no script or ambient rule uses are left lazy.
- `obstaclesNow` takes `Pick<AppState, "workers" | "humans" | "departments">` (it never read more), so `route.ts` can warm without a full state.

## Files changed (all under `apps/living-enterprise/` unless stated; LOC = current length)

New:
- `src/scene/viewCull.ts` 42
- `src/scene/BlobShadows.tsx` 40
- `src/scene/encounterPose.ts` 247
- `src/scene/ceilingPlan.ts` 51
- `src/scene/ceilingPlan.test.ts` 37
- `src/scene/packets/liveMode.test.ts` 84
- `tmp/fps-probe.cjs` (repo root, gitignored), plus helpers `tmp/le-scene-inspect.cjs`, `tmp/le-cpu-profile.cjs`, `tmp/le-node-count.cjs`, `tmp/le-rig-check.cjs`, `tmp/le-banner-check.cjs`, `tmp/le-chrome.cjs`, `tmp/le-404.cjs`

Edited:
- `src/scene/floorplan.ts` 425
- `src/scene/packets/route.ts` 163
- `src/scene/packets/route.test.ts` 99
- `src/scene/packets/timeline.ts` 186
- `src/scene/packets/timeline.test.ts` 139
- `src/scene/packets/speech.ts` 40
- `src/scene/packets/debug.ts` 38
- `src/scene/packets/PacketLayer.tsx` 149
- `src/scene/streams.ts` 22
- `src/scene/followCamera.ts` 191
- `src/scene/CollaborationLinks.tsx` 28
- `src/scene/cameraShots.ts` 43
- `src/engine/store.ts` 435
- `src/engine/ambient.ts` 155
- `src/engine/ambient.test.ts` 131
- `src/scene/pods.ts` 92
- `src/demo/pods.ts` 60
- `src/scene/PersonFigure.tsx` 129
- `src/scene/humanRig.ts` 500
- `src/scene/WorkerAvatar.tsx` 156
- `src/scene/Workstation.tsx` 250
- `src/scene/Office3D.tsx` 115
- `src/scene/encounters.ts` 271
- `src/scene/OfficeBuilding.tsx` 209
- `src/scene/Lighting.tsx` 70
- `src/scene/nameplateLayout.ts` 99
- `src/scene/NameplateProjector.tsx` 212
- `src/scene/podBanner.test.ts` 108
- `e2e/scene.spec.ts` 701

All `.tsx` files are ≤ 300 LOC, all other source ≤ 500, tests ≤ 800. I did not touch `src/engine/{levels,walkStore,display}.ts`, `src/ui/walk/**` or `src/scene/walk/**`.

Captures (gitignored): `apps/living-enterprise/test-results/perf/metal-overview-1440.png`, `metal-follow-1440.png`, `metal-overview-after-follow-1440.png`. A sub-agent read them: no broken or floating figures, figures back at their desks after follow. That read is what found the banner-on-header issue, which is fixed above.

## Requests to the UI agent

1. **Per-tick React re-renders** (Metal CPU profile, idle, about 8–10 % of the main thread):
   - `ui/MissionHud.tsx:52` and `ui/profile/ProfileGlance.tsx:42` / `HumanProfile.tsx:80` select the whole `s.snapshot`, which is a new object every tick.
   - `ColleagueRow` (3 %), `DepartmentGroup`, `HumanRow` and `Chip` re-render every frame.

   Select primitives or the discrete parts (`eventIndex`, `steps`) instead. `useDiscreteSnapshot.ts` already shows the pattern.
2. Typewriter: already wall-clock (`typedLength`). Nothing more needed for the e2e.
3. Keep the testids `top-band` and `panel-toggle`. The scene now measures them, together with the existing `CHROME_TEST_IDS` in `src/scene/NameplateProjector.tsx`.

## Chưa kiểm (not checked)

- SwiftShader fps on an idle machine. Every SwiftShader run shared the CPU with other agents' Chromium (load 9–14), so the fps figures there are not clean. The draw and triangle counts are.
- The Metal **degraded** tier in a browser. I did not force a decline on Metal. The lite path is checked only through SwiftShader (same component path) and unit code. The Metal degraded draw-call drop was not measured.
- A full `npm run e2e`. I ran only `e2e/scene.spec.ts` (13/13) and `e2e/command.spec.ts:266` (2/2); smoke and the rest of the command spec are the orchestrator's.
- Visual review of the new ceiling strip layout. Only the unit test and the sub-agent's general lighting read ("no row notably dark") cover it; there is no dedicated capture.
- One `404` console error on the headed Metal page, from an unidentified resource. A headless run shows no response ≥ 400, so it is probably the favicon. Not investigated further.
- The single unidentified failing vitest test in 1 of 7 `npm run check` runs (output not captured; 6 green runs since).
