# living-enterprise — R3-2 slice `final-look` done (second art-director review, owner: best on the current mesh)

> Brief: scratchpad `kiro/brief-final.md`. Date: 2026-11-09, 03:14–05:40. Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`, Chromium 156.0.8078.4; the global setup passed on every run.
> I was the only worker. No other test or build ran during my browser runs; the Orca app and the Vite dev server were up. No git write of any kind. Every browser run went through `e2e-lock.sh`.
> Images were read only through sub-agents, and only 1440×900 captures.

## Exit gate (final code, real numbers)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors (e2e included) |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` (whole suite) | **178 files / 2663 tests passed** (start of slice: 177 / 2650) |
| e2e `look, scene, floors, budget, flicker, intro, led-figures` (one locked run) | **45/45 in 15.9 min** |
| e2e `look, scene` again after the last follow-camera change | **25/25 in 5.5 min** |
| `e2e/intro.spec` first test "first frame within 1 s" | **815 ms** (was 1306 ms); longest frame gap while moving **42.0 ms, 0 gaps over 50 ms in 2662 frames**; tour 43.6 s |
| Landing (intro-2 Request 4) | 08-overview, 09-landed (+0.25 s) and 10-settled (+3 s) all at camera (-7.5, 12.25, 7.5): no pop (was an 81 cm jump) |
| `e2e/budget.spec` | 2/2, **Smooth default view 60.1 fps** (quiet machine, as above) |
| `e2e/flicker.spec` | 10/10. Light only, worst cell: WCAG ≤ 2/s, 0 cells > 3. With people (not gated): auto overview WCAG 4/s in 1 cell (was ≤ 3/s; the people are now larger in the default view), smooth 3/s |
| `e2e/led-figures.spec` coverage at the default camera (best / median px) | online 793 / 181 · processing 614 / 186 · resting 260 · approval 799 · **error 199** (led-2: 453/125 · 469/126 · 183 · 473 · 28) |
| `e2e/look.spec` "no banding" | close 106/164 047 · mid 347/155 360 · far 28/63 173 skipped px, all < 0.4 % |
| `e2e/scene.spec` hero size | hero figures 127–219 px (was 94–147) |
| fps-probe, `npm run build`, other e2e specs | not checked |

## Result per item

| # | Item | State |
|---|---|---|
| 1 | Overview and follow composition | **Overview: done** (ceiling 33 % → 16 %, hero group centred, people 127–219 px). **Follow: better on the worker beat, still short on the long handoff** (see Left). |
| 2 | Status at mid and far; zone floors | **done**: lines ≥ 5 px far off, a dark channel round every line, saturated far colour, pulse floor 0.55; no floor covering in a status hue (test) |
| 3 | Progress bar | **done**: brighter fill, opaque dark track with a light rim, 42×6.5 px minimum, 1–8 px over the hair |
| 4 | Jacket | **better, mesh-limited**: looser tailoring, softer deltoid, collar body, woven lanyard ribbon with shading and shadow, graphite logo plate |
| 5 | Variety | **done**: per-person head yaw/pitch/roll, 120 hair styles by id; **and** a found bug fixed: at the desk every head looked 17° up (38° when done) |
| 6 | Walk, floor-1 sun, pools and glow, rail label, floor-2 | **done** except the floor-2 bottom-right crop (unclear object, see Left) |
| 7 | AI panel | **already done by the surface slice; verified**: the panel is `WatchCard` (`src/ui/watch/index.tsx` + `src/ui/watch/ProposalCard.tsx`), hidden by default (`cards.watch` false), one entry in the header's "Thêm" menu. A DOM probe at the default view with the hero mission running found no panel over the stage. No change. |
| 8 | DW at mid distance in follow and tour | **done**, unit-tested |
| A | First frame < 1 s | **done**: 815 ms, no regression in smoothness |
| B | Office-life away source | **done** |
| C | Polish Requests 1–4 | **done** (C4 explained, below) |

### 1. Overview (`engine/presets.ts`, `scene/defaultFrame.test.ts`, `scene/podBanner.test.ts`, `e2e/scene.spec.ts`, `building/plan.ts`)

