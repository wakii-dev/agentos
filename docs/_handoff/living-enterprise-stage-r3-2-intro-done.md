# living-enterprise — R3-2 slice `intro` done (cinematic tour with a real mission)

> Brief: owner 2026-11-08 "intro vào phải wow từ cái nhìn đầu tiên, dạo cty các góc cinematic, sẵn demo công việc flow chạy như nào luôn" (the intro must wow from the first glance, tour the company at cinematic angles, and show how a work flow runs).
> Date: 2026-11-08 · Machine: Mac, Apple M2, GPU lane ANGLE Metal (verified: `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`, Chromium 156) · No git writes.
> Resumed from the run the owner stopped at 17:50 and kept its work: shot list, C2 spline, clearance, routes, runner, overlay captions. Finished the open parts and fixed what was red.

## Status

| Gate | Result |
|---|---|
| `npx tsc --noEmit` | 1 error, in `src/scene/building/zz_density2.scratch.test.ts:75` (the DENSITY worker's scratch file, mid-edit). My files have 0 errors. The LED errors in `humanDigital.test` seen at the start have since gone. |
| `npx eslint src --max-warnings=0` | 1 error, in the same DENSITY scratch file. My files have 0. |
| `npx vitest run` on my files + codeHealth | 5 files / 51 tests passed: `intro/tour.test` 14, `intro/spline.test` 10, `introPath.test` 9, `IntroOverlay.test` 8, `codeHealth.test` 10 |
| `npx vitest run` (whole suite, run once before the last `IntroExterior` latch edit) | 165 files / 2501 tests passed |
| `e2e/intro.spec.ts` through the lock | **4/5 pass.** Red: "first frame within 1 s of the canvas", measured at 2.02–2.32 s over 6 runs. The cause is outside my files (Requests 1). Twice a test died because another worker's edit made the dev server reload the page mid-test; both passed when re-run alone. |
| `e2e/look.spec.ts` through the lock (another slice's spec, run because I changed the exterior) | 5/5. It went red after my exterior rework and is green again after the latch fix below. |

Measured on the play-through (`[intro]` line of `e2e/intro.spec.ts`, 1440×900, M2, other workers active):
- first picture 2.08–2.11 s after the canvas element appears;
- warm-up hold 1.3 s, then it moves;
- **longest frame gap while moving 48.9 ms, 0 gaps over 50 ms in 2936 frames**, tour 48.3 s;
- on the earlier runs: 47.7, 49.3, 50.0 and 50.5 ms; one run had a single 51 ms gap at the clock's seek cue (25.2 s);
- before the fix below: 156–165 ms at 0.3–0.6 s.

Planned length per scripted mission, 40–50 s, with every beat present (shots: tower · entry · rise · glide · arrival · approval [with the flow going on] · result · pullback · section · overview):

| Mission | Length (s) |
|---|---|
| m_today (default) | 48.3 |
| m_incident | 48.4 |
| m_finance | 49.97 |
| m_hr | 48.7 |
| m_vaccine | 49.0 |

## Files (all within YOUR FILES)

| File | Change |
|---|---|
| `src/scene/intro/tour.ts` | **Shot list planner**: transit starts from where the previous shot's push ended (this was a collision); aim made calm (`calmAim`); corner-aware pacing; indoor pace near the facade (`FACADE_M`), faster outside; when over budget the transits speed up step by step (`HURRY` 1.1/1.2/1.3), never the shots; glide routed through the clear point with the most people around it (`passingPoint`), gaze level at seated-head height 9 m ahead, turned towards people it passes; glide caption kept apart from the entry caption. |
| `src/scene/intro/routes.ts` | In or out of the building through the nearest *clear and reachable* pane (`viaGate`); `tryFloorRoute` returns null when no grid finds a way, where it used to fake a straight line through a meeting room. |
| `src/scene/intro/ways.ts` | `wayKeys` times points by weighted length: pace per leg plus `CORNER_S_PER_RAD` per radian of turn. New `calmAim`. |
| `src/scene/intro/story.ts` | A handoff ≤ 14 s after the decision is filmed inside the decision's shot, which stays on until the work has left (`CONTINUE_WITHIN_MS`, `LEAVE_MS`). A later one is an optional moment of its own (`continue`, dropped first only when over budget). |
| `src/scene/intro/warmup.ts` | Waits for the scene to settle before warming: nothing loading (drei `useProgress`) and no new material for 20 frames, at most 6 s. Root cause of the 160 ms hitch: the rigged people swap in after `worker.glb` loads and compiled mid-tour. Also precomputes skinned-mesh bounds and draws everything once off screen, hidden objects included. |
| `src/scene/intro/clock.ts`, `runner.ts` | The frame report lists the slow gaps (`slow: {t, ms}[]`) and is kept after the tour ends until the next playing. `firstFrameAt` = the second frame on the tower (the first is then on screen), set even while "pending". |
| `src/scene/CinematicIntro.tsx` | The camera is posed on the tower in a layout effect while "pending" (before, the first frame could be the overview for a frame). Warm-up after settle. Debug state adds `slow` and `overview`. |
| `src/scene/introPath.ts` | Opening key: whole tower, ground to the 125 m spire, inside the letterbox (`tgt [2,60,0]`, fov 40). `SECTION_KEY`: top-floor eye height, 46 m out, long lens (fov 36) so all three floors read as a cut-away. |
| `src/scene/IntroExterior.tsx` | The inside latch also re-arms while the tour is on its approach (`APPROACH_END_S` = ENTRANCE_T − 1.5). Without it, the look lane's hold at 9.2 s after 12.4 s kept the band hidden. |
| `src/ui/IntroOverlay.tsx` | `data-testid="intro-caption-bar"` on the caption strip. Nothing else changed. |
| `src/scene/intro/tour.test.ts` | **new**, 14 tests, see below |
| `src/scene/introPath.test.ts` | rewritten for the new contract (the old one tested the removed 18 s path: `INTRO_KEYS`, `samplePath`, `pchip`) |
| `src/ui/IntroOverlay.test.tsx` | bars and captions read through test ids and a planned caption (the old selector `.h-[10%]` and "a caption with no plan" no longer exist); adds caption rules |
| `e2e/intro.spec.ts` | **new**, 5 tests |
| deleted | my scratch files `src/scene/intro/zz_scratch{,2,3,4,5,_dur,_glide}.test.ts`, `e2e/zz_intro_probe.spec.ts` |

## Contracts

```ts
// src/scene/intro/tour.ts
planTour({ state, mission | null, speed, view }): TourPlan
TourPlan { duration; missionId | null; speed; shots: Shot[]; cues: MissionCue[]; captions: TourCaption[]; keys: CamKey[]; pos; tgt; fov: Track; missionAt(t); beatAt(t) }
Shot { beat: "tower"|"entry"|"rise"|"glide"|"arrival"|"handoff"|"approval"|"continue"|"result"|"pullback"|"section"|"overview"; start; end; fov; from; to: Pose; people: string[]; at: number | null }
MissionCue { at; kind: "start" | "seek"; tMs }   // on the store's own clock: autoAdvance at start, seek forward only, never during a story shot
TOUR_MAX_S = 50
// window.__livingEnterpriseIntro (DEV): hold(t | null); state(): { elapsed, duration, beat, warm, frames, maxGapMs, slowFrames, slow[], firstFrameAt, warmAt, missionId, shots[], cues[], captions[], overview: { pos, tgt } }
```

- **Store writes:** only existing actions: `reset`, `setAutoPilot`, `setSpeed`, `autoAdvance`, `seek`, `setIntro`. There is no second clock. Moments are framed with followCamera's `handoffShot` / `approvalShot` / `teamShot` for the projected state at that mission time.
- **Reduced motion:** still one rule, `introReducedMotion` (IntroOverlay), read by CinematicIntro.
- **Skip:** sets "done"; the cleanup restores the speed and lands the camera on the overview; the mission keeps running under the attract loop.
- **Replay:** sets "pending"; `beginRun` resets the selected mission to its start.

What the unit tests assert, for every scripted mission, for m_today redone by other people (same sorts, other floors first), and for Live with no mission:
- the beat order;
- 40 ≤ duration ≤ 50;
- subjects come from the mission's events, and the approval shot carries the approver;
- each moment happens on the planned clock while its shot is on;
- seeks go forward only and never fall inside a story shot;
- each story frame is on the floor of one of its people;
- `cameraBlocked` is null every 1/30 s against the world at that mission time (walls, slabs, stair, lift, furniture, people);
- C2: `joinSpikes` < 1.5 for velocity and acceleration of position, view direction and lens across every join;
- rest at the tower and at the overview;
- pan < 65°/s and indoor acceleration < 60 m/s²;
- captions: ≤ 6, ordered, not overlapping, ≤ 48 characters, vi + en, no banned words.

Mutation checks I ran: the aim limit off fails 6 tests; the old gate routing fails the collision test (m_finance pullback through a meeting room).

## Captures for the blind review: `tmp/le-intro/` (1440×900, Metal)

Files: `01-tower` (the held first frame), `02-lobby`, `03-glide`, `04-work-arrives` (packet in flight), `05-approval`, `06-result` (caption "Hoàn tất · $680 giá trị tạo ra"), `07-section`, `08-overview`. The e2e prints each capture's camera pose.

Every beat passed `__le_floorCheck` with 0 violations.

I have not judged these as final. A sub-agent's factual notes, to check against:
- **01:** spire inside, sky above.
- **02:** the stair is close on the left.
- **03:** glide over a lounge zone with almost no people in view.
- **04:** about 30 people and a packet.
- **05:** close shot of the rows.
- **06:** a counter blocks about ⅓ of the bottom of the frame.
- **07:** three floors cut away; few people on the upper two.
- **08:** HUD fading in.

## Left / stopped

**Beat 3 (the glide past people) is short of the brief.** The glide on floor 2 runs through the front lounge zone, where nobody is. The seated people are behind monitors facing away from the aisle. I tried three times and stopped under the 2-attempt rule:
1. turned the gaze towards nearby people;
2. routed through the clear point with the most people around it;
3. moved that point late in the glide and levelled the gaze.

The planner will pick up people as soon as some stand or sit in the zones it passes (DENSITY, office-life). See Requests 2.

## Requests to orchestrator

1. **First frame < 1 s (owners: building + figures).** The first canvas commit is one 1.6 s long task. CPU profile: `FloorInterior` → `interiorGeometry` → `building/batch.ts` about 0.94 s; `WorkerAvatar` → `avatarSkin`/`avatarGeometry` about 0.49 s; first `WebGLRenderer.render` program compiles about 0.27 s. Fix at their tier: build the interior geometry off the first commit (a module-level memo, or one floor per idle frame), and build the stand-in avatars once, shared or instanced. The intro holds its tower frame whatever comes later, so it is ready for that.
2. **People in the glide (DENSITY / office-life):** people in the front zones of floor 2, or a few standing or walking ones. Or approve a glide at about 2.2 m, over the monitors (the brief says human eye level, so I kept 1.7 m).
3. **Result frame foreground (followCamera owner):** `handoffShot` for the last handoff puts a counter or credenza within about 1–3 m of the lens. It needs a foreground check (low boxes in the lower third of the view) in `handoffShot` / `teamShot`.
4. **Seek cost (store/projection):** the clock's forward seek costs one frame of about 50 ms (`seek` → `projectMission` → React re-render). It is the only frame at the 50 ms line.
5. **Speech bubbles during the intro (HUD/encounters):** a scene bubble ("Đây là 3 việc cần anh chị quyết định.") shows in the section beside the result caption. Consider hiding bubbles while `intro !== "done"`.
6. **Floor artefact in the approval frame (life/building):** a stair-stepped orange/yellow pattern on the floor zone mats, probably shadow acne.
7. **e2e isolation:** Playwright reuses whatever dev server is on :5290. Another worker's edit reloads the page mid-test (seen twice today), so run the gate in a quiet window. `playwright.config.ts` is not mine.
8. **For the gate:** the intro draws all floors in full (floorView `intro`). When it lands on the overview, the floors below switch to shell; I saw no pop in the captures, but nobody has looked at that frame closely.
