# living-enterprise — R3-2 slice `look-2` done (banding, lighting, hero camera, dressing)

> Brief: `brief-look2.md` (art-director review: the overview `tmp/le-led/overview-default.png` judged worse than the owner's bar
> `tmp/le-hero-r3/01-office-default.png`, `04-running-follow.png`, `09-top-down-pods.png`).
> Date: 2026-11-09 · Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`, Chromium 156 · No git writes.
> Images were read only through sub-agents. Every capture is 1440x900.

## Outcome

1. **Banding: found and fixed at the floor-covering tier. A pixel check keeps it fixed.**
   - **Cause.** The horizontal stair-steps were a depth tie, not shadow acne or an 8-bit gradient. The desks' light pools (`WorkstationScreens`, y 0.016) lie exactly at the height of the pods' rugs (`PodMarkers` `RUG_Y` 0.016). Blob shadows, rings and halos sit 2–12 mm above the rugs. Equal depths passed or failed row by row.
   - **Fix.** Every rug is the `felt` finish (`building/finishes.ts`), so the felt is now drawn 8 depth steps back with a constant offset: `COVERING_OFFSET`, units 8, factor 0. A slope factor would push the rugs under the stone beyond ~15 m. The zones' rugs also lie lower now (top 8/10 mm), under the overlay band.
2. **Lighting: better than BEFORE on all five shots (independent sub-agent review). Still short of the bar on overall brightness and the very top of the sky.**
   - The ceiling went from a flat cream band to dark walnut ribs with lit strips.
   - The windows show an orange-to-red sunset gradient.
   - Desks read as wood and the blacks lifted.
   - The colour is calmer: mean saturation of the overview 0.56 → 0.51.
3. **Hero camera: 1 m lower, flatter and slightly closer. The bottom-centre plant is gone.**
   - The eye went from 3.6 m to 2.6 m and the pitch from 10.4° to 5.5°. Hero figures are 94–147 px, was 92–139.
   - No `defaultFrame` expected value changed.
   - Monitors still hide 10 of 13 hero faces. No pose inside the bar avoids that; see Requests 4.
4. **Dressing:**
   - Removed: both glass rooms' linear pendants, which crossed the wall displays.
   - Calmer: the zones' rug colours.
   - Not mine, listed as Requests 1–3: the floating left label, and the pods' saturated rugs and rims.

## G4.1 record

- **Location:**
  - scene building tier: `building/{finishes,shell,Slab,plan,zones}.ts` and `building/pieces/{workplace,rooms}.ts`;
  - the light rig's environment content (`Lighting.tsx`);
  - the sky shader (`WorldBackdrop.tsx`);
  - the shared wood (`sceneMaterials.ts`);
  - the default pose (`engine/presets.ts`).
- **Template:** a pure rule plus a unit test beside it (`finishes.test.ts`, `pieces/rooms.test.ts`, like `shell.test.ts`). The pixel checks in `e2e/look.spec.ts` follow `e2e/helpers/flicker.ts`: decode the screenshot in the page and count cells.
- **Canonical paths kept:**
  - the one material per finish (`finishMaterial`);
  - `PRESET_POSE`, read by `introPath.OVERVIEW_KEY`, so the intro still ends on it with no cut;
  - the environment's Lightformers;
  - the sky's `applySkyLook` uniforms.
- **Contracts touched:**
  - `PRESET_POSE["executive-overview"]`: the intro's `OVERVIEW_KEY`, followed by the orbit rig.
  - New exports: `COVERING_OFFSET` (finishes), `ZONE_RUG_TOP` / `ZONE_RUG_EDGE_TOP` (pieces/workplace), `ENV` (Lighting).
  - `RIG` and `engine/daylight.ts` DUSK are **untouched**; `life/lifeState.test.ts` pins them together.

## 1. Banding: reproduce → cause → fix → check

**Reproduced** at the three LED captures named in the brief: online-close-front, approval-far-front and error-mid-front (scratch spec, deleted).

Ruled out:

| Test | Result |
|---|---|
| Sun shadow off for every receiver | Stripes unchanged |
| 8192 shadow map | Stripes unchanged |
| Depth bits of the composer buffer | 24-bit unorm, so not 16-bit |
| Camera near plane ×16 | Partial; it also clips the frame |

Confirmed: stripes gone when the transparent floor overlays were hidden, when they were drawn with a polygon offset, or when the pools were lifted 2 mm.

Measured by `e2e/look.spec.ts` "no banding". It is the share of the pixels the overlays light that skip the light while the rows above and below, on the same surface, get it. The view is the mission's approval desk at three distances.

| | close | mid | far |
|---|---|---|---|
| felt offset reverted (units 0) | pools lit 71k px of 168k (hidden under the rug) | **1.7 %** | **3.7 %** |
| final (gate run) | 80 / 168 987 = 0.05 % | 138 / 142 566 = 0.10 % | 22 / 63 649 = 0.03 % |

- The bar is < 0.4 %. That is under a quarter of the smallest broken reading; the fixed readings are thin legitimate edges (a rim, a chair leg).
- Unit checks in `finishes.test.ts` (3):
  - felt is offset by a constant, never by slope;
  - no other finish is offset;
  - a zone's rug lies at least 6 mm under the overlay band and over the stone.
- Side effect, wanted: the pools now show whole, about 2.4× the lit area close up. Their colour is now more visible on the rugs (Requests 1).

## 2. Lighting

Measured on the overview (stage area, L\* percentiles):

| | p50 L\* | mean saturation | L\* < 6 |
|---|---|---|---|
| owner's bar (01) | 41.5 | 0.315 | 15.8 % |
| BEFORE | 19.5 | 0.562 | 12.2 % |
| final | 27.9 | 0.512 | 14.2 % (most of it the now-dark ceiling) |

**Ceiling (`shell.ts`, `finishes.ts`).** The flat cream band came from three sources:
- the coffers' backlit panels, glow ×0.46 over about 70 % of the soffit;
- a warm self-lit soffit;
- the pale skylight over the camera.

Now:
- the soffit is dark warm plaster (#3a3431) with a faint warm-dark self-light;
- the ribs and the skylight's bars are walnut (#6b4d36);
- the coffer panels are removed;
- the halos are at 0.2;
- the skylight is a dim dusk sky (#3b4058 ×0.32).

The sub-agent measured the ceiling as a dark warm brown (median about 47,21,4). The bar is about (10–25, 7–17, 6–12), so ours is a little more rust.

**Ambient (`Lighting.tsx` `ENV`).** The environment is the room's ambient light. Its content was scaled by `ENV_GAIN` 1.5 (panels 5, sunset strip 3.4, bounce 1.1, dome #585e7a, all ×1.5). `RIG.env` is unchanged.
- Variant runs on the overview gave p50 23.6 at ×1, 32.1 at ×2 and 38.7 at ×3. At ×3 it read flat and pastel, with the column shadows gone.
- The front fill is near-neutral; the warmth stays the sun's and the sunset's.
- The glass reflects less: near 1.2 → 0.25, far 1 → 0.35. This came after a lavender veil on the sky.

**Sky (`WorldBackdrop.tsx`).** At dusk the visible band now runs from orange at the horizon to a dark red-orange above, then violet. Sub-agent samples top → horizon:

| | top | horizon |
|---|---|---|
| final overview | (179,90,83) | (228,127,98) |
| final follow | (178,89,83) | (224,119,93) |
| bar | (124,57,47) | (200,97,61) |

- Green is above blue everywhere. No banding and no clipping.
- By day, `glowK` < 0.5 gives the look's own horizon as before.

**Materials:**
- Floor stone #e2d6c6 → #a8a2a1, sheen 1.0 → 0.7. It read pink-beige and too bright once the ambient rose.
- Shared walnut texture lighter and greige (#6b4630 → #8d7562), `woodMat` tint #b9ab9b → #ece4dc. Desks read as wood, not crushed red-black.
- The balustrade handrail is pale stone: the steel one read as a dark stripe at the foot of the lowered view.

**Calm light from CRISP kept.** Nothing animated was added. `e2e/flicker.spec.ts` passed 10/10 on the final code.

## 3. Hero camera

`PRESET_POSE["executive-overview"]` went from `[2, Y+3.6, 11.8] → [0, Y−0.4, −10]` to `[2.25, Y+2.6, 11.75] → [0, Y+0.5, −10]`, with Y = `floorY(2)`.

A grid search ran every `defaultFrame.test.ts` check at 1440x900 and 1280x720:
- frontal grid, about 290 k poses: **140 pass**, all in a narrow window around x 2, z 11.75. 2.6 m is the lowest eye among them;
- oblique views 25–45° off the desks' axis, which would clear the monitors: **0 of 2.7×10⁵ pass**. They fail the 80–150 px hero band and the whole-pod frame.
- The hero pods face the camera across their monitors (monitor top at 1.33 m). Hidden hero faces were 10/13 at the old pose and 10/13 at the new one.

`defaultFrame.test.ts` passes unchanged at both sizes. **No expected value was updated.**

- **Intro contract:** the tour still ends on `OVERVIEW_KEY = PRESET_POSE["executive-overview"]` at rest with its lens, with no cut. `intro/tour.test.ts` (C2 joins, camera never blocked against the world) and `introPath.test.ts` pass.
- **Plant:** the planter at (1.4, 8.05) on floor 2 (`plan.ts`) is removed. It stood in the bottom centre, over the prompt.
- **Not done:** a foreground anchor and filling the empty aisle between the two hero pods. A low piece there means a plan change (zones, density, tour clearance), which I did not make. Lower-centre bare-floor share at the new pose is 0.62, against 0.56 at the old.

## 4. Dressing

- **Pendants:** the pendants of the back-centre meeting room (`rooms.ts`) and of the zones' glass rooms (`workplace.ts`) are removed.
  - A higher and dimmer one still crossed the display from the floor-2 preset (sub-agent: "diagonal bar across the TV").
  - After removal, no light bar crosses any wall display in the five shots.
  - `pieces/rooms.test.ts` (2) checks that neither room holds a light part.
- **Zone rugs:** colours moved a quarter towards a warm grey (`zones.ts` `ZONE_RUG`; the lobby's stone inlay is unchanged).
- **Floating label:** "An Xuất Dữ Liệu · bản 1/2" at the left of the overview is a figure nameplate, not my scene object (Requests 3).

## Files

| File | Change |
|---|---|
| `src/scene/building/finishes.ts` | `COVERING_OFFSET` on felt; soffit self-light; glass reflections |
| `src/scene/building/finishes.test.ts` | new, 3 tests |
| `src/scene/building/shell.ts` | ceiling (soffit, ribs, skylight, bars, halo; coffer panels removed); stone handrail |
| `src/scene/building/Slab.tsx` | floor colour and sheen |
| `src/scene/building/plan.ts` | floor-2 planter removed |
| `src/scene/building/zones.ts` | `ZONE_RUG` calmer |
| `src/scene/building/pieces/workplace.ts` | `ZONE_RUG_TOP` / `ZONE_RUG_EDGE_TOP` (low rugs); glass room's pendant removed |
| `src/scene/building/pieces/rooms.ts` | meeting room's pendant removed |
| `src/scene/building/pieces/rooms.test.ts` | new, 2 tests |
| `src/scene/Lighting.tsx` | `ENV` (environment content ×1.5), neutral front fill |
| `src/scene/WorldBackdrop.tsx` | dusk sky gradient |
| `src/scene/sceneMaterials.ts` | walnut texture and `woodMat` |
| `src/engine/presets.ts` | default pose |
| `e2e/look.spec.ts` | +2 tests: "no banding", "captures the overview, the floors and the follow view" |

Deleted: my scratch specs and tests (`e2e/zz-look2-*.spec.ts`, `src/scene/zz_look2_*.scratch.test.ts`).

## Gates (in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` on my files and their dependants (building/**, Lighting, defaultFrame, departmentFrame, intro/**, introPath, lifeState, saigon, walk/**, daylight) | 23 files / 305 tests passed |
| `npx vitest run` (whole suite, once) | 170 files / 2622 tests passed |
| `e2e/look.spec.ts` | **7/7** (57 s) |
| `e2e/floors.spec.ts` | **1/1** |
| `e2e/budget.spec.ts` | **2/2** (Smooth default view 60.1 fps) |
| `e2e/flicker.spec.ts` | **10/10** (4.6 min). Smooth overview light: WCAG 1/s, soft 1/s, jump 0.06 %. Auto overview light: WCAG 1/s, soft 2/s. |
| `e2e/intro.spec.ts` | **4/5**. The red test is "first frame within 1 s": 2070 ms (pre-existing; INTRO handoff Requests 1 measured 2.02–2.32 s). Longest moving gap 46 ms, 0 over 50 ms. |
| fps probe | not checked |

- The e2e runs went through the lock at 01:02–01:16 on the final code.
- After them I made one comment-only edit in `WorldBackdrop.tsx`, with no runtime change. tsc, eslint and vitest were rerun after it.
- An earlier gate run had one transient flicker red: smooth overview, a 48×48 cell at soft 4/s, attributed first to `progress-bar` (another slice's new mesh). It passed 10/10 on the next two runs.

## Captures

`tmp/le-look2/` (1440x900, Metal) holds `overview.png`, `floor-0.png`, `floor-1.png`, `floor-2.png` and `follow.png`, written by `e2e/look.spec.ts`.
- `before/` is the state at the start, with only the banding fix.
- `v1`–`v12` are the iterations.
- `diag/` holds the banding attribution crops.

Final independent sub-agent review:
- Every shot is better than BEFORE.
- The overview meets the bar on banding, ceiling and the bar across displays.
- It is short of the bar on sky depth at the top of the band, overall brightness and contrast, people size, the empty aisle and bottom-centre UI clutter.
- The follow view is short of the bar on framing (Requests 5).
- Verdict: **not yet "not worse than the bar"**, mainly because of framing and people size, which are set by the layout and the follow camera, plus the tone grade.

## What is left (this slice)

- **Overall brightness:** median L\* 27.9 against the bar's 41.5. More ambient flattens the room; the rest is the grade (Requests 6).
- **Sky:** the top of the band is lighter than the bar (R ≈ 180 against 124), and the sky seen through the glass rooms stays slightly mauve (glass tint).
- **Overview floor:** no foreground anchor yet, and the aisle between the hero pods is bare.

## Requests to orchestrator

1. **WorkstationScreens (pools):** the pools lie exactly on the pods' rug height (0.016). The tie is resolved at the covering now, but lifting the pools 2 mm or more is good hygiene. They are now drawn whole, and their magenta and blue on the rugs is a large part of the "over-saturated mats": calmer colours or lower opacity.
2. **PodMarkers:** a charcoal rug with a neon rim (glow gain 1.35 in the pod colour) reads as the saturated mats of the review: lower the rim gain, desaturate it, and lighten the rug base. The pod rims did not cause the banding: the stripes went away with every transparent overlay hidden or offset while the rims (opaque) were still drawn.
3. **Nameplates (`Nameplate` / `NameplateProjector`):**
   - "An Xuất Dữ Liệu · bản 1/2" floats unattached at the left edge of the overview, against the rail, with no leader;
   - on floor-0 a speech bubble is cut at the left edge (also in BEFORE).
4. **Workstation (faces):**
   - At the monitor's top (1.33 m) and with every hero desk facing the camera, monitors hide 10 of 13 hero faces in the default view, and no pose within the `defaultFrame` bar avoids that (search above). Options: lower the screen ~6 cm, a thinner bezel, or a layout that turns some desks. Owner call.
   - The sub-agent also saw short white strokes across many monitors (HoloStatus monitor strips?).
5. **followCamera:** the follow view puts the ceiling in a third of the frame and a whiteboard and planters in the foreground, with people at 50–70 px against about 250 px in the bar (`04-running-follow.png`).
6. **EffectsTier (grade):** exposure 1.28 with toe 0.06. The rest of the brightness gap to the bar (median L\* 27.9 against 41.5) is a grade decision; more ambient from the room only flattens it.
7. **daylight.ts:** the dusk fills (`hemiIntensity`, `frontIntensity`, `envIntensity`) are pinned to `Lighting.RIG` by `life/lifeState.test.ts`. I left both alone and lit the room through the environment's content. If the owner wants the fills themselves raised, both sides change together.
8. **Intro first frame (building/figures, pre-existing):** 2.07 s against < 1 s, as in INTRO's handoff. INTRO profiled it to the first commit's interior batch and avatar builds; this slice did not touch that path (2.02–2.32 s before, 2.07–2.11 s in my two runs).
9. **Figures:** the sub-agent notes dark navy suits with low contrast against dark desks at overview size.
