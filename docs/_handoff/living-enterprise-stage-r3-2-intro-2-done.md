# living-enterprise — R3-2 slice `intro-2` done (one review round on the intro)

> Brief: `brief-intro2.md` (seven fixes after the showcase render and the INTRO handoff's Requests).
> Date: 2026-11-09 · Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`, Chromium 156 · No git writes.
> Images were read only through sub-agents. Every capture is 1440×900.

## Status

| Gate | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` on my files | 9 files / 62 tests passed: `intro/tour.test` 14, `intro/spline.test` 10, `intro/routes.test` 2 (new), `introPath.test` 9, `followCamera.test` 6, `building/batch.test` 1 (new), `packets/speech.test` 1 (new), `IntroOverlay.test` 9, `codeHealth.test` 10 |
| `npx vitest run` on my files plus their dependants (`building/**`, `packets/**`, `ambientCamera`) | 28 files / 236 tests passed |
| `npx vitest run` (whole suite, once, mid-slice) | 178 / 179 files, 2643 / 2644 tests. The one red is `officeLife.test` "only the scene's poses import it": `App.tsx` now imports office life. That is another worker's file. |
| `e2e/intro.spec.ts` through the lock (final run) | **4/5.** Red: "first frame within 1 s", **1306 ms** (was 2.02–2.32 s). See item 4. |
| Longest frame gap while moving (final run) | **46.9 ms, 0 gaps over 50 ms in 2952 frames**, tour 48.5 s. A quiet earlier run gave 40.0 ms, 0 over 50 ms. One run while another worker's Playwright was on the GPU had 16 gaps of 82–151 ms on the tower approach; a profiled rerun found none. |
| fps probe, other e2e specs | not checked |

Final run: first frame 1357 ms in the play-through and 1306 ms in its own test. Warm-up 1321 ms. Clock cues: start 7.30 s, seek 25.79 s, seek 32.40 s.

Earlier run: in one full run, "Skip, early or late" stayed at elapsed 0 after the header Replay. The test passed alone right after and in the final full run. Not reproduced.

## The seven fixes

### 1. Camera dive: fixed at the blend tier, with a test over every plan

**Reproduced.** In m_today the pitch fell from 0° at 15.5 s to **−44.8° at 17.4 s** and was back to −15.7° at 19.5 s, the glide's down-look. Other missions went to −27…−36°.

**Root cause.** `ways.slerpDir` was a great-circle blend. The glide's look keys are all near level, but `calmAim` blends a key towards its neighbours. Here the neighbours were nearly opposite and both lowered a little: the glide doubled back at its passing point, from heading −z to +z. The great circle between two such directions runs through the nadir, so the blend looked straight down at the carpet.

**Fix:**
- **`slerpDir` is now a camera operator's blend.** Heading (yaw) the short way round, tilt (pitch) in step. A blend's tilt always lies between its ends' tilts and the horizon stays level.
- **The glide never doubles back.** `glideCorners` takes the best passing point whose route turns at most 95° there (`PASS_TURN_MAX`), trying up to 12. The old one ran into a pocket between desks and out the same aisle.
- **The view's turn keeps its calm pace even when the tour hurries.** `moveSeconds(…, hurry)` speeds up the travel only. `TURN_RAD_PER_S` is now 40°/s mean, which peaks at 60°/s under the ease.
- **The glide's final turn onto the first frame starts early enough** for its angle (`END_BLEND`).

The last two were needed once the approval frame moved to the approver's front: the transit into it turned 144° in 2.5 s, 87°/s.

**Test (`tour.test` "moves on one C2 track, calm…", every mission, the other-people mission and Live):**
- pitch stays within −20° … +10° every 0.02 s;
- indoors, the centre of the frame meets the camera's own floor no nearer than 6 m;
- outdoors, the centre ray goes through the tower.

Pan and jolt failures now name their time and beat.

**Mutation check.** The old blend plus no turn limit fails all 6 camera tests.

**Now:**
- pitch −12.8° … +1.3° over all plans;
- the nearest centre-on-floor point indoors is 8.8 m;
- pan under 65°/s;
- largest indoor jolt 48.2 m/s², at the rise's top in m_finance.

### 2. Approval: the approver is the subject, seen deciding

`followCamera.approvalShot` now frames the approver first with `frontShot`, where they are at the decision (`liveAnchor`):
- a mid shot from three-quarter front: 30–64° off their facing, 2.9–3.8 m from the head, eye height 1.75 m, looking at face and hands;
- readable in the safe area, unhidden, not behind their own monitor;
- the asking colleague in frame when a spot allows it;
- a clear foreground first.

The old two-shot remains the fallback. The intro and the follow camera share it, since both call `approvalShot`.

**Test (`tour.test`).** At the tour second the store's clock reaches the decision, the approver is:
- inside the letterbox's safe area;
- unhidden;
- not behind their monitor;
- nearer than 4.2 m;
- at most 70° off their facing.

**Mutation check.** The old shot fails at 4.55 m (m_finance was 101° off the facing).

**Captured** `05-approval`, taken as the clock reaches the decision. The sub-agent saw "a seated person in a mustard jacket … three-quarter view facing … ~280 px head to keyboard". A digital worker in uniform sits behind her. Her own desk takes ~40 % of the lower third and the next desk ~25 %.

### 3. Result: the value large, the foreground clear

- **Foreground (`followCamera.foregroundClear`, exported).** A pose fails when any obstacle within 3 m of the lens shows in the lower third of the picture:
  - the plan boxes the shots steer round, sampled at foot, desk and counter height;
  - the floor's tall things (`intro/clearance.tallBoxesOn`: booths, shelves, columns, lift, back room), sampled up to 2.3 m;
  - excluded: the subjects' own desks and anything over the atrium void.
- **Where it applies:**
  - `pairShot`, so `handoffShot` and `teamShot` with a lead, tries foreground-clear spots first;
  - `teamShot` alone falls back to `frontShot` when its plain `workPose` fails the check;
  - `frontShot` requires a clear foreground first.
- **Tests:**
  - `followCamera.test`: a counter across the view 2.7 m in front of each same-floor handoff shot moves the shot. The counter's top, projected with a real THREE camera, is then outside the lower third. With the check off: 51 violations.
  - `tour.test`: every story shot's from and to poses pass.
- **Value (`IntroOverlay.captions.captionLine`, new; replaces `captionText`).** The result caption carries its figure, the value from `missionEconomy`, set at 30 px, semibold, primary ink, tabular, in the bar (`intro-caption-figure`). The rest of the words keep their style.
- **Test (`IntroOverlay.test`).** The figure equals `fmt.usd(value)`, and before + figure + after is the caption.
- **Captured `06-result`.** Sub-agent: "about 90 % is bare floor … nothing is close to the camera"; "$680 about 25–28 px, roughly twice the height of the surrounding caption text". Before: a cabinet, a booth and a plant covered 70–75 % of the lower third.

### 4. First frame: 2.1 s → 1.31 s, still over the 1 s bar

**Attempt (my tier: `building/batch.ts`).**
- `Batch` used to copy every part to its own unindexed geometry, then call `mergeGeometries`. It now records the parts and writes each finish's merge straight into typed arrays.
- Each part's source keeps its own index, so the output is indexed and has 25–30 % fewer vertices.
- Positions are placed by the matrix and normals by the normal matrix; uvs and colour are copied.
- A scratch comparison over 9 real batches (interiors of floors 0 and 2-cut, storeys 1 full, 0 shell, 2-cut) found the unrolled triangles, normals, uvs and colours identical to the old merge (|Δ| < 1e-4; 168 attribute checks). `batch.test` keeps a small version of that check.

| | Before | After |
|---|---|---|
| All 5 interior variants, node, warm | ~540 ms | 92 ms |
| `FloorInterior` in the browser profile | ~940 ms | 175 ms |
| First frame after the canvas (e2e) | 2.02–2.32 s | **1.31–1.42 s** |

**What is left (browser CPU profile, dev server, first frame at 1458 ms; not my files):**
- The first canvas commit is one 930 ms long task:
  - `WorkerAvatar` 520 ms (`avatarSkin` 393, `avatarGeometry.bake` 346, `SphereGeometry` 130, three `clone` 282);
  - `poseNow` → `lifePose` 109–124 ms;
  - interiors 175 ms;
  - `jsxDEV` 224 ms self (React dev only).
- The first draw is a 430 ms long task: program compiles, `onFirstUse` 221 ms, `setProgram` 270 ms.
- Deferring the figures behind the opening tower would bring the commit to about 410 ms. Fewer programs to compile would follow. That would likely put the first frame under 1 s. Requests 1 and 2.
- I did not lower the bar, change what "first frame" means, or move work before the canvas.

### 5. No scene speech while the intro plays

- **Which component.** I took **`src/scene/packets/speech.ts` `speechOf`** as "the speech bubble component". It is the one answer every bubble reader asks: `Nameplate.tsx` draws the bubble, `NameplateProjector.tsx` lays it out, and `progressBar/ProgressBars.tsx` steps aside for it.
- **Change.** It now returns null while `intro !== "done"`; `handoffSpeech` is unchanged.
- **Tests:**
  - `packets/speech.test` (new): null for "pending" and "playing", the line back once "done";
  - `e2e/intro.spec`: the play-through samples every 400 ms and asserts no `speech-*` bubble; it passes.
- **Not covered: lobby visitors' bubbles.** `life/LobbyVisitors.tsx` draws its own drei `<Html>` bubbles and does not go through `speechOf`. The e2e logs them in the DOM at 18.0–22.5 s, while the camera is on floor 2. The captures show none on screen. Request 3.

### 6. The swerve round someone by the way: wider corridor, one gentle bend

- **Wider corridor.** `cameraBlocked(p, world, margin, peopleMargin)` is new. The tour plans with 0.25 m from things and **0.55 m more from people** (`PEOPLE_CORRIDOR_M`): about a metre round a body.
- **Gentle bend (`routes.swerve`).** When a straight way is blocked over a short stretch, it is passed with **one** bend:
  - an offset of 0.5–2 m off the middle of the blocked stretch;
  - at most 35° in total and at most 1.5 m longer than the line;
  - this is tried before the walking grid.
  - The grid does not know people. Before, it either returned the straight line through the corridor or a route round desks with sharp corners.
- **Reproduction.** I could not reproduce the 60.11 m/s² on today's tree: every plan was ≤ 49.4 m/s², and office-life seed variants did not change it. So the reproduction is synthetic, in `intro/routes.test` (new). On the real floor-2 plan, an 8 m open aisle with a person standing 0.7 m off it:
  - the way bends once;
  - the camera stays more than 0.9 m from the body and is never blocked;
  - sideways acceleration stays under 12 m/s²;
  - with nobody there, the way stays the straight line.
- **Mutation check.** Without the swerve, the way stays straight through the corridor and the test is red.
- **Limit.** 60 m/s² is unchanged; the tours now peak at 48.2.

### 7. Landing: a real pop, in the rig's hand-over (not my file)

Recorded frame by frame:
- the tour lands at rest exactly on `PRESET_POSE["executive-overview"]` (2.25, 11.8, 11.75), pitch −5.49°, fov 48;
- **the first frame after "done"** (after a ~200 ms long frame) jumps **81 cm** to (2.45, 12.66, 12.09) and pitches to **−36.3°**, looking down at the floor;
- it then eases back over ~2.5 s.

**Cause.** `CameraRig` mounts at "done" (Office3D swaps `CinematicIntro` for `CameraRig`). camera-controls starts with its own target at the origin, and the landing `setCameraPreset("executive-overview")` transitions from that state.

**Captures.** `08-overview` is the tour's last frame, held. `09-landed` is 0.25 s after it: "pitched strongly down; floor tiles fill the centre … no ceiling, windows, skyline or TV". `10-settled` is 3 s after, back to 08's framing.

**Floors to shell.** 08 → 10 shows no lighting or shadow change and nothing appears or disappears. No lower floor is visible from this pose. Request 4.

## Captures: `tmp/le-intro2/` (1440×900, Metal)

| File | What it is |
|---|---|
| `01-tower` | the held first frame |
| `02-lobby` | the lobby |
| `03-glide` | the glide |
| `04-work-arrives` | the work arriving |
| `05-approval` | at the decision |
| `06-result` | once the value shows |
| `07-section` | the section of all floors |
| `08-overview` | the tour's last frame, held |
| `09-landed` | +0.25 s after the tour ends |
| `10-settled` | +3 s after the tour ends |

Every beat passed `__le_floorCheck` with 0 violations. The e2e prints each capture's camera pose.

Sub-agent notes to check against:
- **02:** the stair is on the left, and a lounge sits lower right (~45 % of the lower third).
- **03:** level, 6 people.
- **04:** a whiteboard sits in the left foreground, beyond 3 m.
- **07:** the cut-away of all three floors, with the large "$680".

## Files

| File | Change |
|---|---|
| `src/scene/intro/ways.ts` | `slerpDir` blends yaw and pitch; `TURN_RAD_PER_S` 40°/s; `moveSeconds(…, hurry)` |
| `src/scene/intro/tour.ts` | `passingPoints` and `glideCorners` (no doubling back); `END_BLEND`; `PEOPLE_CORRIDOR_M` in `clearAt` |
| `src/scene/intro/routes.ts` | `swerve` before the walking grid |
| `src/scene/intro/clearance.ts` | `cameraBlocked` gains `peopleMargin`; new `tallBoxesOn` (the one list `furnitureOf` and the foreground check use) |
| `src/scene/followCamera.ts` | `frontShot`, `foregroundClear` (exported), foreground-first `pairShot`, `approvalShot` and `teamShot` as above |
| `src/scene/building/batch.ts` | direct merge into typed arrays, indexed output |
| `src/scene/packets/speech.ts` | `speechOf` is silent until the intro is done (the speech bubble component of this slice) |
| `src/ui/IntroOverlay.captions.ts` | `captionLine` with `figure` (replaces `captionText`) |
| `src/ui/IntroOverlay.tsx` | renders the figure large |
| `src/scene/intro/tour.test.ts` | pitch and centre-of-frame check, approval framing, foreground of every moment, located pan and jolt |
| `src/scene/followCamera.test.ts` | counter-in-foreground case |
| `src/ui/IntroOverlay.test.tsx` | the value as the result's figure |
| `src/scene/intro/routes.test.ts`, `src/scene/building/batch.test.ts`, `src/scene/packets/speech.test.ts` | new |
| `e2e/intro.spec.ts` | captures to `tmp/le-intro2/` at the decision, the value and the landing (held last frame, +0.25 s, +3 s); asserts no speech bubble during the tour |

Not touched: `CinematicIntro.tsx`, `introPath.ts`, `IntroExterior.tsx`, `building/floorInterior.ts`, `IntroOverlay.messages.ts` (no new copy).

Scratch files used and deleted: `src/scene/intro/zz_intro{2,3,4,5}.scratch.test.ts`, `e2e/zz_intro2_probe{,2,3}.spec.ts`.

## G4.1 record

- **Location.** The intro planner tier (`intro/**`) and the shared shot tier (`followCamera`), which the follow camera also reads. Building geometry tier (`batch`). One speech rule (`packets/speech.ts`).
- **Canonical paths kept:**
  - shots via `approvalShot`, `handoffShot`, `teamShot`;
  - clearance via `cameraBlocked`;
  - one tall-things list (`tallBoxesOn`, now read by `furnitureOf` too);
  - one bubble rule (`speechOf`);
  - one batch merge.
- **Templates followed:**
  - `followCamera.test`'s real-THREE projection;
  - `tour.test`'s per-mission sweeps;
  - `floorIntegrity`-style pure geometry tests.

## Contracts

```ts
// src/scene/followCamera.ts
foregroundClear(pose: Pose, boxes: readonly Box[], lens: Lens, subjects: readonly P2[], base: number): boolean
approvalShot(...)          // same signature; approver-first front shot, old two-shot as fallback
teamShot(...), handoffShot(...)   // same signatures; foreground-clear spots first
// src/scene/intro/clearance.ts
cameraBlocked(p, world, margin = 0, peopleMargin = margin): string | null
tallBoxesOn(floor): Box[]
// src/scene/intro/ways.ts
slerpDir(a, b, u)          // yaw + pitch blend (same signature)
moveSeconds(length, turn, range, hurry = 1)
// src/scene/packets/speech.ts
speechOf(s, id, pose?)     // null while s.intro !== "done"
// src/ui/IntroOverlay.captions.ts
captionLine(c, plan, s): { text; before; figure: string | null; after } | null   // captionText removed (its only caller was IntroOverlay)
// src/scene/building/batch.ts
Batch.build(): Geometries  // now indexed (position, normal, uv, color + index); same triangles
```

Per-mission tour lengths (40–50 s): m_today 48.5, m_incident 49.5, m_finance 49.7, m_hr 49.9, m_vaccine 46.9; Live with no mission 28.8.

## What is left

- First frame 1.31 s against < 1 s (Requests 1–2). `e2e/intro.spec` stays 4/5 until then.
- The landing pop (Request 4).
- Lobby visitors' bubbles during the tour (Request 3).
- The swerve fix is proven synthetically; the 60.11 case itself was not reproducible on today's tree.

## Requests to orchestrator

1. **Figures (WorkerAvatar / avatarSkin / avatarGeometry owner).** 520 ms of the 930 ms first commit:
   - `avatarSkin` 393 ms;
   - `bake` 346 ms;
   - three `clone` 282 ms;
   - `SphereGeometry` 130 ms.

   Build the stand-ins once and share or instance them, or mount the figures after the tower's first frame. From 275 m nobody is visible, and the tour holds the tower ≥ 1 s while it warms, so the figures can arrive without a visible pop.
2. **Office3D / Interior mount (owner of `Office3D.tsx`, `building/Interior.tsx`).**
   - If the figures alone are not enough, mount interiors and figures one frame after `introClock.firstFrameAt` is set.
   - Also build the two cut variants (`1-cut`, `2-cut`, ~25 % of the interior time) on first use instead of at mount.
   - The first draw's 430 ms of program compiles would also shrink with fewer materials on the first frame.
3. **LobbyVisitors (`life/LobbyVisitors.tsx`).** Its `<Html>` bubbles bypass `speechOf`. Gate `says` on `intro === "done"`, or read `speechOf`'s rule. The e2e logs them in the DOM at 18.0–22.5 s of the tour.
4. **CameraRig hand-over (`CameraRig.tsx`).** In its mount effect, before applying the landing preset, put CameraControls at the camera's current pose with no transition: `ref.current.setLookAt(camera.position…, OVERVIEW_KEY.tgt…, false)`.
   - The tour lands exactly on `PRESET_POSE["executive-overview"]`, so the preset then moves nothing.
   - Today the first frame after "done" jumps 81 cm and pitches from −5.5° to −36.3°, then eases back over ~2.5 s (frame log above; captures 08/09/10).
   - The same frame is a ~200 ms long task: chrome mount, rig mount and floors to shell.
5. **officeLife import rule.** `officeLife.test` fails because `App.tsx` now imports office life. Not mine; whoever edited App.tsx.
6. **Follow camera.** `approvalShot` and `teamShot` changes reach the follow view too:
   - the approver from the front;
   - single-person shots avoid a cluttered foreground.

   `e2e/scene.spec` ("the approver is the subject": target within 6 m of the approver's seat) and the look and flicker specs were not run by me. Please include them in the next gate.
