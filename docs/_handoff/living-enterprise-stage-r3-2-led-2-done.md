# living-enterprise — Stage R3-2 led-2 done (one review round on led-figures)

> Brief: led-2. An art director judged `tmp/le-led/` not ready for executives. Owner's bar: "đồng nghiệp tương lai, không phải robot; đủ siêu thực để lãnh đạo cảm thấy đây là một nhân viên thật".
> Machine: Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`, Chromium 156; the global setup passed every run. Two other workers edited the tree throughout, so every number is **under load**. No git write of any kind. Every browser run went through `e2e-lock.sh`.
> This is the second run of the slice. The first died on a network error and left its uncommitted work in the tree; I audited it and continued it. Progress log: `tmp/le-led2/progress.txt`.

## Result per item

| # | Item | State | Evidence |
|---|---|---|---|
| 1 | Shoulder and arm LEDs dark | **fixed** | The cause had two parts. The arm lines were lit only while processing, and the dark LED channel under every line stayed near black. At rest, and in a pulse trough, that read as a black seam. Now the arm lines are always lit at `ARM_REST` = 0.7 of the level, and at full while the running light passes. The channel under a line is tinted by its own colour (`+ uLedColor × 0.12`), so it is never black. Review: "lit colour, not dark seams". |
| 2 | Status at mid / far | **mostly fixed** | Lines widen in screen space to at least `LED_MIN_PX` = 3.5 CSS px (was 3), up to each part's cap. Far off they glow up to `LED_FAR_BOOST`, and a dim hue is lifted up to `LED_FAR_LIFT` = 2.2 (was 1.7). Far red now reaches luminance 0.47, under bloom (the test checks < 0.96). Measured (table below): every status covers a patch at the default camera. **Weak spot**: the one FAILED figure at the default camera shows only about 35 px of LED, 28 px in its own hue. The reviewer could not find it at overview size. The limit is how little of the figure is visible: small, bent over the desk, an arm raised. Brightness is not the limit. |
| 3 | Chest logo thin, red vanishes | **fixed** | "DW//" is in bold strokes on its own dark plate. Review: "legible on the dark plate in all three close shots", red included. |
| 4 | Flight suit, gaiter | **better, not solved** | Already done before this run: deltoids taken in, front of the torso smoothed (no chest bulge), stand collar in the jacket's own cloth, front zip, twill, folds, yoke seam, no graphite neck band. Added in this run: the collar's top edge is the cloth's own shade, because the graphite edge read as a black ring at the neck (review: "clean collar"). Also two slanted zipped hip pockets, a hem band, and sleeve folds at half strength. The reviewer still sees "a single-piece grey body with seams", partly because the LED lines over the shoulders read as piping by design. |
| 5 | Face, hair, hands | **better close up; still stylised** | New `figureShaderFace.ts` adds relief: a millimetre height field (nose bridge and tip, brow ridge, eye sockets, eyeballs, cheekbones, lips, chin) bends the shading normal by its slope on screen (bump mapping with no texture). The face now takes the room's light from its direction, and the relief fades out once the face is small enough to shimmer. Also: head normals 70 % towards a smooth head (was 45 %), the painted nose reduced to wings, nostrils and its shadow, skin less orange, a less saturated warm falloff, fine strands on the hair mesh, larger fringe locks. Hands: the mesh's fingers **are** separate (about 2,600 vertices per hand) but touch; a contact shade now runs in each gap. No draw call and no vertex added. Review: nose "softer ridge" (was "wedge"). Face still "painted", hair still "helmet": see the mesh limits below. |
| 6 | Badge, armband, FAILED hand | **badge, lanyard and armband fixed; hand improved, not resolved** | Lanyard `#233766` → `#2b4f9c` (royal blue, far greyer than the processing LED), straps 16 mm. Badge glyphs stay sharp to a larger screen pixel, so "DW / 007" reads in a close-up. Armband: dark band, white icon (review: "clear white gear icon"). FAILED hand: see "Stopped" below. |

## LED coverage at the default camera, 1440×900 (`e2e/led-figures.spec.ts`, under load)

The same still frame is taken lit, unlit, lit, and pixels in the LED's own hue are counted inside each figure's box. Mission paused, reduced motion on.

| status | best figure px | median px | figures | gate |
|---|---|---|---|---|
| online | 453 | 125 | 23 | ≥ 25 best, ≥ 10 median |
| processing | 469 | 126 | 30 | |
| resting | 183 | 183 | 1 | |
| approval | 473 | 473 | 1 | |
| error | 28 | 28 | 1 | passes, with little margin |

