# living-enterprise · stage 6b · MODELS: `public/models/worker.glb` restored

Task MODELS (task_7dffe85e7e65). Files written: `apps/living-enterprise/public/models/worker.glb`, `public/models/LICENSE` and `public/models/README.md` (how to reproduce the file). No source code, test or script changed. No git write.

## The file

| | |
|---|---|
| Source page | https://opengameart.org/content/universal-animation-library (author account `quaternius`, licence CC0) |
| Download | https://opengameart.org/sites/default/files/universal_animation_librarystandard.zip, 14,541,205 B, SHA-256 `18FF1A72…85A3AC2` (full hash in `LICENSE`) |
| Licence | CC0 1.0, read in the zip's own `License.txt` and quoted in `LICENSE` |
| Member used | `Animation Library[Standard]/Godot/AnimationLibrary_Godot_Standard.glb` (6,671,104 B, 46 clips, Blender glTF I/O 4.3.47) |
| Processing | The 40 clips the code does not use are dropped, along with the binary data only they used. Nothing else changes: no compression, rescale or renaming. The script is in `README.md`. Running the script copied out of the README reproduces the same SHA-256. |
| Result | **1,628,824 B (1.63 MB)**, SHA-256 `CDD5641C…BFCB5165`, `model/gltf-binary` from Vite |

- **Download path:** plain HTTPS GET, no account. Windows schannel rejects OpenGameArt's new Let's Encrypt chain (`Root YR`, cross-signed by ISRG Root X1). OpenSSL verifies that chain (`Verify return code: 0`), so I downloaded with Git's OpenSSL curl, with verification on.
- **Not used:** quaternius.com refused the TLS handshake. `quaternius.itch.io` answered 403.

## It matches what the code expects (three 0.187 `GLTFLoader`, Node)

- **Clips:** all 6 in `CLIPS` are present: `Walk_Loop` 1.33 s · `Idle_Loop` 2.50 s · `Idle_Talking_Loop` 2.93 s · `Sitting_Exit` 1.03 s · `Sitting_Idle_Loop` 1.67 s · `Sitting_Talking_Loop` 2.93 s. Each has 159 tracks, including `root.position` and `DEF-hips.position`.
- **Bones:** every bone `humanRig.ts` and `figureLook.ts` look up resolves, after the loader strips the dots: `DEF-spine002/003`, neck, head, thigh/shin/foot/toe L+R, upper_arm/forearm/hand L+R, `DEF-f_middle01L/R`, `DEF-hips`. The rig has 53 joints.
- **Meshes:** 2 skinned primitives, `M_Main` (3,389 vertices) and `M_Joints` (5,157 vertices). Both have position, normal, skinIndex and skinWeight, which `prepareBase` merges. Height 1.83 m. No Draco or meshopt, as `useGLTF(url, false, false)` requires.
- **Code changes needed:** none.
- **Size vs stage 1:** stage 1 recorded 1.49 MB. This file is 1.63 MB. Stage 1 did not record its processing, so the cause of the 0.14 MB difference is unknown. It might be the export version or dropped UV sets; Chưa kiểm.

## Verification

| Check | Result |
|---|---|
| `npx vitest run` | 95 files, 1309 tests passed |
| `npx playwright test e2e/smoke-people.spec.ts e2e/scene.spec.ts --workers=1` (GPU lane, ANGLE D3D11, Intel UHD 630) | **16 passed (6.0m)** |
| Same command with the model moved out, same code (baseline) | 16 passed (4.6m) |
| Browser console, model present | No "avatar model … not available" warning. `HEAD 200` then `GET 200 model/gltf-binary 1628824`. No page errors. |
| Browser console, model absent (control) | The warning appears, as before |

**Earlier red runs, explained:**
- `haloShown is not defined`, `leadRingShown is not defined` and `mirror is not defined` came from other workers' half-saved edits to `KindBadges.tsx`, `emblem.ts` and `OfficeBuilding.tsx`, picked up by HMR. They were gone on the next run.
- On one earlier tree, `banner of h_hr_director` failed both with and without the model. It passed on the final tree.
- One probe crash was my own: the probe opened a WebGL context per sample, and Chrome dropped the scene's context. Fixed in the probe; no app code was involved.

## Finding: on this machine the default view still shows the procedural figure

The GLB loads, and for the first ~4 s after the intro all 44 people mounted on the default floor are the rig (`rigged=44 proc=0`). Then `quality: "auto"` degrades (`data-render-tier="degraded"`), and the lite tier draws everyone with the procedural figure by design (`Office3D.tsx` `liteFigures` → `Workstations` `simple`).

- **Not caused by the model:** without it, the same machine degrades at ~4 s too.
- **With quality `high`:** the rig stays (`rigged=44`, 40 visible) at about 16 fps on the Intel UHD 630, 1440×900.
- **Result:** on this machine the default view looks no different from before. On a faster GPU that does not degrade, the rig stays. Stage 1 measured 60 fps on an M2.

Whether `auto` should keep the rig on a GPU this slow is a figures/quality decision, outside this task's files.

## Captures (`agentos/tmp/gate-6b/models/`)

- `default-view-1440x900.png`: the default view (auto quality, degraded tier by then, procedural figures).
- `quality-high-rigged-1440x900.png`: the same view on quality `high`, with the rigged figures.
- Chưa kiểm: I did not look at either image. G12 requires reading images through a sub-agent, and this task forbids sub-agents.

## Left

- Commit: `public/` is untracked and not ignored, so `worker.glb`, `LICENSE` and `README.md` will go in with the next commit. `git check-attr` shows no LFS rule for `*.glb`.
- Owner or FIGURES: whether the `auto` tier should keep the rigged figure on slow integrated GPUs (see the finding above).
