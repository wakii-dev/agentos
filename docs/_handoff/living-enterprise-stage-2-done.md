# living-enterprise — Stage 2 (integration · real-browser verification · visual polish) — DONE

> App: `apps/living-enterprise` · Branch: `feat/living-enterprise` (tree still untracked — commit only after the owner has tested, P8).
> Date: 2026-11-06. Owner of this stage: Kiro (took over after the Stage-1 slices). The Stage-1 panels agent
> was still editing `src/ui/**` concurrently at the time of the final gate run (see "Concurrency" below).

## Why this stage changed the scene, not just verified it

Stage-1 screenshots in a real browser showed the panels were premium but the 3D stage was not: pastel zone
slabs (studio-environment IBL flooding matte carpets), a noisy repeating window texture on the intro city,
cone "trees", a black ceiling, faceless avatars, blank monitors — and the office stood still until someone
pressed Start. The owner's brief for the demo is "a living workforce the executive commands and sees value
from", so the stage work below is the wow-slice, not decoration.

## What was added / changed

| Area | Change |
|---|---|
| `src/engine/store.ts` | `autoPilot` flag + `setAutoPilot` + `autoAdvance()` (start when idle, next mission when finished; same transition as `startMission` but keeps the flag). Every user transport action (`selectMission`, `startMission`, `pause`, `resume`, `reset`, `seek`) clears `autoPilot` — the executive always wins. |
| `src/engine/autopilot.ts` (new) | `useAutoPilot()` — after the intro lands (4.5 s, i.e. after the 3.5 s title card) starts the selected DEMO mission; holds a finished mission 9 s, then advances A → B → C → A. Never in Live Mode, never while Presentation Mode is active. Pure `nextAutopilotDelay()` for the decision. |
| `src/ui/MissionHud.tsx` (new) | Glass card on the stage (top-left): mission title + DEMO + status chip, step progress, the colleague working right now (click → camera close-up), tokens / LLM cost / total cost counting live, and on completion a green value block — value, hours saved, value ÷ cost multiple, value per 1K tokens — all from `missionEconomy` (same numbers as the panels). Labelled *Ước tính*. Autopilot hint line while the loop is on. |
| `src/ui/SettingsPanel.tsx` | Toggle "Tự chạy nhiệm vụ DEMO nối tiếp" (Demo Mode only). |
| `src/scene/OfficeBuilding.tsx` | `MeshReflectorMaterial` floor (high/auto quality, off when degraded), dark carpets (`envMapIntensity 0.3`, 10 % tint) with a glowing light strip + soft additive halo around every zone (`ShapeGeometry` frames), etched floor labels, skirting rails, lit ceiling slab with 5×4 light strips and a perimeter cove. |
| `src/scene/cityMaterial.ts` (new) | World-space facade `ShaderMaterial`: window cells of constant physical size on every instanced block (lit/dark hash, warm/cool tint, spandrel bands, haze towards the sky, scene fog, instancing-aware). |
| `src/scene/IntroExterior.tsx` | Rewritten: starry dusk sky, HQ glass tower with cyan office-storey slab, blue crown, violet spire and a "LIVING ENTERPRISE" sign on the facade, podium/plaza, three rings of city blocks (480 instances, 3 draw calls), 1 100 street lights (1 draw call), fog. |
| `src/scene/sceneMaterials.ts` | `makeScreenTexture(kind)` (analytics desktop for AI, job console for automation), `makeRadialTexture()` (light pools), `makeSignTexture()`; removed the old noisy `makeWindowTexture`. |
| `src/scene/Workstation.tsx` | Monitors show the desktop texture tinted by state; `LightPool` — an additive radial pool under every active workstation (state colour, eased in/out) so activity reads from the executive overview. |
| `src/scene/WorkerAvatar.tsx` · `avatarRig.ts` | Faces (eyes, mouth), collar, lanyard + classification badge; IDLE is no longer frozen — gentle typing bursts staggered per worker (`smoothstep` on a slow sine), so the roster never looks like mannequins. |
| `src/scene/OfficeFurniture.tsx` | Trees: cone → trunk + 3 overlapping sphere canopies (instanced, 2 greens). |
| `src/scene/linkSlots.ts` · `CollaborationLinks.tsx` | **Bug fix**: the handoff arcs never rendered. The pool's `THREE.Group` children were added inside `useMemo`; React StrictMode double-invokes the factory, the second call re-parented the slot groups into a discarded group, and the kept root was empty. Objects are now declared in JSX (`LinkSlotView`) and registered on the slot via refs; pure three code only mutates geometry/materials. Arcs also got a wide soft halo tube, bigger travelling packets and end glows so they read from ~40 m. WorkHalo rings thickened. |
| `src/scene/Effects.tsx` | N8AO (full-res, `quality="performance"`) + Bloom + Vignette. **Bug fix**: `halfRes` on n8ao 2.0.1 creates an MRT whose `texture` getter returns an array → three 0.187 `setupRenderTarget` throws ("reading 'length'") and the render loop dies. halfRes is off with a comment. |
| `src/scene/anchors.ts` | Close-up camera moved to a three-quarter front-right view (face visible past the monitor). |
| `src/scene/Lighting.tsx` | Slightly lower sun/hemisphere (2.5 / 0.7) so the dark floor stays dark; warmer ceiling point lights. |
| `src/scene/Office3D.tsx` · `src/main.tsx` | Dev-only handles `window.__livingEnterpriseScene` / `__livingEnterpriseStore` for the browser smoke lane. |
| `e2e/smoke.spec.ts` | Fixed (the old test clicked a filter chip, not a roster row) and extended: title card, autopilot HUD appears and reports *Đang chạy*, roster → drawer → tabs → Esc, nameplate layer, Start clears the attract loop, End scrub ⇒ results + HUD value `$2,400` / `13,6h`, Reset hides it, presentation advances into the mission scene. |
| `README.md` | Autopilot / HUD behaviour + scene notes. |

