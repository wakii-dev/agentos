# living-enterprise Round 3 — Execution Prompt
> Plan: docs/specs/living-enterprise.html (Round 3: R-19…R-32, §Design, §Tasks T-8…T-19; approved by the owner 2026-11-08, Reviewer Log Pass 3) · Stages: 4 (R3-0 … R3-3) · Deliverables: 12 (T-8 … T-19)

## TASK
Add the six executive features of Round 3 (Ask-and-fly, Day in 60 s, Bottleneck & cost of waiting inside X-Ray, What-If + Parallel Universe, Living Office + heartbeat, Self-observing enterprise) on one WorkFeed, Demo and read-only Live.

## WORKING DIR
`agentos/apps/living-enterprise`, branch `feat/living-enterprise` (cut from `ci`). No commit, push, branch switch, stash or reset inside a stage.

## CONTEXT
- Gate 6B is green (docs/_handoff/living-enterprise.md §"Gate 6B — result"): tsc 0 · eslint 0 · vitest green · full e2e 53/53 on the GPU lane. FPS ≥ 45 is not met on the Intel UHD 630; the owner's mainstream machine is not measured yet.
- Stage R3-0 is done: contracts, store slices, `selectFeed`, stubs and mount points (docs/_handoff/living-enterprise-stage-r3-0-done.md). Every later agent reads that file first.
- Test commands: `npm run check` (eslint + tsc + vitest) · `npm run build` · `npm run e2e` (Playwright, GPU lane by default; `LE_E2E_GL=swiftshader` for no GPU). RAM is low: one browser at a time.
- Live data: `GET /workers`, `GET /v2/runs`, `GET /approvals`, `GET /metrics/value/summary`, SSE `/runs/stream`, all through the BFF `/bff/api/*`, GET only.

## OWNER DECISIONS
- OQ-5: money stays USD everywhere, one formatter `fmt.usd` (R-29). No currency conversion.
- OQ-6: Live shows N/A for SLA target, delay rate, cost per department, setup cost; an assumption table in Settings (browser only, versioned, dated) can fill them, and every derived number carries "theo giả định · bản n · ngày" (R-32).
- OQ-7: FPS ≥ 45 on a mainstream machine is the hard gate; 250 (default) and 300 (split) draw calls are targets with the exception rule of R-30.

## CONSTRAINTS
rules.md G1–G5, P4 (tokens, i18n vi + en through `src/i18n`, no jargon in copy, tsx ≤ 300 LOC). Live never fabricates a number: a missing field is N/A (R-28). Features read the feed only through `selectFeed` (src/engine/feed.ts) and change state only through store actions; nobody in R3-1/R3-2 edits `store.ts`, `storeRound3.ts`, `labels.ts`, `styles.css`, `App.tsx`, `Header.tsx` (ask the orchestrator). Copy lives in the feature folder's `messages.ts`.
A POLISH worker may still own `src/scene/{PersonFigure,WorkerAvatar,humanRig,figureLook,figureShader,figureProfile,occluders}.*`, `src/scene/building/**`, `src/engine/presets.ts`: T-10 (perf) and T-14 (xray) list `src/scene/building/**`, so they start only after POLISH has handed off.

## STAGES (DAG)
### Stage R3-0: shared contracts (orchestrator) — done
T-8 · see living-enterprise-stage-r3-0-done.md. Gate: `npm run check && npm run build` + `npx playwright test e2e/smoke.spec.ts --workers=1`.

### Stage R3-1: foundation (4 agents in parallel) — Reads: living-enterprise-stage-r3-0-done.md
| Agent | T | FILES TO WRITE (no overlap) |
|---|---|---|
| core | T-9 | new `src/domain/{delay,forecast}.ts` + tests, `src/domain/economics.ts` (add `perDay`, `impliedRatePerHourUsd`) + test, `src/engine/signals.ts` (fill the R3-0 skeleton) + test, new `src/codeHealth.test.ts` |
| perf | T-10 | `src/scene/{building/**,Workstation,OfficeFurniture,ZoneDressing,BlobShadows,Office3D,adaptiveQuality,viewCull,EffectsTier}*`, new `scripts/fps-probe.cjs`, new `e2e/budget.spec.ts`, new `e2e/budget-exceptions.json`; writes `sceneDebug.render` |
| live | T-11 | `src/adapters/**` (new `liveRuns.ts`, `liveApprovals.ts`, `liveFeed.ts`; edit `liveAdapter.ts`, `liveMapping.ts`) + tests, `src/domain/assumptions.ts` (extend, keep signatures) + test, new `src/ui/settings/{AssumptionsSection.tsx,messages.ts}`, `src/ui/SettingsPanel.tsx` (mount only), new `e2e/live-feed.spec.ts`, new `e2e/assumptions.spec.ts` |
| demo | T-12 | `src/demo/feed.ts` (fill the R3-0 stub), new `src/demo/{day,backlog}.ts` + tests, `src/demo/missions/**` (add fields only) |
- Exit gate: `npm run check && npm run build && npx playwright test e2e/budget.spec.ts e2e/live-feed.spec.ts e2e/assumptions.spec.ts && node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250`
- Handoff: `living-enterprise-r3-stage-1-{core,perf,live,demo}-done.md`

