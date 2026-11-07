# living-enterprise — Stage 4 (scene: visible coordination) — done

> App: `apps/living-enterprise`. No new dependencies, nothing committed, no git state changed. Files stayed inside the scene's Stage 4 list (`src/scene/**`, `src/engine/presets.ts` untouched in the end, `src/demo/*` untouched, `e2e/scene.spec.ts`, this file).
> Evidence dates: exit gate and the full scene lane 2026-11-07, 11:10–11:45 local, on the shared dev server :5290 (SwiftShader, `data-render-tier="degraded"`).
> **Read this first:** streams and the follow camera work and are asserted in a real browser, including a pixel-measured direction. The two visual-polish items (faces, Bitexco) are **not** visible on SwiftShader and are reported as unverified, with reasons.

## Exit gate

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors repo-wide at 11:40 (earlier in the stage other agents' files had mid-edit errors in `store.ts` / `MissionHud.tsx`; none were mine) |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | **58 files, 907 tests pass** (the `AppShell.test.tsx` red from the start of the stage is gone; it was the shell agent's) |
| `npx playwright test e2e/scene.spec.ts --workers=1` | **5 passed, 3.1 min** (`tmp/living-enterprise-captures/scene-lane-final.log`) |

Every `.tsx` I touched is ≤ 251 LOC (largest `Nameplate.tsx` 244); `e2e/scene.spec.ts` 380 LOC.

## Files changed

