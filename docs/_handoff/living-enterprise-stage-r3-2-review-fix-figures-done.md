# living-enterprise, stage r3-2: review fix, figures

Fixes the digital workers' figure defects from the independent visual review. No git writes. Captures: `tmp/le-fix2/figures/` (gitignored), 1440×900.

## Files changed

- `src/scene/figureShaderLed.ts`: new fine-line kind for the arms (`LED_FINE_*`, `ledFineHalfWidth`, GLSL `ledBand`, `ledFine*`).
- `src/scene/figureShaderDw.ts`: arm lines on `ledFine*`; caps for the compact places (`DW_LED_CAP`); chest logo grows to a lit plate far off; shoulder patch replaces the armband; slim cuff; open neck, lapels, sleeve and side seams, cutaway hem; `DW_LANYARD_HEX`, `DW_TROUSERS_HEX`.
- `src/scene/figureShader.ts`: the DW material takes those two colours; program cache key bumped. `src/scene/figureShaderBadge.ts`: comment only.
- `src/scene/avatarGeometry.ts`: lanyard only.
- `src/scene/humanRig.ts`, `humanRigReactions.ts`, `humanRigSign.ts`, `humanRigStanding.ts`, `humanRigParts.ts`, `figureIk.ts`: FAILED pose, chin rest removed, `earHold`, `sipHold`, `holdPage`, `readPage`, `turnPalm`, `aimBone`; the page turns about the world's up.
- Tests: new `src/scene/figureShaderDw.test.ts`; extended `figureShaderLed.test.ts`, `humanRigSign.test.ts`; rewritten FAILED section in `humanRigReactions.test.ts`.
- `e2e/led-figures.spec.ts`: capture path only (`tmp/le-fix2/figures/led`). `MIN_STATUS_PX` and `MIN_MEDIAN_PX` unchanged.

## Per-defect status

### 1. LED paints whole arms: done

Root cause confirmed by calculation: at the default camera a pixel is about 15 mm, so the 5 px floor gave 74 mm of line plus 1.5 px of channel a side (about 8 px), on an arm about 6 px wide. The channel and the spill also widened in screen space, tinting the rest of the sleeve.

Approach changed instead of retuning the number. The arm lines are a separate kind of line: about 1.1 px, capped at 16 mm wide (at most 18 % of a 90 mm sleeve at any distance, unit-tested from 1 to 60 m). Their channel and spill stay a few millimetres and the spill is gone far off. Under a pixel the line is box-filtered, so it dims rather than snapping on and off. Far-range status now comes from the collar (cap 20 mm half-height, was 34), the back (cap 24 mm, was 40) and the chest logo (a plate lit at 0.95 far off, was 0.38).

LED px at the default camera, floors unchanged at 25 max and 10 median:

| Status | Before: max / median | After: max / median | Figures after |
|---|---|---|---|
| online | 680 / 181 | 389 / 106 | 21 |
| processing | 551 / 186 | 349 / 96 | 25 |
| resting | 260 / 260 | 96 / 96 | 1 |
| approval | 698 / 698 | 420 / 420 | 1 |
| error | 199 / 199 | 123 / 123 | 1 |

Seen in `look/floor-0.png`, `look/floor-1.png`, `intro/10-settled.png`: sleeves are silver with a thin line and the status reads at the collar and shoulders. Caveat: at this distance the collar still reads as two small bright patches either side of the neck. That is the compact place doing its job, but a reviewer may want it smaller.

### 2. Blue lanyard: done

Neutral graphite `#6a6d72`, used for the straps and the card's top band. Seen in `led/approval-close-front.png` on an amber figure: no blue on the chest. The strap shadow is also softer, and the V is a jacket-hued grey, because a near-black V and the straps read as one dark shape.

### 3. Armband and cuffs: done

The black armband is gone. A small woven patch in the jacket's grey sits on the left shoulder, with the role icon unchanged and lit neutral white (seen: cog and nodes icons). Cuffs are slim and in the jacket's own cloth, a shade down.

### 4. Choking pose: done

Root cause: the FAILED pose and its "scratch" reaction used a chin rest. Now the figure leans in with the head level on the screen, brows lifted, both hands still at the desk either side of the keyboard. The reaction is a small slow head shake and raises no hand. Seen in `led/error-close-front.png`.

The new sweep found two more real cases: the phone and the coffee sip put the hand 2 to 4 cm from the throat, because both were measured from the head bone at the base of the skull. Both now come from the head's real centre (`earHold`, `sipHold`), seated and standing. The test sweeps every state and reaction, and people's habits over a minute of the clock: no hand within 12 cm of the throat.

