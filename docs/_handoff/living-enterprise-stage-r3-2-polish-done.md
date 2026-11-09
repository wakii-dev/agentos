# living-enterprise — Stage R3-2 polish done (the open requests of led-2, rings, look-2, office-life)

> Brief: `brief-polish.md`. Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`, Chromium 156.0.8078.4; the global setup passed every run.
> Two other workers (intro, shell) edited the tree throughout, so every number is under load. No git write of any kind. Every browser run went through `e2e-lock.sh`.
> This is the second run of the slice: the first died on a model throttling error at 02:07. I audited its uncommitted work file by file (below) and finished it; nothing was started over.

## Result per item

| # | Item | State | What and where |
|---|---|---|---|
| 1 | FAILED gesture | **done** (first run; checked in this one) | A chin rest replaces the hand to the temple, both as the FAILED pose (`humanRig.ts`) and as the "scratch" reaction (`humanRigReactions.ts` `chinRest`, `chinOf`, `chinPole`, `CHIN`). The arm on the viewer's side, elbow down towards the desk, the curled hand walked down until its top just meets the jaw; head pitch 0.46 → 0.2 rad, chest leaning in 0.3. Seated only: a desk is always sat at (encounterPose.ts), so there is no standing variant. Test replaced, not loosened: `humanRigReactions.test` "FAILED … a chin rest on the viewer's side" checks the raised hand is the viewer's side one, ≤ 3 mm into the face, ≤ 15 mm off it, nothing over the mouth, wrist under the chin, elbow below the wrist, head bowed ≤ 0.25 rad. Mutation: head pitch back to 0.46 → red ("bowed 0.39–0.45 rad"). |
| 2 | `e2e/scene.spec.ts:714` h_cfo 151.2 px > 150 | **done: the measure was wrong, the band is unchanged** | The test protects "hero figures are hero size, not a close-up" with the same 80–150 px band as `defaultFrame.test.ts`. The e2e copy measured every figure as 1.42 m tall; the canonical unit test measures `HEAD_Y[build] + 0.12` (a 1.43 m, b 1.38 m; the rig measured seated scalp tops of 1.432 / 1.389 m). h_cfo is a "b", so the e2e overstated it by 3 %. `figureHeights` now reads `HEAD_Y` from the dev server, as the unit test does. Now: hero figures 94–147 px (look-2's unit search reported the same 94–147), test passes, band and pose untouched. |
| 3 | Dead code | **done** | `RigRefs.pulse`, `RigState.pulseAge` and the COMPLETED pulse block gone (`avatarRig.ts`, `avatarRig.test` NO_REFS); `markerRules.inFocus` gone (its test rewritten as "no floor ring anywhere"), `MOVES_WITH_FIGURE` gone; `people.teamOf` gone; `geo.ring` gone (no caller after item 5). Left: `pulse: null` in `WorkerAvatar.tsx:139` (not my file, compiles; Request 1). |
| 4 | Stale comments | **done** | `liveAnchor.ts` (header, `floor`, `personFloor`, `floorHidden`), `liveAnchor.test.ts` header, `markerRules.ts` header, and the ones rings Request 7 lists: `sightline.ts:3`, `pods.ts:22`, `figureProfile.ts` header, `avatarSkin.ts:42`, `followFocus.ts:3` (comment-only edits). `encounters.ts` was already fixed by office-life. |
| 5 | Kind is not a colour, no floor rings | **done** | `ExtraTeam.tsx`: the teal `parallel-rings` is now `parallel-pools`, the follow pool's own shader (`softPool.ts`) in the simulated side's blue at the hover strength: no edge, no pulse, one draw. `PacketLayer.tsx`: one packet colour, `LED_STATE_HEX.WORKING` (processing blue), whoever sends. `HoloStatus.tsx`: the AI panel in `LED_STATE_HEX.WORKING`, no `KIND_HEX`. |
| 6 | PodMarkers rims and rugs, desk pools | **done, tuned twice more in this run against the bar** | Rim: `RIM_GAIN` 1.35 → 0.85, saturation × `RIM_SATURATION` 0.55 (`rimColor`). Rug: `RUG_BASE` charcoal #34302c → **#7c7890** (light cool lavender grey), team tint 0.13 → `RUG_TEAM_TINT` 0.03. Desk pools `DESK_POOL_Y` 0.016 → 0.02 (4 mm over the rug, 2 mm over the blob shadows at 0.018, under the rims at 0.03). See "Visual" for why the base moved twice. |
| 7 | LED tokens | **done** | `--color-led-{online,processing,approval,error,resting}` in `styles.css`, equal to `LED_HEX`; parity test in `PodStrip.test.tsx` (comments stripped before matching); PodStrip legend dots use `bg-led-*`. |
| 8 | Seat height, standing at ease | **done** (first run mid-edit; finished and tested in this one) | New `humanRigStanding.ts`: `seatLift` (seat height over the desk chair's 0.445 m, × how far seated), `plantFeet`, `standAtEase`. `WorkerPose.seatY?` and `mug?` (encounterPose.ts); office life sets `seatY = STOOL_SEAT_Y` (0.53, `spots.ts`) from sitting down onto the stool until up again, and `mug` for a stay at a pantry counter. `humanRig.ts` raises the root by the lift, keeps the feet on the floor, and reaches the same table top; `liveAnchor` raises the head anchor by the same lift. Standing still to listen or talk: both arms hang relaxed (upper arm 0.20 rad from vertical, was the clip's 0.45 A-pose), a coffee at the waist or at the lips in the right hand at a counter. **Fixed in this run**: the first run's `plantFeet` re-aimed only heel→toe, so the foot rolled and the left heel sank 5 mm through the floor; it now restores the clip's world orientation of the foot. |
| 9 | Faces behind monitors | **measured; the change belongs to `anchors.ts` (not my file): Request 2** | See below. The stand is ready: `Workstation.tsx` `monitorStand()` derives the stand from the desk top to the monitor frame, so lowering the screen is one constant. |

## Item 9: what lowering the monitor buys (default camera, 12 hero figures, rig-measured seated heads)

Line of sight from `PRESET_POSE["executive-overview"]` to points on each hero face (rig head centre a 1.32 m / b 1.28 m, face plane 0.32 m ahead of the seat), tested against every monitor panel on the floor (frame included). Scratch test, deleted.

| monitor lowered by | eyes hidden | mouth hidden | chin hidden |
|---|---|---|---|
| 0 (today, `screen.y` 1.12) | 0 | 8 | 8 |
| 3 cm | 0 | 4 | 8 |
| **6 cm** | **0** | **0** | 7 |
| 8 cm | 0 | 0 | 4 |
| 10 cm | 0 | 0 | 0 |

At −6 cm the whole face down to the mouth is clear for every hero; the frame's lower edge sits 9.5 cm over the desk (15.5 cm today), a normal monitor height. Look-2's "10 of 13 faces hidden" counted the lower face. Not done because `WORKSTATION.screen.y` lives in `anchors.ts`, outside my files, and an offset inside `Workstation.tsx` alone would open a second path (screens, strips, bars' `behindOwnMonitor`, ExtraTeam all read the constant).

## Audit of the first run (state found, what I did)

| Area | Found | Did |
|---|---|---|
| avatarRig, markerRules, people, sceneMaterials, liveAnchor comments, HoloStatus, PacketLayer, ExtraTeam, styles.css, PodStrip, PodMarkers, WorkstationScreens | complete, compiling | verified by grep, tsc, tests |
| humanRig FAILED chin rest + its test | complete | mutation check (above) |
| humanRig seat lift / at ease (`humanRigStanding.ts`), office life `seatY`/`mug` | wired, no test, one scratch probe | wrote `humanRigStanding.test.ts` (4) and 2 office-life checks; fixed `plantFeet`; deleted the scratch |
| e2e/scene.spec `figureHeights` | rewritten to `HEAD_Y` | verified in the browser |

## Visual (sub-agent reviews; captures at 1440×900 under `tmp/le-polish/`)

`e2e/look.spec.ts` "captures …" writes into `tmp/le-look2/`; I backed look-2's captures up (`tmp/le-polish/look2-orig/`), copied each new set out and put look-2's files back (byte-identical).

| Pass | Rug base / tint | Review (overview rug interiors, mean RGB) |
|---|---|---|
| before (look-2) | #34302c / 0.13 | rust (111,56,24), olive (58,75,45) |
| B, first run | #4d4741 / 0.13 | rust (120,67,38), olive (77,86,57): "rims calmer, rugs still team-coloured": not worse than the bar **no** |
| C | #57565e / 0.06 | (105,71,66), (87,82,73): greyer, too dark: **no** |
| D | #8c8696 / 0.03 | (144,113,121): right family, but 1–5 levels off the floor, mats wash out: **no** |
| **E (kept)** | **#7c7890 / 0.03** | (129,101,115), (125,105,118), 14–17 levels under the floor (bar: 19): "**not worse than the bar on rugs/rims/banding: yes**; better than before: yes". Slightly warmer mauve than the bar's lavender (the dusk light). |

Rims: thin pastel lines in every shot, no neon. No banding, no z-fighting, desk pools not louder. `e2e/look.spec.ts` "no banding" passes on the final code. Not verifiable at overview size: packet colour, arm poses and mugs, people on stools (covered by unit tests on the real rig).
Seen, not mine: a faint "DIGITAL WORKFORCE — LIVING ENTERPRISE" on the floor at y ≈ 705 in two overview captures (the intro overlay fading as the shot was taken).

## Files changed (this slice, both runs)

| File | Change |
|---|---|
| `src/scene/avatarRig.ts`, `avatarRig.test.ts` | pulse refs, `pulseAge` and the COMPLETED pulse removed |
| `src/scene/markerRules.ts`, `markerRules.test.ts` | `inFocus`, `MOVES_WITH_FIGURE` removed; test "no floor ring"; header |
| `src/scene/people.ts` | `teamOf` removed |
| `src/scene/sceneMaterials.ts` | `geo.ring` removed |
| `src/scene/liveAnchor.ts`, `liveAnchor.test.ts` | `seatLift` in the head rise; comments |
| `src/scene/humanRig.ts` | FAILED chin rest; seat lift, planted feet, furniture targets in floor metres; at ease and mug when standing still |
| `src/scene/humanRigReactions.ts` | `chinOf`, `CHIN`, `chinRest`, `chinPole`; scratch = chin rest; temple helper removed |
| `src/scene/humanRigReactions.test.ts` | FAILED test replaced (chin rest); `hairSurface` precomputes directions (the wave/cheer test took 5.2 s under a full parallel run, over the 5 s timeout; now 0.68 s alone, same check) |
| `src/scene/humanRigStanding.ts` | **new**: `CHAIR_SEAT_Y`, `seatLift`, `plantFeet`, `standAtEase` |
| `src/scene/humanRigStanding.test.ts` | **new**, 4 tests on the real rig |
| `src/scene/encounterPose.ts` | `WorkerPose.seatY?`, `mug?` |
| `src/scene/officeLife/spots.ts`, `outing.ts` | `STOOL_SEAT_Y`; `seatY` on the stool, `mug` at a counter |
| `src/scene/officeLife/officeLife.test.ts` | +1 test, +2 checks (seat height only on the stool; mug only for coffee) |
| `src/scene/PodMarkers.tsx`, `PodMarkers.test.ts` (new) | `RUG_BASE`, `RUG_TEAM_TINT`, `RIM_GAIN`, `RIM_SATURATION`, `rimColor` |
| `src/scene/WorkstationScreens.tsx` | `DESK_POOL_Y` 0.02 |
| `src/scene/Workstation.tsx`, `Workstation.test.ts` (new) | `monitorStand()` |
| `src/scene/HoloStatus.tsx` | AI panel in processing blue |
| `src/scene/parallel/ExtraTeam.tsx` | soft pool instead of the ring; stand from `monitorStand()` |
| `src/scene/packets/PacketLayer.tsx` | one packet colour |
| `src/styles.css` | `--color-led-*` (tokens only) |
| `src/ui/shell/PodStrip.tsx`, `PodStrip.test.tsx` | legend on `bg-led-*`; parity test |
| `e2e/scene.spec.ts` | `figureHeights` per build from `HEAD_Y` |
| `src/scene/{sightline,pods,figureProfile,avatarSkin,followFocus}.ts` | comment lines only (rings Request 7, item 4) |

Scratch files: all deleted (`zz_polish_{seat,feet,faces,head}.scratch.test.ts`).

## Contracts

- `WorkerPose.seatY?: number` (m over the floor; absent = desk chair) and `WorkerPose.mug?: boolean`. Readers: `humanRig.driveFigure`, `liveAnchor`. Writer: office life only.
- `seatLift(pose) = max(0, seatY − 0.445) × (1 − stand)`: the figure and the head anchor rise together.
- `monitorStand(): { h, y }` (seat-local), read by `Workstation.tsx` and `ExtraTeam.tsx`.
- `RigRefs` without `pulse`; `RigState` without `pulseAge`. `markerRules` exports `MARKER_MAX_OFFSET_M`, `occupantAway`, `deskMarkerShown`, `markerFeet`.
- Scene name `parallel-rings` → `parallel-pools`.

## Exit gate (real numbers, under load)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| vitest, my files | 20 files / 188 tests passed: PodMarkers 3, Workstation 1, WorkstationScreens 3, avatarRig 11, humanRig 3, humanRigReactions 2, humanRigStanding 4, liveAnchor 7, markerRules 12, labels 5, packets/* 49, officeLife 72, PodStrip 16 |
| `npx vitest run` (whole suite, once, final code) | 177 files / 2650 tests passed |
| `e2e/scene.spec.ts` | final run 18/18 (in a 23/23 set with smoke-people 3, office-life 1, floors 1; 6.0 min). An earlier run had 17/18: `:230` "Execution context was destroyed … navigation" (another worker's reload); it passed on the rerun and in the final run. `:721` hero size: 94–147 px. |
| `e2e/smoke-people.spec.ts` | 3/3 |
| `e2e/office-life.spec.ts` | 1/1 |
| `e2e/floors.spec.ts` | 1/1 |
| `e2e/budget.spec.ts` | 2/2; Smooth default view 60.2 fps; `budget-exceptions.json` unchanged (the spec printed no call counts) |
| `e2e/flicker.spec.ts` | 10/10. Light, worst cell: WCAG ≤ 2/s, soft ≤ 2/s, 0 cells > 3; with people (not gated) WCAG ≤ 3/s |
| `e2e/look.spec.ts` "no banding" | 1/1 (extra, rugs changed) |
| fps-probe | not checked (not in this brief's exit gate) |
| `npm run build` | not checked |

## Left

- Item 9 needs the one-constant change in `anchors.ts` (Request 2).
- Rugs read a little warmer (mauve) than the bar's lavender under the dusk light; brightness and contrast to the floor now match.
- The chin rest is unit-tested on the rig but was not re-reviewed in a close-up capture in this run.

## Requests to orchestrator

1. `src/scene/WorkerAvatar.tsx:139`: drop `pulse: null` from the refs literal (dead since `RigRefs.pulse` is gone; it compiles because the literal is not annotated).
2. `src/scene/anchors.ts`: `WORKSTATION.screen.y` 1.12 → 1.06 (owner call, look-2 Request 4). Measured above: every hero face clear down to the mouth, monitor frame 9.5 cm over the desk. The stand already follows (`monitorStand`). Then re-run `defaultFrame`, `progressBar`, `intro/tour`, `e2e/scene.spec.ts` (rings slice: `behindOwnMonitor`) and `e2e/led-figures.spec.ts`.
3. Office life × background work (office-life Request 1): at 02:12 `App.tsx` imported `scene/officeLife` (`awayOnOfficeLife` for `engine/ambientAway.ts`) and `officeLife.test` "read by nothing that computes … a KPI" went red; by 02:19 the import was gone and the test is green. If that design lands, the test's allow-list has to change with an owner yes, since it guards "office life feeds no number".
4. A faint intro title on the floor at the bottom of the overview captures (intro overlay fading as the capture ran), seen in two of the five overview shots.
