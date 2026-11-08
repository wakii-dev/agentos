# living-enterprise — Stage R3-2 "forecast" done (T-16: Thử nếu như R-25, Hai tương lai R-26)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md
> Reads: living-enterprise-stage-r3-0-done.md, -r3-1-core-done.md, -r3-1-demo-done.md, -r3-1-perf-done.md, -r3-1-live-done.md, -r3-2-ask-done.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 (GPU lane, ANGLE D3D11) · No commit, no push.

Harness component (G0): Validation. Every forecast number comes from a deterministic formula in `domain/forecast.ts` over the one `WorkFeed` and the one signal layer. A null input is N/A, never a guess. Context: Demo reads the scripted queue, Live reads only the platform's GET data and the assumption table. Nothing is written to the platform.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | 140 files / 2170 tests: 2169 passed, 1 red outside this row. `src/ui/shell/rosterRenders.test.tsx` (perf's) hits the 5 s timeout in the full suite and passes alone. |
| `npx playwright test e2e/whatif.spec.ts --workers=1` | 4 tests. One run with all 4 green at 60 Hz: split 233 draw calls, closed 174 vs 175 before, Smooth with the split 59.5 fps. With the final code: tests 1, 2, 4 green; the FPS test green alone at 57.1 fps, then red at 29 fps once the machine's display became "Microsoft Remote Display Adapter" at 32 Hz (see below) |
| `npx playwright test e2e/budget.spec.ts --workers=1` | draw-call scenarios green: default 176, five X-Ray lenses 172–177, **two-futures 233** (target 300), day 176, walk 84/160, tower-section 323. Smooth default view 52.4 fps at 60 Hz (green); 29.1 fps under the 32 Hz remote display (red, same cause) |
| `npx playwright test e2e/floors.spec.ts --workers=1` | 1/1 green (8 views). The split's extra desks are checked in `whatif.spec.ts`: `__le_floorCheck()` 0 violations with them on screen, `userData.floor` 2 for Finance |

**FPS caveat:** at about 13:00 someone connected by Remote Desktop. The display became "Microsoft Remote Display Adapter" at 32 Hz (`Win32_VideoController`), the same as in the R3-1 perf handoff. Every view then reads ~29 fps, including the default frame without the split (`budget.spec.ts` Smooth: 29.1). The 60 Hz numbers above were measured before that, with no other browser running. Re-run `npx playwright test e2e/whatif.spec.ts -g "45 fps" --workers=1` on a 60 Hz display.

Shared dev server: the e2e lane reuses `127.0.0.1:5290`. Another worker's run stopping it gave `ERR_CONNECTION_REFUSED` in some of my runs. HMR reloads from parallel edits gave "store undefined" once. Reruns were green.

## UX flow (one glance)