Note: the default camera itself changed during this run (look-2 edited `executive-overview` in `presets.ts`), so these numbers are for the camera as it is now.

## Stopped (2-attempt rule): the FAILED hand

- **First attempt**, in the previous run: the hand moved 2.5 cm off the hair.
- **Second attempt**, this run:
  - What changed: the FAILED pose and the scratch reaction now raise the hand **on the viewer's side**, with its own arm, so the arm is seen and never crosses the face.
  - Why: the far hand had looked like "a claw growing out of the back of the skull".
  - Test: a new one in `humanRigReactions.test.ts`, red when reverted (checked).
  - Reviews disagreed. Round 2 said the arm "clearly arcs over the head and reads as a head-scratch". Round 3, same pose, said the curled fingers "sit on top of the head, reads as a hand through the skull". It also said the head pitch of 0.46 rad makes the neck look stretched.
- I stopped here rather than patch a third time.
- **Proposed change of approach**, for the orchestrator or owner:
  - Make FAILED a chin rest: elbow on the desk, the near hand under the chin, leaning in and looking at the screen. It reads as "working on a problem", touches no hair, and the arm is fully seen.
  - Lower the head pitch to about 0.25.
  - This changes the gesture, so the assertion in `humanRigReactions.test` "at the side of the head" would be replaced, not loosened. It needs a yes.

## What the shared worker.glb limits (honest)

Measured on the mesh: 8,546 vertices, 13,744 triangles in all. The **head** is a few hundred vertices in rings about 4–5 cm apart, an ovoid with no nose, brow, lips or ears. Its front relief is the ellipse's own curve.

- **Outline**: the face's silhouette, jaw and neck join are the mesh's own steps. Relief in the shader changes shading, never the outline. In a tilted close-up the jaw and neck join looks angular.
- **Eyes and mouth** are painted. With relief they sit in sockets, but close up they still read as "painted". A believable close-up face needs real face geometry, a face rig and a skin texture.
- **Hair** is a procedural shell (16 rings × 64 segments). It has a broken hairline, clusters and strands, but no alpha cards. Its silhouette is smooth, so it reads as a cap from any distance where the outline dominates.
- **Hands**: the fingers are modelled and separate, but thick and touching. With the contact shade they read as fingers close up. Curled, they read as "sausages / a claw".
- **Overall**: close up, executives will see a well-made stylised colleague, not a photoreal employee. The reviewer's words were "closer to a mobile-game character". Getting to the sheet's photoreal render needs a different licensed model with face geometry and hair cards. Per the owner's 2026-11-09 decision none was added, and no heavy asset was added.

## Files changed (this slice, both runs)

