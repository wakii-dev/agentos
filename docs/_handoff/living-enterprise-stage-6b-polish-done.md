# living-enterprise — Stage 6B polish (after Gate 6B) — done

Task POLISH: the visual defects the Gate 6B blind review left (`docs/_handoff/living-enterprise.md` §Gate 6B).
Branch `feat/living-enterprise`, uncommitted. Windows, Intel UHD 630 (ANGLE D3D11), headed Chromium 1440×900.
Another worker (R3-0) was editing engine/store files during the run: the machine was loaded and the dev
server reloaded often, so before and after were measured the same way, back to back (see Measurement).

## Files changed (all in this task's list)
- `src/scene/figureLook.ts`: digital workers' dress and hair.
- `src/scene/figureShader.ts`: no visor, no chest core, no rim glow; a temple light line; a lit ID card.
- `src/scene/occluders.ts` + `occluders.test.ts`: occluders fade out with real alpha, then are not drawn.
- `src/scene/building/plan.ts`: floor 2's sofa and table moved from the default view's lower centre to a lounge at the front left; a low planter against the atrium's back rail.
- `src/scene/building/shell.ts` + new `shell.test.ts`: lighter ceiling, baffles stop at openings, slim skylight bars, a light cove round the skylight; the top floor's cut ceiling is drawn in section and closed with a slab-deep band; no halos on a cut ceiling.
- `src/engine/presets.ts`: new `executive-overview` and `tower-section` poses.
- `src/scene/defaultFrame.test.ts`: two new assertions (lift shaft near the lens; dollhouse framing). Nothing loosened.
- `src/scene/humanDigital.test.ts`, `src/scene/avatarSkin.test.ts`: test premise change for the rigged path (below). `avatarSkin.test.ts` is listed here because it asserted figureLook's `dressOf`.

## What was done
1. **Digital workers** (same rig, no new assets). Root cause: `dressOf` gave every digital worker the same kind-tinted suit and a graphite head; the shader added a lit visor, a chest core and an accent fresnel rim, and dropped roughness to ~0.4 (the shiny green). Now:
   - Each digital worker wears a dark suit in its own `look.outfit` colour, deepened (navy, slate, deep green).
   - Shirts vary by id (white, pale grey, or a dark knit with no tie), and so do ties (deep accent, or none).
   - Each has the person's own skin tone from the roster, cooled 22 %, matte (roughness 0.6), with the full face (eyes, brows, mouth).
   - Hair comes from the look profile: the person's own cut (long for build b), or close-cropped for about 1 in 3 by id.
   - Glasses come from the profile.
   - The kind shows only as a thin lapel piping, a pin, a lanyard with a dark ID card with a lit stripe, and a thin light line at each temple.
   - Humans are unchanged: warm jackets, no light.
2. **Ghost column.** Root cause: `fadeMaterial` thinned an occluder by screen-door dithering (`discard` on `gl_FragCoord` noise) down to `GHOST = 0.1`, so a dotted column stayed in view. The fix is at the generic layer, so columns and plants get it with no caller changes:
   - The solid pass collapses any instance that has begun to fade. It is not rasterised, so there is no discard and no pattern.
   - A transparent twin of the same instanced mesh (a child of it, sharing geometry, instance matrices and colours; `renderOrder` 4, after the glass; depth-tested, no depth write) draws only the instances in mid-fade, at alpha = fade. It is visible only while something fades.
   - The target is `STEPPED_ASIDE = 0`: the occluder ends up not drawn.
   - Cost: +1 draw call per occluder mesh, during the ~0.4 s fade only.
3. **Default framing.**
   - Root cause of the "dark beams": the camera stands under floor 2's atrium skylight. One timber baffle (z = 7.3) ran straight across the skylight 0.7 m over the lens, beside 6 cm dark glazing bars every 1.2 m, on a #4f4438 soffit. Ceiling fixes:
     - Baffles stop at every opening (`spansAround`).
     - Skylight bars are 3.5 cm pale oak every 2.4 m.
     - The soffit is #6c6154 with baffles #a3835f.
     - A light cove runs round the skylight.
   - Reframe: a grid search over position × eye × target with every `defaultFrame.test` check (534 valid poses at both 1440×900 and 1280×720) gives `[2, +3.6, 11.8] → [0, −0.4, −10]`. Ceiling share of the frame goes from 31 % to 27 %. Empty floor in the lower-centre stage goes from 41 % to 39 %. The lift shaft is out of frame; the first candidate had its dark frame at the right edge, so the test now asserts no lift shaft within 9 m in frame.
   - The sofa is gone from the lower centre. The low planter now fills the bottom band under the UI pill as foreground greenery, below every hero's feet on screen.
   - Hero 80–150 px, all banners placed, no rail, void or near column: `defaultFrame.test` is strict and unchanged except the added lift check.