1. **Kinh tế → "Thử nếu như"** (Demo and Live), the first section after the headline numbers. The label "Mô phỏng dự báo, không phải kết quả thực tế" is always on, whatever the DEMO switch says. Pick a department, and **two columns** read side by side, **Hiện tại | Giả định**: digital workers (with ±Δ), capacity ×, throughput (in the queue's unit, e.g. "hoá đơn/giờ"), cost a month, time to clear the backlog, and today's SLA ("Trễ hạn 17:30 · xong 17:41" / "Kịp 17:30 · xong 17:22"). Three tiles follow: added value a month, added cost a month, payback. Then three sliders (digital workers 0–3 × n0, capacity 0.5–2 ×, budget USD/month), "Vượt ngân sách: $585 > $500 mỗi tháng" when over budget, and the assumption list (11 rows, each with value, unit and source). When today's team already covers a month's demand, one line explains why added value is $0: more workers only work faster, for example to meet today's deadline. The proposal card's "Thử nếu như" (T-17) opens this section filled in through `store.whatIf`.
2. **"Xem hai tương lai"**: the side panel steps aside, the office splits down the middle and both halves frame the department. Left is "Hiện tại", right is "Mô phỏng dự báo"; the right half has exactly Δ extra desks and people, each on a blue ring ("Vòng sáng xanh: nhân viên số thêm trong dự báo"). Each half has a compact card (throughput, cost, clearing time, SLA in green or amber) and "Tồn đọng sau d ngày" with a bar. The top bar holds the forecast label, the department, the scrubber "Tua tương lai" 0–20 working days, and Esc / ×. Name tags step aside while split (they are placed for one camera).
3. **Esc / ×**: one camera again, the camera and the panel put back as they were, the extra team unmounted and disposed.
4. **Live**: throughput, clearing time, value and payback are N/A (q and A are not on the platform). Cost is the summary's cost per worker, tagged "ước tính". With the assumption table, the team cost, setup cost and SLA target are tagged "theo giả định · bản n · ngày" (always on). SLA stays N/A, because throughput is unknown.

Captures (`agentos/tmp/r3/forecast/`, 1440×900, GPU lane): `1-whatif-demo`, `2-whatif-over-budget`, `3-split`, `4-split-day10`, `5-split-smooth` (60 Hz run), `6-live-na`, `7-live-assumed`.

## Files (T-16 FILES TO WRITE only, plus one approved test edit)

| File | Change |
|---|---|
| `src/ui/economy/WhatIfSection.tsx` | rewritten: R-25 section (109 lines) |
| new `src/ui/economy/WhatIfColumns.tsx`, `WhatIfAssumptions.tsx` | two columns + added tiles; assumption list |
| `src/ui/economy/whatIf.ts`, `whatIf.test.ts` | **removed** (§Design autonomous decision 11) |
| `src/ui/economy/messages.ts` | old `WHAT_IF` copy removed |
| `src/ui/economy/valueBasis.ts` | rate through `domain/economics.impliedRatePerHourUsd` (core's R-29 note); test unchanged, green |
| new `src/ui/economy/whatIfSection.test.tsx` | 7 tests |
| `src/ui/EconomyPanel.tsx` | What-If after the headline in Demo; Live shows tenant totals + What-If |
| `src/ui/forecast/index.tsx` | `ForecastOverlay`: split HUD, scrubber, Esc, hides the name-tag layer while split |
| new `src/ui/forecast/{base,model,format,messages,useForecast}.ts`, `{SplitHalf,SourceTag}.tsx`, `base.test.ts` (9) | inputs, outlook, formatting, copy, polling hook |
| `src/scene/parallel/index.tsx` | `ParallelLayer`: split on → panel off + `focusDepartment`; off → camera and panel restored; `sceneDebug.split` |
| new `src/scene/parallel/{splitView,team,seats,frame}.ts`, `ExtraTeam.tsx` + tests `splitView.test.ts` (2), `seats.test.ts` (14), `frame.test.ts` (4) | two-pass render pass, simulated team, seat placement, split camera, instanced extras |
| `src/scene/CameraRig.tsx` | a department request while split frames the split pose (+10 lines, 268 total) |
| `src/scene/Effects.tsx` | `renderPass={splitRenderPass}`; AO and bloom off while split |
| `src/scene/EffectsTier.ts` (+ `EffectsTier.test.ts` +4) | `fxPipeline(tier, split)` |
| new `e2e/whatif.spec.ts` | 4 tests (Demo What-If, split, Smooth FPS, Live N/A on a fake BFF) |
| `src/ui/charts/panels.test.tsx` | **outside the row, coordinator approved (msg_3a4122ca510d)**: only the old "what if we invest more" block replaced by the R-25 check |
| `docs/specs/living-enterprise.html` | §Tasks: T-16 evidence paragraph |

Not touched although listed: `CameraRigFraming`, `CameraRigPacket`, `viewCull`. three's own frustum culling already runs per camera for each pass. `viewCull.inView` (figure animation) stays on the rig's camera, whose frustum contains both halves' frustums (same pose, wider). tsx sizes: all ≤ 300 lines.

## Contracts

```ts
// ui/forecast/base.ts — pure
forecastContextOf(groupId, { feed, workers, summary, wallNow }) → ForecastContext
  { groupId, mode, now /* Demo feed.asOf, Live wall clock */, base: ForecastBase, unit: Message|null,
    slaTarget: "HH:mm"|null, slaProvenance, assumptions: AssumptionSet|null }
  Demo: n0 roster (not OFFLINE) · λ = signals.workArrivalsPerHour · B = queue + waiting · c0, q, A, v, S, SLA, unit
        from demo/backlog.ts scriptedInputsOf · k = costPerWorkerPerMonthUsd(Σ workerEconomy(w,0).totalCostUsd, periodDays, n0)
  Live: c0 = ratePerWorkerPerHour(Σ ok runs 30 d, n0, 30) or null · λ, B null when runs missing · q, A null ·
        k = table teamCost/n0 (assumed) else summary cost/month/all online workers (estimated) · v = summary value per ok run
        in its window (estimated) · S, SLA only from the table (assumed)
forecastGroups(mode, workers) · inputProvenance(base, input)
// ui/forecast/model.ts — pure
limitsOf(ctx) → { workersMax = 3·max(n0,1), capacity 0.5..2, budgetMax (C at max, ceil 100) }
startChange(ctx) → { groupId, workers n0, capacity 1, budgetUsd ceil100(C0) }
slaOutlook(ctx, side) → no-target | na | never | on-time | late (doneAt = now + T_f, vs vnDeadlineMs)
assumptionRows(ctx) → c0, lambda, B, k, v, q, A, S, sla, H, h (value | null, provenance | null for constants)
// ui/forecast/useForecast.ts
useForecast(groupId) → { ctx, change: store.whatIf ?? startChange, forecast: forecastTeam(base, change) } | null   // polls 1 s
// scene/parallel
splitView.on · SIMULATED_LAYER = 1 · SplitRenderPass extends postprocessing RenderPass (split off ⇒ super.render;
  on ⇒ clear once, left [0, w/2) and right [w/2, w) viewports + scissor on the input buffer, right camera adds layer 1,
  shadow map updated by the first pass only, buffer and pass restored) · splitRenderPass factory (stable)
splitTeamOf(state) → { groupId, floor, y, n0, n1 (clampChange), seats: Δ = max(0, n1 − n0), members } | null   // memoised
extraSeats({ gridOrigin, centre, count, obstacles, bounds, maxZ }) → seats on the 2.3 × 2.25 m pod grid, footprint clear of
  floorplan.floorObstacles, inside the walls, behind SECTION_Z upstairs; nearest the team first
splitPose(team, aspect, fov, inside?) → Pose from the back of the floor (azimuth π + 0.45, polar 0.7), group in NDC y
  [−0.8, 0.3] (under the HUD); front view when the back camera would leave the floor
// DOM / e2e
economy-what-if · what-if-forecast-label · what-if-scope · what-if-{workers,capacity,budget}[-value] · what-if-columns ·
what-if-{now,next}-{workers,capacity,throughput,cost,clear,sla} · what-if-{value,added-cost,payback} · what-if-over-budget ·
what-if-clamped · what-if-demand-met · what-if-assumptions / what-if-assumption-<id> / what-if-assumption-value ·
what-if-split · assumed-label · estimated-label · forecast-split[data-split="on"] · split-{now,next}[-title|-team|-throughput|
-cost|-clear|-sla|-backlog-value] · split-scrubber · split-days · split-close · split-legend
window.__le_scene.split = { on, extraDesks, extraPeople }   // from the InstancedMesh counts
```

Worked example (Demo `m_today` at 0 s, 16:30, Finance, n0 6): c0 300 invoices/h, λ 120/h, B 2,000, q 0.01, A 30/h. X0 = 1,800/h gives T0 = 2,000/1,680 = 1 h 11 min, done 17:41: "Trễ hạn 17:30". With the proposal's prefill n1 = 8: X1 = 2,400/h gives T1 = 52 min, done 17:22: "Kịp 17:30" (unit test against `watchOf`'s own proposal). Cost $439 → $585 a month. D = 120 + 2,000/176 = 131/h ≤ X0, so ΔV = $0 and "Không hoàn vốn"; the `what-if-demand-met` line says why.

## Render budget (R-26, R-30)

- **Draw calls:** split on Finance 233 (target 300), default 175, closed 174. The extra team costs 3 draw calls whatever Δ is: the workstation (desk, chair and monitor merged, vertex colours), the seated lite figure, and the ring.
- **Camera:** from the entrance side the split cost 315–337 draw calls. Each pass drew the pods behind Finance, ~66 rigged figure meshes per pass. From the back of the floor it costs 233 (see the comment on `SPLIT_VIEW`).
- **Post-FX while split:** no AO, no bloom. Tone mapping, toe, vignette and the tier's AA stay, through the same composer, so no scene program is recompiled.
- **Smooth:** 59.5 / 57.1 fps with the split at 60 Hz.
- **Not built:** "drop the right half to the degraded tier first when FPS fails" (§Design). Smooth already holds ≥ 45 fps; open if the mainstream machine needs it.

## Autonomous decisions

1. The split replaces the composer's RenderPass instead of drawing to the screen itself, so both halves get the office's grade and no material recompiles (EffectsTier rule).
2. Both halves share one pose. The worlds differ only in the simulated layer, so a difference the executive sees is the change being tried.
3. Δ < 0 draws nothing extra: the simulated half never removes a real person. The HUD still shows the smaller team's numbers.
4. Extra desks go on the department's own floor, on the pod grid, nearest the team. Up to 3 × n0 always fits (unit test for every department).
5. Split on: the side panel closes and the department is framed. Split off: the camera request and the panel are restored as they were.
6. Name tags are hidden while split. They are placed for one full-frame camera and would label the wrong spots.
7. Live k: the table's team cost when present (assumed), otherwise the tenant's summary cost per online worker per month (estimated). v is the summary's value per ok run, scaled to the summary window.
8. Demo uses the scripted per-item inputs for every department (Finance in invoices), as the demo handoff asked.
9. Budget slider steps are $100. Without a known k, the slider runs to $10,000 and the cost stays N/A.
10. The simulated accent is the `--color-accent` token (#4f7cff) in the DOM and the 3D ring.

## Cross-row needs (not changed)

| Need | Where | Owner |
|---|---|---|
| The proposal card (`WatchCard`, right HUD slot) covers the right half while split. Hide it while `store.split` | `src/ui/watch/**` | T-17 |
| `h_front_desk` is now an fpt_shop person at reception. It widens the split frame for FPT Shop and reddens `departmentFrame.test.ts` fpt_shop | `src/demo/lobby.ts` / `store.ts` / `anchors.departmentBox` | LIFE (routed by the coordinator) |
| `engine/watch.ts` and `ui/forecast/base.ts` each derive Demo k and Live c0 with the same formula. Fold into one helper in `domain/forecast.ts` at R3-3 (as ASK noted for `slaContextOf`) | `engine/watch.ts`, `engine/ask/answerValue.ts`, `ui/forecast/base.ts` | orchestrator |
| `focusDepartment` (outside the split) still fits the whole zone box, which includes an empty meeting area (ASK note). The split uses its own people + desks box; the normal focus was left as is to avoid changing three features' camera | `scene/CameraRig.tsx` `applyCamera` | R3-3 decision |
| `rosterRenders.test.tsx` times out at 5 s in the full suite (passes alone) | `src/ui/shell/rosterRenders.test.tsx` | perf / G10 note |

## Freshness (G3)

No library added or upgraded. APIs checked against the installed packages: postprocessing 6.39.6 `RenderPass` (`render`, `clearPass`, `skipShadowMapUpdate`, protected `camera`), @react-three/postprocessing 3.2.2 `EffectComposer` `renderPass` prop, three 0.187.0 `WebGLRenderTarget.viewport/scissor/scissorTest`, `Layers`, `InstancedMesh` (`count`, `setMatrixAt`, `boundingSphere = null`), `three/addons/utils/BufferGeometryUtils.mergeGeometries` (through `avatarGeometry.bake`), camera-controls `camera` property.