- A grid search (scratch, deleted) ran every `defaultFrame.test` check at 1440×900 and 1280×720 and ranked poses by ceiling share, bare floor in the lower third and hero size.
  - **Within the old checks the best was ceiling 24 %, people 96–143 px**. Two checks bound it: every floor-2 pod's 340×64 banner placed, and pitch < 12°. Closer poses also met the old 150 px cap.
- **Design-bar changes (need the owner's yes, Request 1):**
  - `HERO_PODS` = the Operations Director's pod (the hero mission's team and approver), backdrop `h_ams_orders`. Two middle pods put an empty aisle in the centre.
  - `DEFAULT_FRAME_MAX_FIGURE_PX` 150 → 220. Two independent reviews measured the reference's largest seated figure at 175–210 px.
  - New `DEFAULT_FRAME_PITCH_MAX_DEG` = 16 (was a literal 12 in the test).
  - Banners: the hero and backdrop pods' must be placed; the floor's other pods keep "part of the rug in frame". Same premise in `podBanner.test` and the three `scene.spec` banner checks.
- Pose `[-7.5, Y+3.05, 7.5] → [-4, Y, -4]` (3.05 m eye, 14° down). Ceiling 16 %, the hero figures 127–219 px (median 156), every other check unchanged. The left partition of floor 2 was removed (it filled the lower left).
- The intro still ends on the preset with no cut (`tour.test`, `introPath.test`, e2e 08/09/10).

### 1/8. Follow camera and tour (`followCamera.ts`, `anchors.ts`, `cameraShots.ts`, `intro/tour.ts`)

- Two-shots from a 2.45 m eye aimed at 1.05 m (was 2.1 / 1.2). Handoffs `min(2.9, 2.45 + 0.04·len)`, aimed at 1.25 m, or 0.95 m over a long line.
- **Room dressing in the foreground** (`foregroundClear(…, dressing)`): no fixture or plant nearer than the nearest subject less 1 m, within 8 m, in the lower 45 % of the frame. It is a first-choice tier in `pairShot`; the old rules follow.
- **Long lines (> 9 m), follow camera only**: of every aim (±0.4 of the line) and spot, the subject at about 6 m and near the frame's middle.
- **Digital workers at mid distance** (`DW_MID_M` 4.5 m):
  - `midPose` replaces the face close-up for a DW in `closeupOf` (the close-up preset and the mobilising sweep);
  - a standing DW is shot from 4.85 m;
  - `frontShot` stands ≥ 4.7 m off a DW;
  - a team two-shot that comes nearer than 4.5 m to its DW falls back to the mid shot;
  - the tour uses the same shots.
- The tour keeps its planned spots (`handoffShot(…, dressing = false)`): with the dressing tier on, `m_hr` ran 54.7 s against the 50 s cap.

### 2. LEDs (`figureShaderLed.ts`, `figureShaderDw.ts`) and floors (`building/zones.ts`, `PodMarkers.tsx`)

- `LED_MIN_PX` 3.5 → 5.
- New `ledSurround`: a dark channel `LED_SURROUND_M` 2.5 mm each side near by and `LED_SURROUND_PX` 1.5 px far off, at `LED_SURROUND_DARK` 0.9.
- Far off the whiter core and the spill give way: `LED_FAR_CORE` 0.25, `LED_FAR_HALO` 0.4.
- `LED_FAR_MIN_LUM` 0.5 → 0.4: lifted further, the blue went pale.
- `PULSE_FLOOR` 0.42 → 0.55.
- Peak luminance stays under the bloom test.
- Zone rugs near a status hue are tinted greys, HSL saturation ≤ 0.08: café, project, lounge, showroom, hub, boardroom and library. Pod rug base `#7c7890` → `#817d8c`. Test: `zones.test` "wears no status hue", red when a covering within 30° of a status hue is more saturated.

### 3. Progress bar (`progressBar/progressBar.ts`, `progressBarMaterial.ts`)

- `BAR_PEAK` 1, plus `FILL_WHITE` 0.22 (`barFillColor`, luminance 0.45, hue 200–230°).
- Track alpha 0.96, `RIM_LIGHT` 0.32, `UNKNOWN_BASE` 0.5.
- Size 42×6.5 to 64×8 px, `BAR_H_M` 2.6 cm, gap 2 cm held at 1–8 px.