| File | LOC | What |
|---|---|---|
| `src/scene/linkSlots.ts` | 251 (rewritten) | Directional stream: sender's screen → receiver's emblem, core tube with a head/tail shader (normal blending, saturates to the sender's kind colour), additive halo, comet head travelling to `STREAM_LAND = 0.42`, 7 comet-shaped packets behind the head, source glow, landing ring pulse (`landingPulse`), lite tier (4 packets) |
| `src/scene/CollaborationLinks.tsx` | 117 | Draws streams only for live links whose sender is a digital worker; `lite` prop; writes `sceneDebug.streams` |
| `src/scene/streams.ts` | 35 (new) | One answer for "which links are streams": `streamsOf`, `inStream`, `landingAt`, `travellingStream` |
| `src/scene/followCamera.ts` | 161 (new) | `follow-workflow` preset: `followKey` (mobilize sweep → done → handoff → settle on receiver → approval → current worker), `followShot` (`teamShot` keeps the pod lead in frame ≤ 4.6 m, `handoffShot` holds both ends and the arc apex, `approvalShot` shifts the aim away from the approval card, `WIDE_SHOT` on completion), `approvalCardSide` |
| `src/scene/cameraShots.ts` | 101 (new) | The overview's auto-framing moved out of the rig: `autoFrameKey`, `autoShot`, `closeupOf`, `obstaclesNow` |
| `src/scene/CameraRig.tsx` | 232 (was 274) | Three modes `off / overview / follow`; follow re-frames when the key changes, tracks a walking subject, any pointer/wheel disarms; DEV telemetry (preset, following, shot, target, position) |
| `src/scene/sceneDebug.ts` | 36 (new) | `window.__le_scene` (DEV): `streams`, `activeLinks`, `preset`, `following`, `shot`, `target`, `position`, `seen`, `ready` |
| `src/scene/SceneTelemetry.tsx` | 28 (new) | DEV only, subscribes to the store (not per frame) and tallies the encounters shown in the current mission into `seen` |
| `src/scene/Nameplate.tsx` | 244 | Receiver's plate flashes (`data-landing="true"`, accent outline) on landing; both ends of a stream keep their plates up and sort first |
| `src/scene/KindBadges.tsx` | 111 | Receiver's emblem swells with the landing pulse; `MIN_M` 0.22 → 0.15 so a close-up emblem no longer looms |
| `src/scene/Office3D.tsx` | 105 | Passes `lite` to the streams; mounts `SceneTelemetry` in DEV; exposes `__livingEnterpriseCamera` in DEV |
| `src/scene/encounters.ts` | 491 | Scheduler fix (task 5): deliveries to someone who owns no step are planned after deadline-bound handoffs; a call must begin before the receiver's step ends, else a word from the desk |
| `src/scene/encounterSequence.test.ts` | 58 (new) | 15 tests: every encounter starts before the receiver's step ends, never before its handoff, never after the mission; the sender's next step has not begun |
| `src/scene/figureShader.ts` | 215 | Deeper eye sockets, brow ridge, cheekbone and temple shading, thicker brows (program key `figure-body-4`) |
| `src/scene/figureLook.ts` | 379 | Hair: a fringe variant (`fringe`) by id → 24 hair variants instead of 12 |
| `src/scene/SaigonLandmarks.tsx` | 115 | Bitexco: rounded crown instead of a needle, oval plan 0.78, helipad as a thin disc at 191 m with a lit rim, finer facade cells |
| `src/scene/WorldBackdrop.tsx` | 175 | One more city ring: 70 slender 60–112 m towers at 420–3600 m |
| `e2e/scene.spec.ts` | 380 (new) | The scene lane, see below |

Not touched (and still mine to touch next time): `src/engine/presets.ts`, `src/demo/{workers,humans,departments}.ts`. The pods data already keeps every digital worker within 3.5 m of its lead (`src/demo/pods.test.ts`), so no seat moved.

## Tasks

| # | Task | Status | Evidence |
|---|---|---|---|
| 1 | Handoff streams that read as "A hands work to B" | **PASS** | Drawn only while a link is live and the sender is digital (e2e "a stream is never sent by a person…": `activeLinks: 1, streams: 0` at the Ops Director's handoff; `streams: 1` at the coordinator's; toggle → 0). **Direction measured in pixels** along the core's own projected path, captures on vs off: `head at u=0.59; profile … 0.40:160 0.45:268 0.50:453 0.55:473 0.60:457 0.65:276 0.70:32 0.75:0 0.80:0 …` (sum of RGB deltas; bright just behind the head, nothing ahead). Receiver's plate `data-landing="true"` at the landing; emblem swells (code, not measured). Reduced motion: steady arc, no travel (`uSteady`), covered by the rewind test under `setReducedMotion(true)` only for brightness. Quality tiers: `lite` drops to 4 packets; halo stays (without bloom it is what gives the core a body) |
| 2 | `follow-workflow` camera | **PASS** | e2e: preset set → `following: true`; at the handoff `shot = handoff|w_coordinator|w_export` and the target lands within half the link length + 2 m of the midpoint; at landing `shot = worker|w_export` and the target within 4.5 m of the receiver's seat; approval → `shot` matches `/^approval\|/` and the target within 6 m of the approver; completion → `shot = done`, camera `y > 14`; `setCameraPreset("isometric")` → `following: false`. Tweens are `CameraControls.setLookAt(..., true)` with `smoothTime` 1.3 (auto) / 0.55 (tracking); camera spots are filtered by `blockedAt` + `trackBlocked` in `pairShot`. Mobilizing sweep implemented (`mobilizeKey`, 1.4 s per worker) but **no `store.commission` existed to drive it** (grep: 0 hits) — unit-level only, not exercised |
| 3 | Pods verified in a real browser | **PASS with a visual caveat** | e2e "team pods": 14/14 digital workers ≤ 3.5 m from their lead (store data), `w_coordinator.supervisorId === "h_ams_lead"`, `pods` group has 5 children (5 rugs), 5 `pod-banner-*` visible at the default camera, each inside the viewport, ≥ 30 px tall, **pairwise non-overlapping**. Captures `pods-default.png`, `pods-isometric.png`. Blind read (sub-agent, text only): default camera shows all 5 banners readable; only **2 rugs are visible** at eye level (the rest are flat on the floor behind desks and cards) and 4 of 5 from the isometric preset (the green one under cards); humans read warm/unlit, digital emblems visible |
| 4 | Rewind black frame | **NOT REPRODUCED** | e2e "rewind path": centre brightness (320×320, mean luma) through: running at ×16, five backward scrubs, jump to 0, mission switch mid-run, finished, reset, reduced motion + follow preset + three scrubs; all on the degraded tier. 14 readings, min **29.2** (the completion modal over the stage), none < 6. Also ruled out by reading the code paths: `projectMission` is pure at t=0 (snapshot has 0 links, workers at base state), the camera cuts under reduced motion but never to a pose inside geometry (`WIDE_SHOT`/`pairShot` are clamped inside the floor plate), and `Effects` is off on the degraded tier so no post pass runs on an empty input. **Not called fixed**: no reproduction, and the original sighting was on Metal with bloom, which this lane cannot run |
| 5 | Encounter sequencing test | **PASS, fixed** | `encounterSequence.test.ts` was red before the fix: `call w_legal>w_reporting for notify: starts at 674140 but the step ended at 642000` (m_hr), because the delivery walk to the Labour specialist was planned first and took the sender's only free minutes. Fix in `encounters.ts` at the scheduler, not the content: deliveries (receiver owns no step) yield to deadline-bound handoffs, and a call must start ≥ 1.2 s before the receiver's step ends or becomes a word from the desk. All 144 + 15 scene tests green; the in-person share test (≥ 40%) still passes |
| 6 | Face-to-face share measured in the browser | **PASS** | e2e "how work changes hands": the real store is driven through every mission second by second (`seek` 0 → `durationMs`), `SceneTelemetry` tallies what `encounterAt` shows. Per mission: m_today 5 in person / 4 remote · m_incident 5/2 · m_finance 5/1 · m_hr 3/4 · m_vaccine 4/3 → **22 / 36 = 61 % in person**, 0 briefs |
| 7 | Visual polish within procedural limits | **PARTIAL — unverified** | Code landed (see Files). Blind read of before/after captures found **no visible change** for faces and **Bitexco not visible** in the intro frames; Landmark 81 is recognisable (stepped bundle with spire, ~180 px at the right edge of `intro-1.png`). See "What needs dedicated graphics work" |

## Captures (listed by path; `test-results/` is wiped by every Playwright run, so copies live under repo `tmp/`, gitignored)

`tmp/living-enterprise-captures/scene/`: `default-view.png` · `live-handoff.png` · `landed-on-receiver.png` · `approval-gate.png` · `mission-completed-wide.png` · `top-down-pods.png` · `pods-default.png` · `pods-isometric.png` · `intro-1.png`, `intro-2.png`, `intro-3.png` (skyline, after) · `face-after-crop.png` · `before/` (same names pre-polish: `default-view`, `approval-gate`, `landed-on-receiver`, `pods-isometric`, `intro-1..3`, `face-before-crop`). The spec also writes the same files to `apps/living-enterprise/test-results/scene/` on each run.

Blind reads were done by a sub-agent that saw only the images (3 rounds). What they confirmed: office, rugs, team cards, dark name tags, approval panel, the receiver tag's bright outline, the arc present in both handoff frames. What they could not confirm from a still: the arc's direction (they read it as a uniform band). The pixel profile above is why I trust the direction over that read: against the bright window band the cyan core loses contrast to a human eye on a still, but the measured head/tail is there. Two readers also flagged **"a detached yellow diamond / cyan ring with no figure under it"** in `live-handoff.png` and the first `default-view.png`: these are the emblems of people hidden behind a team card or a pillar (the emblem is billboarded and not occluded by DOM cards). Pre-existing; logged below.

## Decisions made alone

- **Streams start at the sender's screen, not their head**, and land on the receiver's emblem (0.5 m above the head): the work leaves the workstation and arrives at the person. The owner said "rising from the sender's desk".
- **A person never emits a stream** (`streamsOf` filters `from ∈ humans`); their handoffs are shown by the encounters only. The link still counts in `activeLinks`.
- **Core uses normal blending, halo additive.** Pure additive (the previous arcs) blew out to white without bloom on the degraded tier, which is where every browser check runs.
- **Both ends keep their name tags while a stream runs** and the receiver's is exempt from the "listening hides the tag" rule; otherwise "A hands to B" has no B.
- **Follow mode does not rewrite `store.camera.preset` when the user drags**: the picker still says "Theo luồng công việc" while the rig has stopped following. Writing the store would tween the camera away from where the user just put it. Open for the owner (see Requests).
- **`store.commission` is read defensively** (`commissionOf`, optional chaining) and the sweep is 1.4 s per worker; nothing drives it yet.
- **Captures are copied to `tmp/`** because Playwright empties `test-results/` at the start of every run, other agents' runs included (my first set was erased by the command agent's run).
- **Pixel check skips samples under DOM cards** (`elementFromPoint` → `.nameplate-hit`) in either state: the receiver's tag moves with the stream, so those pixels are the tag, not the stream.
- Scheduler ordering change is global (all missions): deliveries after deadline-bound handoffs. Shares moved to 22/36 = 61 % with 0 briefs; all existing encounter tests still pass.