| File | Change |
|---|---|
| `src/scene/figureShaderLed.ts` | `ARM_REST`, screen-space widening (`LED_MIN_PX` 3.5, caps), far boost and lift (`LED_FAR_LIFT` 2.2), lit core and painted spill, `ledPeakRadiance`, `ledHalfWidth`, `ledFar` |
| `src/scene/figureShaderLed.test.ts` | 13 tests (arms lit at rest, widening, far radiance under bloom, …) |
| `src/scene/figureShaderDw.ts` | **new** (split from figureShader): uniform, stand collar, zip, pockets, hem, armband + icon, lanyard and card, logo plate, the four LEDs; housing tinted by the LED |
| `src/scene/figureShaderFace.ts` | **new**: `faceRelief`, `figRelief` (normal), `fingerShade` |
| `src/scene/figureShaderHair.ts` | **new**: `hairEdge` shared by the hair mesh and the scalp paint; fringe locks 0.13 |
| `src/scene/figureShaderBadge.ts` | **new** (split): 5×5 font, `badgeOf`, `roleIcon`; sharper glyph threshold |
| `src/scene/figureShader.ts` | wires Dw/Face/Hair/Badge; `normal_fragment_maps` hook; skin falloff; `withCameraFill(m, strands)`; cache key `figure-body-12` |
| `src/scene/figureLook.ts` | tailoring (deltoid, `drapeFront`), `HEAD_SMOOTH` 0.7, hair clusters + `hairStrand` attribute (zero on face parts and headset), `DW_UNIFORM.lanyard` |
| `src/scene/humanRig.ts` | FAILED hand on the viewer's side |
| `src/scene/humanRigReactions.ts` | scratch on the viewer's side, rub 2.5 → 1.25 Hz |
| `src/scene/humanRigReactions.test.ts` | 3 tests on the real rig and hair (new: the raised hand on the viewer's side) |
| `src/scene/avatarSkin.ts`, `humanRigParts.ts` | previous run, not changed in this run |
| `e2e/led-figures.spec.ts` | **new**: the coverage gate and the capture set; the angle pick also minimises near clutter (frame rays hitting something within 60 % of the way) |

Scratch files: `src/scene/zz_led2.scratch.test.ts` deleted. `e2e/zz-look2-*.spec.ts` belong to look-2.

Contracts:
- `withCameraFill(m, strands = false)`: old callers are unchanged.
- Any geometry drawn with `DETAIL_MAT` must carry a `hairStrand` vec3 attribute (z = 1 on hair). Without it, the GPU reads whatever was last set at that location.
- `material.userData.figure` and `tickLeds` are unchanged.

## Exit gate (real numbers, under load)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors. Earlier in the run, the only error was in look-2's `e2e/zz-look2-stats.spec.ts`; it is gone now. |
| `npx eslint src --max-warnings=0` | 1 error, **not mine**: `src/ui/shell/moreMenu.test.tsx:38` `react-hooks/globals` (another worker's new file). My files are clean. |
| `npx vitest run` on my files | 7 files / 48 tests passed: figureShaderLed 13, figureProfile 9, figureProfileRole 8, humanDigital 8, avatarSkin 4, humanRig 3, humanRigReactions 3 |
| `e2e/led-figures.spec.ts` | 2/2. The capture test failed twice with `__le_scene` undefined, while other workers' edits to IntroOverlay, projection and ambient were reloading the page. It passed on the rerun after a wait. |
| `e2e/scene.spec.ts` | 17/18. Red: `:714` "h_cfo is hero size" at 151.2 px against a 150 px limit. The measure uses only workstation positions and the camera; the cause is look-2's new `executive-overview` pose in `presets.ts`. It failed again on rerun. Not mine. |
| `e2e/smoke-people` + `flicker` + `budget` | 15/15 passed. Smooth default: 60.1 fps. Budget within targets (the spec printed no counts). Flicker, light only: worst 2/s WCAG. With people (not gated): up to 3/s, and at the failed desk 4/s in 1 cell; slowing the rub cut that desk's "steady" cells from 13 to 2. |
| fps-probe | not run (not in this brief's exit gate) |

## Captures

`tmp/le-led2/`:
- each status close, mid and far, front and back, at 1440×900 with the UI hidden;
- `overview-default`, `overview-isometric`;
- `coverage-*.png`, `coverage.json`, `manifest.json`.

The front shots are three-quarters from the open side, at the angle with the fewest blocked sight lines and the least near clutter.
- Close: no monitor fills the frame.
- Mid: a neighbour's monitor can still sit in a corner.
- Far back: the chair hides the lower part of the back line (4 of 5 sight lines are blocked from behind).

## Left / seen outside my files

- In the default view against `tmp/le-hero-r3/01-office-default.png`, the reviewer found the new view worse in places: a pale sky, about 35 % of the frame empty floor, small figures, and flat zone lanes. All of that is camera, lighting and backdrop (look-2, life, density), not the figures.
- Pillars look semi-transparent, with desks visible through them, in `approval-far-front` and `overview-default` (occluders or xray?).
- Dark smudges on a floor at left in `approval-close-front`.
- Resting (dim white on a silver jacket) is hard to tell from "off" at mid range from behind. The design keeps resting dim, and `figureShaderLed.test` requires it under 0.7× of the working level.

## Requests to orchestrator

1. **Decision on the FAILED gesture**: chin rest instead of a hand to the temple (see "Stopped"). Needs a yes because it changes a gesture and its test.
2. **`src/ui/shell/moreMenu.test.tsx:38`** fails `eslint src` (`react-hooks/globals`). Owner: the worker that added it.
3. **`e2e/scene.spec.ts:714`** is red after look-2's camera change (`h_cfo` 151.2 px > 150). Look-2 should re-fit the pose or the band.
4. **Error status at overview distance**: a single small FAILED figure carries about 30 px of red. If the owner wants failure findable at a glance from the overview, it has to come from outside the body's 4 LED places, such as the desk's own state light (`WorkstationScreens`, request 2 of led-figures) or a soft status mark. That is the owner's call, against "LED in 4 places only".
5. **Photoreal close-ups** need a different model (face geometry, hair cards, finger detail). It is on hold per the owner's 2026-11-09 decision; restating it here so the limit stays visible.
6. Still open from led-figures: requests 1, 2 and 5 (`avatarGeometry` fallback dress, kind-coloured desk glow, PodStrip legend).
