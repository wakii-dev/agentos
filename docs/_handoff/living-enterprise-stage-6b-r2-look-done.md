# living-enterprise — Stage 6B round 2 · LOOK (light, environment, post-FX, intro, exterior)

> Branch `feat/living-enterprise`, uncommitted (no commit, no push). Task `task_3284f2084f13`, 2026-11-08.
> Brief: `le-6b-round2-common.md` + `le-r2-look.md`. App `apps/living-enterprise`.

## Gate (from `apps/living-enterprise`, last run)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 1 error, **not mine**: `src/scene/building/floorIntegrity.test.ts(13,40)` unused `FloorIndex` (BUILDING2's new file, being written). No error in LOOK files. |
| `npx eslint src --max-warnings=0` | 1 error, **not mine**: the same unused import in `building/floorIntegrity.test.ts`. LOOK files lint clean. |
| `npx vitest run` | **Test Files 93 passed (93) · Tests 1272 passed (1272)** |
| `npx playwright test e2e/look.spec.ts --workers=1` (SwiftShader) | **4 passed (2.3 min)**. Run 1 had 1 passed and 3 `ERR_CONNECTION_REFUSED`: it had reused another slice's dev server on 5290, which shut down during the run. Run 2 used a temporary config on a private port (5392, deleted afterwards). The test code was the same in both runs. |

## Files changed (LOC now)

- `src/scene/Lighting.tsx` (180, rewritten)
- `src/scene/Lighting.test.ts` (74, **new**)
- `src/scene/Effects.tsx` (89)
- `src/scene/introPath.ts` (103)
- `src/scene/introPath.test.ts` (94)
- `src/scene/IntroExterior.tsx` (254)
- `src/scene/cityMaterial.ts` (314)
- `src/scene/BrandWall.tsx` (141)
- `src/scene/WorldBackdrop.tsx` (183, tag only)
- `e2e/look.spec.ts`

`public/brand/**` was not touched.

## What was done

1. **The Lighting bug is fixed.**
   - The rig now reads `useFloorView().focus`. This is the same rule the building draws by, and it is the reactive form of `currentFloorView()`.
   - The sun's shadow camera is fitted tightly around the storey in focus, from the slab to the slab above with a 1 m margin. It is fitted in the light's own space (`fitShadow`). With no floor in focus (tower in section, intro) it frames the whole tower.
   - Tests:
     - unit (`Lighting.test.ts`): the box per floor; every corner sits inside the frustum and touches its edges;
     - e2e (`look.spec` "the sun's shadow frames the floor in view"): default view → floor-0 → floor-1 → tower-section.
2. **The intro path is re-routed.**
   - The rise now goes up the atrium: in at the back, between the stair's upper flight and the atrium's edge by the lift. The rise column is derived from `building/plan.ts` (`RISE_X = 2.0`, `RISE_Z = 9.3`).
   - The low sweep now runs on the side away from the stair, behind the lift. The old path also cut the 0→1 stair flight.
   - New test: "never cuts through a drawn slab, the stair or the lift". It checks every 60 fps sample against the slabs (open only over the atrium), both flights, and the lift with 0.4 m clearance.
     - It is **red on the old keys**: `['stair 0', 'slab 1', 'slab 2']`.
     - It is green with the new keys and BUILDING2's new overview pose `(6, 11.6, 13)`.
   - The smoothness test is unchanged (< 0.03 of peak speed) and green.
