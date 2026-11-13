# living-enterprise — R3-2 DENSITY done

> Owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều" (at a glance the three floors look empty). Date: 2026-11-08 · Machine: Mac, Apple M2, ANGLE Metal · No git writes.
> This run resumed the slice that the owner stopped at 17:50. Most of the slice was already in the tree, and part of it was already in the WIP commit 4efb0497 (zones, density measure, meeting rooms). This run audited that work, kept it, finished it and gated it.

## Cause (verified)

In the earlier roster, floor 2 held 5 departments and 44 people. Floors 0 and 1 held 2 departments each, with pods of 4 to 6 people against 6 to 8 upstairs. The floor area the pods did not use was bare tile.

## What the slice does

- Roster rebalanced. FPT Shop and the Long Châu pharmacies have three teams each (`THIRD_TEAMS`). A second pass (`FULL_PODS`, 9 roles) grows the pods on floors 0 and 1. The limits come from camera framing (`defaultFrame.test`, `parallel/frame.test`) and from backlog volumes. People per floor are now 29 / 28 / 44 (floors 0 / 1 / 2). There are 14 pods and 101 seated people.
- Zones come from data. `src/scene/building/zones.ts` (already in the WIP commit) lays out every non-pod cell from templates on the pod grid: meeting hubs, boardroom, collaboration tables, pantry/café, storage, library, showroom, focus booths and window seating. Each floor's dressing comes from the `ZONES` list, with no special case per floor.
- Meeting rooms have people at all times. `src/demo/meetings.ts` now runs every room on one session-and-break cycle that spans the whole mission, including the idle office at t = 0 and the finished one. A floor's two rooms take turns, so every floor has exactly one room in session with 3 to 5 colleagues. Those colleagues are illustrative only: no name, not on the roster, never in a KPI. Demo only.

## Coverage, as defined and gated

Definition (`src/scene/building/density.ts`, used by both tests):
- Sample one storey's floor on a 0.5 m grid.
- Keep only the samples the tower-section camera sees: inside the frame; on upper floors only behind the section line; on a lower floor only along sight lines that pass under the slab above; never the atrium void.
- A sample counts as covered when it lies on a pod rug or a zone rug, or within 0.5 m (half a walking lane) of a desk, chair, fixture, column or plant.

| Measure | Floor 0 | Floor 1 | Floor 2 |
|---|---|---|---|
| Unit (`density.test.ts`, preset pose, 1440×900) | 78.8 % | 81.5 % | 79.5 % |
| e2e (`e2e/density.spec.ts`, live camera, 1440×900) | 78.8 % (3875/4915) | 81.5 % (3893/4774) | 79.5 % (3770/4743) |
| e2e, 1280×720 | 77.7 % | 81.6 % | 79.7 % |
| Without zone rugs (furniture and people only, logged, not gated) | 47.7 % | 54.4 % | 61.6 % |
| Meeting colleagues seated at t = 0 (e2e) | 3 | 5 | 4 |

Honest caveat: one rug carries floor 0. The lobby's stone inlay (`f0-lobby`, 17 × 14 m, `fill: false`) adds 12.8 points to floor 0. Without it, floor 0 is about 66 %, below the 70 % bar. The next-largest single zone on any floor adds 4.7 points. See request 1.

## Gate (run on this tree; other workers were editing at the same time)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 7 errors, none in DENSITY files: `avatarSkin.ts` and `humanDigital.test.ts`, which LED is editing. The errors changed between runs (introPath went green, avatarSkin went red), so another worker is mid-edit. |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` (full suite, start of run) | 155 files passed, 4 failed. 2376 tests passed, 6 failed. Every failure is in `humanDigital`, `avatarSkin`, `introPath` or `IntroOverlay` (LED and INTRO), the same set as at the hold. |
| vitest, own files (`src/demo/**` plus building `density`, `zones`, `meetingRooms`) | 454 / 454 passed. roster 175, meetings 22, missions 67, feed 91, lobby 23, backlog 17, pods 15, brands 10, day 8, density 10, zones 13, meetingRooms 3 |
| vitest, wider related set (demo, building, pods, defaultFrame, parallel, ambient, people, chairs) | 25 files, 611 / 611 passed |
| `e2e/floors.spec.ts` (lock) | 1 passed, 0 violations, 16.9 s |
| `e2e/density.spec.ts` (lock) | 1 passed, 11.4 s |
| `e2e/budget.spec.ts` (lock) | 2 passed, 1.3 min; `budget-exceptions.json` unchanged (`[]`); Smooth default view 60.2 fps |
| `node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250` (lock) | exit 0. Smooth 59.2–59.9 fps in all 11 scenarios (vsync-capped). Auto 57.1–59.9, High 59.3–59.9. |
| GL lane | `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`, Chromium 156.0.8078.4: the global setup passed on the Mac GPU |

Draw calls over the 250 target (a warning, not a gate): Smooth tower-section 345, presentation 382, xray 270, day 348. Auto and High: default about 317, tower-section 415, presentation 456. The probe ran at dpr 1, with the dev server on :5290 that was already running.

