# Living Enterprise — Stage 6B gate: e2e harness (E2E-HARNESS) — done

Branch `feat/living-enterprise`, nothing committed. Machine: i5-10400, Intel UHD Graphics 630, 16 GB.
Evidence: `tmp/gate-6b/harness/` (gitignored): `probe.mjs` + `probe-1.txt`, `probe-2.txt` (renderer and fps per launch config), `before-swiftshader.txt`, `after-gpu-1.txt`, `after-gpu-2.txt` (Playwright logs).

## Failures in scope (full run `tmp/gate-6b/e2e-full.txt`, 45 passed / 7 failed)

| Spec | Full run | Alone, before (SwiftShader) | After, run 1 (GPU) | After, run 2 (GPU) |
|---|---|---|---|---|
| `look.spec.ts:41` intro | `intro` not `done` 5 s after `setIntro("done")` | passed (flaky) | passed | passed |
| `scene.spec.ts:437` rewind path | `page.screenshot` past the 300 s test timeout | `page.evaluate` past the 300 s test timeout | passed (tier `degraded`) | passed (tier `full`) |
| `smoke-people.spec.ts:9` legend / Live Mode | `mode` not `live` 5 s after `setMode("live")` | `page.screenshot` past the 180 s test timeout | not run: `ERR_CONNECTION_REFUSED` (see below) | passed |
| `smoke.spec.ts:360` approval gate | `approval-waiting` absent after 90 s | `approval-waiting` absent after 90 s | not run: `ERR_CONNECTION_REFUSED` | passed |

Totals for the 4 specs, `--workers=1`: before **1 passed / 3 failed in 11.3 min** (SwiftShader). After: run 2 **4 passed in 1.3 min** (GPU). In run 1, look and rewind passed in 37 s. The other two never reached the app: another worker's concurrent Playwright run owned the shared `:5290` dev server (`reuseExistingServer: true`) and shut it down. Run 2 used a temporary config that only moved the port (5292). That config has been deleted.

## Measurements (probe, 1440×900, headless shell Chromium 156.0.8078.4, 8 s rAF window)

| Launch config | Unmasked WebGL renderer | Tier | fps idle / mission running | Worst frame | `setMode` visible to `page.evaluate` |
|---|---|---|---|---|---|
| SwiftShader (old config) | `ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)` | degraded (auto) | 2.72 / **0.82** | 3 900 ms | ~1 000 ms |
| SwiftShader + quality `low` | same | low | 0.54 / 1.32 | 3 712 ms | 945–1 164 ms |
| ANGLE D3D11, headless shell (**chosen**) | `ANGLE (Intel, Intel(R) UHD Graphics 630 (0x00009BC8) Direct3D11 vs_5_0 ps_5_0, D3D11)` | full | 8.9* / **44.7** | 83 ms (running) | 289–399 ms |
| ANGLE D3D11, `channel: "chromium"` (new headless) | same Intel D3D11 string | full | 9.2* / 40.3 | 495 ms | 409 ms |

\* Idle includes shader compilation right after the intro (one 2.6 s frame). Running is the steady state.

## Root cause (by layer)

- **Failure:** the 4 specs time out on waits that a working page meets in well under a second. **Root (harness, `playwright.config.ts`):** the test browser was pinned to SwiftShader (`--use-angle=swiftshader`). SwiftShader draws the scene at 0.8 fps on the app's lowest automatic tier. Single frames take 2–4 s, and the page's main thread is busy for all of that time. A store write is therefore not readable by `page.evaluate`, and `page.screenshot` cannot get a frame, within the 5 s poll window (look:41, smoke-people:9) or the test timeout (scene:437). The app's clock (`src/engine/clock.ts`) also advances once per frame with a 250 ms clamp, so at 0.8 fps a mission plays about 5× slower than the wall clock. The approval gate (smoke:360) is then reached after the 90 s wait has run out. **Why it was not caught before:** each spec passed alone often enough (look:41 passed alone here). The full 52-spec run in 54 min, with other workers' runs sharing the 6 CPU cores that SwiftShader renders on, pushes the stalls past the timeouts.
- **App code:** not at fault. The store write is synchronous (zustand). The stall comes from rendering, and the clock clamp is intentional, so the app is unchanged.

## Options evaluated

- **(b) Test-only quality tier (rejected):** SwiftShader already starts on the degraded tier (`initialAdaptive` in `src/scene/adaptiveQuality.ts`). Forcing quality `low` measured 0.54–1.32 fps, no better than the degraded tier. The app has no lower tier to reuse, and adding one would be a second render path just for tests.
- **(a) Real GPU through ANGLE (chosen):** about 54× the frame rate (0.82 → 44.7 fps while a mission runs), and the renderer string confirms the Intel GPU. The headless shell is faster than new headless, so the default browser is kept.

## Fix (one generic change at the harness layer)

- `apps/living-enterprise/e2e/helpers/glLane.ts` (new): `LE_E2E_GL` = `gpu` (default) | `swiftshader`. It returns the launch flags for each lane: GPU is `--use-gl=angle --use-angle=d3d11` on Windows (`metal` on macOS, ANGLE's `default` elsewhere), plus `--enable-gpu --ignore-gpu-blocklist`; SwiftShader keeps the old flags. `checkRenderer` reuses the app's `isSoftwareRenderer`, so there is one definition of what counts as a software renderer.
- `apps/living-enterprise/e2e/helpers/glLane.setup.ts` (new, `globalSetup`): opens the browser once with the lane's flags and prints `[e2e] GL lane <lane>: <renderer>` as the run's record. If the GPU lane gets a software renderer or no WebGL2, setup throws and the run stops, so a run cannot quietly fall back to SwiftShader. An unknown `LE_E2E_GL` value also throws (checked: `LE_E2E_GL=bogus` → `Error: LE_E2E_GL=bogus: expected "gpu" or "swiftshader"`; `checkRenderer("gpu", <SwiftShader string>)` → error; Intel D3D11 string → null).
- `apps/living-enterprise/playwright.config.ts`: `launchOptions.args: glArgs(glLane())`, `globalSetup` wired, header comment updated.
- The 4 specs are unchanged: no assertion, timeout or setup call was edited.
- `tsc --noEmit` (tsconfig includes `e2e` and `playwright.config.ts`) is clean.

## Left open / notes for the coordinator

- **CI portability:** a GPU-less runner uses `LE_E2E_GL=swiftshader`, and the lane still launches and renders there. The 3 timing-bound specs above stay out of reach on SwiftShader (0.8 fps, measured on both tiers) until the scene itself costs less. The Linux/macOS GPU flags are **unverified** (only Windows D3D11 was measured). If they fall back to software, `globalSetup` fails loud instead.
- **Every spec now runs on the GPU,** including the FIGURES and WALK workers' specs. I did not do a full 52-spec run (out of my budget). Their next full run is the first full measurement on this lane.
- **Tier on this GPU is not fixed:** Intel UHD 630 sits near the `FPS_BOUNDS` decline bound (40 fps), so `data-render-tier` came out `degraded` in run 1 and `full` in run 2. scene:437 is titled "on the degraded tier" but does not assert it, and it passed on both tiers.
- **Shared dev server:** concurrent Playwright runs on one machine share `:5290` (`reuseExistingServer: true`), and whichever run started the server closes it under the others. This only matters while several workers run e2e at once. I did not change it.
