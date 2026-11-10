# living-enterprise · stage 1 · 3D scene: done, short of the owner's bar

Owner of `apps/living-enterprise/src/scene/**`, `src/engine/presets.ts`, `public/models/`. No git run. No dependencies added.

## Verdict

The scene works and passes every automated check except one stress check (below), but it does **not** reach the owner's bar. Last blind reviews, on real GPU captures:

| Review | Premium | City | Digital figures | Human figures | Clear what is happening |
|---|---:|---:|---:|---:|---:|
| All frames, paused (`v9`) | 2.5/5 | 2/5 (sky ~4, ground ~1.5) | 2/5 | 2/5 | |
| Real playback, camera moving (`v10`) | 3/5 | | | | 3/5 |

Verdict from `v9`: "at default distance, acceptable stylised 3D people. At mid range, game NPCs. In close-up, uncanny mannequins." Asked whether an executive would say "wow", the reviewer said no: "a decent game prototype, not a premium digital twin."

After `v9` I fixed the yellow slab, floor lines, ceiling spacing and tag placement. `v10` confirms the slab is gone and no tag covers the wall signs. No full re-review of figures or close-ups followed those fixes.

## Gate on the final code

| Check | Result |
|---|---|
| `tsc --noEmit` | exit 0 |
| `eslint src --max-warnings=0` | exit 0 |
| `vitest run` | 673/673, 40 files |
| `vite build` | passes |
| Playwright, full suite (SwiftShader) | 15/15 |
| SwiftShader gate (`gate`, `tier`) | 10/10, 0 console or page errors, 0 external requests |
| Scrub determinism on rendered bones, Metal | identical after jumps and after 16x playback, max diff 0 |

- **Failed stress check:** on SwiftShader forced to `high`, my harness finds no reflector material on the floor, though the composer is on. Cause not found. That run was before the last code change (simple figures on software renderers) and I did not repeat it. Software renderers do not take this path by default, and Metal `high` does have the reflector.
- **Playwright flake, resolved:** an earlier run failed 2 of 15, and `smoke.spec.ts:68` failed again when re-run. The cause looks like slow frames from the rig on SwiftShader while the machine was loaded (not proven). Software renderers now use the simpler procedural figures, and the full suite then passed 15/15 once.

## Renderer and FPS

Renderer: `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)`. This is a real GPU, in headless Chromium, with no other browser running and the mission playing.

| Quality, viewport | Mean FPS | Range | Worst frame | Draw calls | Triangles |
|---|---:|---:|---:|---:|---:|
| `high`, 1440×900 @1x | 60.2 | 59–61 | 49 ms | ~515 | 1.33 M |
| `balanced`, 1440×900 @1x | 60.3 | 59–61 | 51 ms | ~262 | 0.87 M |
| `high`, 1440×900 @2x | 30.1 | 29–32 | 139 ms | ~516 | 1.33 M |
| `balanced`, 1440×900 @2x (dpr capped 1.5) | 60.6 | 60–61 | 49 ms | ~263 | 0.87 M |
| `auto`, 1440×900 @1x | 60.4 | 59–61 | 48 ms | ~451 | 1.31 M |
| `auto`, 1440×900 @2x | 52.0 | 29–62 | 284 ms | ~316 | 1.01 M |

FPS and worst frame exclude each run's first 2 seconds. Draw calls and triangles are per-frame means across every pass.

- **A Retina laptop on `auto` does not keep the full look.** It runs at about 30 FPS on the full path, drops to the base path (no reflections, dpr 1) at about 6 s, tries the composer path once more at about 9 s, and from about 12 s stays on the base path at 60 FPS. This is measured at deviceScaleFactor 2 on this M2, not on a physical Retina display.
- SwiftShader is software and its numbers are not reported as performance. On it, Skip became clickable at 11.6–12.0 s, against 16–20 s before simple figures.

## Avatars

