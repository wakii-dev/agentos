# living-enterprise — Stage R3-2 crisp done (calm and sharp on the Apple M2 Retina)

> Brief: owner feedback 2026-11-08 on the M2 ("cảm giác hình bị bể, đèn chớp chớp nhức mắt … k thấy mượt và nét + đẹp").
> Date: 2026-11-08 · Machine: Apple M2, 16 GB, macOS (Darwin 27.0.0), Chromium 156.0.8078.4, ANGLE Metal. No commit, no push.
> **Every frame rate here was measured UNDER LOAD** (two other workers' builds, tests and browsers on the same machine). They are pessimistic: re-measure on a quiet machine.
> Resumed from the run the owner stopped at 17:50. That run's tree was audited and kept. This run finished the slice: AI panel fade, the settle test, before/after captures, the probe and the gate.

## Outcome

- Calm. No region flashes more than 3 times a second in any measured view, including a FAILED desk in close-up.
  - Light-only recordings, worst cell: WCAG ≤ 2/s, soft rule ≤ 3/s, steady ≤ 0.67/s.
  - Nothing jumps in one frame: jump ≤ 0.46 % of the screen.
- Every blink became slow easing (`life/calmLight.ts`):
  - a light that follows a state fades with τ = 0.6 s;
  - a light that rises and falls by itself (heartbeat, failed screen) breathes on a raised cosine, one breath per 2.4 s or slower.
- Sharp on high-DPI. The render resolution starts from the real `devicePixelRatio` and is then settled once, from the measured frame rate.
  - On the 2x Retina, Smooth went from 0.375 of the device pixels per axis to 1.0.
  - "auto" draws 0.775–0.85 of them under load, with AO, bloom and reflections kept.
  - Every tier keeps its edge pass: SMAA, or FXAA on Smooth.
- No tier pop. "auto" and Smooth change at most once per quality choice, about 3.5 s after it, and never climb back.
  - The settle moment measured mean step 0.36 L* and jump 0.05 %, against 1.43–2.39 L* and 22–29 % shift when the old tier popped.
- Visual bar: an independent image review found "after not worse than the bar".
  - Smooth/Retina is "much sharper, large difference" against before.
  - "auto" is unchanged in sharpness at 0.85.
  - Details are under "Visual bar" below.

## G4.1 record

- Location: scene render-quality governor (`adaptiveQuality.ts` + `Office3D.tsx`) and the time-driven lights (`WorkstationScreens`, `HoloStatus`, `PodMarkers`, `life/*`).
- Template: the existing pure-rule + component split (`adaptiveQuality.ts` ↔ `Office3D.tsx`, `life/podGlow.ts` ↔ `PodMarkers.tsx`, `life/screenLevel.ts` ↔ `WorkstationScreens.tsx`).
- Canonical paths kept: R3F's own `setDpr` / Canvas `dpr`, the existing composer tiers (`EffectsTier.fxPipeline`), and the existing pulse frame (`LIFE.pulses`, `engine/pulse.ts`). No new library.
- One governor replaces drei's `PerformanceMonitor` + `AdaptiveDpr`. Nothing runs beside it.
- Contracts touched: `RenderProfile` / `renderProfile()` signature (Office3D is the only caller). `SmoothHint` gains an optional `armed` prop, default `true`, so the old call sites still work. `setPodTint` now takes a colour and a share. New: `window.__le_settled` (DEV). The fps probe gains `--dpr` and a `px` column.

## Leads: before → after (1440×900 CSS, deviceScaleFactor 2, camera held still)

"Light" = recording with the people taken out (a figure walking across a cell is motion, not a flash); "with people" is reported beside it.

Metrics:
- wcag: WCAG 2.3.1 general-flash pairs in the worst second.
- soft: the same count on L*, with a step of 6.
- steady: pairs per second over the whole recording.
- shift: share of the screen moving ≥ 3 L* in one frame.
- jump: share moving ≥ 12 L* in one frame.

Raw logs:
- `tmp/r3/flicker/spec-before.txt`: the before build, frozen dev-mode bundle of HEAD.
- `spec-after.txt`: frozen after build.
- `spec-gate.txt`: the standard lane on the live dev server.
- `attribution-{before,after}.txt`.
- `fps-probe-*`.
- JSON per test.

### A. Smooth drew 0.75 CSS px: proven

| | before | after |
|---|---|---|
| Smooth canvas on a 2880×1800 screen | 1080×675 = **0.375** per axis (14 % of the pixels), FXAA only | 2880×1800 = **1.0** |
| "auto" canvas | 2880×1800 (1.0), then degraded to 1440×900 (0.5) in floor-1 and tower-section | 2232–2448 wide (0.775–0.85), full tier |
| image review, Smooth crops | "soft and blocky … text unreadable … stair rails jagged … figures ghosted" | "much sharper (large); clean rails; readable titles" |

### B. auto flip-flopped around [40, 55] fps: proven

| | before | after |
|---|---|---|
| auto overview, light: shift in one frame | **28.78 %** of the screen | 0.17 % |
| auto floor-1, light: shift | **22.49 %**, ended degraded/off at 0.5 | 1.32 % |
| failed desk, light: shift | **29.10 %** | 0.00 % |
| auto tower-section, with people: shift | 21.74 %, degraded/off | 7.18 % (people moving; light 0.20 %) |
| changes over 37 s of view switching | — | exactly 1: 2880 → 2232 at 0.6 s |
| the settle moment itself (new test) | — | mean step 0.36 L*, jump 0.05 %, shift 5.91 % (fine edges redrawn at the new size) |

### C. Time-driven light: proven, every source found was fixed

| Before (worst cell) | wcag | soft | steady |
|---|---|---|---|
| auto overview | **4/s** | 5/s | 3.14/s |
| smooth overview | **4/s** | 4/s | 2.24/s |
| smooth tower-section | **4/s** | 6/s | **4.83/s** |

Sources, from the before attribution (hiding one part at a time, `attribution-before.txt`):

- **Pod rims.** Hiding them took shift from 16.5 % to 0.2 %. They were a lub-dub blink at up to 4.4 blinks a second.
- **The failed screen.** It flickered on `sin(t·23) > 0.6`, which is 3.66 Hz by construction.
- **Desk screens, light pools and monitor strips.** They cut on a state change.
- **The AI's holo panel.** It bobbed 8 mm, and in the stopped run it grew in scale from a point. Either way its one-pixel frame swept across pixel rows.
- **Scrolling screen lines.** They are thinner than a device pixel from the overview, so they crawl across pixel rows.
- **The crown** and **the follow marker.**
- With all of them hidden, the overview read WCAG 0, soft 1.

Not found as a source with the camera still: z-fighting, the dithered occluder fade (it moves with the camera), and other thin static geometry.

After, worst cell. Standard lane (`npx playwright test e2e/flicker.spec.ts`), light recordings:

| view | wcag | soft | steady | jump |
|---|---|---|---|---|
| auto overview | 1/s | 2/s | 0.41/s | 0.07 % |
| auto floor-1 | 1/s | 2/s | 0.41/s | 0.46 % |
| auto tower-section | 2/s | 2/s | 0.50/s | 0.05 % |
| smooth overview | 1/s | 1/s | 0.42/s | 0.07 % |
| smooth floor-1 | 1/s | 3/s | 0.67/s | 0.00 % |
| smooth tower-section | 2/s | 2/s | 0.67/s | 0.02 % |
| FAILED desk close-up (w_collector) | 1/s | 2/s | 0.66/s | 0.00 % |

With people, the worst readings were WCAG 3/s and soft 5/s, in 4–10 cells (4×4 px). The cause is figure motion and figure effects; see Requests.

## Fixes (one rule per group, at the generic layer)

- **`src/scene/life/calmLight.ts`** (new) is the one rule for scene light that changes over time:
  - `lightShare` / `easeLight`: state-driven light, τ = `LIGHT_TAU_S` 0.6 s, hitch-capped.
  - `breath` / `breathPeriodS` / `advanceBreath`: raised cosine, `BREATH_MIN_S` 2.4 s to `BREATH_MAX_S` 6 s, four heartbeats per breath. The phase is carried from frame to frame, so a change of rhythm changes the pace, never the position.
  - Reduced motion: no breathing, and a change applies at once.
  - Consumers:
    - pod rims (`podGlow.stepPodLight`, `PodMarkers`);
    - the crown (`life/index.tsx` `uPulse`);
    - desk screens, light pools and activity lines (`WorkstationScreens`);
    - monitor strips and the AI holo panels (`HoloStatus`).
- **Failed screen:** `failedIntensity()` breathes between 1.15 and 1.5 over 3 s, in the failure colour.
- **Thin moving geometry**, handled by level of detail rather than by lowering quality:
  - Screen lines draw only where they are at least 1.5 device px tall (`lineDetail`), and taper at the scroll ends.
  - The AI panel stands still at full size and only its light fades. It is additive, so black adds nothing.
- **Resolution and tier** (`adaptiveQuality.ts`):
  - `nativeDpr` takes the screen's real ratio, capped at 2.
  - `settleStep`: 1.5 s warm-up, then the median frame over a 2 s window, once.
  - `settle`: a fill model (`FILL_SHARE` 0.7, from the R3-1 Intel UHD 630 measurement) picks the highest ratio expected to reach 55 fps. It is floored at 1.0 for auto (below that, auto takes the cheaper path once) and at 0.75 for Smooth (what the UHD 630 needs for 45 fps).
  - A software renderer starts settled, as before.
  - No machine names are used beyond the existing software-renderer regex.
  - `Office3D.SettleQuality` applies the ratio inside the frame (R3F `setDpr`) and remounts only for a new quality or a new screen ratio.
  - `SmoothHint` is armed only after the settle, so the measured frames don't count as "slow".
- **Intel UHD 630 (not re-measured here, no Windows machine).** By the model, Smooth at 1x measuring 33 fps settles to exactly 0.75, its tuned share (unit test). A UHD 630 that measures better settles sharper. Cost: its first 3.5 s run at 1.0.

## Files changed (all in YOUR FILES)

| File | Change |
|---|---|
| `src/scene/adaptiveQuality.ts` | rewritten: settle-once governor (exports above); `FPS_BOUNDS`, `MAX_DECLINES`, `nextAdaptive`, `initialAdaptive`, `SMOOTH_DPR` removed (no other caller) |
| `src/scene/adaptiveQuality.test.ts` | rewritten for the new contract (the brief changed the behaviour) |
| `src/scene/Office3D.tsx` | PerformanceMonitor/AdaptiveDpr out; `useNativeDpr`, `SettleQuality`, `__le_settled`; R3-0 mount lines kept |
| `src/scene/WorkstationScreens.tsx` (+ new `.test.ts`) | eased screens, pools and lines; failed breath; line LOD |
| `src/scene/HoloStatus.tsx` | eased strips; AI panel fades in place (no bob, no grow) |
| `src/scene/PodMarkers.tsx`, `src/scene/life/podGlow.ts` | rims breathe through `stepPodLight` |
| `src/scene/life/index.tsx` | the crown breathes |
| `src/scene/life/calmLight.ts` (+ `.test.ts`) | new |
| `src/scene/Effects.tsx`, `src/scene/EffectsTier.ts` | comments only (no performance monitor any more) |
| `src/ui/shell/SmoothHint.tsx` | `armed` prop |
| `scripts/fps-probe.cjs` | `--dpr`, `px` column (share of device pixels) |
| `e2e/flicker.spec.ts`, `e2e/helpers/flicker.ts` | new: 10 tests, per-cell luminance flash and jump measurement, part attribution by raycast |

The scratch diag specs (`playwright-report/crisp-diag/`, gitignored) and the frozen builds in `/tmp` are deleted.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 1 error, in DENSITY's scratch `src/scene/building/zz_density2.scratch.test.ts`; 0 in crisp files |
| `npx eslint src --max-warnings=0` | 1 error, the same DENSITY scratch file (`sec` unused); 0 in crisp files |
| `npx vitest run` on crisp files (adaptiveQuality, EffectsTier, WorkstationScreens, life/**, SmoothHint) | 10 files / 89 tests passed |
| full `npx vitest run` | not checked (other slices mid-edit) |
| `e2e-lock.sh npx playwright test e2e/flicker.spec.ts --workers=1` (standard lane, dev server) | **10/10 passed in 4.6 min**, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`: the global setup works on Metal |
| other e2e specs | not checked |

### fps probe, under load

Command: `e2e-lock.sh … node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250 [--dpr 2]`.

It was run against the frozen after build (vite preview on 5291), because against the shared dev server on 5290 the probe read the GPU renderer as `null` and refused to run. That was not investigated; the e2e lane on 5290 reads the renderer fine.

| | DPR 1 (the brief's command) | DPR 2 (Retina) |
|---|---|---|
| Smooth, 11 scenarios | 59.2–59.9 fps (vsync), px 1 | **59.2–59.9 fps at px 1.0** (before: 59.9 at px 0.375) |
| auto | 57.8–59.9 fps, px 1 | default 40.6 at px 1, read before its one settle had applied (cause not verified: the settle waits for intro "done", and the Smooth pass ends with the presentation and day scenarios; a plain Smooth → auto switch traced in the browser settled once, 4 s after it, to 1.7), then 50.7–59.9 at px 0.825 |
| high (explicit, every device pixel) | 59.4–59.9 | **38.2–46.1, FAIL < 45** in 9 scenarios (before: 38.4–43.1, same) |
| draw calls (target 250) | default 321 (auto) / 319 (high) / 162 (smooth); tower-section 415 / 344 | same |

## Visual bar (sub-agent image review)

Inputs:
- 1440×900 device-pixel crops, before against after.
- Full views downscaled to 1440×900, against `tmp/le-hero-r3/01`, `04` and `09`.
- Files in `tmp/r3/flicker/visual/`.

Findings:
- Smooth after is much sharper than before (large difference).
- Smooth before was smeared, and its figures were ghosted or missing.
- auto after has the same sharpness as before.
- Nothing is broken, and nothing is worse than the bar.
- Two pre-existing points, present in the before captures too:
  - The default view is flatter than 01: less floor sheen, contact shadow and bloom. That comes from the camera and content, not from this slice.
  - A blocky magenta light patch sits on the orange carpet under the left AI desks in the overview, at about (195–245, 495–565) of 1440×900.

## What is left

- FPS on a quiet M2, and Smooth ≥ 45 on the Intel UHD 630 (no Windows machine here). The orchestrator re-measures.
- The magenta patch above: source not identified (not a flash).
- `e2e/flicker.spec.ts` records about 5–6 s per view. Sampling costs about a third of the frame rate ("fps sampled"), so on a loaded machine "auto" settles lower inside this spec than it would for a visitor. The decision logic is unit-tested and doesn't depend on that.

## Requests to orchestrator

1. **Draw calls are above target.** The default view is at 319–326 (auto/high) against 175 at HEAD on the same probe; Smooth is at 162 against 123; tower-section is at 415.
   - The rise is not from crisp files, which add no mesh. It most likely comes from DENSITY and LED in progress.
   - `e2e/budget.spec.ts` will flag it.
2. **People still blink in small spots.** With people in the picture, up to soft 5–6/s and WCAG ≤ 3/s show in 4–10 cells of 4×4 px. The FAILED close-up with people reached WCAG 4/s in 3 cells in one earlier after run (`spec-after.txt`).
   - These are figures: walking, typing, face blinks, LED lines and reactions. Their owners are the LED and figure slices.
   - The area is far under WCAG's flash area, but the LED owner should run `e2e/flicker.spec.ts` with its own changes. It should check that the "pulse" and "running" LED modes and the reactions hold the calm-light bar (`life/calmLight.ts` can be reused).
3. **High fails 45 fps on the native Retina.** At 2x under load it runs 38–46 fps, unchanged from before. It is the visitor's explicit choice and was left at `[1, 2]` on purpose (the brief: don't lower hero quality on a capable GPU).
   - Decision for the owner: keep High as "every pixel", or let High settle as well.
4. **DENSITY scratch file.** `src/scene/building/zz_density2.scratch.test.ts` is the one tsc and eslint error in the tree. It belongs to DENSITY.
