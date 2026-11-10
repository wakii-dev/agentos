# Living Enterprise, Gate 6B: the flaky "work packets" check (WALK, with LOOK's Effects files)

## The failure
`e2e/scene.spec.ts` "work packets show who hands work to whom…" failed at line 225: `nameplate-w_coordinator` was hidden at the handoff two-shot.

- Baseline on the GPU lane (Intel UHD 630, ANGLE D3D11) with `--repeat-each=5 --workers=1`: **0/5** (log `tmp/gate-6b/flaky/baseline-rep5.txt`).
- Every failure was the same. The sender `w_coordinator` was on the left of the frame and the panel was closed.

## Root cause, by layer
- **Shot pick, live vs stale head, safe area: not the cause.**
  - The final two-shot puts the sender's head at x = 104–107 px, y = 434. The safe area starts at x = 72.
  - The sender's tag shows once the camera arrives.
  - With quality pinned to `high` (no adaptation), the tag was up 2.7 s after the seek (one diagnostic run).
- **Render tier: the cause.**
  - follow-workflow draws all three floors. This GPU then runs at about 22 fps, below `FPS_BOUNDS` 40.
  - drei's PerformanceMonitor declines about 1.5 s after the seek, which is legitimate. `data-render-tier` goes from full to degraded.
  - The "off" FX tier dropped the composer and drew the scene straight to the screen.
  - three folds the output into every material's program: renderer tone mapping and sRGB for the screen, neither for a render target. So every material in view was recompiled: 75 → 127 programs.
  - The recompile caused two main-thread stalls of 2.3 s and 1.9 s, inside `getProgramInfoLog`. The tag came up at 5.4–6.7 s, past the 5 s expect.
  - Toggling bloom off by itself reproduced this: 68 → 94 programs and a 2.1 s freeze.
  - Logs: `tmp/gate-6b/flaky/diag-*.txt`.

## Fix (product side; the test is unchanged)
- `src/scene/EffectsTier.ts`:
  - `fxPipeline(tier)` describes what each tier draws.
  - **Every tier, "off" included, renders the scene through the composer.**
  - "off" keeps the tone mapping only, with 4× hardware multisampling for edges (the screen path had MSAA from the canvas). There is no bloom, vignette or SMAA on "off".
  - `sceneOutput()` states the renderer state that the scene's materials are compiled against.
- `src/scene/Effects.tsx`:
  - Always mounts the composer from `fxPipeline`.
  - No longer sets `gl.toneMapping` for "off".
- `src/scene/EffectsTier.test.ts` (new):
  - Every quality/bloom/degraded combination draws to the frame buffer.
  - three's own `WebGLPrograms` cache key is identical across full, lite and off for standard, basic and physical materials.
  - A control asserts that a screen path would change the key.
  - The test is red without the fix: 2 of 4 fail when "off" goes back to no composer.

## Measured: forced full → degraded switch (quality held at `high` until the monitor declined, then `auto`)
| | programs | longest main-thread stall |
|---|---|---|
| before | 69 → 97 (+28) | 2.70 s (2 runs: 2699, 2701 ms) |
| after | 69 → 63 (none new) | 0.24 s (2 runs: 237, 238 ms; the React rebuild of the lite figures) |

## Results
- `scene.spec.ts -g "work packets" --workers=1 --repeat-each=5`: **5 passed (2.8 m)**. Log: `tmp/gate-6b/flaky/fixed-rep5.txt`.
- `look.spec.ts --workers=1`: 4 passed. Log: `tmp/gate-6b/flaky/look.txt`.
- tsc 0, eslint 0, vitest 94 files / 1293 tests passed.

## Follow-up (next round, perf; not part of this fix)
- follow-workflow draws all three floors in full and drops this GPU to about 22 fps, so `auto` degrades within seconds of entering it, on the overview too.
- Switching the tier to degraded still rebuilds the lite figures in one React commit (about 0.24 s).
- Switching to follow-workflow builds two floors' interiors and their figures in one frame of about 1.4 s (`building/Interior.tsx`, `WorkerAvatar.tsx`).