**The rigged GLB replaced the procedural figures on real GPUs: 22 skinned meshes confirmed on Metal.** The procedural figure remains for loading, load failure and software renderers, so `scene.png` shows procedural figures, not the rig.

- **File:** `public/models/worker.glb`, 1.49 MB, 6 clips.
- **Source:** Quaternius, Universal Animation Library (Standard), https://opengameart.org/content/universal-animation-library
- **Licence:** CC0 1.0, read in the download's own `License.txt` and quoted in `public/models/LICENSE`. No account needed. No code from the download was run.
- **Rejected:** Khronos CesiumMan and RiggedFigure (CC-BY). Quaternius Universal Base Characters (the page says CC0, but the licence file could not be read, because the only download is through itch.io, which timed out).
- **Limit of the source:** it is a bare mannequin with no clothes, hair or face. All of those are mine, built procedurally:
  - `figureShader.ts` paints clothes and faces per pixel in the rest pose.
  - `figureLook.ts` reshapes the mesh and fits hair and ears to the actual head.
  - `humanRig.ts` drives clips from `tMs`, plus IK for hands and walking legs.
- **Humans and digital workers** share the same rig and encounter logic. Humans wear warm clothes, a lanyard and an ID card, with no glow. Digital workers wear navy with a thin lit lapel accent and a small badge. Reviewers could tell them apart at close and mid range, but not reliably from behind, at far desks, or for the charcoal-brown jacket.

## Handoff split

Measured in the browser with `DEFAULT_SPEED` 4 and the longer durations.

| Mission | Walk | Meet halfway | Call | Brief | Approval |
|---|---:|---:|---:|---:|---|
| m_today | 5 | 0 | 4 | 0 | visit |
| m_incident | 4 | 1 | 2 | 0 | call, then waits |
| m_finance | 4 | 1 | 1 | 0 | visit |
| m_hr | 3 | 0 | 5 | 0 | visit |
| m_vaccine | 3 | 1 | 3 | 0 | visit |
| **Total, 37 handoffs** | **19** | **3** | **15** | **0** | 4 visits, 1 call |

**59% in person, and every same-zone handoff walks** (both asserted in tests). The test allows calls only for pairs at least 12 m apart.

Behaviour you may want to judge:
- **In-person handovers lag the event feed by up to 23 s real**, which is walking time. One call lags 30 s and starts after the receiver's step has ended: m_hr `w_legal → w_reporting`. That order is wrong; I left it visible rather than dropping the handoff.
- **Rule exceptions:**
  - In a meet, the host leaves during the start of their own step and must be back before it ends.
  - A talk must begin before the receiver's step ends, but may run past it.
  - Same-zone pairs skip that deadline.
- **Presentation Mode speeds:** walking pace at 8× is 2.7 m/s (2.1 gait cycles/s), and at 16× it is 5.4 m/s (4.2 cycles/s). These are computed. Chưa kiểm: how that looks.

Real length at the default speed: 155–195 s per mission.

## Kiro's stage-2 work

**Audit:** reverse-applying my edits to a copy reproduced exactly the hash recorded before my first edit (`16af6f5723ff1f3e`), and all untouched files were identical. **Nothing of Kiro's had been overwritten by accident at that point.**

- **Still in place, re-read today:** N8AO `halfRes={false}`; link slots declared in JSX (`LinkSlotView`).
- **Changed on purpose under later owner decisions:** floor labels became hanging signs; carpets became thin zone lines; trees became leaf foliage; the close-up moved; link sizes were reduced; the intro was split; holographic panels and the beam were removed; links are off by default.
- **Correct your records:** Kiro's "478 draw calls" and "reflective floor ✅" were measured on the degraded path. On healthy GPUs my own `flipflops` bug had been dropping to that path after about 10 s. It is fixed in `adaptiveQuality.ts`.

## Saigon