### 4/5. Figures (`figureLook.ts`, `figureShaderDw.ts`, `humanRig.ts`, `humanRigParts.ts`)

- **Tailoring:**
  - upper arm 0.72 → 0.8, forearm 0.8 → 0.86, shoulder 0.76 → 0.82, spine x 0.9 → 0.95 and z 0.82 → 0.9;
  - deltoid taper 0.12 over 3 cm → 0.18 over 5 cm;
  - seam smoothing radius 0.05 → 0.06;
  - collar body: the neck stands out up to 11 mm round the collar's height.
- **Lanyard:** a 12 mm ribbon, lit along one edge and darker along the other, with a centre weave and a soft cast shadow, running up over the collar.
- **Logo plate:** the jacket's graphite with a fine bevel near by; far off it melts into the cloth.
- **Head bias** (`headBiasOf`): FNV hash of the id, yaw ±0.18, pitch ±0.07, roll ±0.07 rad, at plain desk work only; never on the FAILED chin rest.
- **Hair** (`hairStyleOf`): parting [-1, -0.5, 0.5, 1], five volumes and three fringes, each from its own bits of the hash.
- **Found and fixed:** measured on the real rig, every seated head looked 17° up from level, and 38° when COMPLETED. The review saw "heads craned back, a stretched neck".
  - `DESK_HEAD_LEVEL` 0.4 at plain desk work; COMPLETED head pitch −0.05 → 0.12.
  - Now 6° down while working and 6° up when done; FAILED is unchanged at 0.5°.
  - The rig's reaction and standing tests stay green.

### 6. The rest

- **Walk** (`walk/path.ts` `talkPitch`, `walk/session.ts`): arrived, the colleague's head sits 0.13 rad over the centre of the view. The prompt under the reticle reads on their chest and desk. The final review: "head not clipped, the prompts on the chest and shoulder, not the face". `session.test` checks it.
- **Floor-1 sun:** slab roughness 0.42 → 0.62 (`building/Slab.tsx`). The review: no longer blown out. The sun is unchanged (pinned to `daylight.ts`).
- **Pools, glare and markers:**
  - Desk pools are one warm white (`POOL_HEX`) at ≤ 0.2; FAILED is no longer the strongest pool.
  - Screens stay under bloom, WORKING 2.1 → 1.3.
  - The AI holo panel gain 1.6 → 1.0; the follow pool 0.7 → 0.45 (focus 0.42 → 0.3).
  - Tests in `WorkstationScreens.test`.
- **Left rail:** `NameplateStage.HEAD_CLEAR_PX` 12. A head within 12 px of the floating UI gets no tag, the same margin the cameras keep a subject inside (`cameraShots.TAG_SIDE_PX`, now exported, parity-tested).
- **Lobby bubbles** (intro-2 Request 3): `LobbyVisitors` says nothing while the intro plays.

### A. First frame (`figureGate.ts` new, `Workstation.tsx`, `CinematicIntro.tsx`, `PersonFigure.tsx`, `intro/warmup.ts`)

- The people are built once the tour's first picture, the tower from 275 m, is on screen. `CinematicIntro` opens the gate on the frame it notes `firstFrameAt`; the intro ending (done, skip, reduced motion) opens it too.
- A stand-in waiting for its rigged figure counts as loading. The model's HEAD probe is tracked by three's loading manager, and `figuresPending()` is read by `warmup.settled`.
- Without this, React's reveal of suspended content came after the warm-up, as a 177 ms hitch at 0.16 s of the tour (probe: rigged figures arriving after `warmAt`). With it they arrive before the warm-up: 0 gaps over 50 ms.

### B. Office-life away source (`officeLife/index.ts`, `OfficeLifeLayer.tsx`)

- `awayOnOfficeLife(scheduleOf)` is the surface handoff's function. The schedule lookup is passed in, so the module does not import `encounters.ts` back.
- It is registered on mount and removed on unmount.
- The import guard in `officeLife.test` "only the scene's poses import it" stays green: no new importer.

### C. Polish Requests