4. **Tower section.**
   - Root cause of the "missing ceiling": the camera at y = 16 was above the top floor's ceiling, which hides when the eye is above it, and nothing closed the top floor at the cut.
   - Now a dollhouse shot: the eye is level with the top floor (`[0, floorY(2)+2.8, 35] → [0, 4, 3]`), under its ceiling, which is drawn, cut with the section and closed by a slab-deep band (`shell.ts`, within the storey's bounds).
   - The frame runs from that cut ceiling, just under the header, to the ground floor's front edge, just below the frame. No street band and no sky terrace.
   - Grid search with every section check; the smallest figure is 31 px (was 33). The pods span the plate's full width, so it cannot be tighter sideways.
   - New test: the eye is under the top ceiling, the cut ceiling sits between the header and the top floor's heads, and the ground-floor front edge is off the bottom.

## Test premise change (G4.3)
`avatarSkin.test` "a digital worker's head is dark graphite on both render paths" asserted `dressOf(w).skin` luminance < 0.08. The task asks for a matte skin-like head on the rig, so that half of the assertion is replaced, not loosened, by `humanDigital.test` "a digital worker on the rig" (all four tests fail on the old code):
- The skin stays within 0.1 luminance of the person's own roster skin, above 0.2, and warm (r > 1.15·b).
- The suit is dark (< 0.08) and every colleague's jacket is warm.
- Suits, shirts and tie/no tie vary per kind.
- The compiled shader has no view-dependent accent term and no visor.

The procedural (software-renderer) path keeps its graphite head and its assertion. `occluders.test` (new) fails on the old dither. `shell.test` (new) fails when the baffle fix is reverted (checked by reverting it).

## Measurement (probe = `tmp/gate-6b/probe.cjs` views, headed, 1440×900, UHD 630 D3D11)
Both runs used the same app on a second, no-reload dev server (:5291, no watch/HMR), because the shared :5290 server reloaded mid-probe on the other worker's edits. The machine was loaded by that worker, which is why the before numbers sit 1–2 fps under the quiet-machine Gate 6B numbers (default auto 33 fps / 259 calls).

| view | tier | before fps / worst ms / calls | after fps / worst ms / calls |
|---|---|---|---|
| default | auto (degraded) | 32 / 55 / 260 | 32 / 58 / 260 |
| tower-section | auto | 27.2 / 66 / 475 | 26.6 / 73 / 478 |
| floor-1 | auto | 33.8 / 65 / 139 | 33.7 / 60 / 139 |
| walk floor 0 | auto | 34.4 / 62 / 95 | 33.6 / 73 / 95 |
| walk floor 2 | auto | 30.8 / 71 / 243 | 30.3 / 74 / 244 |
| default | high (full) | 23.8 / 76 / 350 | 22.8 / 86 / 350 |
| tower-section | high | 18.4 / 105 / 590 | 20.0 / 95 / 598 |
| floor-1 | high | 22.1 / 86 / 191 | 24.6 / 62 / 191 |
| walk floor 0 | high | 21.9 / 94 / 154 | 23.4 / 67 / 140 |
| walk floor 2 | high | 20.8 / 90 / 329 | 22.8 / 95 / 319 |

- Draw calls on the default view are unchanged (260).
- Tower section is +3 calls (475 → 478; high +8): the top floor's ceiling is now drawn there (soffit + strips; halos skipped on a cut ceiling), and the lower camera sees more of the skyline. It was already over the 450 target before this task.
- Triangles are +70 k on the default view (860 k → 930 k) and +91 k in section: digital workers now have hair (≈1.4 k triangles each).
- FPS differences are within run-to-run noise on this loaded machine (±1–2 fps; the second after run of the same code gave default auto 32, tower 27.5, walk 0 37.8).
- Floor check: 0 violations, 1 unowned (same as before).

Captures: `tmp/gate-6b/polish/before/*.png` and `tmp/gate-6b/polish/after/*.png` (same names, plus after-only close-ups `05-closeup-ops-pod`, `06-closeup-cfo-pod`, `07-closeup-face`) and both `probe.json`. Before close-ups could not be taken: see "Found, not mine". The Gate 6B captures `tmp/gate-6b/probe3/` show the old figures.

## Gate
- `npx tsc --noEmit`: exit 0
- `npx eslint src --max-warnings=0`: exit 0
- `npx vitest run`: Test Files 112 passed (112), Tests 1758 passed (1758)
- `npx playwright test e2e/scene.spec.ts e2e/floors.spec.ts e2e/walk.spec.ts --workers=1`: 15 passed (5.4 m), first run (`tmp/gate-6b/polish/e2e-1.txt`)

## Found, not mine (requests)
- **Camera owner (WALK, `cameraShots.ts` `closeupOf`/`facePose`):** `worker-closeup` (`followWorker` / `focusWorker`) puts the camera at ground-floor height for a person on floor 1 or 2. For `w_docgen` on floor 2 the camera was at y = 1.46 and the frame was the inside of a slab. `facePose` appears not to add the worker's `workstation.position[1]`.
- **Camera owner (`CameraRigFraming`):** the default view's ceiling share (27 %) is bounded by geometry: vfov 48°, pitch < 12°, heroes 80–150 px, the eye under 3.66 m. A vertical lens shift (`camera.setViewOffset` / `filmOffset`, as archviz does for straight verticals) would move the horizon down without tilting and is the real lever for the remaining ceiling.
- **HUD/FIGURES (`avatarGeometry.ts`, `avatarSkin.ts`):** the procedural fallback figure (software renderers only) still has the graphite head and visor. Bring it in line if that path matters for the demo.

## What is left
- No commit (P8.1). Blind re-review of `tmp/gate-6b/polish/after/*` against the Gate 6B defects is the orchestrator's.
- The tower section stays over its 450-call target (478), as it was before this task.
