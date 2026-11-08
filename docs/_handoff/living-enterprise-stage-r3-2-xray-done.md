# living-enterprise — Stage R3-2 "xray" done (T-14: Xuyên thấu hoạt động, R-24 + R-21; building owner extras)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md
> Reads: stage-r3-0, r3-1-{core,demo,perf,live}, r3-2-ask handoffs · Date: 2026-11-08 · Machine: Windows, Intel UHD 630 (GPU lane, ANGLE D3D11) · No commit, no push.

Harness component (G0): Observability made visible (one value per department from the one signal layer on the one `WorkFeed`) and Governance (an approver's wait reads as a control step, never as an error). Validation: every number is a pure function (`engine/xray.ts`), N/A when the input is missing, never 0. Nothing is written to the platform: Live stays GET-only.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | 144 files / 2242 tests: 2232 passed, 10 red, all in `src/scene/encounters.test.ts` (`encounters.ts` and `encounterPose.ts` were edited by another row at 13:53 while I ran; I did not touch them or anything they import). Earlier full runs on my final code: 140 files / 2170, red only `rosterRenders.test.tsx` (5 s timeout under load, 1/1 green alone, T-10's test) and `liveAdapter.test.ts` (known). My files alone: 5 files / 62 tests green |
| `npx playwright test e2e/xray.spec.ts --workers=1` | **3/3 passed** (1.3 min), GPU lane, run 3 times on the final code |
| `npx playwright test e2e/budget.spec.ts --workers=1` | 2/2. `test-results/budget.json`: default 176, X-Ray wip 174 · backlog 174 · overload 177 · cost 179 · bottleneck 173 (all ≤ default + 5 and ≤ 250), two-futures 233, day 179, walk 84 / 162, tower-section 324 (target 450). Smooth default 52.1 fps (60.1 on a quiet machine) |
| `npx playwright test e2e/floors.spec.ts --workers=1` | 1/1, 0 violations in every view; `xray.spec` also runs `__le_floorCheck` with X-Ray on: 0 |
| `node scripts/fps-probe.cjs --qualities smooth --gate smooth --views default,xray` | Smooth default 52.8 fps (p95 21.7 ms), **X-Ray 53.5 fps** (p95 22.1 ms), exit 0. One read of every lens costs 1.6 ms on the 2,975-item Demo feed, 4 times a second |

## UX flow (one glance)

1. Header button **"Xuyên thấu"** (icon ScanEye, `aria-label` says what it does and "phím X"; `aria-pressed`). Key **X** toggles anywhere but a text field, **Esc** leaves. From the default view the camera lifts to the floor's plan view (preset `floor-2`, ceiling off) and gives the default view back on exit; a department in focus keeps its framing.
2. The office goes to a dim, cool grey (`uXray`), the glass thins to 20 % of its opacity, the ceiling lifts off. **People keep their colours** (their materials are not touched). Each department's zone lights up in the lens colour with a brighter rim (one mesh per floor).
3. **A card over each zone**: department, its number in the lens's unit (Finance "1.973 hoá đơn", "gấp 327 lần sức chứa · quá tải", "$1,234/tháng", "13,7 giờ chờ · Giá của chờ đợi $27.40"), N/A when there is none. Cards are laid out by the name tags' own solver (`nameplateLayout.layoutPlates`): none on another card, a pod banner, a name tag or the floating UI; a card that would stray more than 160 px from its zone hides.
4. **Bottom dock**: the 5-lens strip (radio group: Đang làm · Tồn đọng · Quá tải · Chi phí vận hành · Điểm nghẽn) and **one legend**: what the lens means, the 5-step scale with min and max, the unit, "so với khối cao nhất" or "thang cố định, từ 100% là quá tải", the N/A swatch, the whole company's figure (and the cost of waiting on Bottleneck), DEMO badge / "theo giả định · bản n · ngày" / "Nguồn: nền tảng, chỉ đọc", "Số liệu lúc HH:mm".
5. **Left card**: every department ranked by the lens with its floor ("Tầng 1") — one click flies there (`focusDepartment`), floors upstairs included. With one in focus: its value big, its four other numbers, and on **Điểm nghẽn** what waits, longest first: "Đang chờ người duyệt · bước kiểm soát" (no error colour), the approver by title, how long, the cost of that wait, the rate used; "N/A" lines where the platform has nothing (Live "chờ dữ liệu").
6. A click on a zone on the floor or on its card does the same as the ranking.

## Files (only the T-14 row; nothing else touched)