1. **`pulse: null`** is dropped.
2. **Monitor height:** `WORKSTATION.screen.y` 1.12 → 1.06.
   - Dependants checked by grep: `monitorStand`, screens, holo strips, packet anchors (`workerAnchor.screen`), `progressBar.behindOwnMonitor`, the clearance comment. All tests are green.
   - One unit case changed: `progressBar.test` "hidden by its own monitor". An eye at 1.25 m now sees the head over the lower screen; the hidden case is now a sight line through the screen.
3. **Office-life away source:** done at its cause (B).
4. **Faint title:** not a 3D leftover.
   - It is the intro's "done" title card (`ui/IntroOverlay.tsx`, `intro-title-card`), which holds 3.5 s and fades for 0.8 s at `bottom-[16%]`.
   - The look spec shot inside that window. `e2e/look.spec.ts` now waits for the card to be hidden, as `scene.spec` and `led-figures` already did.
   - The final review saw no overlaid title.

## Captures: `tmp/le-final/` (1440×900, Metal)

- `look/` (overview, floor-0/1/2, follow)
- `rings/` (default, follow, walk, selected-closeup, manifest)
- `led/` (every status close / mid / far, front and back; coverage; overviews; manifest)
- `intro/` (01–10)

The capture paths in `e2e/{look,led-figures,scene,intro}.spec.ts` now point here.

**Final independent review against `01`, `04` and `09` (sub-agent):** conditional pass. 10 of 14 are "not worse than the bar".

- **Overview:** yes ("fewer labels, larger people, a clear centre pod", ceiling 15 %).
- **rings/follow:** yes (people about 300 px, ceiling 6 %).
- **Walk:** yes.
- **Floors 0/1/2:** yes.
- **intro/08:** yes.
- **LED processing-mid and error-mid:** yes.
- **No:**
  - `look/follow`: the long cross-floor handoff. About 30 % ceiling, empty café tables in the foreground, the nearest worker cut at the right edge.
  - `approval-mid-front`: yellow is weak on the silver.
  - `processing-far-front`: blue is marginal at about 50 px.
  - `online-close-front`: no visible dark channel close up; the lanyard still reads flat.

## What stays limited by the mesh (shared `worker.glb`, 8,546 vertices)

- **Face:** a few hundred head vertices in 4–5 cm rings; eyes and mouth are painted. Close up it reads as a well-made stylised colleague, not a photoreal one. The cameras now keep 4.5 m or more from a digital worker.
- **Hair:** a procedural shell; its outline is smooth and reads as a cap at range. Styles now vary, but the silhouette family is the same.
- **Jacket:** every figure shares one body mesh. The jacket cannot stand off the body at the hem or hang open, and the shoulder keeps the mesh's own cap shape. Tailoring only moves vertices; the review still sees "close-fitting, rounded caps".
- **Lanyard and logo:** painted, with no geometry. Even shaded as a ribbon, the lanyard reads flat close up.
- **Hands:** separate, thick fingers; at close range they read long (walk capture).

## Files changed (this slice)

