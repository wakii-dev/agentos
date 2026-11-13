# living-enterprise — Stage 6B round 2 · FIGURES (people, labels, markers, floor hiding)

> Task `task_08207aa2fa3f`. Branch `feat/living-enterprise`, uncommitted (no commit, no push). Reads the common brief, `living-enterprise-stage-6b-hud-done.md`, `-paused.md`, `-building-done.md`.
> App `apps/living-enterprise`. Machine: i5-10400 + Intel UHD 630 (ANGLE D3D11), shared with 3 other workers. **All FPS below were taken under parallel load and are not gate results.** Draw calls and triangles are the evidence.

## Gate (from `apps/living-enterprise`, last run)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | exit 0 |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | `Test Files 92 passed (92)` · `Tests 1283 passed (1283)` |

## e2e (SwiftShader, `--workers=1`, my spec files)

| Spec | Result |
|---|---|
| `e2e/smoke-display.spec.ts` | **5 passed** (3.8 min) |
| `e2e/smoke-reveal.spec.ts` | **5 passed** (5.6 min) |
| `e2e/smoke-people.spec.ts` | **3 passed** (part of a 10-test run with command.spec) |
| `e2e/command.spec.ts` | 5 of 7 passed in the full-file run. The 2 failures were `:266` Presentation act 3 at 1440×900 and 1280×720. I fixed the cause (item 6 below), and a rerun of `-g "Presentation act 3"` gave **2 passed** (3.8 min). |
| `e2e/smoke.spec.ts` | **12 passed, 1 failed**: `:360` "an executive-started mission stops at the approval gate". It failed again when rerun alone. The cause is not in my slice; see "Found, not mine". |
| `e2e/floors.spec.ts` (BUILDING2's check, run on request) | **1 passed**, 0 violations in all 8 views. The only unowned item is `Group/Mesh`, which is drei `ContactShadows` (plane + orthographic camera) in `Office3D.tsx`. It is not mine. |

An earlier run with parallel workers (19 failed) is not counted. It hit timeouts and the shared dev server going away (`ERR_CONNECTION_REFUSED`). Logs: `agentos/tmp/stage-6b-r2/figures/e2e-*.txt`.

## What was done

### 1. Floor hiding (`liveAnchor.floorHidden`)
- **Failure:** tags and emblems of floor 0–1 people showed over floor 2 in the default view.
- **Root cause:** `floorHidden` read only `useWalk.viewFloor`, and that is null outside walk mode.
- **Why it was not caught:** there was no test.
- **Fix:** `floorHidden(p, view = currentFloorView())` uses the building's one rule. A person's markers are hidden unless their floor is drawn in full, and on a cut floor only desks behind `SECTION_Z` keep them. This is the same rule `Workstation.tsx` uses to seat the figure.
- **Callers:** `KindBadges` and `NameplateProjector` read the floor view once per frame.
- **HoloStatus monitor strips:** these were also drawn on every desk of every floor. They are now one instanced mesh per floor drawn in full.
- **Test:** `src/scene/liveAnchor.test.ts` (5 tests). With the old code it is red: 2 failed, "default orbit view" and "floor preset". Checked by swapping the old body in temporarily.

### 2. People: opaque, finished, cheap
- **What was really drawn:** on this checkout `public/models/worker.glb` is missing (`public/` is untracked). So every person was the procedural `WorkerAvatar`, and the "white bulb heads" were its digital-worker head: `mix(accent, #cfd8e3, 0.85)`, luminance 0.65, plus a rim glow in that pale colour.
- **One skinned mesh per person:** new `src/scene/avatarSkin.ts`.
  - Every part of `avatarGeometry` is bound with full weight to its joint, and the joints are WorkerAvatar's existing groups. The skeleton has identity inverses and an identity bind.
  - `avatarRig.ts` is unchanged. A hidden part becomes a joint scaled to 0.
  - The lit visor, chest badge and core get a per-vertex `emit` weight instead of a second, unlit mesh.
  - Result: about 7 draw calls per person become 1.
- **Far level of detail:** past 13 m, unless the person is selected or hovered.
  - About 40–50% of the triangles, and under 2,500 per person (asserted).
  - Eyes, brows, mouth, fingers, glasses and the headset are left off. Fewer segments everywhere else.
- **Look:**
  - The digital head is dark graphite tinted by the kind (`digitalHead`, luminance 0.65 → 0.07), on both the procedural path and the rigged path (`figureLook.dressOf`).
  - The visor moved onto the head joint, so it now turns with the head.
  - The core sits on the chest surface (it was inside the torso, from the translucent days).
  - A thinner rim on digital workers.
  - A camera-side fill on everyone, so faces and edges read against the dusk glazing (the same idea as the rigged path's).
  - Every material is opaque (asserted).
- **Hit proxy:** the pointer's hit volume is a cylinder fitted to the body every frame: hips to head seated, shoes to head standing. A 1.85 m cylinder on a seated person caught the pointer meant for whoever sat behind, which flipped hover between two people (`smoke-display` hover test).
- **Model probe:** `PersonFigure` checks once (HEAD) whether the model exists. The dev server answers a missing file with its HTML page, which counts as missing. Before, on a real GPU every person threw `Could not load /models/worker.glb` (71 page errors). Now there is one warning, and everyone uses the procedural figure.
- **Shadows (LOOK request):**
  - No figure casts into the sun's shadow map (`humanRig` body `castShadow=false`; the skinned avatar never casts).
  - Standing people get the existing foot-shadow quad.
  - On lite tiers `BlobShadows` still grounds everyone.
- **Instancing:** I did not instance the people. Three's `InstancedMesh`/`BatchedMesh` do not skin, so I did not try. Skinning per person at 1 call was the reachable step.
- **Shell-floor people:** not seated at all (BUILDING's `Workstations` filter), so they cost nothing.
- **Tests:** `src/scene/avatarSkin.test.ts` (5 tests): every vertex bound to one joint, the far level lighter, only digital workers lit, opaque, the dark head on both paths. `humanDigital.test.ts` imports the materials from `avatarSkin`.

### 3. Emblems and rings
- **Size:** `emblem.ts` `MIN_M` 0.18 → 0.06 m and the gap 0.16 → 0.07 m. The emblem is now about 34 px at 1.6 m, where it was about 100 px. It still reads from the floor (≥ 6 px at 20 m, asserted).
- **Near rule:** emblems show only within 7 m of the camera (was 9 m) or on the hovered, selected, followed or streamed person. This is now the pure `emblemShown()`, with a unit test (`emblem.test.ts`).
- **Floor halo:** subtler. Ring opacity 1 → 0.55 and gain 2.0 → 1.15; fill 0.2 → 0.1.
- **Cost:** a floor's emblem meshes are not drawn while none is up close. A floor costs 2 calls (halo and fill) plus 7 only when needed.
- **Floor tags:** `KindBadges` is one group per floor drawn in full, `kind-badges-floor-N`, carrying `userData.floor` and `userData.ids` (the worker ids in instance order). Every mesh is named.

### 4. Tower-section banners
- `PodBanner` is now compact dark glass with an edge in the pod's colour, like the LED card. It is at most 248 px wide.
  - Line 1 is the role; line 2 is "phụ trách N nhân viên số".
  - The department moved to the tooltip.
  - `nowrap`, 40 px tall: the e2e needs at least 30 px, and no text is clipped (checked with `scrollWidth`).
- **Real DOM, `lead` preset, tower-section, 1440×900:**
  - **Before:** 8/10 placed; `h_ams_orders` and `h_cfo` hidden; sizes up to 340×64.
  - **After: 10/10 placed**, sizes 147–244 × 40.
- `podBanner.test.ts` keeps its 300×40 stand-in, which is now larger than the real banner, so it is conservative.

### 5. Floor integrity tags (owner rule, 2026-11-08)
- **Tagged with `userData.floor`:**
  - each person (`worker-<id>` in both `WorkerAvatar` and `PersonFigure`);
  - `kind-badges-floor-N`;
  - `monitor-strips-floor-N`.
- **Could not tag with one number:** nothing left in my slice. The two cross-floor instanced meshes were split per floor.
- **DOM layers:** name tags, LED card and banners are not 3D objects. They follow `floorHidden` and `currentFloorView`.

### 6. Requests from other slices, done
- **WALK:**
  - `WalkOverlay` lift caption reads `useWalk.rideTo ?? floor`.
  - `humanDigital.test` imports `CARD_H` as `PACKET_HEAD_M` and is renamed "packet light at the default camera".
- **command.spec `:266` (found while running my specs):**
  - **Failure:** act 3 opened the command bar and handed the words over in the same tick, so the composer was never seen.
  - **Root cause:** `usePresentationClock` advanced by wall time. One long frame (SwiftShader takes about 1.2 s per frame for the whole scene now) carried the show past the beat.
  - **Fix:** the pure `advance()` caps one tick at 0.25 s of show time. A stalled machine slows the show instead of skipping beats; on a healthy machine nothing changes, since ticks are 0.2 s.
  - **Test:** `usePresentationClock.test.ts` (+3).
- **BUILDING2 / coordinator: "work packets show who hands work to whom" (`e2e/scene.spec.ts`):**
  - **Coordinator's decision:** show both ends' names during an active handoff, then calm. It is already the rule. `nameplateLayout.tagKind` gives both ends of a mission packet a tag in "hover" mode while the packet flies, and the test runs in "detail" anyway (`names: "always"`).
  - **Real cause, measured with an instrumented run:** the follow-workflow two-shot puts the sender's head at x ≈ 26 px, under the nav rail (12–62 px). The receiver is at x ≈ 1333 px. The sender's bubble would have to move about 170 px to clear the rail, more than `MAX_SHIFT_PX` 150, so the layout hides it rather than label someone behind the UI.
  - **What I did:** no change to `display.ts`, and no change to the test premise or to the layout limit (raising it would be loosening). This is a camera-framing fix; see the request below.

## Draw calls and triangles

Whole frame at 1440×900, `gl.info` averaged over 90 frames. "Figures" is the frame with the `worker-*` groups and `kind-badges` hidden, subtracted from the whole frame.

| View (tier) | Figures before | Figures after | Whole frame before → after |
|---|---|---|---|
| Default (degraded tier, the one this PC runs) | 301 calls / 283k tris (44 people) | **47 calls / 107k tris** | 540 → 233 calls |
| Default, quality high | 731 / 757k | **69 / 162k** | 1257 → 474 |
| Close-up of `w_coordinator` (worker-closeup, all floors drawn, 71 people) | 70 / 91k | 24 / 89k | 236 → 194 |
| Tower-section, lead | n/a (the run was on another tier) | 84 / 183k | 433 (degraded) |

- The whole-frame numbers also include other slices' changes over the same hours. The figure share is mine.
- FPS (under load): default degraded 42.6 → 40.8. The FPS is noise at this load; do not read it.
- **The share of the 250-call default budget:** figures 47 calls.
- **SwiftShader, default view:** 0.8 fps with figures and 0.8 fps without. The figures are not what makes the software renderer slow.

Probe JSON: `agentos/tmp/stage-6b-r2/figures/probe-before.json`, `probe-final.json`.

## Captures (`agentos/tmp/stage-6b-r2/figures/`)
- `before-01-default.png` → `final-01-default.png`: default view, degraded tier.
- `before-01b-default-high.png` → `final-01b-default-high.png`: default view, high tier.
- `before-02-hero.png` → `final-02-hero.png`: close hero shot (follow `w_coordinator`).
- `before-03-section-lead.png` → `final-03-section-lead.png`: tower-section with the `lead` preset.

**Not blind-read by me.** The dispatch rule (no helpers) and the repo rule (images only through a sub-agent) conflict, so I did not read the images. The captures need the orchestrator's blind read. I only checked that none is black (mean luma 30–75).

## Found, not mine (requests)
- **WALK (`followCamera.ts`, the handoff two-shot):** keep both heads inside the free stage, clear of the nav rail and the right panel, with a margin of at least about 180 px. Today the sender lands under the rail at x ≈ 26 px, which fails `scene.spec` "work packets…".
- **BUILDING (`floorView.ts`):** `worker-closeup` and `follow-workflow` have no `PRESET_FLOOR`, so a close-up draws the whole tower in section: 71 people, all floors full. Focus the subject's floor instead.
- **BUILDING / LOOK (scene cost on SwiftShader):** about 1.2 s per frame with or without people. The store clock clamps a frame to 250 ms (`engine/clock.ts`), so missions play about 5× slow there. `smoke.spec.ts:360` (approval gate within 90 s) then times out, alone as well. Decide between a cheaper software-renderer scene and a premise change for that test.
- **BUILDING (`Office3D.tsx`):** drei `ContactShadows` is the only unowned mesh in `floors.spec`. Tag or exempt it.
- **BUILDING (`Workstation.tsx`):** with people no longer casting into the sun map, the high tier relies on the foot shadow (standing) and the chair and desk (seated). If seated people look like they float on the high tier, mount `BlobShadows` on every tier (it costs one call).
- **Owner / orchestrator:** `public/models/worker.glb` is missing on this checkout. The rigged path is never used here, and the procedural figure is what everyone sees. Decide whether the rigged path stays.

## Files
- **New:**
  - `src/scene/avatarSkin.ts` (111 LOC, a new file in my area)
  - `src/scene/avatarSkin.test.ts`
  - `src/scene/emblem.test.ts`
  - `src/scene/liveAnchor.test.ts`
- **Changed:**
  - `src/scene/{PersonFigure 158, WorkerAvatar 191, KindBadges 268, HoloStatus 66, PodBanner 154, NameplateProjector 249}.tsx`
  - `src/scene/{liveAnchor, avatarGeometry 291, emblem, figureLook, figureShader, humanRig}.ts`
  - `src/scene/humanDigital.test.ts`
  - `src/ui/walk/WalkOverlay.tsx`
  - `src/ui/presentation/usePresentationClock{,.test}.ts`
  - `README.md`: the Emblems row only, synced with the code. It is outside my listed files; this is a doc-sync note.
- No new UI strings.
- All `.tsx` files are ≤ 300 LOC and all `.ts` files ≤ 500.
- Temp probes deleted (`tmp-figures-probe/`, the `zz-*` tests, the NameplateProjector instrumentation). No dev server or browser of mine left running.

## Left
- A blind read of `final-*.png` against the 13:37 bar (figure finish, contrast, emblem size).
- People are not instanced. A GPU-skinned crowd (vertex texture animation) would be the next step if the call count must drop further.
- `smoke.spec.ts:360` and `scene.spec` "work packets…" wait on the requests above.

## Gate 6B follow-up: the kind-halo e2e failures (scene.spec.ts:535 and :723, now :734)

- **:723 "kind halo vs w_coordinator at 0 is 18.44 m away".** The code did not misplace the halo. The spec still read the pre-split layout: one `kind-halo` mesh whose instance i is `s.workers[i]`. Since the r2 split there is one badge set per floor in full view, and instance i of a set is its group's `userData.ids[i]`. `getObjectByName` returned the first floor's set, so the spec compared that floor's halo 0 with w_coordinator, a different person on another part of the floor. The distance was in plan (x, z). A height error would already have been a floors.spec `bounds` violation, and floors.spec reported 0. The spec now walks every `kind-halo` set, maps each instance to its owner through `userData.ids`, and also checks the halo's height against the figure's (within 0.1 m, so it is on the figure's floor).
- **Anchor layer, one source.** `liveAnchor.ts` exports `personFloor(p) → { floor, floorY }`. `LiveAnchor` now carries `floor` and `floorY`, and the head is placed from that `floorY`. `floorHidden`, the KindBadges floor grouping and halo height (`a.floorY`), the HoloStatus floor grouping, and the figure floor tags in PersonFigure and WorkerAvatar all read it. In `liveAnchor.test.ts`, a new test checks that every person's anchor floor, `floorY(floor)`, seat height and head-in-storey agree. That test fails without the change (`personFloor is not a function`). A second new test shows floorIntegrity's `bounds` rule flags a floor-2 halo drawn at floor 0's height. floorIntegrity checks storeys, not owners, so it cannot catch a plan-view wrong-owner mix-up. The marker-on-owner e2e covers that case.
- **:535 halo count (expected 61, received 38).** The premise holds: a floor not drawn in full has no figures on show, so its digital workers have no halo, stem or emblem. The spec now expects the number of digital workers on floors whose `currentFloorView().show` is `"full"`, summed over every badge set. Default view: 38 halos drawn for the 38 digital workers on floors in full view (61 in all), so no halo is missing on a visible floor.
- Run (`--workers=1`): floors.spec 1/1, scene.spec:535 and :734 passed, 3 passed (11.3 m). Marker-on-owner checks: 1057. Log: `agentos/tmp/gate-6b/figures-r3-e2e.txt`.

## Gate 6B r2b: blind-review fixes and the rig on every tier (FIGURES, task_4ea56e47e877)

Producers were found by raycast and by hiding scene parts (scripts in `agentos/tmp/gate-6b/r2b/figures/`):

- **Thin orange/teal lines from the ceiling**: the rod from the ceiling to each pod banner (`PodMarkers.tsx` `podFloorGeometry`). Removed; the banner's own DOM leader line ties it to its pod.
- **White panel with white circles, walk floor 2**: the lift call panel (`building/pieces/rooms.ts` `liftLobby`), about 1.5 m from the floor-2 walk spawn. Routed by the coordinator to BUILDING2; not touched.
- **Truncated chip "An Kiểm Tra KênhTích…"**: the name tag had `max-w-[160px]` and `truncate`. It now shows the whole name on one line (`Nameplate.tsx`).
- **Bubble over people**: speech bubbles are laid out first, by `nameplateLayout.layoutBubbles`, in this order:
  1. clear of every on-screen body (head top to feet, projected per frame in `NameplateProjector`);
  2. otherwise clear of every face and of every speaker;
  3. otherwise not drawn.

  The person rects are exported as `onScreen`; `scene.spec` asserts that no visible bubble covers a face.
- **Rings under every desk**: there were three producers. Each now shows only for whoever is hovered, selected, followed, in a stream or receiving a handoff (`markerRules.inFocus`, `emblem.haloShown`):
  - the kind halo (`KindBadges`);
  - the lead's double ring (`PodMarkers`, coordinator-approved);
  - the desk `FloorRing`, which was always on for humans (`Workstation.tsx`, coordinator-approved).

**Rig on every tier:**
- `Office3D.tsx:82` sets the figure kind to "simple" only for a software renderer.
- `Workstation.tsx` passes `simple={simpleFigures} lite={lite}`.
- `PersonFigure` drives the nearest 12 on-screen people, and anyone in the story, every frame. Everyone else at a desk is recomputed one frame in 4 (one in 8 on lite) and held in between, with the skeleton and matrices frozen. Beyond 24 m they also skip the posture and arm work.
- **Cause of the slow auto tier (6.9 fps default, 1.8 fps tower with the GLB)**:
  - When the tier dropped to degraded, all 44–71 rigged figures were rebuilt as procedural ones.
  - Separately, the closed but mounted Colleagues panel re-rendered all 61 roster rows and their icons on every state flip. That was about 30 % of main-thread time and gave a p95 frame of 115 ms.
  - `ColleagueRow` and `HumanRow` are now `memo`. With that, React is about 6 % of main-thread time, the p95 frame is 48 ms, and the frame is GPU-bound.
- `tiercheck.cjs`: one tier change (full→degraded at 5.7 s), no flip-flop. 0 procedural figures in every view.

**probe.cjs (UHD 630, 1440×900), fps / worst frame in ms:**

| View | Before, with GLB: auto | After: auto | After: high |
|---|---|---|---|
| Default | 6.9 / 2327 | 36.9 / 46 | 27.6 / 62 |
| Tower section | 1.8 / 892 | 30.4 / 46 | 24.0 / 65 |
| Floor 1 | 16.8 / 615 | 41.4 / 42 | 28.4 / 51 |
| Walk floor 0 | 35.7 / 137 | 43.3 / 43 | 28.7 / 47 |
| Walk floor 2 | 37.8 / 119 | 37.8 / 45 | 27.1 / 62 |

Before-high was 23.9 / 15.3 / 18.2 / 26.2 / 26.8 fps. The after captures are in `r2b/figures/rig-after/` and the before captures in `r2b/figures/rig-before/`.

**Gate:**
- `tsc` and `eslint` are clean.
- vitest: 1308 of 1309 passed. The failure is `ambient.test` under full-run load; it passes 31/31 alone.
- e2e (smoke*, command, scene), `--workers=1`: 46 passed. Result lines: "0 drawn at rest", "speech bubbles measured: 6", "marker-on-owner checks: 172". The log is `r2b/figures/e2e-final.txt`.
