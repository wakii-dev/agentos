# living-enterprise — Stage 6B round 2 · BUILDING2 (default camera, building cost, premium fixtures, floor integrity)

> Branch `feat/living-enterprise`, uncommitted (no commit, no push). Task `task_607d2189a0c4`, 2026-11-08.
> Reads `living-enterprise-stage-6b-paused.md`, `living-enterprise-stage-6b-building-done.md`, the round-2 common brief.

## Gate (from `apps/living-enterprise`, last runs)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | exit 0 |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | `Test Files 1 failed \| 91 passed (92)` · `Tests 1 failed \| 1282 passed (1283)`. The one red is `src/engine/ambient.test.ts` "ambient work during m_vaccine › never involves…": **5000 ms timeout**, not an assertion. See "Found" below. The run before it was `93 passed (93)`, `1272 passed`. |
| `npx playwright test e2e/floors.spec.ts --workers=1` | **1 passed** (3.8 min, SwiftShader) |
| `npx playwright test e2e/floors.spec.ts e2e/scene.spec.ts --workers=1` (2 full runs) | run 1: 9 passed / 5 failed; run 2: **10 passed / 4 failed**. Details below. |

`e2e/scene.spec.ts`, run 2 (22.5 min, SwiftShader, machine under parallel load):

- **Passed:** both stale tests, rewritten for this task:
  - round 2: "with the attract loop running, the default camera still holds every pod of its floor 20 s after the intro";
  - round 3: "the default camera holds the hero pods at hero size (80–150 px) and every pod of its floor identifiable; the tower in section holds every desk and rug of every floor".
  - Also passed: "one pod per person…", both banner-vs-chrome tests, markers, speech bubbles, in-person share, packet-never-from-a-person, and marker-on-owner.
- **Failed, not mine:**
  - "work packets show who hands work to whom…": `nameplate-w_coordinator` is hidden at the handoff in both runs. HUD's display presets show names only on hover, selection or follow (`src/engine/display.ts`, `names: "hover"`), and the sender is neither. This needs a premise decision for HUD.
  - "rewind path…": a `page.screenshot`/`evaluate` timeout at 300 s in both runs. SwiftShader under load.
  - "a packet in flight…" (run 2): `net::ERR_CONNECTION_REFUSED` on port 5290. The shared dev server went away mid-run. In run 1 this test passed.
- `e2e/floors.spec.ts` failed in run 2 because a preset poll timed out after 5 s. I fixed it at the generic layer: it now re-issues the preset until it holds. The two reruns after that hit a Vite HMR reload from another slice, then the 300 s cap. I raised the cap to 600 s and the next run passed. Every view checked returned **0 violations**.

## 1. Default camera (`executive-overview`, `src/engine/presets.ts`)

- **New pose:** `[3, floorY(2)+2.1, 13] → [0, floorY(2)+0.9, -6]`. The camera stands at the front edge of the atrium at standing eye height, turned ~9° towards the back left.
  - Hero figures are **86–133 px** at 1440×900.
  - The back windows and the sunset sky are in frame, with the lit ceiling above.
  - Hero people fill the middle of the frame.
  - Nothing tall stands between the camera and a hero: not the lift, a booth, shelves or the pantry.
  - All 6 floor-2 banners are placed at their measured size (340×64), and part of every floor-2 rug is in frame.
- **Grid search (round 2), A vs B, sent to and decided by the coordinator (answer: A):**
  - **A (chosen):** angled 8–10°. It holds everything above. The pose first tried for A, `[3, +3.0, 13] → [0, +1.2, -4]`, put the back-right pod's rug centre at ndc x 1.12 and hid its banner in the real DOM. The final pose fixes both.
  - **B:** every floor-2 rug *centre* in frame plus real-size banners only passes at yaw ≤ 6° (square-on, e.g. `[-3, +1.8, 14] → [0, +0.8, -14]`, 80–125 px).
  - Wider angles fail:
    - at ~20° (`[-6, +1.8, 11]`) the nearest desk is 167 px and the back-left pod's banner leaves the frame;
    - my first try, `[6, +2.4, 13]`, sat behind the glass lift shaft, which filled the middle of the frame.