| File | Change |
|---|---|
| `src/engine/presets.ts` | default pose; `HERO_PODS` / `HERO_BACKDROP_PODS`; `DEFAULT_FRAME_MAX_FIGURE_PX` 220; new `DEFAULT_FRAME_PITCH_MAX_DEG` |
| `src/scene/defaultFrame.test.ts`, `podBanner.test.ts` | pitch from the constant; banners of the hero group and backdrop; in-frame pods only for the size check |
| `src/scene/building/plan.ts` | left floor-2 partition removed |
| `src/scene/followCamera.ts`, `followCamera.test.ts` | two-shot heights, dressing tier, long lines, DW mid distance; new describe "a camera that dwells on a digital worker stays at mid distance" |
| `src/scene/anchors.ts` | `screen.y` 1.06; `DW_MID_M`, `midPose`; `standingFacePose(…, dist)` with more angles |
| `src/scene/cameraShots.ts` | `closeupOf` for a DW at mid distance; `TAG_SIDE_PX` exported |
| `src/scene/intro/tour.ts`, `intro/clearance.ts`, `intro/warmup.ts` | `handoffShot(…, false)`; comment; waits for stand-ins |
| `src/scene/figureGate.ts`, `figureGate.test.ts` | **new** |
| `src/scene/Workstation.tsx`, `CinematicIntro.tsx`, `PersonFigure.tsx` | people behind the gate; gate opened on the first frame; stand-ins counted, probe tracked |
| `src/scene/CameraRig.tsx` | controls synced to the intro's last frame on mount |
| `src/scene/life/LobbyVisitors.tsx` | no bubble while the intro plays |
| `src/scene/figureShaderLed.ts`, `figureShaderLed.test.ts`, `figureShaderDw.ts` | LED width, channel, far colour, pulse floor; lanyard ribbon, logo plate; 3 new tests |
| `src/scene/figureLook.ts` | tailoring, collar body, deltoid, hair styles |
| `src/scene/humanRig.ts`, `humanRigParts.ts` | head bias, desk head level, COMPLETED head |
| `src/scene/building/zones.ts`, `zones.test.ts`, `PodMarkers.tsx` | rug colours; `RUG_NEAR_STATUS_SAT`, `RUG_STATUS_HUE_DEG`; test |
| `src/scene/progressBar/progressBar.ts`, `progressBarMaterial.ts`, `progressBar.test.ts` | size, gap, fill, track, rim; monitor case; 2 new tests |
| `src/scene/WorkstationScreens.tsx`, `WorkstationScreens.test.ts`, `HoloStatus.tsx`, `softPool.ts`, `building/Slab.tsx` | calm screens, neutral pools, panel gain, pool strength, stone roughness; 2 new tests |
| `src/scene/NameplateStage.ts`, `NameplateStage.test.ts` | `HEAD_CLEAR_PX` |
| `src/scene/walk/path.ts`, `walk/session.ts`, `walk/session.test.ts` | `talkPitch`, arrival pitch |
| `src/scene/officeLife/index.ts`, `officeLife/OfficeLifeLayer.tsx` | away source |
| `src/scene/WorkerAvatar.tsx` | `pulse: null` dropped |
| `e2e/look.spec.ts`, `led-figures.spec.ts`, `scene.spec.ts`, `intro.spec.ts` | captures to `tmp/le-final/`; wait for the title card; banner premise |

Scratch files used and deleted:

- `src/scene/zz/**`: the frame search, pod/mission dumps and rig head measurement.
- `e2e/zz_final_probe{,2}.spec.ts`

## Contracts

```ts
// engine/presets.ts
HERO_PODS = ["h_ops_director"]; HERO_BACKDROP_PODS = ["h_ams_orders"]
DEFAULT_FRAME_MAX_FIGURE_PX = 220; DEFAULT_FRAME_PITCH_MAX_DEG = 16   // new
// scene/anchors.ts
DW_MID_M = 4.5; midPose(worker, boxes, look?): Pose; standingFacePose(x, z, yaw, boxes, dist = 2.3)
// scene/followCamera.ts
foregroundClear(pose, boxes, lens, subjects, base, dressing = false)
handoffShot(from, to, boxes, lens, s?, dressing = true)   // the tour passes false
// scene/cameraShots.ts
export TAG_SIDE_PX = 12
// scene/figureGate.ts (new)
openFigureGate(); useFigureGate(): boolean; figurePending(±1); figuresPending(): number
// scene/officeLife/index.ts
awayOnOfficeLife(scheduleOf: (s) => Schedule | null): AwaySource
// scene/walk/path.ts
TALK_HEAD_OVER_CENTRE_RAD = 0.13; talkPitch(desk, x, z, eyeY): number
// scene/humanRigParts.ts
headBiasOf(id): { yaw; pitch; roll }; HEAD_BIAS_MAX; Figure.headBias
// scene/figureShaderLed.ts
LED_SURROUND_M, LED_SURROUND_PX, LED_SURROUND_DARK, LED_FAR_CORE, LED_FAR_HALO; GLSL ledSurround(d, hw, px, cap)
// scene/progressBar/progressBarMaterial.ts
barFillColor(); FILL_WHITE
// scene/WorkstationScreens.tsx
export POOL, POOL_HEX
// scene/NameplateStage.ts
HEAD_CLEAR_PX = 12
// scene/building/zones.ts
RUG_NEAR_STATUS_SAT = 0.08; RUG_STATUS_HUE_DEG = 30
```

## G4.1 record