The chin rest test was deleted because its behaviour is what the review rejected, and replaced by the stricter tests above. No threshold on a surviving test was changed.

### 5. Jacket on the current mesh: partial

Added in paint only: an open V neck, lapels with a shadowed edge and a notch, a set-in sleeve seam, side seams, a hem with a stitch line, cut away at the centre front and throwing a shadow on the trousers, and mid-grey trousers with a crease and side seam. Close up and at mid range it now reads as a tailored jacket with seams.

How far it got: the silhouette is still the mesh's, so nothing stands off the body, and the lapels are flat paint with no lit edge. At the default camera the seams average away and it reads as a grey suit, not a bodysuit, mainly thanks to the trouser colour. A hem at y 0.93 wrapped a seated hip like shorts, so it sits at 0.955, higher than a real jacket's hem.

### 6. Approval beat: partial

The hands were placed in the figure's frame while the page turned to the viewer. Now each holding hand takes its own page edge from the page's real transform, with fingers over the edge by under 5 cm, and the palm turned so fingertips no longer poke through. The face turns down to the page (under 0.3 rad off its centre, for any viewer and with someone standing by). The page turns only 0.3 of the way to the viewer and stays level across. While signing, the pen hand stays entirely on the reader's side, none through the page.

Seen in `intro/05-approval.png` and `intro/page-*.png`: the head reads the page and the two hands no longer fuse. Remaining: the writing hand at the tour's camera is still a small curled shape near the page's edge, because every finger shares one relaxed curl set at build time. Opening it would need a per-pose finger pose, which I did not build. A green check over the page in that frame comes from another layer, not the figures.

## Tests

- `npx tsc --noEmit`: 0 errors. `npx eslint src --max-warnings=0`: 0.
- `npx vitest run` on 15 figure and encounter test files: 15 files, 195 tests passed.
- `e2e/led-figures.spec.ts` through the lock: 2 passed (1.8 min), on M2 GPU ANGLE.
- `e2e/scene-figures.spec.ts`: 7 of 8 passed. See Request 1.
- `e2e/flicker.spec.ts`: 8 of the 9 tests I saw passed, 1 failed. See Request 5. My output filter cut the run off after 10 lines, so any test after the ninth is not checked. The people pass reported 0 cells over 3 flashes a second in the failing case; in the other cases I read only pass or fail.
- At 12:03, after the last code edit: tsc, eslint and vitest as above. `e2e/zz-figures.scratch.spec.ts` deleted.
- Not checked: full vitest suite, full e2e suite, FPS (the shader gained a few seams and one box filter; not measured), `intro.spec.ts` as written (its captures go to `tmp/le-fix`; I took the same beats with a temporary spec, since deleted).

## Requests

1. `e2e/scene-figures.spec.ts:477` "bars only over digital workers at work" fails with `default: bars are drawn` (expected > 0, got 0), twice in a row. `src/scene/progressBar/*` is uncommitted and not my files, so another agent is probably mid-edit. My only link is `ledRadiance`, which I did not change. Not proven on a clean baseline; rerun once that work lands.
2. `src/scene/figureLook.ts`: set `DW_UNIFORM.lanyard` to `#6a6d72` and `trousers` to `#62666d`, and update its comment ("a blue lanyard"). Then drop `DW_LANYARD_HEX`, `DW_TROUSERS_HEX` and the overrides in `figureShader.ts` and `avatarGeometry.ts`, leaving one source. Until then the fallback avatar's trousers stay dark.
3. `src/scene/avatarSkin.ts:109`: the fallback figure's arm LED is a band from 34 mm outward on a limb of about 50 mm radius, so it may fill the sleeve the same way. I did not check whether it is drawn at the default camera.
4. `src/scene/figureProfile.ts`: if it or its docs still describe "scratch" as a chin rest, update the wording. The cue's name is unchanged.
5. `e2e/flicker.spec.ts:77` "smooth · tower-section" fails twice in a row: WCAG 5/s against a limit of 3, 30 cells. The spec names the region as `storey-2-front-glass`, and it fires in the pass without people; the pass with people shows wcag 2/s, 0 cells over the limit. That points at the building's glass, where `src/scene/building/*` is uncommitted and not my files, rather than at the figures. This is attribution from the spec's own report, not proven on a clean baseline. It matters for the video if the capture uses the tower section in Smooth.
