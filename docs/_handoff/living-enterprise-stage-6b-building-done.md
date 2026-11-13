# living-enterprise — Stage 6B · BUILDING items 1–2 (+ the 2 red tests, + a Windows test fix)

> Branch `feat/living-enterprise`, uncommitted (no commit, no push). Reads `living-enterprise-stage-6b-paused.md` §BUILDING.
> App: `apps/living-enterprise`. Worker task `task_584c42bab4ea`, 2026-11-07.

## Gate (one run each, from `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | exit 0 |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | `Test Files 1 failed | 84 passed (85)` · `Tests 7 failed | 1202 passed (1209)`. The 7 are all `src/demo/brands.test.ts` (`public/brand/` assets are missing on this machine; not this task). |
| `npx playwright test e2e/scene.spec.ts -g "one pod per person"` | 1 passed (1.3 min, SwiftShader) |

Full e2e, build and FPS probe: not run.

## What was done

1. **Walkable registered at runtime.** `src/scene/Office3D.tsx` imports `./building/walkable`. In a browser, walk mode reads 93 obstacles on floor 0 and 130 on floor 2. The walker was never inside an obstacle.
2. **The building is drawn from `building/plan.ts`.** The floor view (`building/floorView.ts`) decides what each floor draws:
   - **full:** the floor in view gets everything.
   - **shell:** floors below it get slab, glazing and columns.
   - **hidden:** floors above it get nothing. This now applies in walk mode too: the walker's floor shows its own ceiling, the atrium opening is capped by a frosted skylight, and the floors above are hidden. Floor 2's interior renders when walking there (capture `05`).
   - The tower in section draws every floor, with the upper ones cut at `SECTION_Z`.

   What is drawn:
   - **Slabs:** stone top plus structural slab, open over the atrium on floors 1–2. Planar reflections only on the floor in view.
   - **Glass curtain wall per storey:** panes, mullions, head and sill rails. The ground floor has its entrance gap. The front steps aside for a camera outside the front of the building.
   - **Columns and plants per storey.** The occluder fade is now per storey.
   - **Ceiling of the floor in view:** soffit open over the atrium, skylight with timber bars, baffles, the floor's light strips from `ceilingPlan` with halos, and a perimeter cove.
   - **Feature stair:** 2 flights, timber treads, steel stringers and handrails, glass balustrades.
   - **Glass lift:** shaft through the drawn floors and a lit car. The car rides with the walker (`walkPose`, activity `lift`).
   - **The plan's FIXTURES as plain procedural furniture** (`building/Furniture.tsx`). This was not in item 2. Walk mode already collides with these footprints, so without it they were invisible walls.
   - **Meeting room on floors 1 and 2** (`BACK_CENTRE` is an obstacle on both). The lobby (reception, sofas, brand wall) shows on the ground floor only. These are hidden, not unmounted, so the brand-wall logos stay loaded for `e2e/look.spec.ts`.
   - **Floor-aware existing parts:**
     - pod rugs, rods and head rings sit on their floor, with one group per pod always;
     - zone dressing;
     - people: only floors in full view are seated;
     - blob shadows and team rings use the person's floor height;
     - contact shadows sit on the floor in view and are rebaked when it changes.
3. **The 2 red tests.**
   - `pods.test` "no two rugs overlap" was fixed by re-laying out (`src/demo/layout.ts`, `departments.ts`, café fixtures in `plan.ts`). The 12 pod slots less the 2 the atrium takes on the upper floors are exactly 10:
     - Legal & Labour Relations moved to the ground floor, front left (`DEPARTMENT_FLOOR.legal = 0`).
     - Long Châu Pharmacies and Long Châu Vaccination moved to the left and right of floor 1's middle row.
     - Floor 1 gets a lounge and a meeting pod between them.
     - The `floor-0` label is now "Tầng trệt · FPT Shop & Pháp chế" / "Ground floor · FPT Shop & Legal".
     - The `floor-1` pose was re-solved to frame the new pods: `[0, floorY(1)+12, 27] → [0, floorY(1), 1]`, at least 41 px per figure at 1440×900.
   - `podBanner.test` "places every pod's banner at the default camera…":
     - **Producer bug fixed:** `pods.ts` hung every banner at y = 2.75 on the ground floor. It now hangs at `floorY + BANNER_Y` (new `Pod.floorY`).
     - The renderer (`PodBanner.projectBanners`) hides the banners of floors not in full view.
     - **Test premise changed, approved by the coordinator (option A).** The default camera is the owner's one-floor, eye-level hero view inside floor 2 (`defaultFrame.test`). The 4 pods on floors 0–1 are under its slab, so no layout can honestly name them from there.
     - The test now asserts every pod on `PRESET_FLOOR["executive-overview"]` at the default camera (6/6 placed) and every pod at `tower-section` (10/10 placed).
     - The no-overlap, no-chrome and max-shift checks are unchanged.
     - The same premise change was made in `e2e/scene.spec.ts` "one pod per person…". Only the default floor's banners are required visible. The test now also sets display preset `lead` first, because HUD's calm default `watch` turns banners off (without it, 0 banners are in the DOM).
   - A knock-on red after the re-layout was fixed at its layer: `encounters.test` "always goes over to a colleague in the same pod" (`w_legal → h_labour` in m_hr became a word from the desk). `encounters.ts` now retries a walk once an earlier booking that clashes is over, bounded to 4 tries, with the deadline unchanged.
