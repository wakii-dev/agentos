# living-enterprise — Stage 6B round 2 · WALK (walk mode, packets, camera rig)

> Branch `feat/living-enterprise`, uncommitted (no commit, no push). Worker task `task_b486c721ec43`, 2026-11-08.
> Reads: the round-2 common brief, `living-enterprise-stage-6b-paused.md` §WALK "Left to do", `living-enterprise-stage-6b-building-done.md` §"Found, not mine".
> Coordinator messages applied: floor integrity (owner rule 2026-11-08), measuring under parallel load, `--workers=1`.

## Gate (from `apps/living-enterprise`, run at the end)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | exit 2. The only error is `src/scene/building/floorIntegrity.test.ts(13,40): TS6133 'FloorIndex' is declared but its value is never read`. That file is new, in progress, and belongs to another slice. My files compile. |
| `npx eslint src --max-warnings=0` | exit 1. The only error is the same unused import in `floorIntegrity.test.ts`. |
| `npx vitest run` | `Test Files 4 failed \| 89 passed (93)` · `Tests 5 failed \| 1267 passed (1272)`. All 5 are `Test timed out in 5000ms` under machine load, in `engine/ambient.test.ts`, `ui/charts/panels.test.tsx`, `ui/shell/humans.test.tsx` and `ui/shell/missionStatus.test.tsx`. Run alone, those 4 files give `Tests 127 passed (127)`. None of them is mine. |
| `npx vitest run src/scene/walk src/scene/packets` | all green (86 tests at the last run). |
| `npx playwright test e2e/walk.spec.ts --workers=1` (SwiftShader) | run 1 **failed** at `prompt` null (reproduction, before the fix). Run 2 **`1 passed (4.6m)`**. |

## What was done

### 1. Packets follow the building's floor view
- **The rule.** `packets/where.ts` has the new `packetShownAt(view, y, z)`. A dot of packet light is drawn only when `view.show[floorOf(y)] === "full"`. On a floor in section it must also be behind the section line (`keepsZ`). This is the building's own rule, read through `currentFloorView()`. The old rule hid only the floors above `viewFloor`, and outside walk mode `viewFloor` is null.
- **The test.** `packets/where.test.ts` (5 tests) checks the default view (floor 2 full, floors 0–1 shell), a floor preset, walking, the section/intro, and the cut-away front.
- **Red without the fix.** With the old rule put back temporarily, 3 of the 4 original cases failed. The section case was added afterwards.

### 2. `e2e/walk.spec.ts`: the null prompt
- **Reproduce.** Run 1 failed at `prompt not null`. A diagnosis on the real GPU walked to the first pin. On arrival, `prompt = h_ams_lead`, with the head 0.13 rad off the reticle sideways, −0.08 rad vertically, at 1.6 m. So the walk code and the pick cone are right.
- **Failure:** the spec polled `activity === "free"`, which is already true before the rig reads the walk request. It then gave the prompt 30 s. At ~2 fps on SwiftShader with the step capped at 0.1 s, a 15 s walk takes about 75 s of wall time.
- **Root:** the test harness waited on the wrong signal. **Why not caught before:** unit tests do not depend on frame rate.
- **Fix, at the test layer, with the premise unchanged.**
  - New DEV fields `__le_walk.arrivedAt` and `near` (heading and pitch offsets of the 3 nearest heads), for diagnosis.
  - The spec picks the pin of the lead sitting nearest the walker, to keep the SwiftShader walk short.
  - It waits for `arrivedAt === id`, then asserts `prompt === id`. This is stricter than before (it was "not null").
  - The test timeout went from 300 s to 480 s, because of SwiftShader wall time.
- No change to `interact.ts` or the stand pitch was needed.

### 3. Now that the building is drawn
- **Fly in / out never crosses a slab.**
  - **Failure:** the default view is now *inside* floor 2. The old fly bent through one point in front of the glazing, so going from floor 2 down to the lobby (and back) went through the floor-2 and floor-1 slabs. Session tests show it at frame 24 (in) and frame 47 (out): red on the old `flight.ts`, green now.
  - **Fix (`walk/flight.ts`):**
    - `flyVia` routes the inside end level, through its own storey's front glazing.
    - The change of height happens outside, 4 m in front of the facade.
    - An outside end behind or beside the building goes over the roof.
    - Corners are rounded within 2.5 m, always outside the plate.
    - The fly takes 1.2 s, as before.
  - **Measured in the browser:** fly-in from the default view 0 slab crossings (views 2→1→0); fly-out 0 crossings (views 0→1→2).
