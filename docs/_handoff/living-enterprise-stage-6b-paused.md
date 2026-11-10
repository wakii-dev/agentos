# living-enterprise — Stage 6B · PAUSED by the owner (2026-11-07, ~20:45)

> Orchestrator file `docs/_handoff/living-enterprise.md` §Stage 6B (and the "Owner paused 2026-11-07" section there).
> Branch `feat/living-enterprise`, everything untracked. **No commit, no push.**
> Written by the WALK slice. I only checked my own slice in detail. For BUILDING, LOOK and HUD I list the files changed on disk since Stage 6B started and the shared gate results. I did not check where their work stands. **Each of those agents must write its own state below its heading.** No other 6B handoff (`living-enterprise-stage-6b-*-done.md`) existed when I wrote this.

## Gate now (one run each, from `apps/living-enterprise`, ~20:45)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | **green** (exit 0) |
| `npx eslint src --max-warnings=0` | **green** |
| `npx vitest run` | **2 failed / 1206 passed** (85 files). The failures are in BUILDING's files: `src/scene/pods.test.ts` "keeps the pods apart: no two rugs overlap" and `src/scene/podBanner.test.ts` "places every pod's banner at the default camera…". They follow the 3-floor re-layout. Not fixed (not my files). |
| `e2e/walk.spec.ts` (SwiftShader, 1 run, started before the pause) | **failed** after 3.0 min. Enter, hold-forward (moved, never inside an obstacle), lift to floor 2 and walking to a lead's map pin all passed. It failed at `prompt` not null: on SwiftShader nobody was under the reticle after the auto-walk. The run predates the last stand-spot change (1.6 m, aim at the head), so it is not rerun. |
| Full `npm run e2e`, build | not run (paused) |

## Visual regression: the bar (owner, highest priority)

The owner said: "sao xây giao diện xấu hơn ban đầu". A blind comparison is in the scratchpad note `le-stage6-visual-regression.md`. **The 13:37 captures are the minimum bar:** `tmp/le-hero-r3/01-office-default.png`, `04-running-follow.png`, `09-top-down-pods.png`. The exit gate gains a blind side-by-side of fresh Metal 1440×900 captures. They must be judged better or equal on every point:

1. **Hero-size people.** Figures should be ~80–150 px. A camera pulled back to fit everyone is not acceptable.
2. **No wall of white labels.** Info shows on hover.
3. **An angled view near eye level**, with windows, sky, the warm sunset, depth and contrast.
4. **No icon clutter**, and aggregate badges per pod.
5. **No translucent "ghost" figures.** A lite figure must be opaque and finished. Recover FPS through LOD, culling of other floors, and shadows near the camera only.
6. **No empty floor** in the middle of the frame.
7. **No team-chip overflow.**
8. **A close hero shot.**

Visual problems seen in the walk captures (`tmp/stage-6b-walk/00…05.png`, described by a sub-agent that read only the images). The owner is in brackets:

- First person, lobby (BUILDING): there is **no ceiling**, and floors 1 and 2 float overhead as desk undersides over the sky. The lobby looks empty, and spawn faces the reception desk 1.6 m away.
- Floor 2 (BUILDING/WALK): **only the city is visible, no interior.** Either the floor is not rendered in walk mode or the arrival faced the glass. WALK now arrives facing the building's spawn yaw. This is not re-checked.
- Floor 1 at a desk: the camera was too close to the person and to a neighbour's monitor. WALK moved the stand spot from 1.25 m to 1.6 m and now aims at the head. This is not re-checked. **The figures are translucent cyan ghosts (HUD/figures).** The AI emblem is a large ring/beam near the camera (HUD). The hover LED card overlapped the prompt; WALK no longer sets hover while walking.
- Orbit (`00`/`05`): floors float with no shell or windows, ghost figures, hex markers, truncated hover labels, bloom blobs on the corner lamps, and an intro caption box over the reception desk. These belong to BUILDING, LOOK and HUD.

## WALK (this slice) — where it stands

Built and unit-tested:

- **Walk session (pure).** The new `src/scene/walk/session.ts` (280 LOC) covers:
  - fly in (1.2 s, eased, curving through the front glazing at the target floor's height, never through a slab) and fly out to `executive-overview`;
  - walking with eased acceleration, braking and turning;
  - collision that slides along walls, with no tunnelling;
  - auto-walk (`walkTo`) along an A* path to a stand spot that faces the colleague;
  - the floor switch: walk to the lift, ride ~1.8 s, step out (a lift does not stop mid-ride);
  - `walkTo` to someone on another floor (lift first);
  - F: a glide over the shoulder onto their monitor, hold 3 s, glide back;
  - G: a chase camera behind a work packet to its receiver, then stepping out beside them;
  - requests held during the fly in.

  Pure helpers: `physics.ts` (turn easing added), `path.ts`, `trip.ts`, `interact.ts` (reticle pick, with a bonus for the person just walked to), the new `flight.ts`, and the new `crane.ts` (follow camera between floors via the lift shaft, or out through the glazing for the wide shot).
- **Rig and input.**
  - New `WalkRig.tsx`, mounted inside `CameraRig.tsx`. It turns the orbit controls off while walking (`enabled`) and writes the camera after them. Scene pointer events are off. E opens the profile (`selectWorker`); F and G go through the session. It reports floor, activity, prompt and focus to `walkStore`, and exposes a DEV hook `window.__le_walk` and `window.__le_walkStore`.
  - New `useWalkInput.ts`: WASD/arrows/Shift, E/F/G, pointer lock on click, and drag or touch to look. It ignores keys in text fields, with modifiers, or while a dialog is open, and **never handles Esc**.
  - New `world.ts` (the store adapter) and `walkPose.ts`.
- **UI (`src/ui/walk/**`).**
  - `index.tsx`: the `WalkControls` entry button "Đi bộ trong công ty", then the dock with the pad or touch joystick, the floor switcher (Trệt/1/2), "Về toàn cảnh" and the mini-map. It also exports `walkTo(id)`. HUD's `FigureMenu` already calls `useWalk.getState().walkTo`.
  - `WalkOverlay.tsx`: the reticle, the name and E/F/G chips, the caption for screen, packet, auto-walk and lift, and the hints.
  - `MiniMap.tsx`: the walkable obstacles, the heading arrow, a clickable lead pin per team on the floor, and the current-step worker pulsing.
  - `WalkPad.tsx` and `messages.ts`: all strings in vi and en.
- **Packets and follow camera across floors.**
  - `packets/route.ts`: a cross-floor route runs along the sender's aisles to the lift doors, into the lift's glass shaft, vertically, out at the doors and along the receiver's aisles. `shaftOf` is generic over `Walkable`: the core is the obstacle the lift portal faces, or `atrium()` if the building adds one. Per-floor obstacles come from `cameraShots.obstaclesOn`, and the per-floor travelling height is in `cruiseAt`.
  - `packetSlots.ts`: the floor trace sits on each leg's own slab.
  - `PacketLayer.tsx`: no packets are drawn on floors out of view.
  - `timeline.ts`, `streams.ts`, `CollaborationLinks.tsx` now read `display.workFlow` instead of `showLinks`.
  - `followCamera.ts`: shots are relative to the subject's floor. A cross-floor handoff frames the receiver.
  - `CameraRig.tsx`: cranes between floors and lifts the walker-tracking shots to the floor. Split into `CameraRigFraming.tsx` and `CameraRigPacket.ts` (size budget; CameraRig is 256 LOC).
  - `FollowMarker.tsx` sits on the subject's floor.
  - `cameraShots.ts` close-ups use per-floor obstacles.
- **Tests:**
  - `walk/physics.test.ts`, `walk/session.test.ts` (sequence, walkTo, floor switch, screen, packet, fly in/out), `walk/interact.test.ts` (reticle, crane, fly-in path) and `packets/crossFloor.test.ts` (shaft-only vertical run, fake and real building). All green.
  - `packets/route.test.ts` was updated for per-floor obstacles (the roster now spans 3 floors).
  - The new `e2e/walk.spec.ts` failed once (see above).
- **FPS** (Metal, headed, 1440×900, `tmp/stage-6b-walk/walk-probe.cjs`, second run, machine shared with other agents):

  | Scenario | fps |
  |---|---|
  | orbit before walking | 55.5 |
  | floor 0, standing | 51.1 |
  | floor 0, walking | 54.5 |
  | floor 1 | 54.3 |
  | floor 2 | 56.1 |
  | orbit after walking | 50.8 |

  The first run was lower under load: 37.3 orbit, 46.6 floor 1, 43.0 floor 2. JSON: `tmp/stage-6b-walk/walk-probe.json`.

Decisions I made alone:

- Packets change floors **inside the lift's glass shaft**, not at the lift doors. Rising at the doors would cut the slab. BUILDING declined an `atrium()` on the walkable.
- `import "../building/walkable"` is in `WalkRig.tsx` and `packets/route.ts` so that the building's walkable is registered before routes are warmed. Until then `Office3D` did not import it, and cross-floor routes would have been cached as direct.
- Looking at someone shows only the small prompt (calm). E opens the profile.

Left to do, in order:

1. Rerun `e2e/walk.spec.ts` once. If the prompt is still null after `walkTo` on SwiftShader, read `__le_walk` (yaw, pitch, position) against the target's head and adjust the stand pitch or the pick cone. That is a generic fix in `interact.ts`/`session.ts`.
2. Recapture on Metal (lobby, floor 1 at a pod with the prompt, the mini-map, floor 2) and get a blind read against the 13:37 bar. The rejected items above depend on BUILDING (ceiling, upper floors hidden in walk mode, floor 2 interior) and HUD (ghost figures, emblem size).
3. Polish:
   - reticle contrast;
   - pad icons: turn as rotate, strafe as arrows (now `«`/`»` for strafe, ←/→ for turn);
   - a mini-map title with the floor name and higher-contrast obstacles.
4. Write `docs/_handoff/living-enterprise-stage-6b-walk-done.md`.

Requests to other slices:

- **BUILDING:**
  - In walk mode (`viewFloor` = the walker's floor), draw that floor's ceiling and hide the floors above. Draw floor 2's interior when walking.
  - Import `building/walkable` from `Office3D`.
  - Fix `pods.test`/`podBanner.test`.
  - The spawn on floor 0 faces the reception desk 1.6 m away; consider facing into the lobby.
- **HUD:**
  - Make the lite or ghost figures opaque.
  - Keep the AI emblem small at close range (first person stands 1.6 m from heads).
  - The `showLinks` mirror can go: the packet code reads `display.workFlow`.

## BUILDING — filled in by the orchestrator (the agent was aborted; it wrote no handoff)

State, read from disk by the orchestrator (not a full review):
- **Done as data, not yet drawn:** `src/scene/building/plan.ts` (atrium, stair, glass lift, section line, furniture per floor, `staticObstacles`), `fixtures.ts`, `floorView.ts`, `walkable.ts` (+ `walkable.test.ts`); `src/demo/layout.ts` puts every department on a floor (`DEPARTMENT_FLOOR`); `floorplan.ts` and `ceilingPlan.ts` read the plan; `presets.ts` has the new poses.
- **Not wired:** `OfficeBuilding.tsx` / `OfficeFurniture.tsx` / `Office3D.tsx` were not changed, so no slabs, ceilings, facade shell, stair, lift or new furniture are rendered. This is why the captures show floors floating with no ceiling or windows.
- **`walkable.ts` is not imported by anything at runtime**, so `registerWalkable` never runs and walk mode collides with the fallback (an empty box). It must be imported from `Office3D.tsx` (as the brief said).
- **Broken:** 2 vitest tests in its files after the 3-floor re-layout: `pods.test.ts` "no two rugs overlap" and `podBanner.test.ts` "places every pod's banner at the default camera…".
- Files changed: `src/scene/building/{plan,fixtures,floorView,walkable,walkable.test}.ts`, `src/scene/{floorplan,ceilingPlan,ceilingPlan.test,encounters,encounters.test,defaultFrame.test,humanDigital.test}.ts`, `src/engine/presets.ts`, `src/demo/{departments,layout}.ts`, `src/demo/{pods,roster}.test.ts`.
- FPS: not measured by this slice.

Remaining BUILDING work, in order:
1. Import `./building/walkable` from `Office3D.tsx`; draw the slabs, ceilings, glazing shell, stair and lift from `plan.ts`.
2. Fix the two red tests by fixing the layout (rug overlap; banners at the default camera), not the assertions.
3. Re-solve the default camera against the 13:37 bar: an angled, near-eye-level hero view of one floor with people 80–150 px, not the whole tower pulled back. The sectional tower becomes a preset, not the default.
4. Render only the active floor in full; other floors cheap or hidden.
5. Premium furniture from `fixtures.ts`; lobby that is not empty; spawn facing into the lobby.

## LOOK — see `living-enterprise-stage-6b-look-done.md`

- **Done:** Long Châu logo replaced with the pharmacy's current header logo from its own CDN (found on its normal 404 page, Cloudflare not bypassed), on the site's blue #1250dc; real Tiêm chủng Long Châu logo; old Commons/vaccination SVGs deleted; provenance in `public/brand/SOURCES.md`. A blind read saw "NHÀ THUỐC LONG CHÂU" on the facade. New exterior tower (3 warm floors, fins, floor lines). Intro camera path smoothed (worst jump 0.33 → 0.009 of peak speed, with a test). Neutral tone mapping on every tier (blind A/B beat ACES and linear), bloom lowered, SMAA added.
- **Partly done / open:** lobby-only reflections, atrium fog, a cost table per effect; on the exterior a stray bar before "FPT RETAIL" on the crown, a white ground floor, a repetitive window grid. Atrium light shafts were removed (invisible, and the owner had banned beams).
- **Checks:** `e2e/look.spec.ts` 3/3 (the intro test failed first, was fixed and rerun alone). FPS Metal 1440×900 on a loaded machine: idle 50, follow 46.3, intro 47–60.
- **Remaining, in order:** see its handoff §"Remaining LOOK work"; first the exterior defects, then a full-tier recapture on an idle machine against the 13:37 bar (warm sunset interior, windows, contrast).

## HUD — see `living-enterprise-stage-6b-hud-done.md`

- **Done:** no tags at rest; hover LED card (glass, kind-colour edge, dot-matrix title, leader line); AI emblem = double ring + core, automation = hexagon chip, people none, old gear badge deleted; "Hiển thị" popover with 3 presets + per-layer switches (persisted) also in Settings; DEMO badges hidden by default with a Settings toggle and the disclosure "Số liệu vận hành là mô phỏng" in Settings → Giới thiệu; slimmer header; `walk-dock` with `<WalkControls />`; right-click / long-press figure menu. From the 13:37 note: all figures opaque (digital workers in dark suits), emblems only near the camera or on the person in focus, team chips page instead of overflowing.
- **Checks:** `e2e/smoke-display.spec.ts` 5/5. The full shell e2e was killed at the pause after 12 tests: 11 passed, `command.spec.ts:266` (Presentation act 3, 1280×720) failed, cause unknown. FPS after its changes not measured.
- **Remaining, in order:** see its handoff §"Remaining HUD work"; first the `command.spec.ts:266` failure, then figure size/contrast against the 13:37 bar.

## Gate at the pause (orchestrator, one run, ~21:00)

`npx tsc --noEmit` green · `npx eslint src --max-warnings=0` green · `npx vitest run` **1206 passed, 2 failed** (both BUILDING, listed above). Build and full e2e not run (paused).

## Resume order (orchestrator)

1. BUILDING items 1–2 (wire the renderer and the walkable, fix the 2 red tests) — everything visual depends on it.
2. BUILDING item 3 (default camera) + HUD figure size, judged blind against the 13:37 captures on Metal.
3. LOOK exterior defects and recapture; HUD `command.spec.ts:266`; WALK `e2e/walk.spec.ts` rerun.
4. Gate 6B: `npm run check`, `npm run build`, full `npm run e2e`, FPS probe ≥ 45 fps per scenario, blind side-by-side ≥ the 13:37 bar on every point of the list above.