4. **Windows fix.** `markerRules.test.ts` now uses `path.basename(f.path)` instead of `split("/")`.

## Files

- **New:** `src/scene/building/{Storey,Slab,Facade,Ceiling,Stair,Lift,Furniture}.tsx`, `src/scene/building/instances.ts`.
- **Changed:**
  - `src/scene/{Office3D,OfficeBuilding,OfficeFurniture,Workstation,PodMarkers,PodBanner,ZoneDressing,BlobShadows}.tsx`
  - `src/scene/{pods,occluders,encounters}.ts`
  - `src/scene/building/{floorView,plan}.ts`
  - `src/demo/{layout,departments}.ts`, `src/engine/presets.ts`
  - Tests: `src/scene/{podBanner,markerRules}.test.ts`, `e2e/scene.spec.ts`
- Every tsx file is ≤ 300 LOC. `OfficeBuilding.tsx` went from 199 to 52 lines; the largest touched file is `Workstation.tsx` at 240. No new UI strings except the floor-0 preset label (vi + en).

## Cost (photoreal but light)

All repeated parts are instanced unit geometry. Materials are PBR standard. Physical glass is used only on the floor in view and the lift. There are no new light sources (emissive strips, cove, skylight and pendants instead).

Draw calls per part (main pass; parts that cast shadows are drawn again in the shadow pass):

| Part | Draw calls |
|---|---|
| Slab | 2 per drawn floor |
| Curtain wall | 6 per drawn floor (panes, mullions, rails × front/rest; the cut view has no front) |
| Columns | 1 per drawn floor |
| Plants | 3 per full floor |
| Ceiling | 7 per full floor (soffit, skylight, skylight bars, baffles, strips, halos, cove) |
| Stair | 3 |
| Lift | 4 |
| Furniture | 1 per (kind × part) on the full floors, at most 38 |

Measured in SwiftShader at 1440×900 (whole frame, including people and post-FX):

| View | Draw calls | Triangles |
|---|---|---|
| Default | 594 | 614k |
| Tower in section | 1094 | 1.05M |
| `floor-1` | 341 | 297k |
| Walking, floor 0 | 190 | 197k |
| Walking, floor 2 | 167 | 250k |

FPS on Metal was not measured.

Captures (not committed, `tmp/` is gitignored): `agentos/tmp/stage-6b-building/01-default.png`, `02-tower-section.png`, `03-floor-1.png`, `04-walk-floor0.png`, `05-walk-floor2.png`, `06-section-lead.png`. They were read by me only; no blind review yet.

## Found, not mine (for the owners named)

- **LOOK `Lighting.tsx`:** follows `useWalk.viewFloor ?? 0`, so in the default orbit view (floor 2) the warm lights and the sun's shadow camera are on the ground floor. Read `currentFloorView().focus` instead.
- **LOOK intro path:** the rise from (9, 3.4, −3) to the overview passes through floor 1's slab, which is now drawn. Floor 2's slab is crossed inside the atrium, which is fine.
- **HUD `liveAnchor.floorHidden` and WALK `PacketLayer`:** in orbit they hide only floors above `viewFloor`, and outside walk mode `viewFloor` is null. The building also hides people on shell floors and uses the preset's floor. Both should read `currentFloorView()` (`show[floor] !== "full"`). For example, tags and emblems of floor 0–1 people can show over floor 2 in the default view.
- **e2e with the same stale premise, not changed (not authorised):** in `e2e/scene.spec.ts`, round 2 "the default camera still holds every pod 20 s after the intro" and round 3 "the default camera holds every desk of every pod…" both expect every rug, figure and banner of all floors at the default camera. Both also read rug positions as local `position` (now relative to the pod's floor group). They will fail until their premise matches the one above.
- **Tower in section, real DOM:** with the `lead` display preset's chrome and the real banner sizes (340×64 when wrapped), the browser placed 8 of 10 banners; `h_ams_orders` and `h_cfo` were hidden by the layout. The unit test's simplified chrome places 10 of 10. This matters for item 3 or HUD banner size.

## Left (BUILDING list, items 3–5)

3. Re-solve the default camera against the 13:37 bar and judge it blind on Metal (it is already a floor-2 hero pose; not re-judged).
4. Only the active floor fully rendered: done structurally (full, shell, hidden), FPS not measured. Next is LOD for the shell floors and culling the reflector when the camera is not on that floor.
5. Premium furniture: the plan's fixtures are plain boxes now, and the green wall reads as a flat green slab (capture `05`). The lobby is still sparse, and the floor-0 spawn faces the reception desk 1.6 m away; it should face into the lobby.