- **The floor in view is the storey the camera is in.**
  - `WalkSession.viewFloor = storeyOf(camera y)` is reported to `walkStore.viewFloor` (`report` now accepts `viewFloor`).
  - Before, it stayed on the floor being left until arrival. The camera then rose into a hidden floor, or flew over the departure floor's ceiling, and the destination popped in on landing.
  - Now, during the fly, the lift ride and a packet chase, the building draws what is around the camera, and nothing above its head. Measured: `outOfStorey 0` on every track.
- **Lift ride.**
  - **Failure:** the camera rode at the lift **doors** (7.8, 9.2), 1.9 m outside the car, through the slabs, with the car beside it (capture r2a).
  - **Fix (`walk/trip.ts`):** step into the car (the obstacle the doors face, `packets/route.ts shaftOf`, the same shaft the packets ride), ride inside it, turned to face the doors, then step out. New test "steps into the car, rides inside it, then steps out clear of it". Measured: the ride now runs at (5.9, 9.2), the car's centre.
  - **Still crossed:** the slabs themselves at the shaft. `building/Slab.tsx` has no hole at `LIFT` (only at the atrium), so a slab top passes through the car at knee height for about 0.3 s. That is BUILDING's request below.
- **Collisions against what is drawn.** I drew the walkable's obstacles over the `floor-0/1/2` presets (`20-obstacles-floor*.png`). Desks, columns, plants, reception, café, sofas, the stair flight, the lift, the atrium void, the meeting room and the bookshelves match their outlines on every floor. One suspect: the slatted screen in front of floor 1's meeting room is drawn about 1 m in front of its thin obstacle at z ≈ −6.4 (BUILDING to check). Chairs are not obstacles (unchanged).
- **The lift caption needed the destination.** New `walkStore.rideTo` (and `WalkSession.rideTo`), reported during a trip. The UI caption reads `floor`, which is the floor being left, so it says "tới Tầng trệt" while leaving the ground floor (capture `11`). That is a FIGURES request below.

### 4. Packets as light
- **What it looks like.** A packet is now a small glowing point in the sender's colour, its core leaning to white, with a short fading trail (9 dots 0.17 m apart, 4 on the lite tier and for ambient traffic), and a soft flash into the receiver's monitor on docking. There is no card, no "+1" badge and no floor trace (less clutter). The sender's speech bubble (`packets/speech.ts`) still says what is handed over.
- **Brightness.** Only a mission head is over the bloom threshold: gain 3.2 × cyan luminance 0.53 ≈ 1.7 > 1.2. The trail (gain 1.05) and ambient traffic (0.9) stay under it, so nothing smears into a beam. Asserted in `glow.test.ts`.
- **Cost.** One additive, depth-tested `InstancedMesh` of glow sprites **per floor** (`packets/packetSlots.ts`), each tagged `userData.floor`. A floor with no dots is not drawn.
  - Before: per packet, a group of 5 meshes plus one canvas texture per slot. A mission packet cost 3–4 draw calls, so up to about 48 for 12 packets (counted from the old structure, not measured).
  - Now: at most 1 draw call per floor in full view, usually 1 in total. Measured: 1 mesh / 10 dots in the cross-floor follow shot.
- **Pure code.** `packets/glow.ts` (new) says where each dot is; `glow.test.ts` (6 tests) covers the trail behind the head, shrinking and dimming, bloom only on the head, lite/ambient, the docking flash, reduced motion and gone.
- **Contracts kept.** `sceneDebug.streams` (a mission counts while it travels and through its landing moment at the receiver), and `packetDebug` count/mission/ambient/positions/keys/route/routeKey.