Logs and captures are in `tmp/r3-density/`: `floors.txt`, `density.txt`, `budget.txt`, `fps-probe.txt/json`, `tower-section-*.png`, `captures/*-high.png`.

## Visual read (sub-agent, against tmp/le-hero-r3 01 / 04 / 09)

- Fullness is better than the reference in the default and follow views: about 20 or more figures against 8, and people in the glass rooms.
- Worse than the reference, not from DENSITY:
  - Digital workers render as magenta or cyan checkerboard bodies with no faces (LED is mid-edit on `avatarSkin` and `figureShader`).
  - The follow view is darker than reference 04.
  - On `floor-1`, the stair stringers poke up past the ceiling line.
  - On `floor-0`, the facade fills the bottom-left foreground.
- Still reads as empty:
  - Floor 0: the lobby centre (bare stone round the stair) and the empty collaboration bench desks.
  - Floor 1: the café, which has no people.
  - Floor 2: the front half round the stairwell in the single-floor view.
  - The floor presets frame about half bare floor.

## Files changed (DENSITY, uncommitted)

| File | Change |
|---|---|
| `src/demo/rosterRolesMore.ts` | `THIRD_TEAMS` (was `MORE_ROLES`) and new `FULL_PODS` (9 roles). `MORE_ROLES = [...THIRD_TEAMS, ...FULL_PODS]` is unchanged as an export. |
| `src/demo/layout.ts` | Header plan comment for 14 pods and their zones; two comments fixed (mojibake "ChÃ¢u"). No data change compared with HEAD. |
| `src/demo/meetings.ts` | Continuous session-and-break cycle; a floor's rooms (`f<floor>-` prefix) take turns. Signatures unchanged. |
| `src/demo/roster.test.ts` | Count edits plus one new test (listed below) |
| `src/demo/meetings.test.ts` | Rewritten for the new cycle (listed below) |
| `e2e/density.spec.ts` | New: live-camera coverage of at least 70 % on every floor at 1440×900 and 1280×720, plus meeting colleagues on every floor at t = 0; captures saved |
| `src/scene/density/probe.scratch.test.ts` | Scratch, deleted (along with a second scratch probe this run added; the folder is gone) |

`zones.ts`, `density.ts`, `meetingRooms.ts`, `MeetingPeople.tsx` and the floor dressing were already in the WIP commit. This run did not edit them.

### Test edits, each one the intended new behaviour

1. `roster.test.ts`, "adds N roles": 35–40 became 45–50 (the `FULL_PODS` roster growth is the brief).
2. `roster.test.ts`, "about N people on the floor": 85–95 seated became 96–104 (same reason; now 101).
3. `roster.test.ts`, new test: every floor seats at least 27 people and at least 60 % of the busiest floor (the owner's complaint as a test).
4. `meetings.test.ts`: "two sessions a room" became "at least 2, in order, each a session long". "Mostly in session" became "some in session and some free at every moment, t = 0 and the end included". A new test asserts exactly one room in session per floor at every moment. "Meeting rooms with people" in the brief means the idle office must show them.

No other test was edited. Missions, backlog, defaultFrame, parallel/frame and ambient tests pass unedited.

## Contracts

- `MORE_ROLES` and `meetingsOf(mission, rooms)` / `meetingsAt(mission, rooms, t)` keep the same signatures.
- New convention: a `MeetingRoom.id` prefix `f<floor>-` groups a floor's rooms; a room without the prefix is its own group.
- `DENSITY_MIN = 0.7` and `floorCoverage(view, floor, covers)` in `building/density.ts` are the one measure, used by the unit test and the e2e test.

## Left / Requests to orchestrator

1. **Lobby (floor 0) is bare, and floor 0 relies on its inlay to reach 70 %.** Make `f0-lobby` a furnished zone: a `lobby` template in `zones.ts` `furnish` with a waiting lounge, product plinths and plants. Seat waiting visitors at the lobby sofas from `src/demo/lobby.ts` (I can write the data), drawn by `scene/life/LobbyVisitors.tsx`. Then stop counting zones with `fill: false` as rugs in `density.ts`. Owners: building/** (xray/perf) and life. I did not do this because those files are outside my list.
2. **Unoccupied collaboration and café zones.** `office-life` (queued) should send its 3–5 free staff per floor to `cafe` and `collab` zones first. `ZONES` already lists them by kind.
3. **Floor presets frame about half bare floor** (`floor-0/1/2`; `src/engine/presets.ts`). Reframe toward the occupied back half. The floor-0 foreground facade and the floor-1 stair stringers above the ceiling (`building/Stair.tsx`) should go to their owners. `floors.spec` does not catch either.
4. **Not DENSITY:** the checkerboard digital-worker figures and the darker follow view should be checked by LED and CRISP before the blind review.
5. Draw calls in tower-section and presentation are over the 250 target in every quality, while fps holds at 60 on the M2. If a gate needs them under target, instance the zone fixtures per kind across floors (`floorInterior.ts` batches them per floor today). That is perf/building scope.

Not checked: `npm run build`; a full e2e run; dpr 2 (Retina); a quiet-machine fps (other workers were running).
