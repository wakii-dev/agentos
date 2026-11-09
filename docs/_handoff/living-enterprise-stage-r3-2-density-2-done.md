# living-enterprise — R3-2 DENSITY-2 done (review round on DENSITY)

> Brief: furnish the lobby and stop the lobby inlay counting as coverage; reframe the floor-0/1/2 presets toward the occupied floor (no foreground facade on floor 0); keep the floor-1 stair under the ceiling line, with a check. Date: 2026-11-08 · Mac, Apple M2, ANGLE Metal · No git writes. Two other workers were editing the tree during this run.

## What changed

1. **Lobby furnished, inlay no longer counted.**
   - `zones.ts` now has three `lobby` zones (`fill: true`), all stone: the hall `f0-lobby` and two wings along the front glass, `f0-lobby-l` and `f0-lobby-r` (11.6 × 5.8 m, between the front pods and the glass).
   - The `lobby` template picks its layout from the zone's depth, like the existing `storage` shallow variant. The hall (`lobbyHall`) gets two waiting lounges, five product plinths (`display`) and two planters around reception, the stair and the lift. A wing (`lobbyWing`) gets two plinths, a lounge facing the glass (sofa, table, two armchairs, 0.45 m of knee room) and a planter. Only low pieces are used, so the intro camera and walk-in views see over them.
   - New `ZONE_FINISH` (felt or stone per kind). `density.ts` counts a zone's surface only when it is felt (`zoneCovers`). The lobby's stone is floor and never counts, furnished or not.
2. **Waiting visitors (Demo only).** `demo/lobby.ts` has `lobbyWaitsOf(mission, sofas)` and `lobbyWaitingAt(mission, sofas, t)`.
   - Same deterministic, hash-seeded pattern as the visits. Each sofa runs a 150 s ± 20 s stay, then 90 s free, staggered by the golden ratio, so they cover t = 0 through the end.
   - Two in three parties are a pair; the rest are one person.
   - They are illustrative only: no name, not in the roster, the feed or any KPI.
   - Seats come from the template's sofas (`scene/life/LobbyVisitorsSeats.ts`, two cushions per sofa, 10 seats). `LobbyVisitors.tsx` draws them on the same rig. Pairs sit turned slightly towards each other; a person alone is on a call.
   - The first drive snaps to the seated clip, so no bind pose is ever shown. There is no foot shadow, and they are culled off screen.
3. **Floor presets reframed** (`engine/presets.ts`), each picked by grid search against every check:
   - floor-0 from the front-right corner, 7 m up.
   - floor-1 from the front-left corner, 6 m up.
   - floor-2 from the front right, 16.5 m up.
   - To keep the floor-1 corner view open, `f1-focus` (tall booths) and `f1-lounge` swapped cells. The booths now sit at the front right beside the plan's booths. The `lounge` template is now a two-corner break-out lounge with planters (used only by `f1-lounge`).
4. **Stair** (`Stair.tsx`). Each flight is split at the ceiling line of the floor it rises from (`splitAt`, `flightStoreys`).
   - The part above belongs to the floor above and is drawn only when that floor is drawn (`stairInView`).
   - The group's `userData.spans` now covers only the storeys it actually draws. The browser floor check (`floors.spec`) therefore fails a stair part that pokes into a hidden storey; before, `spans` was always `max + 2`, which let it pass.
   - `flightParts` is unchanged (whole flight), so `floorIntegrity.test` is untouched.

## Numbers

