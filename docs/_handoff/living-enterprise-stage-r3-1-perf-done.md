# living-enterprise — Stage R3-1 PERF (T-10) — done

Task R3-1 PERF: spec T-10 (R-30 render budget), the two POLISH camera items, the owner's "Mượt" (Smooth) mode, and
the Finance framing bug that the ASK worker found. Branch `feat/living-enterprise`, uncommitted. Windows, Intel UHD 630
(ANGLE D3D11), Chromium 156, headed, 1440×900, devicePixelRatio 1.

## Files (each one was assigned or approved by the coordinator)
- **T-10 perf:**
  - new `scripts/fps-probe.cjs`, `e2e/budget.spec.ts`, `e2e/budget-exceptions.json`
  - `src/scene/{Office3D.tsx, adaptiveQuality.ts(+test), EffectsTier.ts(+test), Effects.tsx, Workstation.tsx}`
  - new `src/scene/WorkstationScreens.tsx`
  - `src/scene/PersonFigure.tsx`: the `drive` prop only.
  - `src/ui/ColleaguesPanel.tsx`, `src/ui/shell/DepartmentGroup.tsx`, new `src/ui/shell/rosterRenders.test.tsx`
- **Smooth mode:**
  - new `src/engine/quality.ts(+test)`
  - `src/engine/store.ts`: 4 lines (the `Quality` union, one import, the initial value, and `setQuality` persists).
  - `src/ui/SettingsPanel.tsx`: the QUALITIES list and one label.
  - `src/ui/shell/{DisplayOptionsForm,DisplayMenu}.tsx`
  - new `src/ui/shell/SmoothHint.tsx(+test)`