| File | Change |
|---|---|
| `src/engine/xray.ts` | new: `xrayValues`, `readXray`, `readXrayAll`, `demoTeamCostUsdPerMonth`, `overloadStep`, `LENS_UNIT`, types (229 lines) |
| `src/engine/xray.test.ts` | new, 18 tests |
| `src/scene/xray/index.tsx` | `XrayLayer` filled: `uXray` easing, glass, zone tint per floor, click to fly, label projection, `sceneDebug.xray` (157) |
| `src/scene/xray/zoneTint.ts`, `labels.ts` | new: one RGBA mesh per floor repainted in place; label registry + obstacles |
| `src/ui/xray/index.tsx` | `XrayToggle`, `XrayOverlay` filled (59) |
| `src/ui/xray/{XrayToggle,XrayLegend,XrayPanel,XrayWaits,XrayLabels}.tsx` | new (80 / 83 / 101 / 49 / 52 lines) |
| `src/ui/xray/{messages,format,useXrayView}.ts` | new: copy vi + en, number text (USD only through `fmt.usd`), 4 Hz read |
| `src/scene/sceneMaterials.ts` | add `withXray(material)`: the one shared X-Ray uniform on a building material (uniform only, no recompile) |
| `src/scene/building/finishes.ts` | every finish `withXray`; `setGlassXray(u)`; warmer self-lit soffit (emissive #1c1610 × 0.5 → #3a2817 × 0.6) |
| `src/scene/building/Storey.tsx` | variant + `visible` props; ceiling off in X-Ray; crown band on the top floor; columns/plants only on the variant in view |
| `src/scene/building/Interior.tsx`, `OfficeBuilding.tsx` | every variant built once and kept, the view only toggles `visible`; `Prewarm` (`compileAsync` once after the intro) |
| `src/scene/building/variants.ts` + `variants.test.ts` | new: the 7 storey and 5 interior variants, which one a view shows (16 tests: every preset, walk, intro, focused department) |
| `src/scene/building/Slab.tsx` | one shared stone material, never disposed (its program was freed and compiled again on every floor switch) |
| `src/scene/building/shell.ts` | coffered ceiling (`cofferGrid`, pale-oak ribs on the lights' grid, backlit recess per strip), skylight bars both ways, lighter bars |
| `src/scene/building/crown.ts` + `crown.test.ts` | new: the crown band that beats with `SHARED_UNIFORMS.uPulse` (2 tests) |
| `e2e/xray.spec.ts` | new, 3 tests |
| `docs/specs/living-enterprise.html` | §Tasks: T-14 evidence |

All tsx ≤ 300 lines. `ZoneDressing.tsx` was already deleted on disk by an earlier stage; nothing to extend.

## Contracts

```ts
// src/engine/xray.ts — pure
type XrayUnit = "items" | "percent" | "usdPerMonth" | "hours";
interface XrayCell { groupId; value: number | null; step: 0..4 | null; over: boolean; unit: Message | null; provenance;
  waits: WaitSignal[]; waiting: number; delay: GroupDelay | null; waitCosts: (number | null)[]; ratePerHourUsd: number | null }
interface XrayView { lens; mode; unit; scale: { min: 0; max: number | null; fixed: boolean }; cells; order: DepartmentId[];
  total: { value; provenance; window | null; delay | null }; provenance; assumptions: AssumptionSet | null; asOf }
xrayValues(lens, signals /* signalsOf(...) */, { feed, groups, demoCostUsdPerMonth, companyCost, now }) → XrayView
readXray(state, selectFeed(state), lens, Date.now()) · readXrayAll(state, feed, wallNow) → Record<XrayLens, XrayView>
//   now = Demo feed.asOf (script clock) · Live wall clock
// DOM: [data-testid=xray-overlay][data-xray=on][data-xray-lens] · xray-toggle[aria-pressed] · xray-lens-<lens>[role=radio]
//      xray-legend[data-lens][data-unit][data-min][data-max] (exactly one) · xray-legend-{min,max,unit} · xray-total · xray-total-cost
//      xray-label-<dept>[data-value][data-step][data-placed] · xray-rank-<dept>[data-value] · xray-detail[data-group] · xray-detail-value
//      xray-detail-<lens> · xray-detail-wait-cost · xray-wait[data-kind][data-wait-ms] · xray-live-na · xray-assumed · xray-back · xray-close
// window.__le_scene.xray = { on, lens, values: { [dept]: number | null } }  (what the floor is painted with)
// scene: SHARED_UNIFORMS.uXray 0..1 (eased, snapped with reduced motion) · finishes setGlassXray(u) · sceneMaterials.withXray(m)
```

## Formulas and a worked example

| Lens | Value | Scale | N/A when |
|---|---|---|---|
| Đang làm | `wip` | 0 → max of the departments | no signal row; Live `runs` missing |
| Tồn đọng | `queue + waiting` | relative | same |
| Quá tải | `overload × 100` (%) | fixed 0–150, ≥ 100 = top step + "quá tải"; ≥ 200 % reads "gấp x lần sức chứa" | overload null |
| Chi phí vận hành | Demo Σ `costPerWorkerPerMonthUsd(workerEconomy(w,0).totalCostUsd, periodDays, 1)`; Live table `teamCostUsdPerMonth[g]` ("assumed") | relative | Live without a table cell; total = summary `cost_usd` for its window |
| Điểm nghẽn | Σ `waitMs` / 3.6e6 (h) of `waitsOf`; cost `groupDelayUsd(hours + N/A for unknown starts, delayRateOf(feed, g, script))` | warm, relative | Live `runs` or `approvals` missing |

Step: relative `min(4, ⌊5·v/max⌋)` (0 when v ≤ 0); overload `≥100 ⇒ 4, else min(3, ⌊v/25⌋)`.

Demo `m_today` at 60 s (16:31): Finance backlog = 1,973 invoices = `signalsOf(...).finance.queue + waiting`, top step (unit test). Bottleneck: Legal 13.7 h waited (two scripted "chờ dữ liệu" of 6 h 51 min), $2.00/h ⇒ $27.40; company 14.9 h, $33.48. Live with the fake BFF: Finance's one approval wait (30 min, "Kế toán trưởng") ⇒ 30 min, cost **N/A** (no table rate); Cost lens all N/A, company total **$12.50** (summary, measured).

## Bugs found while testing (G4.3)

1. **Company cost of waiting read "$0.00" in Live with no table** (e2e). Root (`engine/xray.ts` total): a department with nothing waiting has a true $0 and counted as "priced", hiding the unpriced wait elsewhere. Fix once: only departments with a wait count. Red-without-fix: `xray.test.ts` "Live: no table ⇒ cost N/A" (total assertion). Re-measured: Live e2e green, Demo totals unchanged.
2. **Department cards overlapped each other and the pod banners** (coordinator's visual review of `1-wip`, `2-backlog`). Root: my first layout only avoided other X-Ray cards, not the DOM layer it shares the stage with. Fix: the name tags' solver with every banner, tag and chrome rect as obstacles (the full-screen `nameplate-layer` container excluded); `xray.spec` asserts no overlap and no clipping on every lens. Detail rows no longer truncate.

## Extra (a): floor pre-warm — measured, partly met

Root of the 0.4–2.2 s hitch (CPU profile + the renderer's program list across a switch, scripts in `tmp/r3/xray/`): (1) the floors' merged geometry was rebuilt per view (interior 90–200 ms per floor); (2) parts disposed their material when a floor left the view, which freed the shader program, so the next view compiled it again (50–150 ms each on this GPU). In my row: every storey/interior variant is built once and kept (+~150 ms at load, inside the intro), the stone is one shared material, and `compileAsync` runs once after the intro.

Worst frame entering a view (dev server, Smooth, 1440×900, `tmp/r3/xray/hitch.cjs`, 2nd visit; before = the same code with my four building files reverted, measured back to back on a quiet machine; after = final code, measured while other workers held the CPU at 100 %):

| view | before | after |
|---|---|---|
| follow-workflow | 910 ms | 181 ms |
| presentation | 1,618 | 581 |
| tower-section | 1,006 | 273 |
| floor-0 / floor-1 | 709 / 727 | 335 / 360 |
| department upstairs (pharmacy) | 729 | 370 |
| walk floor 0 | 779 | 451 |
| X-Ray | 32 | 27 |

Not met: the "no hitch" target. What is left is outside my row (programs re-compiled because their owners dispose per-floor materials): `workstations/desks-N` screens and light pools (`WorkstationScreens.tsx`), `kind-badges-floor-N` (`KindBadges.tsx`), the figures' `Mannequin` material, `follow-marker`, `ContactShadows key={focus}` (`Office3D.tsx`), and Presentation adds a 3rd DirectionalLight, which recompiles every lit program on first entry. I tried a renderer-level fix (keep every compiled program alive by holding one use): it removed almost all of it (after: 30–150 ms), but **it made the digital workers render as glowing green** (A/B reproduced twice), so it is not shipped; see cross-row.

## Extra (b): the ceiling as an asset

Coffered soffit on the lights' own grid (pale-oak ribs every 5 m across, 3 m deep, each linear strip centred in its coffer with a warm backlit recess), a warmer self-lit soffit, the skylight barred both ways so it reads as a glazed lantern instead of one flat pale sheet over the default camera. All merged into the ceiling's existing finishes: +0 draw calls, no light source. Captures `ceiling-before.png` / `ceiling-after.png`. Blind review against the 13:37 bar still to do (R3-3).

## Crown pulse (coordinator, from LIFE)

`building/crown.ts`: a slim band along the head of the top floor's curtain wall (back and sides) at 55 % that rises to 100 % with `SHARED_UNIFORMS.uPulse` and dims with X-Ray. One shared material, +1 draw call on the top floor in full view (default 174 → 176 with life's changes), inside the storey (floor check 0). Capture `crown-tower-section.png` (subtle by design).

## Captures (`agentos/tmp/r3/xray/`, 1440×900, GPU lane, from `e2e/xray.spec.ts`)

`1-wip` · `2-backlog` · `3-overload` · `4-cost` · `5-bottleneck` · `6-bottleneck-detail` (Legal's waits) · `7-finance-backlog` (Finance in focus) · `8-live-bottleneck-na` · `9-live-cost-na` · `10-live-runs-failed` · plus `ceiling-before`, `ceiling-after`, `crown-tower-section`.

## Cross-row needs (files not mine)

| Need | Where | Owner |
|---|---|---|
| Keep per-floor materials alive (shared, or hidden instead of unmounted) so a floor switch compiles nothing: desk screens/light pools, kind badges, follow marker, contact shadows (`key={focus}` remounts them) | `scene/WorkstationScreens.tsx`, `KindBadges.tsx`, `FollowMarker.tsx`, `Office3D.tsx` | perf / POLISH / orchestrator |
| Presentation adds a DirectionalLight: every lit program recompiles on first entry (1.6–2.5 s) — keep the light count constant (intensity 0 instead of unmounting) | `scene/Lighting.tsx` / presentation | LIFE / orchestrator |
| Holding compiled programs (renderer-level, the generic fix for all of the above) turns digital workers green: some figure material relies on its program being compiled fresh. Find which (the figures share `customProgramCacheKey "figure-body-7"`; a lite/intro variant with other shader code under the same key would explain it) before anyone shares programs | `scene/figureShader.ts`, `avatarSkin.ts` | POLISH |
| Overload counts items per digital worker, so Finance (invoices, 300 an hour per worker) reads "gấp 327 lần sức chứa". The number is the signal layer's (one number everywhere); a rate-aware overload (`(wip+queue) / (capacity × c0 × 1 h)`) would read truly | `engine/signals.ts` | CORE / orchestrator |
| "Xem nơi" on the Finance SLA proposal opens the Bottleneck lens, where Finance shows "Không có việc chờ" (its 2,000 invoices are a queue, not a wait, per R-21). The Backlog lens shows the pile; suggest `setXray(true, "backlog")` for a queue risk | `ui/watch/ProposalCard.tsx` | SHOWCASE |
| Name tags and pod banners do not know the X-Ray cards (the cards avoid them, not the reverse); adding `xray-label-*` to `CHROME_TEST_IDS` would let them step aside too | `scene/NameplateProjector.tsx` | POLISH |
| The camera has no dedicated X-Ray pose; it uses `floor-2` (the plan view), whose lower half is the atrium. A higher top-down preset would fill the frame with zones | `engine/presets.ts` | POLISH |
| `encounters.test.ts` 10 red from another row's in-progress `encounters.ts` edit (13:53) | `scene/encounters*` | owner of that edit |

## Autonomous decisions

1. Values read 4 times a second, not per frame (the feed moves every frame; a colour step does not need to): 1.6 ms per read of all five lenses.
2. Turning X-Ray on from the default view lifts the camera to the existing `floor-2` preset (no new preset: `presets.ts` is not this row's) and puts it back on exit.
3. A department with no digital worker (the executive space) is N/A, neutral, as the R-24 rule says, rather than hidden.
4. Departments on another floor are reached from the ranking (one click flies there) instead of drawing every floor (the tower in section is 320+ draw calls, over "default + 5").
5. The glass keeps 20 % of its opacity in X-Ray (still reads as a wall); the building mutes 78 % toward a cool grey; people untouched.
6. "Overload ≥ 200 %" reads "gấp x lần sức chứa" (the answer cards' wording) because a five-digit percentage does not read.

## Freshness (G3)

No dependency added. three 0.187.0 APIs used: `WebGLRenderer.compileAsync` (KHR_parallel_shader_compile), `onBeforeCompile` + `customProgramCacheKey`, RGBA vertex colours (`vertexAlphas`); lucide-react `ScanEye` (in the installed typings). Checked in `node_modules` on 2026-11-08.