### Floor integrity (owner rule 2026-11-08)
- **Tagged with `userData.floor`:**
  - `packet-lights-0/1/2` (one per floor, only that floor's dots);
  - `follow-marker` (set per frame to the subject's floor).
- **Same sources as the building and the people:**
  - Packet visibility: `currentFloorView().show[floor]` + `keepsZ`.
  - Follow marker: hides by the people's own rule (`liveAnchor.floorHidden`), and its y is `floorY(floorOf(workstation y))`.
- **Nothing to tag:** `CameraRig`, `CameraRigFraming` and `WalkRig` draw nothing; `CollaborationLinks` only mounts the packet layer.
- **Could not fix (not my files):** the lift car (`building/Lift.tsx`, tagged `floor: view.focus` while it rides through floors) and the slabs at the shaft (below).

## Perf (Intel UHD 630, D3D11, headed, 1440×900, **under parallel load**; draw calls and triangles are the evidence)

| Scenario | Draw calls | Triangles | fps (under load) | Packet meshes |
|---|---|---|---|---|
| Orbit, default | 559 | 1.01M | 14.6 | 0 |
| Walk, lobby (floor 0) standing | 317 | 837k | 22.7 | 0 |
| Walk, floor 0 walking | 274 | 621k | 22.5 | 0 |
| Walk, floor 1 arrival | 291 | 748k | 20.5 | 0 |
| Walk, floor 1 at a pod (prompt up) | 346 | 833k | 19.9 | 0 |
| Walk, floor 2 | 365 | 865k | 11.2 | 0 |
| Follow camera, cross-floor packet | 563 | 1.39M | 13.5 | 1 (10 dots) |

- **The earlier run.** The same probe 40 minutes earlier gave walk lobby 180 / 171k, floor 1 163, floor 1 pod 226, floor 2 257. The building and furniture changed in between (another slice's in-progress work). The packet layer drew 0 meshes in all walking scenarios, so the rise above the walking budget of 200 is not from this slice.
- **This slice's share:** packets ≤ 1 call per full floor, follow marker 2 calls.

## Captures (`agentos/tmp/stage-6b-r2/walk/`)
- `01-lobby-r2c.png`
- `02-floor1-pod-prompt-r2c.png` (prompt on `h_vaccine_lead`, E/F chips)
- `03-floor2-r2c.png`
- `04-cross-floor-packet-r2c.png` (packet at the shaft on floor 0)
- `05-packet-light-3400-p1.png` + `-zoom` (a mission packet as light with its trail)
- `10-fly-in-mid`, `11-lift-mid`, `12-floor1-arrival`
- `20-obstacles-floor0/1/2.png`
- `probe-r2c.json` (numbers + tracks)

## Files
- **New:**
  - `src/scene/packets/glow.ts`, `glow.test.ts`, `where.test.ts`.
- **Rewritten:**
  - `src/scene/packets/PacketLayer.tsx`;
  - `src/scene/packets/packetSlots.ts` (now the per-floor light meshes; it still exports `CARD_H` = the head's size for `humanDigital.test.ts`).
- **Changed:**
  - `src/scene/packets/where.ts`, `timeline.ts` (doc only);
  - `src/scene/walk/flight.ts`, `session.ts`, `trip.ts`, `interact.ts`, `walkPose.ts`, `WalkRig.tsx`;
  - `src/scene/walk/session.test.ts`, `interact.test.ts`;
  - `src/engine/walkStore.ts` (`viewFloor` in `report`, `rideTo`);
  - `src/scene/FollowMarker.tsx`, `src/scene/CollaborationLinks.tsx` (doc);
  - `e2e/walk.spec.ts`.
- All tsx files are ≤ 300 LOC (largest is `WalkRig.tsx`, about 130). No new UI strings. Temp probes, the private dev server and backups are deleted or stopped.

## Requests to other slices
- **BUILDING:**
  - Cut the `LIFT` rect out of every slab in `Slab.tsx plateShape`, as is done for the atrium. The camera and the packets ride inside the car through every floor, and without the hole a slab top passes through the car.
  - Floor 0 in walk mode shows no ceiling (sky over the lobby, captures `01`).
  - Floors 1–2 spawn yaw (+x) faces the green wall and the glazing (capture `03`): face into the floor (towards the pods).
  - Check the floor-1 slatted screen against its obstacle.
  - `floorIntegrity.test.ts` has an unused `FloorIndex` import (tsc/eslint red).
  - `Lift.tsx`: the car's `userData.floor` while riding.
- **FIGURES (`src/ui/walk/WalkOverlay.tsx`):** the lift caption should read `useWalk.rideTo` (new), not `floor`. It now names the floor being left.
- **HUD (`src/scene/humanDigital.test.ts`):** "packet card at the default camera" now measures the light's head (`CARD_H` = `HEAD_M` 0.34 m). A rename to the light's size is welcome, but there is no hurry.

## Left
- The slab hole at the lift (BUILDING); until then a slab top passes through the car for about 0.3 s per slab.
- The walking draw calls are now above 200 after the building's latest work. Not from this slice.
- `packets/title.ts packetTitle` is no longer drawn (no card). It is still tested and could serve a hover card later. Remove it if nobody wants it.
- No blind review against the 13:37 bar yet. FPS must be measured by the orchestrator in a quiet window.