| Measure | Before | After |
|---|---|---|
| Tower-section coverage, floor 0, lobby inlay not counted (unit = e2e, 1440×900 / 1280×720) | 66.0 % / — | **74.4 % / 74.2 %** |
| Floors 1 / 2, section (1440) | 81.5 / 79.5 | 81.5 / 79.5 (unchanged) |
| Floor 0 furniture and people only, no zone rug at all (logged) | 47.7 % | 56.1 % |
| Floor 0 section if the lobby templates' pieces are removed (unit test) | — | < 70 % (asserted) |
| floor-0 preset: share of frame showing the facade below the floor, frame / bottom-left third | 28.7 % / 97.8 % | **4.3 % / 0 %**, bottom edge 0 % |
| floor-1 preset: floor fills the frame | 57.9 % (rest was sky) | **75.9 %**, atrium void 2.0 % |
| floor-2 preset: occupied share of the floor in frame | 64.6 % | **75.2 %** |
| Preset occupied share (e2e, 1440): floor-0 / floor-1 / floor-2 | — | 76.9 / 78.5 / 75.2 % |
| Smallest figure (px at 900): floor-0 / floor-1 / floor-2 | 38.5 / 42.4 / 36.8 | 38.3 / 39.5 / 38.9 |
| Waiting visitors seated at t = 0 (e2e) | 0 | 5 (every mission: at least 2 at every second, never every sofa) |
| Meeting colleagues at t = 0 (floors 0 / 1 / 2) | 3 / 5 / 4 | 3 / 5 / 4 |

All three old preset poses fail the new preset tests: floor-0 shows the facade in the corner, floor-1's floor fills less than 60 % of the frame, and floor-2 is under 70 % occupied with 5.7 % void. The new poses pass at both sizes.

## Gate (this tree)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| vitest, my files and their direct neighbours | 10 files, 188 / 188: lobby 43, density 24, floorIntegrity 21, Stair 21, walkable 11, zones 15, defaultFrame 41, lobbyPose 7, meetingRooms 3, LobbyVisitorsSeats 2 |
| vitest, wider set (building, life, demo, intro, introPath, encounters, packets, walk, ambient, defaultFrame) | 43 files, 889 / 889 |
| `npx vitest run` (full, once at the end) | 162 files, 2497 / 2497 passed |
| `e2e/density.spec.ts` (lock) | 1 passed, 45.3 s (log: `tmp/le-density2/density.txt`) |
| `e2e/floors.spec.ts` (lock) | 1 passed, 0 violations in all 8 views, 16.3 s (`tmp/le-density2/floors.txt`) |
| `e2e/budget.spec.ts` (lock) | 2 passed, 1.3 min. Medians: default 209, tower-section 411 (target 450), walk-floor0 161, two-futures 217, day 213, xray 205–210. Smooth default 60.2 fps. `budget-exceptions.json` unchanged (`[]`) (`tmp/le-density2/budget.{txt,json}`) |
| GL lane | `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`, Chromium 156.0.8078.4; the global setup passed |

Not checked: `npm run build`, the full e2e run, `scripts/fps-probe.cjs`, dpr 2.

## Captures for the blind review

`tmp/le-density2/`: `floor-0`, `floor-1`, `floor-2`, `tower-section` at 1440×900, plus the same four at 1280×720. These are the idle office at t = 0, written by `e2e/density.spec.ts` (`LE_DENSITY_SHOTS`).

Close-ups of the waiting visitors are raw offscreen renders, not for the blind review. They are in `tmp/le-density2-closeups/`.

Sub-agent visual read over four rounds, against `tmp/le-hero-r3` 01/04/09:
- **floor-0:** the facade is gone and the view is dense. At least as good as 09.
- **floor-2:** the lower half is filled. At least as good as 09.
- **tower-section:** the lobby front is now furnished. At least as good.
- **floor-1:** no sky and no stair above the walls, but the bottom-left still reads as bare (see Left, item 1).
- **Seated visitors:** in the last round they sit with hips on the cushion and their backs to the backrest, with no arm held out.

## Contracts