- **Camera:**
  - `src/scene/anchors.ts` (`facePose`, `workPose`, `departmentBox`)
  - `src/scene/cameraShots.ts` (`closeupOf`)
  - `src/scene/building/floorView.ts` (follows a focused department's floor)
  - new `src/scene/closeupFloor.test.ts`, new `src/scene/departmentFrame.test.ts`
- **Docs:** `README.md` (Run section), the spec's T-10 row, this file.
- Not touched, although listed for the camera item: `src/engine/presets.ts`, `src/scene/CameraRigFraming.tsx` and `src/scene/defaultFrame.test.ts`. The lens shift was dropped (see below).

## Measurement method
- **Probe:** `scripts/fps-probe.cjs` replaces `tmp/gate-6b/probe.cjs`. It uses the scene's own counters, `window.__le_scene.render`, written by `Office3D.RenderStats` in DEV: every pass of the frame, summed, read after the composer at priority 2. It drives 11 scenarios: default, tower-section, floor-0/1/2, walk floor 0/2, follow-workflow, presentation, X-Ray, day.
  - Timing has no GPU timers in the loop. **Timer queries cost frame rate on this GPU**: the old ablations read 10–20 fps low.
  - `--gpu-timers` adds GPU ms per pass in a separate window.
- **Before baseline:** a frozen copy of the app taken at the start (`tmp/r3-perf/before-app`), served next to the new code. Every before/after pair below was measured back to back. Other workers' tests were not running (checked).
- **Production build:** the coordinator asked for prod numbers. "Prod" below is React's production build, minified, with `import.meta.env.DEV` kept true so the probe can drive it (`tmp/r3-perf/vite.prodprobe.config.mts`, preview on :5298; the before copy on :5299). "Dev" is the Vite dev server.
- **Remote desktop:** at about 04:40Z someone connected by Remote Desktop. The display became "Microsoft Remote Display Adapter" at 32 Hz and every view read 31.9 fps.
  - The tables below were measured before that, at 60 Hz.
  - One later run used the probe's `--uncapped` (no vsync), marked as such.

## Root causes and what changed
1. **The scene pass is fill-bound, and 4× MSAA was the biggest single cost.**
   - GPU timers, default view, auto/degraded tier: the scene pass into the 4× MSAA buffer took 23.3 ms of 24.5 ms. Without MSAA it takes 17.2 ms.
   - Ablation, scene pass with MSAA: MSAA 4→0 −6 ms; half the pixels −9 ms; a plain material on everything −10 ms (shading); building −6 ms; people and desks −4 ms; city backdrop −4 ms; environment light −1 ms; sun shadow sampling −1.5 ms. The shadow map is frozen, so it cost 0 ms.
   - **Fix:** the "off" tier (degraded auto, low, bloom off) now uses SMAA, the same edges as the full and lite tiers, instead of 4× MSAA. Tier switches still compile no scene program: `EffectsTier.test` is extended to Smooth.
2. **Per-person draw calls.** Every desk drew its screen, its activity lines and its light pool as separate meshes, about 100 of the default view's 261 calls.
   - **Fix:** `WorkstationScreens.tsx` instances them per floor: screens per desktop texture, lines, and pools (additive, so colour × opacity is the light), plus one mesh per video-call screen.
   - Same look and the same per-frame rules: state tint, the kind colour at idle, the FAILED flicker, call portraits, pools easing.
   - Draw calls: default 261 → 173, tower-section 463 → 318, presentation 507 → 360.
   - Checked in the page: 44 screens, 102 line instances for 17 working desks, 37 lit pools.
3. **The roster re-rendered on every store tick**, even with the panel closed: ~2.6 ms/frame in dev, 3222 group renders over one mission in the unit test.
   - Root cause: `ColleaguesPanel`'s filtered lists depended on the state vectors even when no state filter was set, and `DepartmentGroup` was not memoised.
   - **Fix:** states feed the lists only when the list is filtered by state, and `DepartmentGroup` is wrapped in `memo`.
   - `rosterRenders.test.tsx` was red before the fix (3222 renders) and is green after (0).
4. **CPU-bound tower in section:** ~70 rigged people. `PersonFigure` has a `drive` prop, `{ near, hold }`. Smooth passes `{ near: 6, hold: 12 }`: the 6 nearest on screen are driven every frame and the rest re-posed every 12th frame. The selected, hovered, followed, streamed and FAILED figures are still driven every frame (unchanged rule).
5. **Smooth ("Mượt"),** a fixed profile in `adaptiveQuality.renderProfile`. The performance monitor never changes it.
   - Render scale 0.75 (`SMOOTH_DPR`). DOM names, tags and the HUD stay sharp.
   - Post-FX: FXAA, no MSAA, no AO, no bloom; tone mapping, toe and vignette kept.
   - Figures: the lite figures (real rig, blob shadows) with the drive above.
   - Persisted in localStorage `living-enterprise.quality`; storage failures are caught.
   - Controls: a tab in Settings, a one-click switch in the header's "Hiển thị" popover (`display-smooth`), and `data-render-tier="smooth"`.
   - Auto-suggest: `SmoothHint`, on "auto" after the intro, appears when the office stays under 40 fps for 5 s in a row. One calm card, "Máy đang chậm — bật chế độ Mượt?", once per session.
6. **Close-up on floors 1–2 (POLISH request a).**
   - Root cause: `anchors.facePose` and `workPose` returned an absolute camera y (1.46 / 2.0) while their target went through `toWorld` (+ the desk's floor height). For `w_docgen` on floor 2 the lens was inside the slab.
   - **Fix:** both lift the camera by the desk's floor (`floorY(floorOf(...))`, the rule `personFloor` uses). `closeupOf` takes the floor from `personFloor`.
   - `closeupFloor.test.ts` was red 3/4 before the fix and is green now. Before/after captures: `tmp/r3-perf/closeup-{before,after}-w_docgen.png`; before was black (inside the slab), after shows the desk.
7. **Finance focus framed an empty area (ASK request).**
   - Root cause: `anchors.departmentBox` stood on the ground floor (y 0…3.2) for every department.
   - **Fix:** it stands on `floorY(floorOfDepartment(d))`. The floor view (`building/floorView.ts`) now takes `camera.department`: the focused department's floor is shown in full, with the floors above lifted off.
   - `departmentFrame.test.ts`, 2 checks × 9 departments, was red for the 7 departments on floors 1–2 and is green now.
8. **Lens shift (POLISH request b): not shipped,** with the coordinator's agreement.
   - Grid search: pose x 0–6, eye 3.0–3.6 m, z 10.6–16, target, and a vertical `setViewOffset` shift of 0–24 % of the height. Every `defaultFrame.test` check ran on the shifted camera at 1440×900 and 1280×720: 145 valid poses.
   - The shift trades ceiling for bare floor about 1:1:

| ceiling ≤ | best bare floor in the lower-centre stage | shift |
|---|---|---|
| 27.2 % (today) | 48.3 % (today) | 0 |
| 26 % | 52.5 % | 12 % |
| 24 % | 56.5 % | 9 % |
| 20 % | 60.1 % | 9 % |
| 16 % | 67.7 % | 15 % |

   - With bare floor kept at or below today's level, no pose goes under 27.2 % ceiling, with or without the shift.
   - Data: `tmp/r3-perf/lens-search.json`.

## GPU ms per pass (dev, `--gpu-timers`, default view; tower-section in brackets)
| tier | scene | AO (N8AO) | bloom | SMAA | FXAA / final effect pass + copy | shadow | total |
|---|---|---|---|---|---|---|---|
| auto/degraded, before (4× MSAA) | 23.3 (27.2) | – | – | – | 1.3 (1.3) | 0 | 24.5 (28.5) |
| auto/degraded, after (SMAA) | 17.2 (21.1) | – | – | 2.7 (3.0) | 1.5 (1.7) | 0 | 21.4 (25.8) |
| high/full, before | 18.8 (22.0) | 8.8 (8.0) | 1.7 (1.7) | 2.7 (2.8) | 2.4 (2.5) | 0 | 34.4 (37.1) |
| high/full, after | 18.9 (22.2) | 8.6 (7.9) | 1.7 (1.7) | 2.7 (2.7) | 2.4 (2.4) | 0 | 34.3 (36.9) |
| smooth, after (1080×675) | 13.0 (14.5) | – | – | – | 2.0 (1.9) | 0 | 15.0 (16.4) |

- Run-to-run noise on these timers is ±2–3 ms; one high run read 23.6 ms for the scene, and the re-run read 18.9 ms. Light pools cost 0.4 ms (ablation).
- The shadow map converges and freezes, so it costs 0 ms per frame.
- High stays at 34–37 ms GPU: AO is 8–9 ms, the scene ~19 ms.

## FPS and draw calls (probe, 1440×900, 60 Hz display)
Production build, before → after (`tmp/r3-perf/probe-prod-before.json`, `probe-prod-after-2.json`):

| view | auto before fps / calls | auto after fps / calls | high before | high after | **Smooth after** fps / p95 ms / calls |
|---|---|---|---|---|---|
| default | 34.5 / 261 | 39.3 / 175 | 26.5 / 339 | 26.6 / 224 | **54.3 / 20.5 / 173** |
| tower-section | 30.5 / 463 | 34.2 / 324 | 24.1 / 573 | 24.5 / 373 | **49.9 / 23.1 / 318** |
| floor-0 | 39.0 / 146 | 42.1 / 120 | 28.0 | 27.8 | **54.4 / 19.3 / 116** |
| floor-1 | 39.3 / 134 | 41.7 / 110 | 27.5 | 27.5 | **54.2 / 19.7 / 108** |
| floor-2 | 34.1 / 262 | 36.6 / 175 | 25.0 | 25.0 | **54.2 / 19.7 / 169** |
| walk floor 0 | 39.9 / 83 | 41.5 / 82 | 27.3 | 27.1 | **54.2 / 19.4 / 80** |
| walk floor 2 | 35.7 / 236 | 38.8 / 161 | 26.5 | 26.2 | **54.5 / 21.3 / 161** |
| follow-workflow | 37.0 / 212 | 39.5 / 177 | 26.4 | 26.4 | **54.3 / 19.8 / 175** |
| presentation | 41.3 / 506 | 42.7 / 361 | 29.7 | 30.1 | **53.6 / 21.1 / 360** |
| X-Ray (stub) | 32.9 / 268 | 35.9 / 189 | 24.6 | 24.7 | **51.8 / 23.6 / 186** |
| day (stub) | 41.1 / 242 | 36.0 / 206 | 28.9 | 24.1 | **52.3 / 21.4 / 201** |

- **Smooth holds 45 fps or more in every view on the production build** (49.9–54.5; the worst frames are 22–31 ms, except day's 156 ms seek).
- On a 60 Hz screen the frames settle at ~18.4 ms (54 fps), the browser's pacing for this window.
- `--uncapped`, measured later under the 32 Hz remote desktop: 57 (tower) to 84 fps. 60 fps is held everywhere except the tower in section (57).
- **Dev server, Smooth** (`probe-dev-after-smooth.json`): default 50.8, tower-section 44.4, floors 49.8–54.3, walk 52.6–54.3, follow 52.2, presentation 54.3, X-Ray 46.6, day 44.2. The dev build's React costs ~3 ms/frame, which executives do not see.
- **Not met:**
  - Auto settles to the degraded tier at 34–43 fps on this iGPU. It gains 2–5 fps from SMAA and the instancing, and now offers Smooth.
  - High is unchanged at 24–30 fps: GPU-bound, 34–37 ms.
  - The R-30 hard gate (high quality, ≥ 45 fps) is defined on the mainstream machine (M1/M2). That machine is still not measured.
- **Draw calls:** the default view (173) and every R-30 scenario are under 250 (budget.json: default 173, five X-Ray lenses 172–177, Two futures 172, day 176, walk 80 / 175). tower-section 318 is under its Gate 6B target of 450. `budget-exceptions.json` is empty.
- **Floor switch hitch** (prod, worst frame entering the view): follow-workflow 415 → 389 ms, tower 589 → 558, presentation 1680 → 1531 ms; dev 1.1–2.2 s. Not fixed (see What is left).

Captures:
- Default view, Smooth vs auto: `tmp/r3-perf/cap-prod-after/default-{smooth,auto}.png`. Smooth is a little softer (0.75 scale) and has no bloom; the framing and the figures are the same.
- Before/after auto, the same view: `tmp/r3-perf/cap-prod-before/` vs `cap-prod-after/` (no visible change; the screens are seen from behind).

## Gate
- `npx tsc --noEmit`: exit 0
- `npx eslint src --max-warnings=0`: exit 0
- `npx vitest run`: Test Files 126 passed (126), Tests 1958 passed (1958)
- `npx playwright test e2e/budget.spec.ts e2e/scene.spec.ts e2e/floors.spec.ts e2e/walk.spec.ts --workers=1`: 17 passed (5.7 m), log `tmp/r3-perf/e2e-gate-2.txt`. The budget spec measured Smooth's default view at 60.1 fps on the GPU lane.
  - The first run had 1 red: `floors.spec` found a desk screen collapsed to the world origin while its person was on a call.
  - Fix: a hidden screen collapses where it stands (`WorkstationScreens` `hidden` matrix). The re-run was green.
- `npx playwright test e2e/look.spec.ts e2e/smoke.spec.ts --workers=1`: 18 passed (3.6 m)
- Probe, Smooth gated: `node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250 --qualities smooth --gate smooth`. On the production build at 60 Hz every view was ≥ 45. The final re-run under the 32 Hz remote desktop exits 1 (31.9 fps everywhere: display-capped); `--uncapped` exits 0.
- The stage command's default gate is now Smooth + High (`--gate smooth,high`). It exits 1 on this machine because High runs at 24–30 fps. On the mainstream machine run `--gate high`.

## Found, not mine
- The follow-workflow / presentation floor build (0.4–2.2 s on entry) is still there. A pre-warmed build means keeping every floor's interior and figures mounted and hidden: Interior, Workstations, Storey, KindBadges, HoloStatus and PodMarkers all filter by the floor view, and the floor-integrity rules have to treat hidden-but-mounted as hidden. That is a building-wide change, best done together with T-14 (X-Ray owns `building/**` in R3-2).
- High tier: AO (N8AO, 8–9 ms) is the lever. Half-res AO is already on. Quarter-res AO, or AO only on capable GPUs, is a look call for the LOOK owner.
- The procedural fallback avatar (software renderers) is unchanged; see POLISH.

## What is left
- No commit (P8.1).
- Measure on the mainstream machine (M1/M2, Metal) with `node scripts/fps-probe.cjs --gate high`, and run the blind review of the Smooth capture against the 13:37 bar.
- Pre-warmed floors (above), so entering follow-workflow does not hitch.
- Temporary measurement servers (:5296, :5297, :5298, :5299) were stopped; scratch scripts are in `tmp/r3-perf/` (gitignored).