- **Location:**
  - scene camera tier: `presets`, `followCamera`, `anchors`, `cameraShots`, `CameraRig`, `walk/`;
  - figure tier: `figureLook`, `figureShader*`, `humanRig*`;
  - building and floor dressing: `zones`, `plan`, `Slab`, `PodMarkers`, `WorkstationScreens`, `HoloStatus`, `softPool`;
  - markers: `progressBar`, `NameplateStage`;
  - intro and warm-up: `figureGate`, `CinematicIntro`, `warmup`, `PersonFigure`, `Workstation`;
  - office life.
- **Canonical paths kept:**
  - the shots stay `pairShot`, `frontShot`, `teamShot` and `closeupOf`, shared by the follow camera and the tour;
  - one warm-up settle rule (`warmup.settled`);
  - one bubble rule (`speechOf`'s intro silence, now honoured by `LobbyVisitors` too);
  - one away source (`engine/ambientAway`);
  - one LED GLSL (`LED_GLSL`);
  - `PRESET_POSE` read by the intro's `OVERVIEW_KEY`.
- **Templates:**
  - `defaultFrame.test`'s geometric checks, used for the search;
  - `figureShaderLed.test`'s pure-rule tests;
  - `humanRigReactions.test`'s real-rig setup (the head measurement);
  - `displayLayers.test`'s `renderHook` style for the gate.

## Left

- **`look/follow`** is the long cross-floor hero handoff (`w_coordinator` → `w_export`, 15 m). It is still below `04`: about 30 % ceiling, empty tables in the foreground, the nearest worker cut at the right edge.
  - The unit-level pick places the receiver at 6 m, near the middle (head at x 555 of 1440), but the capture does not show that. I did not find out why within this slice; the camera's lean towards the packet (`CameraRigPacket`) is the first suspect.
  - The docked-receiver beat (`rings/follow`) meets the bar.
- **LED:** yellow is weak at mid on the silver jacket and blue marginal at far off (about 50 px figures). The dark channel is not visible close up, where by design it is 2.5 mm. More would need either a darker jacket (the owner's "silver-grey" sheet) or wider channels.
- **Overview:** the hero pod's monitors still face the camera and hide most faces (layout). The lower third is the hero pod's front desk and some bare floor.
- **Floor-0:** the right hub's meeting-room heads sit at the right edge (x 1404–1452, y 249–270, measured from the plan).
- **Floor-2:** an object (a head or a stool top) is cut at the bottom right (1120–1190, 865–900). Not identified.
- **Floor-0:** a speech bubble is cut at the left edge (0–147, 250–300); seen in the final review.
- **Approval mid capture:** the pillar draws as a see-through ghost (occluder fade).
- **Ask flight:** the flight to Finance lands in one frame on the M2 (surface Request 4, `CameraRig`). Not done.
- **Surface Request 2:** `openFromMore` into `e2e/helpers/shell.ts`. Not visual; not done.
- **fps:** the fps-probe was not run.

## Requests to orchestrator

1. **Owner yes on the design-bar changes:**
   - the default view's hero group is one pod (`HERO_PODS`);
   - the hero size cap 150 → 220 px (the reference measured 175–210);
   - down-look ≤ 16°;
   - banners required for the hero group and backdrop only.

   The brief's "people at least as large as the reference, a clear hero group" could not be met under the old ones (best: 24 % ceiling, 96–143 px).
2. **Long-handoff follow shot:** an owner call between a closer, unbalanced two-shot (receiver large, sender small) and following the receiver only for lines over about 9 m. The latter would relax KINDS' "packet in frame" rule (`followCamera.test`).
3. **Hero pod layout:** turn the Operations Director's pod (or its front row) so the default camera sees faces past the monitors. This is a `demo/layout.ts` change, not my file.
4. **`ui/walk` (not mine):** the walk dock (470–970, 725–890) covers an arrived colleague's lap. The camera now keeps the face and chest clear; moving the dock lower or making it narrower would clear the torso.
5. **Flicker gate policy:** with the larger people in the default view, the not-gated "with people" recording reads WCAG 4/s in one cell (auto overview). Light only stays ≤ 2/s.
6. **Photoreal close-ups** still need another model (face geometry, hair cards, garment mesh). Restated so the limit stays visible.