- `Covers.zones` is now `Pick<Zone, "kind" | "x" | "z" | "w" | "d">[]`. Only felt zones count (`zoneCovers`, `ZONE_FINISH`).
- `floorCoverage(view, floor, covers, sight = "section")` takes a new `sight` argument; `"floor"` means a floor preset (floors above lifted off).
- New `frameLanding(view, floor, box?)` returns `{ plate, past, opening }`: shares of a screen box landing on the plate, past its front or side edges, or in the atrium void.
- `inFrame` and `seenFrom` are exported. `seenFromSection` is unchanged.
- `zones.ts` adds `ZONE_FINISH`, `LOBBY_WAIT_SOFAS` (the same objects as in `ZONE_FIXTURES`) and the zones `f0-lobby-l` / `f0-lobby-r`.
- `demo/lobby.ts` adds `LobbyWait`, `WAIT_TIMING`, `lobbyWaitsOf(m, sofas)` and `lobbyWaitingAt(m, sofas, t)`. `lobbyAt` and the visits are unchanged.
- `Stair.tsx` adds `topOf`, `splitAt`, `flightStoreys` and `stairInView`. `flightParts` and `<Stair view>` are unchanged. Scene groups are named `lobby-waiting-<id>` under `lobby-people` (floor 0).

## Files changed

`src/scene/building/{zones,zones.test,density,density.test,Stair}.ts(x)`, new `src/scene/building/Stair.test.ts`, `src/demo/{lobby,lobby.test}.ts`, `src/scene/life/LobbyVisitors.tsx`, new `src/scene/life/LobbyVisitorsSeats{,.test}.ts`, `src/engine/presets.ts`, `e2e/density.spec.ts`.

`floorInterior.ts` needed no change: it already draws every zone's rug and fixtures. Scratch tests and specs were deleted. No test was loosened. The `zones.test` lobby assertions and the `density.test` preset and inlay assertions are new, and each goes red on the old data or poses.

## Left / Requests to orchestrator

1. **Window wings carry about 5 points on floor 0.** The felt window-seating rugs (`wings()`, 3.8 m wide, benches only near the glass) read as bare carpet in close views; that is the floor-1 bottom-left. Without them:
   - Section floor 0 is 69.3 % at 1440 and 68.4 % at 1280.
   - Section floors 1 / 2 are 72.9 / 71.0 %.
   - The presets stay at 70.3 % or more.

   I did not change them, because they are outside the brief. Next step for zones/density: furnish the wings' inner half or narrow their rugs to the bench row. Office-life could also seat free staff there.
2. **`pieces/workplace.ts` `zoneRug`** (not my file) still hard-codes `z.kind === "lobby" ? "stone" : "felt"`. Please have it read `ZONE_FINISH[z.kind]`, so the finish has one source. The behaviour is the same today.
3. **Rig, for the figures owner.** A seated figure has no lounge pose:
   - `Sitting_Idle_Loop` with "listening" holds the hands over the lap as if typing.
   - "calling" shows a headset and no phone.
   - Seated "talking" holds the arm out level, because its gesture target is a standing one.

   I used "listening" for pairs (turned only partly towards each other, because a full turn stretches an arm) and "calling" for a person alone. A sofa pose with hands resting or holding a phone would read better at close range.
4. **`building/MeetingPeople.tsx`** (not mine) has the same first-frame issue I fixed for the waiting visitors. A newly built figure starts in its bind pose at clip weight 0 and blends in over about 0.5 s; driving it once with `animate: false` snaps it.
5. **Existing issues seen in the visual read** (outside the brief, not changed):
   - The eye-level preset stands 2 m behind the blue reception totem, which fills about 20 % of that frame.
   - The totem reads as a flat blue slab at the stair foot in tower-section.
   - On floor 1 there is an over-exposed sun patch between the pods (lighting).
   - The digital-worker figures changed look during the run (LED slice in progress).
6. **The intro tour is sensitive to the lobby layout.** Moving the two hall plinths 0.9 m towards reception sent `intro/tour.test` "a mission done by other people" past the stair's clearance and broke the floor-0 walk spawn's 5 m of open floor. Both pass with the layout as committed. If INTRO re-plans the glide, re-run both tests.