## Requests to other agents / owner

- **command (store)**: when `store.commission` lands, the scene reads `commission.phase === "mobilizing"` and `commission.workerIds` (`followCamera.ts: commissionOf`). If the shape differs, only that function changes. Please also set `camera.preset = "follow-workflow"` *after* `startMission`, as the contract says; the rig frames the current step immediately.
- **shell / command**: on a user drag in follow mode the rig stops following but the header picker still shows the follow preset. Either accept the mismatch, or let the scene call a store action that changes the preset **without** issuing a camera request (a new `CameraRequest` would move the camera). I did not add one: `store.ts` is not mine.
- **shell**: in `mission-completed-wide.png` / `top-down-pods.png` the completion modal covers the whole stage ("Tiếp tục" overlapped by the "Giao nhiệm vụ" bar; one frame showed `$0` with an empty lower half while the other showed `$680` for the same moment). The wide shot underneath is there (`position.y > 14` asserted) but cannot be seen.
- **owner**: rugs are hard to see from the eye-level default camera (2 of 5 visible); the banners carry the pods there. If 5 visible rugs at the default view matter, the default pose or the rug (a low plinth instead of a flat decal) has to change.

## What needs dedicated graphics work (said plainly)

- **Faces**: on SwiftShader the app uses the procedural fallback figure (`isSoftwareRenderer` → `simple`), so the `figureShader.ts` face changes are **not visible in any capture here**; the captures show the dot-eyed `avatarGeometry` heads. On a real GPU the rigged figure with the shader face is used, and that is what I changed. Even there, a per-pixel painted face on a 1.5 k-vertex mannequin will not pass for a person at a close-up: this needs a modelled head (eye sockets, nose, lips as geometry) and a skin shader with subsurface, i.e. an asset, which the procedural-only rule forbids.
- **Bitexco**: now a rounded-crown lotus profile with a cantilevered helipad and a lit rim at 191 m, but it stands 1.5 km out at `(1324, −704)` and did not appear in either intro frame the reader saw; whether it is behind the HQ tower, out of the window band, or just too small was not established. A recognisable Bitexco wants a modelled oval tower with vertical fins and a sculpted helipad, placed where the intro path actually looks.
- **Landmark 81** reads (stepped bundle, spire). The skyline still reads as one height band plus Landmark 81 and the bridge; 70 more mid-rise towers did not change that perception at 0.4–3.6 km.

## Pre-existing issues seen, not fixed (not in scope)

- Emblems (yellow diamond, cyan ring, green gear) show through DOM team cards and in front of pillars with no visible figure under them (`KindBadges` is 3D, cards are DOM).
- A "grey speckle column" on pillars in several frames: the occluder dither fade (`occluders.ts`), reads as noise on SwiftShader.
- From the isometric preset the camera is outside the glass and the mullion grid draws over the whole interior.

