# living-enterprise — R3-2 OFFICE-LIFE done

> Owner decision 2026-11-08: free staff get up and move so the office feels alive (pantry, a colleague's desk). 3 to 5 per floor at most, deterministic, data-driven destinations, Demo only, no effect on any KPI, automation stays seated. Density review: send people to the café and the collaboration zones first.
> Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`, Chromium 156.0.8078.4. Two other workers were editing the tree during this run. I made no git writes.

## What it does

Free staff leave their desk, walk an aisle route to a destination from the layout data, stay there and come back. Free staff means people and AI digital workers whom the running mission does not reference, who are not OFFLINE, not automation and not the front desk.

Per floor there are two passes:

- **Zone lanes.** One person at the floor's café and two at its collaboration tables, from before the mission starts until after it ends. A lane hands over: the next person is settled before the current one gets up. If nobody can arrive in time, the current one stays a little longer. If a zone would still be empty, `fillGaps` sends someone to cover it. In the idle office (t = 0) every floor already has three people at those zones. A floor with no café (floor 2) uses the stand tables of a zone other than the collaboration zone.
- **Errands.** On seeded slots:
  - a coffee at a pantry counter (people only);
  - a look at a product display (the lobby and the showroom);
  - a word at a pod colleague's desk. The colleague stays seated and turns to the visitor.

**Destinations.** `spots.ts` reads them only from `building/plan.ts` FIXTURES (collaboration-table stools, pantry counters, stand tables, displays) and from `building/zones.ts`, plus `VISIT_SPOTS` beside a colleague's desk. No floor is special-cased.

- Collaboration tables use only stools with room to step out. Stools squeezed between two tables are excluded.
- Stools with a laptop are preferred.
- A floor with two cafés keeps the larger one.

**Motion.**

- Walking pace is the encounters' pace (`paceOf`, now in `encounterPose.ts`).
- The walk eases in and out over 0.6 s, with the legs tied to distance walked (`STRIDE_M`).
- Facing is taken over the 0.7 m around the walker, so a corner is turned through rather than snapped round.
- Turns on the spot last longer for larger angles: a quarter turn takes 0.5 s, a half turn 1 s.
- Getting up from the desk or sitting down on a stool blends through `stand`, never faster than 0.66 × walking pace sideways.
- People standing together at one table turn to each other and talk by turns.

## G4.1 record

- **Location (all new unless noted):**
  - `src/demo/officeLife.ts`: policy, seeds and timings, following the `demo/lobby.ts` pattern.
  - `src/scene/officeLife/{spots,outing,book,routes,plan,index}.ts`, `OfficeLifeLayer.tsx`, `officeLifeDebug.ts`.
  - `src/scene/encounters.ts` (`poseNow` asks office life first; comments).
  - `src/scene/encounterPose.ts` (pace constants moved here; comments).
  - `src/scene/PersonFigure.tsx` (drive rule only).
  - `src/scene/life/index.tsx` (mount only).
  - `e2e/office-life.spec.ts`.
- **Templates:** `demo/lobby.ts` (seeded, pure function of mission id and time), `encounterPose.ts` `legPose` (outing pose), `life/LobbyVisitors` / `lobbyPose.ts` (scene-side pose from demo data).
- **Canonical paths reused:**
  - Every pose reader goes through `poseNow`: figure, name tag (`liveAnchor`), markers, camera, walk-mode collisions and the intro planner. No second path was added.
  - Routes use `floorplan.bestRoute` / `findRoute` / `floorObstacles` / `freeSpots`.
  - The busy set is `projection.missionActorIds`.
  - The background-work schedule is `engine/ambient.ambientAt`.
  - The lobby uses `lobbyAt` + `lobbyPose`.
- **Boundary contracts:**
  - `poseNow(s, id)` keeps its signature and its null in Live Mode.
  - `WorkerPose` is unchanged; only existing `Activity` values are used.
  - `paceOf`, `WALK_M_PER_S` and `AI_WALK_M_PER_S` are now exported from `encounterPose.ts`. `encounters.ts` re-exports them.

## Guarantees and where they are tested

`src/scene/officeLife/officeLife.test.ts` checks each of these on all 5 Demo missions, sampled every 0.5 s of mission time:

- **Pure:** a re-plan gives the same plan, and poses asked forward and backward are equal.
- **Who never leaves:** anyone the mission or the lobby needs (step owners, both ends of a handoff, approvers, front desk, lobby hosts and workers), OFFLINE and automation workers. A digital worker is never away during its own background handoff (`ambientAt` links). A visited colleague stays at their desk, turned to the visitor.
- **How many:** 3 to 5 away per floor at every moment. Nobody on a floor starts to get up within 3.5 s of anyone else.
- **Zones:** the café and the collaboration tables of every floor are taken at every moment (f0-cafe, f0-collab, f1-cafe, f1-collab, f2-collab; floor 2's third lane uses storage-zone stand tables).
- **Where:**
  - Only layout destinations.
  - Routes go through no desk, wall or fixture: the inflated obstacle test is checked every 0.2 m.
  - Everyone stays on their own floor and on their own side of the section line.
  - Nobody comes within 0.75 m of anyone else up and about: office life, the mission's walkers and the lobby's visitors.
- **Motion:**
  - Never faster than the pace in any 1/30 s frame.
  - Under one third of the pace in the first and last 0.1 s of a walk.
  - Turns stay under 0.3 rad per frame.
  - `stand` is continuous.
  - Facing is never sideways at pace, and more than 20° off the way in under 5 % of walking frames.
- **Edges:** at t = 0 and t = end, nobody is walking or getting up.
- **Demo only:** nobody leaves in Live Mode, with reduced motion, or in a quiet office (`LIFE.quiet`). A source scan shows that only `scene/encounters.ts` and `scene/life/index.tsx` import office life. Nothing that computes the feed, a KPI, tokens, cost or value can read it.

Mutation check: I removed each rule in `book.ts` (capacity, links, clear, stagger) and the automation rule in `demo/officeLife.ts` one at a time. Each made its tests go red, 5 to 7 failures each.

`src/demo/officeLife.test.ts` covers the busy set, `mayLeave`, seeds, stay ranges and the limits.

## PersonFigure drive rule

A figure that is up and about (`activity !== "desk"` or `stand > 0`) counts as `near`. It is driven in full every frame at any distance, in every tier including Smooth, and never held. Before this, held poses were already limited to activity `desk`. Moving figures now also always get posture and arm work, and the rule is explicit.

e2e evidence in Smooth, walker `h_pharmacy_wh`: across 40 consecutive frames it moved in 39 and its thigh bone was posed in 39 (every frame whose clock advanced). The largest step was 0.023 m per frame.

## Gate (real numbers)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 4 errors, all in another worker's scratch files (`e2e/zz-look2-stats.spec.ts`, `src/scene/zz_look2_pose.scratch.test.ts`). None in my files. |
| `npx eslint src --max-warnings=0` | 0 |
| vitest, my files | `officeLife.test.ts` + `demo/officeLife.test.ts`: 2 files, 85/85 |
| vitest, related set | officeLife, encounters, encounterSequence, intro/**, introPath, lobby, life/**, ambient, codeHealth: 16 files, 345/345 |
| `npx vitest run` (full) | 170 files: 169 passed, 1 failed; 2613/2614 tests. The failure is `figureShaderLed.test.ts` "what the LEDs show in each state". It fails the same way with office life switched off, so it is not mine: it is the LED/look worker's in-progress file. |
| `e2e/office-life.spec.ts` (lock) | 1/1 passed, 42.3 s (`tmp/le-office-life/e2e-office-life-final.txt`) |
| `e2e/floors.spec.ts` (lock) | 1/1, 0 violations in all 8 views |
| `e2e/budget.spec.ts` (lock) | 2/2. Smooth default 60.2 fps. `budget-exceptions.json` unchanged (`[]`). |
| `node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250` (lock) | **exit 0** (`tmp/le-office-life/fps-probe.{txt,json}`). Smooth 59.0–59.9 fps in 10 of 11 scenarios. Auto 59.1–59.9. High 57.4–59.9. |
| GL lane | ANGLE Metal, Apple M2 (global setup passed) |

**Smooth follow-workflow.** In the full probe run this scenario read 47.9 fps, because a single frame took 1175 ms. Measured alone straight after, it read 59.9 fps with a 23 ms worst frame (`fps-probe-follow.txt`). An earlier full run had the same kind of one-off ~1.1 s frame in auto floor-1, which read 59.9 on rerun. Both look like the shared machine (other workers' dev-server reloads), not this slice.

**Draw calls.** People are the same figures moved, so no draw call was added: default 155 Smooth, 333–352 auto/high, tower-section 341/414.

**Plan cost**, measured in a since-deleted scratch test (vitest/node). Planning is per floor and only happens the first time a floor is posed:

- first floor of the first mission: 94 ms cold (route grid and first routes);
- later floors and missions: 3–57 ms each;
- routes are cached per roster across missions;
- the layer plans floors that are not in view in idle time, never forced into a busy frame.

The encounters schedule costs 3–20 ms per mission, for comparison.

**Extra regression e2e** (not in my gate; lock; `tmp/le-office-life/e2e-extra.txt`):

- **smoke-people:** 3/3.
- **life:** 5/6. "Live (with history)" failed on `pulse perMinute`, then passed 1 of 2 on rerun. Live Mode has no office life.
- **intro:** 4/5. "First frame within 1 s of the canvas" reads 2.10–2.14 s. It reads the same 2.10–2.12 s with office life switched off and its layer unmounted, so it is not this slice.

## Visual read (sub-agent, against tmp/le-hero-r3 01/04/09)

Captures are in `tmp/le-office-life/`: `floor-{0,1}-t0`, `tower-section-t0`, `floor-1-walking`, and canvas-only close-ups `floor-{0,1}-{stand,seat}-*` and `floor-1-walking-close`.

- **The office:**
  - At least as full as the references in the floor-0 and tower-section views, and borderline on floor 1. On floor 1 the people away from desks are tiny at the preset distance, and the watch panel hides part of the frame.
  - The section view shows people at the café and the collaboration tables on every floor, and nobody in the cut-away void.
- **Close-ups:**
  - Seated digital workers sit at table height with their hands on the laptop.
  - The walker is mid-stride in the aisle, facing the way, through nothing.
  - Standing café figures are upright and clear of the table, but their arms hang stiffly and the right hand is flat and splayed (see limits).
  - One seated figure without a laptop rested its hands on the bare table. Laptop stools are now preferred; I did not re-capture after that change.
- **Not verifiable at that size:** whether seated figures touch the stool, and whether feet touch the floor (cropped).

## Honest limits

- **Stool height.** The stool cushion is 0.53 m high and a desk chair is 0.445 m. The rig has no seat height, so a person on a stool sits about 8 cm into the cushion. This could not be seen in the captures (request 2).
- **Standing idle.** The rig has one standing idle clip, so a person alone at a counter or table stands with stiff arms. There is no cup in hand: the coffee mug exists only in the desk habit (request 2).
- **Digital workers' LEDs while walking.** The ambient overlay may mark a free digital worker WORKING, so its LEDs run blue while it walks. Office life keeps digital workers off outings only around their background *handoffs* (packets), not their desk-work cycles (request 1).
- **Shorter stays for digital workers.** A digital worker's stays are cut short when one of its background handoffs is coming up (it must be back first). People therefore hold most café stays, and digital workers hold most collaboration-table stays and chats.
- **A chat or stay can run past the end.** The finished office (t = end) can show it still under way, frozen. Nobody is mid-walk at either end.
- **The intro tour is sensitive to people near its path.**
  - What happened: the floor-2 third lane first used the collaboration zone's stand tables. The tour camera in m_finance passes 0.7 m from one of them at head height, and `intro/tour.test` "calm" read a jolt of 60.11 against a bar of 60.
  - What I changed: a lane with no café now goes to another zone's stand tables, which also spreads people over the floor. The test passes again.
  - What remains: the planner's sensitivity (request 3).

## Files

New: `src/demo/officeLife.ts`, `src/demo/officeLife.test.ts`, `src/scene/officeLife/{spots,outing,book,routes,plan,index}.ts`, `src/scene/officeLife/{OfficeLifeLayer.tsx,officeLifeDebug.ts,officeLife.test.ts}`, `e2e/office-life.spec.ts`.

Edited:
- `src/scene/encounters.ts`: `poseNow` asks `lifePoseNow` first. The stale "station" / "AutomationStations" comments at the approval wait and the packet handoff now say an automation worker asks from its chair and never leaves it. The pace constants moved out.
- `src/scene/encounterPose.ts`: `WALK_M_PER_S`, `AI_WALK_M_PER_S`, `paceOf` exported. Station comments fixed.
- `src/scene/PersonFigure.tsx`: the `moving` drive rule (one constant, one condition, a comment).
- `src/scene/life/index.tsx`: mounts `<OfficeLifeLayer />` and adds one comment line.

Scratch tests were deleted.

## Contracts

- `poseNow(s, id)`: Demo → office-life pose if that person is away or hosting, else the schedule's pose. Live → null, as before.
- `lifePoseNow(s, schedule, id)`: null in Live Mode, with `reducedMotion`, or while `LIFE.quiet`.
- `officeLifeOf(s, schedule)`: `{ rate, floorOf, floor(f), planned() }`, memoised per mission, roster, departments and schedule.
  - `floor(f)` returns `{ outings, byWorker, byHost, company, away }`.
- `planOfficeLife`, `allOutings`, `laneGroups`, `floorBoxes`.
- `window.__le_officeLife` (DEV): `{ state, missionId, tMs, away: [{ id, floor, purpose, zoneId, x, z, activity, moving }], planned, maxAway, frame }`.
- `OFFICE_LIFE` in `demo/officeLife.ts` holds every threshold:
  - at most 5 away per floor, 3 lanes;
  - stagger 3.5 s, overlap 3 s, early 30 s;
  - stays in seconds: seat 55–85, stand 35–55, coffee 10–16, chat 7–11, display 9–14;
  - cooldown 20 s;
  - walks 2–36 m.

## Requests to orchestrator

1. **`engine/ambient.ts` / `engine/projection.ts`.** Give no background work (WORKING state or ambient link) to someone away on office life. Then a walking digital worker's LEDs show resting rather than processing, and office life can drop its "no outing across a background handoff" rule, so digital workers could hold longer stays. The engine would need the office-life "away" spans without importing the scene: move the plan's timing into a demo or engine module, or pass an away predicate into `projectMission`. This needs a design decision.
2. **`humanRig.ts` (figures owner).**
   - A seat height on `WorkerPose` (or `driveFigure` input), so a stool at 0.53 m seats the hips on it rather than 8 cm into it.
   - A standing break pose for a stay at a counter or table: relaxed arms, the existing `mug` in hand for a coffee.
   - The rig's standing idle reads as a stiff A-pose with a flat hand in close-ups.
3. **`scene/intro/**` (INTRO).** The tour's clearance planner swerves with near-limit acceleration (`tour.test` "calm": 60.11 against 60) when a person stands about 0.7 m from its path. Please make the swerve gentler or widen the corridor, so that people standing anywhere along the indoor path cannot break the bar.
4. **Not caused by this slice:**
   - `e2e/intro.spec.ts:126`: first frame 2.1 s after the canvas (bar 1 s), the same with office life off.
   - `src/scene/figureShaderLed.test.ts`: red, the LED worker's file.
   - `e2e/scene.spec.ts`: does not type-check (another worker mid-edit: `drawn` declared twice), so I did not run it.
5. **Density follow-up:** floor 2 has no café zone, so its third lane stands at the storage zones' stand tables. If the owner wants a café look on floor 2, the zones owner should add a café zone (the plan's pantry at the front left has no zone today).

Not checked: `npm run build`; the full e2e suite (`scene.spec` cannot compile right now); dpr 2; a quiet-machine fps run; close-up captures after the laptop-stool preference.