| Landmark | Intro | Default camera |
|---|---|---|
| Landmark 81 | Recognisable as a stepped tower, small and speckled | Recognisable but small, about 30×70 px, base hidden by sign and wall |
| Bitexco | Not recognisable (last reviewed before I moved it closer; not re-reviewed) | Found after the move, but reads as "a dark tapered lattice spire", not a lotus bud; helipad disc not confirmed |
| River | Clear S-bend, but a flat hard-edged ribbon with no real lights | Not recognisable: a pale flat band |
| Bridge | Reads well, but its deck seems to run along the water, not across it | Partial: split by a column and hidden in part by a plant |

The sky is the strongest element. The ground is not a convincing city.

## Still short of the brief

1. **Faces and necks in close-up:** uncanny, everyone shares one face, hair is a helmet. Clicking a person goes straight to this. It is the limit of a procedural look on a bare mannequin; a real improvement needs a clothed, faced CC0 character (none verified) or authored art.
2. **City ground:** repeated boxes on a dark plane, with empty areas, no traffic and no pools of light.
3. **Intro at about 10 s** (`v9`, not re-reviewed): grey wash, flat facade, dollhouse office, illegible caption. The grey wash is most likely `flashRef` in `src/ui/IntroOverlay.tsx` (it sits above the letterbox bars; not confirmed), which is not my file. The facade is mine.
4. **Walking:** two of four sampled frames in a gait cycle look crouched in `v8`, and `v9` still reports it after my lift change. Feet read as clogs or hooves in some frames. The page arm is locked and the contact shadow is weak.
5. **Calls and signing are hard to read.** A call reads only when the camera is close enough to see the headset and screen; from afar it is a hand to the ear. Signing has no pen.
6. **Some moments stay hidden or weak in playback:** `meet-a` is behind the $420 modal and a partition, and `walk-a` is tiny behind a plant and column. Approval and some dialogue show only in the UI.
7. **Materials and lighting:** blown-out desks, flat plants, clay sofas, slab chair backs, ceiling still prominent. Some sign text is clipped by UI ("V..N HÀNH CHUỖI") or hidden by monitors.
8. **Clothing:** crack-like creases, a painted tie, bib-like shirt, bandage cuffs, a bodysuit silhouette at distance.
9. **Status label says "Đang chạy" after a mission's toast says it ended** (`meet-a`, `meet-b`). This is UI text; I did not investigate it.

## Not checked

- Chưa kiểm: `docs/specs/living-enterprise.html` and the meta-prompt were not on disk, so I judged against the coordinator's summaries and the brief, not the documents.
- Chưa kiểm: `WebGLFallback` lists digital workers only, not humans.
- Chưa kiểm: real browsers other than headless Chromium, and real laptop GPUs other than this M2.
- Chưa kiểm: deploy and E2E on EKS, tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR. This app is outside the Python/AI paths, and no git was run.

## Files (lines, final)

Pure logic: `people.ts` 36 · `floorplan.ts` 258 · `encounters.ts` 454 · `adaptiveQuality.ts` 48 · `nameplateLayout.ts` 63 · `saigon.ts` 40 · `anchors.ts` 158 · `introPath.ts` 46 · `useSceneState.ts` 37.

Tests: `encounters.test.ts` 292 · `adaptiveQuality.test.ts` 60 · `avatarRig.test.ts` 108 · `nameplateLayout.test.ts` 51.

Figures: `humanRig.ts` 495 · `figureLook.ts` 377 · `figureShader.ts` 208 · `PersonFigure.tsx` 114 · procedural fallback `WorkerAvatar.tsx` 150, `avatarRig.ts` 358, `avatarGeometry.ts` 233, `WorkerBadge.tsx` 70.