## Chưa kiểm (not checked)

- Chưa kiểm: anything on a real GPU — bloom over the streams, the rigged figures and the shader faces, frame rate, how the comet head and the landing pulse feel in motion. All evidence is SwiftShader stills and store/pixel reads.
- Chưa kiểm: the mobilizing sweep against a real `store.commission` (none exists).
- Chưa kiểm: the follow camera during a *running* mission at ×4 (every e2e step seeks while paused, so the per-frame tracking of a walking subject in follow mode ran only in code review).
- Chưa kiểm: the approval shot's "card side" shift with the card actually on screen at the asserted moment (the approver-distance assertion passed; which half the card was on was not recorded).
- Chưa kiểm: the rewind black frame on Metal with bloom, where it was first seen.
- Chưa kiểm: Bitexco's placement relative to the intro camera path; the face polish visually; the hair fringe variant visually.
- Chưa kiểm: `npm run build`, `npm run e2e` (full suite incl. other agents' specs), deploy, senior review (G8), secret scan. Nothing is committed.

---

# Round 2 — blind-review defects S1–S6 (scene)

> Brief: `/tmp/le-round2.md` §SCENE. Evidence 2026-11-07, 12:00–13:05 local, shared dev server :5290, SwiftShader (`data-render-tier="degraded"`, fallback figures). Nothing committed, no git state changed, no dependency touched.

## Exit gate (round 2)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors repo-wide at 13:00 (a `KpiBar.tsx` type error from the shell agent's mid-edit was present 12:05–12:40 and is gone; none were mine) |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | **60 files, 930 tests pass** (+23 scene tests: `sightline.test.ts` 7, `nameplateLayout.test.ts` +2, the rest unchanged) |
| `npx playwright test e2e/scene.spec.ts --workers=1` | **8 passed, 5.6 min** (`tmp/le-hero-r2/scene-lane.log`). One earlier full run had the rewind test fail with `__livingEnterpriseStore` undefined mid-test (the page reloaded; most likely a Vite full reload from another agent's edit on the shared server — not verified); it passed alone and in the final full run |

Every `.tsx` ≤ 233 LOC (largest `Workstation.tsx` 233, `CameraRig.tsx` 222, `NameplateProjector.tsx` 210); `e2e/scene.spec.ts` 544.

## Root causes found (why the reviewer saw what they saw)

1. **S1** — the rig had a second automatic mode, `overview`, that auto-framed the active worker / encounters whenever a mission played, attract loop included (`autoFrameKey` → `workPose` at 2 m). The default view never held. Removed: the camera moves by itself only in `follow-workflow`.
2. **S3 (biggest)** — on the SwiftShader fallback figure the seated head is ~0.08 m forward of the chair, but every head-borne marker (emblems, tags, bubbles, stream landing) used the rigged model's 0.29 m lean (`SEATED_HEAD_Z`). On every capture the markers sat a hand's width in front of their owners. Plus `WorkHalo` (violet torus + Sparkles) hovered 1.15 m over a WORKING worker's **desk**, staying there when they walked off — the "purple ring in mid-air". Plus the emblems floated 0.5 m up with nothing joining them to the head.
3. **S4** — `pairShot` only required the camera spot to be inside the office; for a long handoff no side-on spot is, and the fallback clamped a spot that left one end out of frame or behind a column. The arc's apex (2.6 + 0.12/m) projected at the pod banners' height, so banners (DOM, z-index 30) covered the stream.
4. **S6** — bubbles were laid out after the banners and could be nudged up to 480 px (the layout's far `search`), with a fixed centre tail; a banner could also slide between bubble and speaker.

## Files changed (round 2)

| File | LOC | What |
|---|---|---|
| `src/scene/CameraRig.tsx` | 222 | Only `follow-workflow` moves the camera; the overview auto mode and `unsubscribeAuto` are gone; a close-up still keeps its person in frame when they walk (what the user asked for). Writes `followFocus.id` / `sceneDebug.subject` / `sceneDebug.frame` |
| `src/scene/cameraShots.ts` | 43 | `autoFrameKey` / `autoShot` deleted (dead); `closeupOf`, `isAway`, `obstaclesNow`, `standingBodies` kept |
| `src/scene/followCamera.ts` | 180 | `pairShot`: candidates swing from side-on to over-the-shoulder (±83°), at 1×/1.35×/0.75× the distance, every one pulled inside the office first; the first spot with BOTH ends inside ±30° of the lens axis and unhidden by a column/plant wins (`seesBoth`), then face, then clear |
| `src/scene/followFocus.ts` | 23 (new) | `followFocus.id` (the beat's subject) + `subjectOf(key)`: worker / mobilize → that worker, handoff → receiver, approval → approver |
| `src/scene/sightline.ts` | 56 (new) | `headHidden(camera, head)`: exact segment–box test (slab, not sampled) against `TALL_BOXES` = columns (to the ceiling) + plants (foliage to 2.4 m), at the height the line passes the box |
| `src/scene/sightline.test.ts` | 53 (new) | 7 tests: hidden behind a column, not beside it; a 40 m line never misses a 0.6 m column; a column hides from any height, a plant only below its foliage; sitting against a column; `subjectOf` |
| `src/scene/liveAnchor.ts` | 40 (new) | `liveAnchor(s, person)`: head + feet RIGHT NOW (seated lean from `figureProfile`, stand rise from `pelvisY`); `markerExempt` (selected / hovered / stream end / follow subject / on their feet keep markers even behind a column — the columns fade for them) |
| `src/scene/figureProfile.ts` | 26 (new) | Which figure is drawn and its seated head lean: rigged 0.29 m, simple 0.08 m. Set once by `Office3D` |
| `src/scene/anchors.ts` | 228 | `EMBLEM_LIFT_M` shared; `workerAnchor().head` uses `seatedHeadZ()` |
| `src/scene/emblem.ts` | 30 (new) | Emblem size / stem length / `emblemTop(distance)`, shared by emblems and tags |
| `src/scene/KindBadges.tsx` | 184 | Emblem just over the head on a thin stem (constant ~10 px), kind-coloured **halo at the feet** (ring + 20 % disc, instance colours) following the live position, lead diamond on its own stem; hidden (size 0) when `headHidden` and not exempt; writes `sceneDebug.hidden`. 8 instanced draws |
| `src/scene/FollowMarker.tsx` | 51 (new) | White ring at the follow subject's feet with a 1.2 s pulse ring (steady under reduced motion); gone when not following |
| `src/scene/Nameplate.tsx` | 134 | Card only (projector split out); `data-follow` brightens the subject's tag; bubble tail at `--tail-x`, flips to the top via `data-tail="up"` |
| `src/scene/NameplateProjector.tsx` | 210 (new, from Nameplate.tsx) | Order of claim: priority tags (speech, stream ends, follow subject) → the **lane down to their head** → pod banners (also kept off every live **stream's projected arc**) → everyone else. Tags above the emblem, never through it. Hidden with the figure (`headHidden`). `MAX_SHIFT_PX` 150: a tag that would stray further is hidden, not misplaced. `command-composer` / `command-pill-wrap` added to the chrome list. Writes `sceneDebug.heads` |
| `src/scene/nameplateLayout.ts` | 84 | `layoutPlates(..., maxShift)` |
| `src/scene/nameplateLayout.test.ts` | 77 | +2 tests for `maxShift` |
| `src/scene/linkSlots.ts` | 262 | Arrow-head cone instead of a stretched sphere, chevron packets (direction readable in a still, also under reduced motion); arc lift 1.4 + 0.04/m, max 1.9 (apex ≈ 2.1–2.35 m, under the banners); `streamCurve()` shared with the projector; landing at `EMBLEM_LIFT_M` |
| `src/scene/CollaborationLinks.tsx` | 86 | `WorkHalo` (ring + Sparkles over the desk) removed |
| `src/scene/Workstation.tsx` | 233 | Digital workers' state `FloorRing` only when selected / hovered / WAITING_APPROVAL / FAILED (the kind halo owns their chair now); humans unchanged |
| `src/scene/avatarGeometry.ts` | 238 | Fallback figures follow the rigged rule: humans warm natural outfit (`mix(outfit, "#9a5a34", 0.3)`, cream shirt), digital workers one cool navy uniform with a kind-tinted tie |
| `src/scene/Office3D.tsx` | 111 | Mounts `FollowMarker`, imports the projector from its file, sets `setFigureKind` |
| `src/scene/sceneDebug.ts` | 45 | `subject`, `hidden`, `heads`, `frame` |
| `e2e/scene.spec.ts` | 544 | Captures now go to `tmp/le-hero-r2/scene/`; `settled()` waits for ≥ 3 rendered frames with the camera within 2 cm before every camera capture (a wall-clock wait proved nothing on SwiftShader: the first "landed" capture was the pre-tween frame); handoff asserts `hidden` excludes both ends, `subject` = receiver, `data-follow`, follow marker within 1.5 m of the receiver's seat; the "ahead of the head" pixel check skips the landing point / 110 px around the receiver's head (its tag and emblem change with the stream); 3 new tests (below) |

## Tasks S1–S6

| # | Task | Status | Evidence |
|---|---|---|---|
| S1 | Default view shows the five pods; auto-follow only in `follow-workflow` | **PASS** | e2e "with the attract loop running…": autopilot on, `playback: running`, 20 s wait → `preset: executive-overview`, `following: false`, `subject: null`, camera within 0.8 m of `[-21, 2, 10.6]`, **all 5 rug centres inside the frustum (NDC), all 5 banners visible**. Capture `attract-default-20s.png` (read it: five banners, rugs' lit edges, halos and emblems on the near digital workers, camera at the overview). The other presets never move by themselves either (code: `CameraRig.useFrame` returns before any shot unless `follow.current`) |
| S2 | Human vs digital distinguishable without reading, fallback path included | **PASS (pixel-checked by count, judged by eye)** | e2e "digital workers wear a kind halo…": `kind-halo`, `kind-halo-fill`, `kind-stem` instance counts = number of digital workers; humans > 0 and carry none. Captures `markers-default-view.png`, `markers-ai-closeup.png` (navy figure, cyan ring-and-core emblem on a stem over the head, cyan halo round the chair base, tag above the emblem; the human lead beside in a brown suit with only the yellow diamond), `markers-human-closeup.png`. Blind read by a stranger: **not done** (no sub-agent round; I judged the captures myself) |
| S3 | No floating sprites | **PASS on the captures I read; the general rule is enforced, not every frame checked** | Root causes 2 above fixed: `WorkHalo` gone; emblems on a stem over the head of the **drawn** figure (`figureProfile`), following `liveAnchor`; hidden with the figure behind columns/plants (e2e: across 12 moments of the hero mission, every id in `sceneDebug.hidden` has its tag hidden — 19–29 checks per run). Before the `figureProfile` fix the close-up capture showed every emblem ~35 px in front of its head; after, on the head (`markers-ai-closeup.png`) |
| S4 | Handoff reads sender → receiver, starts on screen, tags on heads, nothing drawn for an undrawn figure | **PASS** | e2e handoff: `hidden` contains neither end; both tags visible; the two-shot's candidate set guarantees both ends inside ±30° (`seesBoth`). Direction: arrow-head cone + chevrons; pixel profile along the core `… 0.50:233 0.55:403 0.60:412 0.65:285 0.70:43 0.75:19 0.80:8 …` (head at u = 0.59: bright behind, dark ahead). Captures `live-handoff.png` (sender bottom-left with emblem + tag, chevrons climbing right to the receiver's tag; banners moved off the arc), `landed-on-receiver.png` (receiver with the lead in frame, emblem swollen, halo, stream arriving). Undrawn figure → no tag/bubble: `headHidden` for columns and plants; **not** for low furniture or other bodies (see Chưa kiểm) |
| S5 | Follow beat has a subject | **PASS** | e2e: `subject === receiver` during the handoff and after landing, `nameplate-<to>[data-follow="true"]`, `follow-marker` visible within 1.5 m of the receiver's seat. Marker in `landed-on-receiver.png` at the receiver's chair |
| S6 | Speech bubble on the speaker | **PASS** | e2e "a speech bubble sits on its speaker's head…": 6 bubbles over the hero mission in follow mode, each measured in one DOM read: tail centre within 24 px of the head's x, bubble bottom above the head (or tail flipped up when below), head not inside the card. Capture `speech-on-speaker.png`: bubble → tail → emblem → stem → head of the standing speaker; the banner that used to slide in between now sits beside the lane |

## Captures (`tmp/le-hero-r2/scene/`, repo tmp, gitignored; also `apps/living-enterprise/test-results/scene/` per run)

`attract-default-20s.png` (S1) · `markers-default-view.png`, `markers-ai-closeup.png`, `markers-human-closeup.png` (S2/S3) · `live-handoff.png`, `landed-on-receiver.png` (S3/S4/S5) · `speech-on-speaker.png` (S6) · `default-view.png`, `approval-gate.png`, `mission-completed-wide.png`, `top-down-pods.png`, `pods-default.png`, `pods-isometric.png` (lane, re-taken). Lane log: `tmp/le-hero-r2/scene-lane.log`.

## Decisions made alone

- **Close-ups still follow their person when they walk.** The brief's rule names encounters/handoffs; a `worker-closeup` the user asked for staying on that person is what they asked for. The overview and every fixed preset never move.
- **`autoFrameKey` / `autoShot` deleted** rather than left as dead code; follow mode has its own key (`followKey`).
- **Digital workers' state ring at the chair is now conditional** (selected / hovered / WAITING_APPROVAL / FAILED): with the kind halo at the same chair, two concentric rings read as a target. State still shows on the light pool, the monitor strip, the screen and the tag.
- **Fallback figures' clothing** follows the rigged rule (humans warm, digital navy). Same message on both paths; the data (`look.outfit`) is untouched.
- **A tag that must move > 150 px is hidden, not placed.** Pod banners have no limit (they hang from the ceiling).
- **Hidden-figure test is columns + plants only**, with height. Monitors, sofas and other people are not tested (cost, and from the overview height they rarely hide a head).
- **Stream arc lowered** (apex ≈ 2.1–2.35 m) and banners pushed off the arc's screen path: the arc is below banner height from any camera the follow mode uses, and the DOM layer no longer covers the handoff.
- **`settled()` in the lane waits for rendered frames**, not wall time: SwiftShader can take > 1 s per frame, and the first "settled" capture was the frame before the tween began.

## Requests to other agents / owner

- **shell**: `command-stage-area` is a full-stage container (`fixed`, top band → bottom inset). It is not in the scene's chrome list (adding it hid every tag); the scene reads `command-stage`, `command-composer`, `command-pill-wrap`, `command-bar`, `mobilisation`, `value-reveal`, `pod-legend`, `pod-strip`, `kpi-bar`. If a new floating card appears, give it one of these ids or tell me the new one (H7).
- **command**: `store.commission` exists now and the mobilizing sweep reads `phase === "mobilizing"` + `workerIds` — still not exercised in the scene lane (no mobilizing moment is scripted through the store there). The follow marker and bright tag now mark the swept worker too.
- **owner**: on the fallback (software) path the figures are the procedural ones; the markers now sit on *their* heads. On a real GPU the rigged figure's head is 0.29 m forward and the same code places the markers there (`figureProfile`), but I could not look at it.

## Chưa kiểm (not checked)

- Chưa kiểm: anything on a real GPU — the rigged figures with the 0.29 m lean, bloom over the arrow-head and halos, frame rate with the extra instanced draws (8 for emblems/halos + 1 follow marker). All evidence is SwiftShader stills.
- Chưa kiểm: a stranger's blind read of `markers-*.png` / `live-handoff.png` (I read them myself; no sub-agent round this time).
- Chưa kiểm: the hidden-figure rule against monitors, sofas, the reception desk and other bodies (not in `TALL_BOXES`); the rule for a *walking* figure behind a column (walkers are exempt because the columns fade for them — not verified in a capture).
- Chưa kiểm: the mobilizing sweep against a real `store.commission` in the browser; the presentation lane at 1280×720 (command agent's C6) with the new markers.
- Chưa kiểm: the rewind test's one-off failure cause (page reload mid-test); it passed twice afterwards.
- Chưa kiểm: `npm run build`, `npm run e2e` (full suite incl. other agents' specs), deploy, senior review (G8), secret scan. Nothing is committed.


---

# Round 3 (fast mode) — S7–S12

Fast mode (owner): no screenshots, no blind reads, no before/after captures. Verified only by `tsc` / `eslint` / `vitest` and one run of `e2e/scene.spec.ts`. This run continued a cancelled run that had already edited `pods.ts`, `PodBanner.tsx`, `OfficeBuilding.tsx`, `avatarGeometry.ts`, `linkSlots.ts`, `figureShader.ts`, `figureLook.ts`, `sceneDebug.ts`, `Workstation.tsx`, `CollaborationLinks.tsx`, `PodMarkers.tsx`, `WorkerAvatar.tsx`, `followCamera.ts`, `Office3D.tsx`, `src/demo/{workers,humans,departments}.ts` and `e2e/scene.spec.ts` (round-3 tests at lines 567–664). Those edits were kept.

## Exit gate (round 3, run from `apps/living-enterprise`)

- `npx tsc --noEmit`: clean.
- `npx eslint src --max-warnings=0`: clean.
- `npx vitest run`: **66 files, 964 tests passed**.
- `npx playwright test e2e/scene.spec.ts --workers=1`: **11 passed (5.6 min)**, run once on the dev server already listening on 127.0.0.1:5290 (I did not start it). Lane output that matters:
  - round 3 default camera: `smallest figure 44 px; banners 148,247 337×46 · 1080,357 340×64 · 555,312 340×46 · 984,257 336×46 · 68,340 340×64`
  - round 3 markers: `marker-on-owner checks: 257` (≤ 1 follow marker, every floor marker ≤ 0.6 m from its owner)
  - round 3 stream: `stream head at u=0.42; ends w_coordinator 88 px, w_export 55 px`
  - streams/follow: `stream head at u=0.59`; rewind: no black frame (lowest 28.9 is the "finished" wide shot, as in round 2); face-to-face share: 25/36 = 69 %.

## Files changed in this run (LOC = file size now)

| File | LOC | Change |
|---|---|---|
| `src/scene/markerRules.ts` (new) | 30 | One rule for desk-anchored markers (`deskMarkerShown`, `occupantAway`, `MARKER_MAX_OFFSET_M = 0.6`) plus `markerFeet` (live position) |
| `src/scene/Workstation.tsx` | 243 | Uses `occupantAway` from `markerRules`; `TeamRings` (selection team rings) now follow each member's live feet every frame instead of their chair |
| `src/scene/nameplateLayout.ts` | 87 | `layoutPlates(..., strict)`: in strict mode a plate that cannot be placed clear is hidden instead of clamped on top of something |
| `src/scene/PodBanner.tsx` | 146 | `layoutBanners` (strict, `BANNER_MAX_SHIFT_PX = 260`) used by `projectBanners` |
| `src/scene/linkSlots.ts` | 263 | `CORE_R` exported, for the test |
| `src/engine/presets.ts` | 48 | `executive-overview` pose re-solved: `position [1, 11, 24]`, `target [0, 0.5, 2]` (was `[0, 13, 22]` → `[-1, 0.8, -7]`) |
| `e2e/scene.spec.ts` | 664 | `OVERVIEW_POSITION` follows the new pose |
| `src/scene/markerRules.test.ts` (new) | 79 | S9/S10 |
| `src/scene/defaultFrame.test.ts` (new) | 65 | S12 |
| `src/scene/podBanner.test.ts` (new) | 79 | S11 |
| `src/scene/humanDigital.test.ts` (new) | 61 | S7/S8 deterministic part |

## S-items

| Item | Verdict | Evidence |
|---|---|---|
| **S7** human vs digital, both render paths | **PARTIAL** | Done in code by the cancelled run: digital workers are a translucent kind-coloured hologram with a lit visor and chest core on the rigged path (`figureShader.ts` `uHolo`, `HOLO_OPACITY 0.76`, `figureLook.ts::dressOf`) and on the fallback path (`avatarGeometry.ts::AVATAR_HOLO_MAT`, opacity 0.74, Fresnel rim, visor and core in the glow geometry). Digital desks keep a kind-coloured light pool at rest (`Workstation.tsx` `DIGITAL_DESK_POOL`). `humanDigital.test.ts` asserts: humans `accent === null` and opaque; every digital worker carries its `KIND_HEX` accent and a transparent body (opacity < 0.85) on both paths. Figures ≥ 40 px at the default camera: `defaultFrame.test.ts` + e2e (44 px). **The blind read, "can you tell them apart without reading?", was not run.** I did not check legend swatches against the floor. |
| **S8** stream reads as a ribbon mid-flight | **PARTIAL** | Core radius 0.1 m. `humanDigital.test.ts` asserts ≥ 6 px thickness at the arc's middle for every pair of pods at the default camera. The e2e test catches the head at u = 0.42 and u = 0.59 with both ends on the stage. **Open:** in the e2e two-shot the receiver measured 55 px (`w_export`), below the brief's ≥ 100 px. The sender measured 88 px. No capture was taken. |
| **S9** no ring on an empty chair; exactly one follow marker | **PASS** (by test) | `markerRules.test.ts` covers all 5 missions, sampled every 250 ms, with and without reduced motion. A desk marker is never shown more than 0.6 m from its owner, and it is hidden whenever the owner has walked off. Exactly one `<FollowMarker` is mounted in `src`. Every file that draws a floor ring imports `liveAnchor` or `markerRules` (`WorkerAvatar` is exempt because its pulse rides inside the moving figure group). Fixed this run: the selection `TeamRings` were drawn at the chair; they now follow the live feet. e2e: `marker-on-owner checks: 257`. |
| **S10** ownerless sprites | **PARTIAL** | Emblems, gears, lead diamonds, halos and stems (`KindBadges.tsx`), name tags and speech bubbles (`NameplateProjector.tsx`), the pod head ring (`PodMarkers.tsx`) and the follow marker all read `liveAnchor`. They are culled when a column or plant hides the head (`markerExempt` + `headHidden`). The static source check in `markerRules.test.ts` covers floor rings only. Not changed: `WorkerAvatar` still mounts its own `WorkerBadge` (drei `Float`, gear/ring) above the fallback figure on hover/select, which doubles the `KindBadges` emblem at those moments. It is owned by the figure, so it is not ownerless. I did not remove it in fast mode. |
| **S11** pod banners | **PASS** (by test) | The cancelled run added: banner at `BANNER_Y = 2.75` over the rug centre, a thin leader line to the rug, a compact one-line plate when the rug is < 160 px wide, and chrome as obstacles. This run added strict layout (`layoutBanners`), so a banner is never clamped on top of another banner or the UI and is hidden instead. `podBanner.test.ts`: at the default camera all 5 banners are placed with no overlap with each other or a chrome model (rail, header + KPI, timeline, mission card), each within 260 px of its anchor, and all full size; 5 banners on one spot never stack; a banner whose only place is under the UI is hidden. e2e: 5 banners placed (sizes above). |
| **S12** all five pods at the default camera | **PASS** (by geometry + e2e) | Grid search over position × target with the real fov (48), seats and `HEAD_Y`. Constraint: every rug centre, desk foot and head inside the clear stage (88 px sides, 120 px top, 150 px bottom) at 1440×900 and 1280×720. Objective: maximise the smallest figure. Result `[1, 11, 24] → [0, 0.5, 2]`: smallest figure 43.7 px at 1440×900 and 35 px at 1280×720 (required ≥ 32). The old pose put `w_export` at x = 1406 px and, at 1280×720, the ops pod rug under the bottom chrome. `defaultFrame.test.ts` asserts this. e2e round-3 lane: smallest figure 44 px. **The blind count of team groups was not run.** |

## Decisions made alone

- The default pose is chosen by a numeric search against a chrome *model* (fixed margins). It is not measured from the live DOM. The live lane passes with it.
- In strict banner layout a banner that cannot find a clear place within 260 px is **hidden** rather than overlapping. The trade-off: during a stream or a speech bubble, a banner can disappear for those frames.
- Pod seats were not moved again. The pose search found a pose that frames all five pods without moving them.
- `WorkerBadge.tsx` was kept as is (see S10).

## Requests to other agents

- **shell**: the e2e lane placed one banner at x = 68. If the rail is wider than its `nav-rail` bounding box (a shadow or a flyout, for example), please confirm that the test id covers the visible width.

## Chưa kiểm / còn lại (not checked; nothing was checked visually)

- Chưa kiểm: **nothing in round 3 was looked at.** No screenshots, no captures under `tmp/le-hero-r3b/`, no blind reads by a sub-agent (fast mode). Every visual claim above (hologram look, visor, ribbon readability, banner legibility, five pods "readable") is a code or geometry claim only.
- Còn lại: S8 receiver ≥ 100 px in the two-shot (measured 55 px). This needs a tighter two-shot in `followCamera.ts`.
- Còn lại: S7 legend swatches vs floor colours were not compared. The `pod-legend` belongs to shell; the floor colours belong to me.
- Còn lại: S10 duplicate `WorkerBadge` over the fallback figure on hover/select.
- Chưa kiểm: rigged figures on a real GPU (the hologram shader path). All browser evidence is SwiftShader.
- Chưa kiểm: the full Playwright suite (other agents' specs), `npm run build`, senior review (G8), secret scan. Nothing is committed.