## Exit gate (run from `apps/living-enterprise`, 2026-11-06 23:3x)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | clean |
| `npx eslint src --max-warnings=0` | clean |
| `npx vitest run` | 14 files · **243 tests** pass |
| `npx vite build` | OK — index 465 kB (147 kB gz), three chunk 1 275 kB (380 kB gz; n8ao + reflector added ~165 kB raw) |
| `npx playwright test` (SwiftShader) | **3 / 3 pass** (1.6 min) — 0 page errors, 0 console errors |
| Headless screenshot review (intro 0–18 s, title card, autopilot overview, mission running, close-up, eye-level, collaboration room, finished HUD, handoff arcs in A and B, approval, failure) | all rendered; arcs now visible from the executive overview |
| Renderer stats (overview, mission running) | 478 draw calls · 119 k triangles · 126 geometries · 21 textures |
| Scan: secrets / `Math.random` / `Date.now` / banned copy (`agent`, `archetype`, `op-chain`, `trợ lý`) in new/edited files | none |
| LOC: every new/edited `.tsx` ≤ 300, `.ts` ≤ 500 (largest: `store.ts` 254, `OfficeBuilding.tsx` 199) | OK |

**Not verified here**: frame rate on a real GPU (SwiftShader is software; the earlier frames take seconds, so
intro screenshots at a given second lag — the intro itself runs on the wall clock). The reflector + N8AO path
is gated to `quality ∈ {high, auto}` and switched off when `PerformanceMonitor` degrades; if a demo laptop
stutters, Settings → Chất lượng → Cân bằng drops both.

## Concurrency note for the orchestrator

While this stage ran, another session kept writing `src/ui/**` (e.g. `economy/LiveNotice.tsx`,
`economy/TrendMultiples.tsx`, `mission/useDiscreteSnapshot.ts`, `presentation/useStageRect.ts`,
`PresentationMode.tsx`, `SettingsPanel.tsx` at 23:27). One transient `tsc` failure in `LiveNotice.tsx`
(nullable `LiveSummary` fields) disappeared on the next run — they fixed it themselves. My Settings toggle
survived their rewrite. Files I own in this stage: `src/engine/{store,autopilot}.ts`, `src/ui/MissionHud.tsx`,
`src/scene/**`, `src/main.tsx`, `e2e/smoke.spec.ts`, `README.md`. Re-run `npm run check && npm run e2e`
once that session stops before committing.

## Definition of done (meta-prompt §22) — status

Open in a browser ✅ · cinematic intro ✅ · realistic 3D office ✅ (reflective floor, glass, lit ceiling, zone
strips, plants) · multiple digital workers ✅ (12, idle-animated, faces, badges) · click & inspect ✅ (profile
drawer, 5 tabs, camera close-up) · AI vs Automation ✅ (cyan ring / green gear, badge, screen content) · start a
mission ✅ (Mission Control + autopilot) · watch collaboration ✅ (arcs now render; DAG + Gantt) · workflow
progress ✅ (timeline bar, HUD, step strip) · token & cost ✅ (HUD live counters, Token Intelligence) · business
value ✅ (HUD on completion, Results, Economy; all *Ước tính*/DEMO) · replay ✅ (Time Travel, scrubber, whole
office follows) · Presentation Mode ✅ (5 scenes, keyboard) · compelling demo ✅ (vertical slice runs hands-free).

## Known limitations / follow-ups

- Live Mode still shows N/A for per-worker tokens (no read API) and animates on `run.*` only (firehose) — Stage-1 content note stands.
- Nameplates clutter the executive overview when all 12 are in frame; a density rule (hide IDLE plates beyond 35 m unless hovered/selected) is a 20-line follow-up in `Nameplate.tsx`.
- The ROI percentage in Mission Results is mathematically right but reads absurd (value $2 400 vs cost $1.24 ⇒ 193 000 %); the HUD shows the ×multiple instead. Consider the same in `ResultsView` (panels owner).
- Avatars are procedural primitives by design (meta-prompt §21.8/9); a GLB rig would be the next visual step if licensing allows.
- `three` prints `THREE.Clock` deprecation warnings (from drei/R3F internals) — harmless, upstream.