### Stage R3-2: features (5 agents in parallel) — Reads: the four R3-1 handoffs
| Agent | T | FILES TO WRITE (no overlap) |
|---|---|---|
| ask | T-13 | new `src/engine/ask/**`, `src/ui/mission/**`, new `e2e/ask.spec.ts` |
| xray | T-14 | new `src/engine/xray.ts` + test, `src/scene/xray/**`, `src/scene/{ZoneDressing,OfficeBuilding,sceneMaterials}*`, `src/scene/building/**`, `src/ui/xray/**`, new `e2e/xray.spec.ts` |
| life | T-15 | new `src/engine/{daylight,pulse}.ts` + tests, `src/engine/ambient.ts`, `src/scene/{Lighting,WorldBackdrop,cityMaterial,Workstation,PodMarkers}*`, `src/scene/life/**`, `src/ui/pulse/**`, new `e2e/life.spec.ts` |
| forecast | T-16 | `src/ui/economy/**`, `src/ui/EconomyPanel.tsx`, `src/ui/forecast/**`, `src/scene/parallel/**`, `src/scene/{CameraRig,CameraRigFraming,CameraRigPacket,viewCull,Effects,EffectsTier}*`, new `e2e/whatif.spec.ts` |
| showcase | T-17 | new `src/engine/{dayReplay,watch}.ts` + tests, `src/ui/day/**`, `src/ui/watch/**`, new `e2e/{day,watch}.spec.ts` |
- Exit gate: `npm run check && npm run build && npm run e2e && node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250 --split-target-calls 300`
- Handoff: `living-enterprise-r3-stage-2-{ask,xray,life,forecast,showcase}-done.md`

### Stage R3-3: integrate and check (orchestrator)
T-18: Live Mode against the CI portal BFF, read only, every number matches the portal or is N/A; blind image review against the 13:37 bar; senior review to 0 P0–P3 (G8); secret scan (G9); spec §Tasks, README, handoffs updated in the same change. T-19: GitLab issue, owner test, then commit (P8).

## ORCHESTRATOR
Re-read the spec each stage · dispatch one agent per row · verify each exit gate by command, never by narrative (G2, G12) · a failure goes back to the owning agent through the G4.3 order, 2-attempt rule · write the stage handoff · launch the next stage.

## ERROR RECOVERY
Agent returns short ⇒ rerun the missing slice narrowly · infra down ⇒ restart it, no mock · long job ⇒ background · freshness tool unavailable ⇒ record `unverified` in the handoff.

## FINAL EXIT
R-19…R-32 and T-8…T-19 all ✅ · e2e and FPS gate meet R-30 · review 0 P0–P1 · scan CLEAN · commit only after the owner confirms.

## ambient.test perf

- **Failure:** `src/engine/ambient.test.ts` (31 tests) took 12.8–22 s alone and hit the 5 s per-test timeout 1–4 times per full `npx vitest run` under load. Slowest tests: "never involves the mission's people…" 1.8–4.9 s per mission, "never shows more than 4 links…" 0.4–1.0 s per mission.
- **Root (test layer, not production):** those two tests ran one `expect` per id per frame over an hour of frames: about 370k `expect` calls per mission at ~12 µs each. The same sweep without `expect` takes ~20 ms. The test also recomputed the hour of frames in each of three sweeps and ran under jsdom (~1.4 s of setup) without touching the DOM.
- **Production cost (measured, unchanged):** `ambientAt` costs ~5.6 µs per call (71 actors, ~34 touched ids per frame, plan and slot schedule already memoised per roster/busy set/seed). `projectMission(…, { ambient: true })` costs ~22 µs against ~7 µs without ambient. One call per frame is ~0.02 ms of the 16.7 ms budget, so `ambient.ts` was left as is and its exports are unchanged for T-15.
- **Fix (`ambient.test.ts` only):** the sweeps collect violations into a list and assert it is `[]` once. The failure output names the id, the time and the rule. The hour of frames is computed once per mission and shared, since `ambientAt` is pure (the first test asserts this). The file runs under `// @vitest-environment node`, as signals/delay/forecast tests do. Every check is the same check as before. I confirmed both rewritten sweeps go red under mutation: dropping the busy filter fails "never involves…" on 10 tests, and a cross-pod receiver fails "…inside one pod" on 5 tests.
- **After:** the file runs in 1.45–2.78 s alone (tests ~1.0 s, slowest test ~108 ms). In 3 full runs it took 1244 ms, 2380 ms and 1332 ms, with no timeout.
- **Gate:** `tsc --noEmit` clean. eslint is clean on the ambient files. `eslint src` reports 2 `no-irregular-whitespace` errors in `src/ui/mission/AskAnswer.tsx`, a new ASK file outside this task. Full runs: `Tests 2 failed | 1819 passed (1821)`, `2 failed | 1854 passed (1856)`, `2 failed | 1855 passed (1857)`. Both failures are in every run and both are in `src/ui/mission/commandBar.test.tsx` "the pill" (the label is now "Hỏi hoặc giao việc"). They come from ASK's in-progress `CommandBar.tsx` and are not related to ambient. `e2e/smoke-people.spec.ts --workers=1`: 3 passed.