3. **Photoreal but light.**
   - **Lights.** One warm, low sunset sun (`#ffb877`, 18° high, from the back facade where the sky's sunset glow is). It is the only realtime shadow. A cool hemisphere fill was lowered to 0.34 for contrast. A soft front fill (0.75) lights faces.
     - The **4 per-fixture point lights are removed**, following the brief's "no per-fixture realtime lights". The ceiling's emissive strips plus the environment's ceiling panels replace them.
   - **Environment.** drei `<Environment frames={1}>` is built only from procedural parts:
     - a cool sky dome (a back-side sphere);
     - a warm sunset strip and a hot sun disc on the sun's side;
     - 6 warm-white ceiling panels;
     - a dark warm floor bounce.

     There is no HDR file and nothing is downloaded.
   - **Converge-and-freeze.** Every 12 frames, `casterSignature` hashes the visible shadow casters: world matrices, instance-matrix versions and skinned bones. After 3 unchanged checks the sun's map is frozen (`shadow.autoUpdate = false`, with one last render). Any change un-freezes it at once. A rig change (floor, map size) re-converges.
     - So the map never shows a stale shadow. Unit tests cover the state machine, including the NaN start bug found while writing them, and the signature.
     - Measured: on **low** the map freezes, because figures do not cast there. On **high/balanced** it stays live, because the figures cast and animate. See "Requests".
   - **N8AO at half resolution.** n8ao 2.0.1 builds its half-res depth+normal target with a `texture` getter that returns an array, which three ≥ 0.17x cannot bind. That is why r1 left half-res off. `Effects.tsx` now rebuilds that one target the current way (`WebGLRenderTarget` with `count: 2`, float red depth, half-float normals) by wrapping the pass's `configureHalfResTargets`. AO runs with `halfRes` + depth-aware upsampling.
     - The e2e checks `__livingEnterpriseFx.aoHalfRes` with no errors.
     - On the GPU there are no WebGL errors; the only shader-compile warning is an unrelated D3D X3595.
   - **Post chain.** Tone mapping stays neutral at exposure 1.12 (the r1 blind pick). Bloom threshold 1.2, intensity 0.38. The vignette is lighter (darkness 0.5 → 0.36). SMAA stays.
4. **Exterior defects.**
   - **The stray bar before "FPT RETAIL"** was a lit window column of the crown's facade showing through the transparent text plane. The name now sits on a dark band around the crown (`CROWN_BAND`). Capture `check/intro-06.png` shows no bar.
   - **The white ground floor.** From outside, the ground floor now wears the same warm curtain wall as floors 1–2 (`GroundShell`). It dissolves between 38 m and 12 m from the front glass, so the camera still flies into the real lobby it sees. The e2e checks `ground-shell` is shown on the approach. Capture: `check/exterior-09.png`.
   - **The repetitive window grid.** `facadeMaterial` changes, for every facade (city blocks and the tower):
     - a wider pier every 4th bay;
     - a louvred plant-room floor every 9th storey;
     - windows lit by zone (5 bays per floor share a chance), not cell by cell;
     - blinds part-way down in some windows.

     The cost is ALU only, with no extra draws.
5. **Floor integrity (owner rule msg_6605876ed0c6).**
   - The `lighting` group is tagged `userData.floor = focus`. It draws nothing, and `focus` is null for the whole tower.
   - `brand-wall` is tagged `userData.floor = 0` and placed at `floorY(0)` (the lobby floor, `LOBBY_FLOOR`).
   - `world-backdrop` and `intro-exterior` are tagged `userData.exterior = true`. They belong to no floor, and BUILDING2's `floorIntegrity.ts` skips them.
   - Nothing in LOOK uses a hard-coded floor y any more.

## Draw calls / triangles (load-independent) and FPS (**under parallel load**: Intel UHD 630, ~87% GPU busy from other workers' browsers; not a gate result)

Headed Chromium, D3D11, 1440×900, quality high. "Before" = the first run, before any LOOK edit. That run had round-1 LOOK code plus the other slices' code as of then, so the totals include their changes too.

| View | Before calls / tris / fps | After calls / tris / fps |
|---|---|---|
| Default (executive-overview) | 1261 / 1.21M / 8.1 | **568 / 1.03M / 15.5** |
| Intro, wide exterior (6 s) | 2404 / 2.10M / 10.2 | **785 / 1.57M / 2.0–13.8** |
| Exterior, office band and signs (9.2 s) | (that capture was invalid in run 1) | **763 / 1.52M / 10–26** |
| Intro, inside the atrium (15.2 s, cam 2, 3, 6.1) | 1258 / 1.23M / 6.7 | **530 / 1.49M / 17.2** |
| Intro, rising past floor 1 (16.6 s, cam 1.8, 8.2, 9) | 1509 / 1.61M / 8.8 | **580 / 1.57M / 19.9** |

Most of the drop in draws is BUILDING2's batching. Two triangle notes: the intro has more triangles after because every floor draws in full during the intro (`floorView` intro rule), and the intro had no window-zone shader cost before.

**LOOK's share (default view, high), from a runtime ablation:**

| Part | Draws | Triangles |
|---|---|---|
| Sun shadow pass (live; 0 when frozen) | 579 → 490 = **89** | 1.04M → 0.73M = **~310k** |
| Environment | 0 per frame (`frames={1}`) | – |
| Composer | about 10 full-screen draws | – |
| Point lights | none now (they cost per-fragment work in every lit material, not draws) | – |

**Per-tier cost table (default view):**

| Tier | What runs | Calls | Tris | fps (under load) |
|---|---|---|---|---|
| high / auto (`full`) | Reflector floor (BUILDING), N8AO half-res, bloom, neutral TM, vignette, SMAA, 2048 shadow map (live while figures cast) | 559–568 | 1.02M | 17.6–19.6 |
| balanced (`lite`) | No reflector, no AO; bloom, TM, vignette, SMAA; 2048 shadow map | 339 | 673k | 31.9 |
| low (`off`) | No composer (renderer neutral TM), 1024 shadow map **frozen**, no contact shadows, lite figures | 247 | 381k | 40.8 |

## Captures (`agentos/tmp/stage-6b-r2/look/`)

The `check/` captures carry the camera position measured at shot time. The intro captures in `after/` may be one scenario late under load, so use `check/` for the intro.

- **Default:** `after/default.png`. Warm sunset light across the floor from the back glazing, desk shadows, a darker room. The stone floor still reads white (see Requests).
- **Intro mid-flight:** `check/intro-15.png` (entering the atrium on the ground floor) and `check/intro-16.6.png` (rising past floor 1 inside the atrium, no slab cut).
- **Exterior:**
  - `check/intro-06.png`: wide shot; the crown name on its band, the warm 3-floor band, varied windows;
  - `check/exterior-09.png`: the signs and three warm floors including the ground floor;
  - `after/crown-06.png`: crown close-up.
- **Ablation:** `ablate/{base,env0,sun0,hemi0,fill0,expo07,mix0,lights0}.png` (white floor). The probe scripts were deleted as the brief asks.

## Requests to other slices

- **BUILDING2 (`building/Slab.tsx`): the white floor is the reflector.** A runtime ablation on the GPU showed the cause:
  - the floor stays white with the sun off, the environment off, fills off, or exposure 0.7;
  - `MeshReflectorMaterial.mixStrength = 0` alone turns it warm grey stone (`ablate/mix0.png`).

  Lower `mixStrength` to about 0.15–0.25 (or raise `mixContrast`, or clamp what the reflection pass sees). The reflector is also the largest single cost on high (high → balanced = 229 draws, ~350k triangles).
- **FIGURES (`WorkerAvatar.tsx` / `humanRig.ts`): people should not cast into the sun's shadow map on any tier.** Ground them with `BlobShadows` plus the floor's contact shadows instead; that is the brief's "dynamic shadows only near camera". The sun's map then freezes on high too, which saves **89 draws and ~310k triangles per frame** in the default view, and no shadow goes stale (the freeze already handles anything else that moves).
- **BUILDING2:** `BlobShadows` on every tier, not only lite, once the item above lands. Ceiling slabs could `castShadow` (2 draws, frozen) so the low sun stops lighting floor depths the slab above would shade.
- **Orchestrator:** `/models/worker.glb` 404s on every load ("Could not load /models/worker.glb"). The owner rule is procedural only, so something still requests a GLB (FIGURES?).

## Decisions I made alone

- The sun comes from the back facade (−z, 18° high), where the sky shader puts the sunset. The default view looks towards it, so people are rim-lit and the front fill lights their faces.
- I removed the 4 point lights rather than tiering them. A different light count per tier would recompile every material on a quality change.
- The freeze is "converge, then freeze, un-freeze on any change". I did not use drei `BakeShadows`, which would freeze moving people's shadows in place.
- I chose to patch n8ao's half-res target in place, not to upgrade or replace n8ao. It is 2.0.1, the version `@react-three/postprocessing` 3.2.2 pins.

## Left / not checked

- I did not run a blind side-by-side against the 13:37 captures. The white reflector floor dominates the default frame until BUILDING2 changes it.
- FPS on a quiet machine: for the orchestrator at Gate 6B.
- `npm run build` and the full e2e suite (not in this slice).
- `e2e/floors.spec.ts` (BUILDING2's) was not run by me.

[STEERING msg_6605876ed0c6 floor integrity: handled in §5 and in a reply (msg_a78c6862bd0a).]
[STEERING msg_705d3f89807e perf: draws and triangles are the evidence; FPS is marked "under parallel load"; one headed browser at a time, closed after each run.]
[STEERING msg_55ebae0afd78 RAM: look.spec runs with --workers=1; my dev servers and browsers were all closed (ports 5391/5392 free).]

---

## R2B — Gate 6B visual fail: light, shadows, skyline (task `task_c7e76e0a58a8`, 2026-11-08)

Input: `tmp/gate-6b/blind/review.md` (items: "visible shadow dithering" on the lobby walk, flat contrast, flat low-detail city). GPU: Intel UHD 630, ANGLE D3D11, headed Chromium, 1440×900. The dev server on :5290 was another worker's; I reused it and started none. Other slices were editing at the same time (floor material, presets, figures), so every before/after below was captured **in the same session, back to back**, with dev overrides standing in for the old values.

### Gate (from `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | clean |
| `npx eslint src --max-warnings=0` | clean |
| `npx vitest run` | **Test Files 95 passed (95) · Tests 1309 passed (1309)** |
| `npx playwright test e2e/look.spec.ts --workers=1` (GPU lane) | **5 passed (1.1 min)**, first run |

### Files changed

- `src/scene/Lighting.tsx` (212): noise-free PCF chunk, `SUN_SHADOW_RADIUS` 4 → 3, `RIG` light levels.
- `src/scene/Lighting.test.ts`: 2 new tests (PCF taps, key-to-fill ratio).
- `src/scene/EffectsTier.ts` (97): `filmToe`, `DEFAULT_TOE = 0.06`, `DEFAULT_EXPOSURE` 1.12 → 1.28, dev override `le.fxToe`.
- `src/scene/EffectsTier.test.ts`: 1 new test (the toe). The tier/program tests are unchanged and green.
- `src/scene/Effects.tsx` (107): `FilmToeEffect` after `ToneMapping` on every tier; `__livingEnterpriseFx.toe`.
- `src/scene/saigon.ts` (110): `seeded`, `Ring`, `cityBlocks` (moved out of WorldBackdrop and extended).
- `src/scene/saigon.test.ts` (**new**, 4 tests).
- `src/scene/cityMaterial.ts` (353): per-instance look, roof parapet, aerial perspective.
- `src/scene/WorldBackdrop.tsx` (173): rings built from `cityBlocks` with instance colours; sky hash without `sin()`.
- `e2e/look.spec.ts`: 1 new test.

### What was done

1. **Shadow dithering (root cause, fixed at the shader-chunk layer).**
   - In three 0.187, `PCFShadowMap` takes 5 taps on a disc that is rotated per pixel by interleaved gradient noise (`shadowmap_pars_fragment`). That pattern assumes temporal AA, which this app does not have. With `radius = 4`, every penumbra on the floor showed the noise as a fine dither. Crop: `ab/crop-walk0-probe2-before.png`.
   - `Lighting.tsx` swaps that block, once at import and before any material compiles, for 4 fixed taps on a rotated grid. Each tap is a hardware 2×2 compare, and the taps sit 0.75 texel apart, so their ramps join into one smooth penumbra. The fragment does 4 taps instead of 5.
   - It is the same chunk on every tier, so a tier change still recompiles nothing (EffectsTier.test is green). Point-light shadows keep three's own code. If three's chunk ever stops matching, the unit test fails.
   - Measured on the walk floor-0 sunlit floor patch (mean absolute luminance Laplacian, which includes the tile joints): **5.09 → 3.25**. Crop: `ab/crop-walk0-after.png`.
2. **Contrast and depth (lighting ratio plus grade).**
   - Lights: sun 2.6 → **3.2**; hemisphere 0.34 → **0.24**; front fill 0.75 → **0.45**; environment 0.55 → **0.42**.
   - Grade: neutral tone mapping, then a **film toe** in display space, f(x) = (1+t)·x²/(x+t) with t = 0.06. It keeps black and white and never brightens. The shade side loses about 24% at display 0.15; the sunlit side loses about 1% at 0.8. Exposure goes 1.12 → **1.28** to give the mid-tones back.
   - The toe effect merges into the existing tone-mapping pass, so it adds no draw call.
   - Luminance histogram of the whole frame (0–255, HUD included), same session:

| View (high) | std | p5 | p25 | p50 | p75 | p95 | ≤10 % |
|---|---|---|---|---|---|---|---|
| default, before | 52.3 | 7 | 39 | 53 | 111 | 184 | 8.9 |
| default, after | **56.9** | **2** | 26 | 43 | 104 | 186 | 13.7 |
| walk floor 0, before | 57.4 | 7 | 35 | 68 | 116 | 192 | 8.7 |
| walk floor 0, after | **62.3** | **2** | 23 | 57 | 107 | 201 | 15.3 |

   - Read: the spread is wider (std +9%), the blacks are deeper (p5 7 → 2), and the highlights are kept or slightly higher. Nothing clips: the share of pixels ≥ 248 is 0% in all four. Captures: `ab/AB-{before,after}-{default,walk0}.png`, numbers in `ab/stats.jsonl`.
   - The darkest shade now sits on desks and sofas. If the owner finds the shade too deep, `DEFAULT_TOE` is the single knob.
3. **The city: from flat blocks to a stepped skyline.**
   - `cityBlocks` places the same lots, now built as podium + setback tower (55% of blocks over 16 m), plus a rooftop plant room on 60% of roofs.
   - Every building carries its look in the instance colour:
     - its facade, glass curtain wall or punched concrete with smaller windows (35%);
     - how busy it is (0.5–1.5 × the ring's lit share);
     - whether it is a plant room (louvres, no windows).
   - Lit rooms are brightest under their ceiling lights. Roofs are dark gravel with a paler parapet rim, so block outlines read from above. Aerial perspective (`airDistance` 2600 m) veils far blocks in the dusk air, so the skyline steps back in layers. Landmarks and the HQ have no air veil and keep their silhouettes.
   - Cost: **0 extra draw calls** (still one instanced draw per ring). Boxes go 1450 → 2887, i.e. **+17k triangles** with every ring in view. The rest is ALU in the facade shader.
   - Sky: the cloud noise used a `sin()` hash, which loses precision on D3D and cut straight seams across the sky in the wide intro shot. It now uses an arithmetic hash. Capture: `ab/exterior-city-intro4.png`. The city through the glass: `ab/lobby-city-intro.png` and `04-walk-floor0-high.png`.
4. **e2e** (`look.spec` "floor shadows are noise-free, the grade has its toe, and the skyline is stepped…"). On the real page it checks:
   - every compiled program that samples a shadow map uses the fixed taps;
   - `__livingEnterpriseFx.toe > 0`;
   - every city ring has instance colours with all three kinds (block, setback, plant room) and a non-zero air distance.

### Probe (`tmp/gate-6b/probe.cjs` → `tmp/gate-6b/r2b/look/`, `probe.json`)

These are whole-frame numbers; other slices' code changed between probe2 and now. floorCheck: 0 violations, 1 unowned (not LOOK's).

| View | auto calls / tris / fps | high calls / tris / fps |
|---|---|---|
| default | 216 / 362k / 28.8 | 350 / 869k / 21.1 |
| tower-section | 400 / 703k / 25.7 | 592 / 1.57M / 19.5 |
| floor-1 | 122 / 280k / 29.8 | 190 / 415k / 24.2 |
| walk floor 0 | 94 / 258k / 30.0 | 140 / 284k / 23.8 |
| walk floor 2 | 210 / 374k / 26.8 | 328 / 833k / 21.8 |

LOOK's change to the frame: 0 draws, about +17k triangles (city), one fewer shadow tap per lit fragment, and the toe's ALU folded into the tone-mapping pass.

### Requests to other slices (not mine to edit)

- **BUILDING2 (`building/shell.ts`):** the frosted atrium skylight (`"glow"`, `#c9d6ea`, intensity 0.8) is the brightest large area in the walk floor-0 view (the pale lavender bands at the top, ~p95). Warming it towards `#ffe2c0`, or lowering it to about 0.5, would pull the lobby's highlight into the sunset palette.

### Left

- No blind re-review by me; the captures above are for the orchestrator's Gate 6B.
- FPS is not a gate figure: other workers' browsers and dev servers were running.

[STEERING msg_c02265e673e6 dev server: :5290 was up (another worker's), so I reused it and started none; nothing of mine is left running.]