Building and world: `Office3D.tsx` 99 · `OfficeBuilding.tsx` 223 · `OfficeFurniture.tsx` 180 · `ZoneDressing.tsx` 99 · `BrandWall.tsx` 76 · `Workstation.tsx` 201 · `Lighting.tsx` 71 · `Effects.tsx` 24 · `WorldBackdrop.tsx` 172 · `SaigonLandmarks.tsx` 109 · `IntroExterior.tsx` 48 · `CinematicIntro.tsx` 60 · `cityMaterial.ts` 227 · `sceneMaterials.ts` 389.

UI in the scene: `Nameplate.tsx` 232 · `CameraRig.tsx` 171 · `HoloStatus.tsx` 52 · `CollaborationLinks.tsx` 102 · `linkSlots.ts` 118 · `WebGLFallback.tsx` 72.

Also: `src/engine/presets.ts` 41 · `public/models/worker.glb` · `public/models/LICENSE`.

## Verified versions

From `package.json` and `node_modules`: three 0.187.0 · @react-three/fiber 9.8.2 · @react-three/drei 10.7.9 · @react-three/postprocessing 3.2.2 · postprocessing 6.39.6 · zustand 5.0.16.

## Scene graph

`Office3D` → `Canvas` → `Lighting`, `WorldBackdrop` (sky, 4 city rings, street lights, tower base, `SaigonLandmarks`), `OfficeBuilding` (floor, glass, columns, ceiling, `ZoneDressing`, `ZoneSigns`, `BrandWall`), `Workstations` (instanced furniture, screens, one `PersonFigure` per person), `ContactShadows`, `CollaborationLinks` (off by default), `HoloStatus`, `StageFraming`, `CameraRig` or `CinematicIntro`, `NameplateProjector`, `Effects`. DOM beside the canvas: `Nameplates`, one layer.

## Patterns worth keeping

- **Three pitfalls in the rig, each of which looked like a broken figure:**
  - Start actions in the effect, not at build: StrictMode's cleanup stops them for good.
  - The mixer writes a bone only when its clip value changes, so post-mixer rotations must be undone each frame or they accumulate.
  - The loader strips dots from bone names.
- Filling an `InstancedMesh` with `continue` leaves instances at the origin. That was the glowing slab in the middle of the office; set `count` to what was placed.
- Pose, position and gait are pure functions of `(mission, tMs)`; only breathing, fidgets and blinks follow the clock.

## Screenshot

Chưa kiểm: a description of the final gate screenshot, `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os/da5b0021-2280-45fe-9148-b640c3c19313/scratchpad/scene.png` (1280×800, SwiftShader, procedural figures). The read-only reviewer I asked had not reported when I handed back, and images may only be read through a subagent (G12). The file exists and the gate that wrote it passed.

Console errors on the final gate: 0.

## Dev servers

- **5290 was mine and is stopped.** Restart with `npm run dev -- --host 127.0.0.1 --port 5290`. Playwright also starts its own if none is running.
- **5291 was not mine.** The panels agent started it (`vite preview`). I did not stop it, and nothing was listening on it at my last check.

## Polish round (supersedes the split, cast and FPS status above)

Cast is now 5 people, 19 desks. Split in `computeEncounters` on that cast: 16 walk, 3 meet, 18 call, 0 brief (51% in person); 4 approval visits, 1 call. Not re-checked in a browser.

Added: pillars and plants fade between camera and subject; walkers are followed; close-ups stay three-quarter from the front and follow the person; a failure books its worker at the desk; sign, hand-back and return after approval; signs hide when clipped; team and supervisor floor rings; intro city dimmed, HQ lit, `COMPANY_COPY.name` on a dark plate.

**Broken, not diagnosed:** the last capture (`accept8`) shows a black 3D view at `05-rewind-failure`; `accept7` was fine there. After it, wrap-up was ordered.
Also open: `04-value-moment` has no subject; the walking close-up is side-on.
Not re-run on the final code: FPS, Playwright, scrub, full `eslint`, SwiftShader gate. The earlier figures in this file predate this round. Dev server 5290 now belongs to the coordinator.