- **`src/scene/defaultFrame.test.ts`.** Numbers are unchanged; new assertions, each with its reason in the file:
  - no hero figure taller than `DEFAULT_FRAME_MAX_FIGURE_PX` = 150 (the bar's 80–150);
  - the view is 8–45° off the desks' axis, towards the back (`DEFAULT_FRAME_ANGLE_DEG`);
  - people sit in the middle of the frame (the hero box spans the frame centre);
  - every pod of the floor stays identifiable: part of its rug is in frame and its banner is placed at 340×64;
  - the camera stands clear of furniture, the lift and the columns, with nothing tall between it and a hero. An orbit camera may hang over the atrium void, as the old pose did.
  - The tower in section is still a preset and its tests are unchanged.
- **Premise change, e2e (coordinator-approved option A, extended by the coordinator's answer):**
  - At the default camera: hero pods 80–150 px on stage, part of every rug of the floor in frame, and every banner of the floor visible with its leader line and no overlap.
  - At tower-section: every desk of every floor on stage at ≥ `SECTION_MIN_FIGURE_PX` and every rug in frame.
  - Rugs are read in **world space** (`rugsOf`, `getWorldPosition`), and seat heights are floor-relative in `figureHeights`.
  - The round-2 test now sets the display preset `lead` (banners are off in HUD's calm `watch`).

## 2. Building draw calls

**How it works now:**

- **Shared batching (new `building/batch.ts`):** every static part is a procedural geometry tagged with a finish. Per floor, all parts of one finish merge into one geometry and keep their colours per vertex. One material per finish (`building/finishes.ts`); each material takes its colour from the vertices.
- **Storey (`building/shell.ts`, `Storey.tsx`):**
  - **Shell floors (LOD):** structure and glass only. The columns are folded into the slab, every other mullion is dropped, the glass is plain and nothing casts shadows.
  - **Full floor:** the stone top, structure, glass, the front wall (it still steps aside), the fading columns, the plants and the merged ceiling. The ceiling is 3 draws (soffit+baffles, lights, halos), down from 7.
- **Interior (`building/floorInterior.ts`, `Interior.tsx`):** fixtures, meeting room, reception, lobby lounges, lift lobby and zone dressing are merged per finish per full floor. This replaces `Furniture.tsx` (~30 draws) and `ZoneDressing.tsx` (6). The meeting room alone was ~30.
- **Pods (`PodMarkers.tsx`):** per floor, merged rugs + merged edges and rods + one instanced head-ring mesh: 3 draws instead of 5 per pod. The empty `pod-<id>` groups stay for the lanes, with `pod-rug` and `pod-head-ring`.
- **Glass:** the physical material only on the floor in view; the lift shaft uses standard glass.
- **Planar mirror:**
  - Before: Slab.tsx drew a reflector on the floor in view whenever the tier was auto or high, i.e. on every capable machine.
  - Measured, default view: +311 draw calls and 29.7 → 9.8 fps.
  - LOOK also measured that it blows the stone out to white.
  - Now it is drawn only at the user-chosen `high` tier, on the floor in view, faint (`mixStrength` 0.72 → 0.22, `mirror` 0.3 → 0.12, resolution 1024 → 512).
  - Everywhere else the stone is a low-roughness standard material lit by the Lightformer environment (roughness 0.36).

**Draw calls, measured.** Headed Chromium, ANGLE D3D11 on the Intel UHD 630, 1440×900. Whole frame (all passes) / building share (the frame minus the frame with the `building` group hidden, which includes its shadow and mirror passes). "balanced" is the full tier without the mirror, which is what `auto` gives on a capable machine; draw calls do not depend on dpr.

| View | Before: auto (degraded here) | Before: high (mirror) | Before: balanced | **After: balanced** | After: auto (degraded here) |
|---|---|---|---|---|---|
| Default | 594 / 163 | 1231 / 276 | 920 / 163 | **258 / 54** | 240 / 47 |
| Tower in section | 1094 / 306 | 2279 / 505 | — | **440 / 78** | 424 / 78 |
| `floor-1` | 341 / 154 | 714 / 249 | — | **149 / 32** | 131 / 32 |
| Walking, lobby | 185 / 126 | 594 / 216 | — | **115 / 36** | — |
| Walking, floor 2 | 164 / 109 | 698 / 194 | 486 / 105 | **244 / 47** | — |

**Reading the numbers:**

- The building share is ≤ 80 in every view; the target was ≤ 80 in the default view.
- The whole-frame totals also include other slices' changes made at the same time (for example LOOK's shadow converge-and-freeze), so only the building column is attributable to this slice.
- Walking on floor 2 is 244 for the whole frame. Its building share is 47; the rest is people and other layers.

**Triangles, building only** (sum of the visible geometry, main pass): default **90.5k**, tower-section **296k**, `floor-1` **137k**. Before, the hide-and-subtract method gave 67k / 128k / 60k on the degraded tier. The premium furniture (leaf cards, bevels, books) costs triangles, not draw calls: ~1.4× in the default view and ~2.3× in the tower view. This method is noisy for triangles because hiding the building can wake the shadow pass, so I give geometry counts for "after".

**FPS (under parallel load:** GPU ~87 % busy with other workers' browsers; not a gate result). After, balanced: default 34.7, tower 27.0, `floor-1` 34.6, lobby walk 35.8, floor-2 walk 28.9. Before, balanced: default 29.7. Before, high: default 9.8.

## 3. Premium fixtures and the lobby

- **Every plan fixture is now a shaped piece** (`building/pieces/furniture.ts`), each inside its walk footprint:
  - **sofa:** plinth on tapered legs, three seat and back cushions, rolled arms, throw pillows;
  - **armchair:** oak legs, deep cushion, curved back;
  - **coffee table:** walnut top on a brass pedestal, with a stone tray, books and a vase;
  - **stand table:** stone disc;
  - **phone booth:** felt shell, framed glass door, shelf, stool, lit ceiling;
  - **meeting pod:** steel-framed glass, felt roof with oak slats, table for four with chairs, pendant, screen;
  - **bookshelf:** oak, with five shelves of books in varied sizes and colours;
  - **pantry:** oak island with a stone top and brass foot rail, back counter, cabinets, coffee machine, pendants, stools;
  - **media wall** with an oak surround;
  - **oak-slat partition.**
- Finishes are PBR: fabric 0.93, leather 0.5, timber with grain, brushed metal 0.32/0.88, stone 0.28, felt 0.98.
- **Green wall** (`pieces/greenery.ts`): an oak frame and felt backing packed with ~1,600 seeded leaf cards, plus a trough clump. It reads as foliage (capture 03). Planters have a dense clump and taller stems.
- **Rooms** (`pieces/rooms.ts`):
  - meeting room;
  - reception: walnut desk, stone top, lit plinth, back counter, chairs, screen, totem, planters;
  - lobby lounges with rug and floor lamp;
  - **lift lobby on every floor:** steel portal, glass doors, call panel, the floor number lit;
  - zone credenza and corner lounge.
- **Lobby not sparse** (`plan.ts` FIXTURES, floor 0): I added a lounge facing the atrium (-7.6, 11), a lounge island under the atrium backed by a planter (2.0, 6.9 / 5.7), and planters along the front glass (±12.6, 19.0). Walk mode and routes collide with all of them (`staticObstacles`).
- **Spawns** (`building/walkable.ts`), with a new test that the spawn has ≥ 5 m of open floor ahead:
  - Floor 0: from (4.2, 18.6), right of reception, looking diagonally into the lobby (reception, lounge island, stair, lit glass lift).
  - Floors 1–2: out of the lift doors, turned towards the pods (WALK request; before, they faced the side glass).

## 4. Floor integrity (owner rule "tầng nào ra tầng đó", new gate)

- **New `building/floorIntegrity.ts`**, a pure checker. It flags four things:
  - **bounds:** an object's world box outside its storey. The range is from the underside of its own slab to its ceiling (+ `spans` floors for the stair and the lift shaft), ± 0.06 m (documented).
  - **hidden:** anything visible on a floor the view hides.
  - **shell:** anything except "shell" parts visible on a shell floor.
  - **untagged:** any visible mesh under the `building` or `workstations` roots that belongs to no tagged object.
- `userData.exterior` objects are skipped, per LOOK.
- Instanced meshes use their instance bounds; skinned meshes use their posed bounds (`SkinnedMesh.computeBoundingBox`). Before that, the figures' bind-pose boxes read as −0.5 m below the floor.
- DEV hook: `window.__le_floorCheck()`, installed by `OfficeBuilding`.
- **`floorIntegrity.test.ts`:**
  - On the real building and roster, every camera preset, walking on floors 0/1/2 and the intro draw 0 violations.
  - Built for the test: the same pure geometry builders the renderer uses (shell, interior, pod markers, stair flights), plus the seat positions as the desks' extent.
  - Negative cases catch: wrong floor, a part through the ceiling, hidden floor, shell detail, untagged, and an exterior part skipped.
- **Lift-shaft holes** (WALK request; a slab crossed the riding car): the slabs of floors 1–2 and the ceilings of floors 0–1 are open over `LIFT`, with tests that are red without the holes. The shaft's beams no longer reach into the slab of an undrawn floor.
- **`e2e/floors.spec.ts`:** in the browser it checks default, `floor-0/1/2`, tower-section and walking on floors 0/1/2. **0 violations in every view** (entries: 70, 38, 38, 70, 102, 38, 38, 70).
- **Tagged by me (`userData.floor`, `level`, `spans`):**
  - `storey-N` (level = full/shell);
  - `interior-N`;
  - `pod-markers-N`;
  - `pod-<id>` (anchor groups);
  - `stair` (lowest floor + spans);
  - `lift` (floor 0 + spans);
  - `lift-car` (the floor it rests on);
  - `lobby` (brand wall group, floor 0);
  - `desks-N` (desks, team rings, blob shadows and each person's group at the desk).
  - Team rings are now drawn per floor, only for team members seated on that floor (before, rings could show for people on other floors).
- **Could not tag:** the lift car while it is riding between floors. It keeps its rest floor and is outside its bounds mid-ride; the e2e checks only at rest.
- **Untagged, other slices** (outside my roots; listed by the check as `unowned`, not failed):
  - `kind-badges/*`: `kind-halo`, `kind-halo-fill`, `kind-stem`, `emblem-ai-ring`, `emblem-automation-chip` and a `Mesh` (HUD);
  - two unnamed scene-root meshes, `Group/Mesh` and `Mesh` (probably `ContactShadows`/`FollowMarker` or a LOOK part; owner unknown).

## Bugs fixed on the way

- **No ceiling in the lobby while walking (G4.3).**
  - Reproduced: walking on floor 0, `ceiling-0.visible === false` in the scene graph, with sky over the lobby in the capture.
  - Root (`Storey.tsx`): the ceiling and the front wall read `camera.position` in `useFrame`. The walk rig writes the camera after the orbit rig in the same frame, so the ceiling saw the overview's y (12.2 > 4.26) and hid. It never failed on floor 2, because 12.2 < 13.46.
  - Fixed generically: both now read the viewer's eye (`walkPose.position` while walking).
- **Lift beams in the slab of an undrawn floor.** The floor-integrity check flagged `building/lift` at y 0…4.60 on floor 0.

## Files (this slice)

- **New:**
  - `src/scene/building/{batch,finishes,shell,floorInterior,floorIntegrity}.ts`
  - `src/scene/building/{BatchMeshes,Interior}.tsx`
  - `src/scene/building/pieces/{furniture,greenery,rooms}.ts`
  - `src/scene/building/floorIntegrity.test.ts`
  - `e2e/floors.spec.ts`
- **Rewritten:** `src/scene/building/{Storey,Slab}.tsx`, `src/scene/{OfficeBuilding,PodMarkers}.tsx`. `src/scene/OfficeFurniture.tsx` now holds only `Plants`.
- **Changed:**
  - `src/scene/building/{Lift,Stair}.tsx` (tags, standard glass, beams), `plan.ts` (lobby fixtures), `walkable.ts`, `walkable.test.ts`
  - `src/scene/Workstation.tsx` (per-floor desks, tags, team rings per floor)
  - `src/engine/presets.ts`, `src/scene/defaultFrame.test.ts`, `e2e/scene.spec.ts`
- **Deleted:** `src/scene/building/{Facade,Ceiling,Furniture}.tsx`, `src/scene/ZoneDressing.tsx` (merged into the new files).
- **Sizes:** every tsx ≤ 300 LOC (largest `Workstation.tsx` 269); ts ≤ 500 (largest `shell.ts` 190); tests ≤ 800 (`e2e/scene.spec.ts` 782).
- No new UI strings, no assets, no new libraries. `RoundedBoxGeometry` and `mergeGeometries` are from three's addons, already used in the repo.

## Captures (`agentos/tmp/stage-6b-r2/building2/`, Intel UHD 630, 1440×900, balanced tier)

- **After:**
  - `01-default.png`: the new default view.
  - `02-lobby-walk.png`: the floor-0 spawn, with ceiling and skylight, reception, the lounge island, stair and lift.
  - `03-floor2-walk.png`: the floor-2 walk, before the floor-1/2 spawn turn.
  - `04-tower-section.png`, `05-floor-1.png`.
- **Before:** `00-before-default.png`, `00-before-lobby-walk.png`, `00-before-floor2-walk.png`.
- I looked at them myself; there is no blind read yet. Reading them, I see:
  - The default view has pods at hero size against the sunset windows.
  - The bottom ~20 % of the default view is the atrium void and its balustrade, looking down onto floor 1's dark shell slab. It reads as a dark band in the foreground, not mid-frame.

## Found, for other slices

- **HUD:**
  - `e2e/scene.spec.ts` "work packets…" expects both handoff ends' nameplates visible, but `names: "hover"` hides the sender. Decide the premise: show both ends of a live handoff, or change that assertion.
  - The `kind-badges/*` meshes have no `userData.floor`.
- **LOOK:**
  - `Lighting.tsx` header still mentions `building/Ceiling.tsx`, which is now part of `building/shell.ts`.
  - The two unnamed root meshes (`Group/Mesh`, `Mesh`) are untagged; owner to confirm.
  - The planar mirror is now off unless the tier is `high` (see §2).
- **Orchestrator, `src/engine/ambient.test.ts`:** it times out at 5 s under this machine's load.
  - Measured with `--testTimeout=60000`: 4.2–7.6 s per mission case with my lobby fixtures, 2.7–5.1 s with them removed. Variance from load is as large as the difference: a run with only the island removed took 5.2–6.9 s.
  - It passes with a longer timeout and was green in my earlier full run (93/93).
  - Route planning grows with the number of floor-0 obstacles, because `floorObstacles` over a cross-floor roster merges every floor. A per-floor obstacle set for single-floor routes would be the generic fix; that is the floorplan/routes owner's call.
- **WALK:**
  - Done: the lift-shaft holes, the ceiling in lobby walk mode, and the floor-1/2 spawn yaw.
  - Walking draw calls: the building share is 36 (lobby) and 47 (floor 2); the rest of the 115–244 is people and other layers.

## Left

- A blind read of 01–03 against the 13:37 bar on an idle machine; the dark atrium foreground band in the default view is the first thing to look at.
- An FPS gate in a quiet window (orchestrator).
- A floor change in walk mode rebuilds that floor's merged geometry on the main thread, about a second in the unit tests on this machine. That cost is not measured in the browser.
