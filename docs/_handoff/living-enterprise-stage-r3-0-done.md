# living-enterprise — Stage R3-0 done (T-8, shared contracts)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 · No commit, no push.

Every Round 3 entry point now exists, compiles and renders nothing, so the screen is unchanged. Stage R3-1 and R3-2 agents fill their own files and call store actions; none of them needs to edit `store.ts`, `storeRound3.ts`, `styles.css`, `App.tsx`, `Header.tsx`, `Office3D.tsx` mount lines or `labels.ts`.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | 99 files / 1358 tests passed (was 96 / 1312 at Gate 6B; +3 files / +46 tests from R3-0) |
| `npm run build` | ok |
| `npx playwright test e2e/smoke.spec.ts --workers=1` | 13/13 passed in 4.0 min, GPU lane (ANGLE D3D11, Intel UHD 630) |

The first full vitest run had 4 timeouts (5 s) in `src/engine/ambient.test.ts` "never involves the mission's people…", while other workers' dev servers were running. The file passes alone (31/31, 12 s) and the full suite passed on the rerun. It imports only demo data, `ambient.ts` and `projection.ts`, none of which R3-0 changed (only a type was added to `domain/types.ts`), so this is a slow test near its timeout under load, not a regression. Not changed (out of scope); worth a G10 note if it recurs.

## Files

| File | Change |
|---|---|
| `src/domain/types.ts` | add: `DEPARTMENT_IDS`, `isDepartmentId`, `Provenance` (adds `"assumed"`), `WorkStatus`, `WORK_STATUSES`, `WorkItem`, `FeedField`, `FEED_FIELDS`, `ASSUMABLE_FIELDS`, `AssumptionSet`, `WorkFeed`, `XrayLens`, `XRAY_LENSES`, `PulseStatus`, `AskIntent`, `AskTarget`, `Answer`, `WhatIfChange`, `Proposal`. No existing type changed. |
| `src/domain/assumptions.ts` | new: `ASSUMPTIONS_KEY`, `ASSUMPTIONS_MAX`, `AssumptionDraft`, `StoredAssumptions`, `parseStoredAssumptions`, `serializeAssumptions`, `vnDate`, `nextAssumptionSet`, `assumedFields`, `applyAssumptions`, `provenanceOf` |
| `src/domain/assumptions.test.ts` | new, 29 tests |
| `src/engine/feed.ts` | new: `selectFeed`, `useFeed`, `EMPTY_LIVE_FEED` |
| `src/engine/feed.test.ts` | new, 13 tests (WorkFeed shape, memo, Live N/A, every slice action) |
| `src/engine/storeRound3.ts` | new: Round 3 slice types + `createRound3Slice`, `loadAssumptions`, `IDLE_DAY` |
| `src/engine/store.ts` | add: `AppState extends Round3Slice`; slice spread into `useStore` with the day-restore projection; `setMode("live")` clears `liveFeed` |
| `src/engine/signals.ts` | new skeleton: `SIGNAL_WINDOW_MS`, `COMPANY`, `WaitSignal`, `GroupSignals`, `signalsOf` (returns `{}`) |
| `src/demo/feed.ts` | new stub: `demoFeedAt(snapshot)` → demo feed with no items, `asOf` = script clock |
| `src/scene/sharedUniforms.ts` | new: `SHARED_UNIFORMS` (`uPulse`, `uXray`, `uDayHour`), `XRAY_SCALE_HEX`, `XRAY_WARM_HEX`, `XRAY_NA_HEX`, `xrayScaleOf`, `PULSE_HEX` |
| `src/scene/sharedUniforms.test.ts` | new, 4 tests (hex tables equal the CSS tokens) |
| `src/styles.css` | add tokens `--color-xray-1..5`, `--color-xray-warm-1..5`, `--color-xray-na`, `--color-pulse-{healthy,slow,abnormal,resting,unknown}` |
| `src/scene/sceneDebug.ts` | add dev slots `render`, `screens`, `xray`, `split` + `SceneRenderStats` |
| `src/ui/common/provenanceLabels.ts` | new: `PROVENANCE_COPY` (assumed, assumedSource, forecast, forecastShort), `assumedLabel`, `assumedSource` |
| `src/ui/{xray,pulse,day,watch,forecast}/index.tsx` | new stubs (return null) |
| `src/scene/{xray,life,parallel}/index.tsx` | new stubs (return null) |
| `src/App.tsx` | mount `PulseHud`, `XrayOverlay`, `WatchCard`, `ForecastOverlay`, `DayOverlay` over the stage |
| `src/ui/shell/Header.tsx` | mount `XrayToggle`, `DayButton` beside the display menu |
| `src/scene/Office3D.tsx` | mount `LifeLayer`, `XrayLayer`, `ParallelLayer` inside the Canvas (after `HoloStatus`) |
| `docs/_handoff/living-enterprise-r3.md` | new orchestrator prompt |
| `docs/specs/living-enterprise.html` | §Design G3 versions table, 7 autonomous decisions; §Tasks T-8 evidence; R3-0 handoff name fixed to this file |

Beyond the spec's T-8 FILES TO WRITE: `storeRound3.ts` (store.ts would pass its 500-line budget), `signals.ts` skeleton and `assumptions.ts` contract (the task asked for them; T-9 and T-11 fill/extend them), `provenanceLabels.ts` (one shared label for five features). Recorded in §Design "Quyết định tự chủ". No POLISH-owned file was touched and no wiring into one is needed.

## Contracts (shapes)

```ts
// src/domain/types.ts
type Provenance = "simulated" | "measured" | "estimated" | "assumed";
type WorkStatus = "queued" | "running" | "waiting_approval" | "waiting_data" | "waiting_login" | "done" | "failed";
interface WorkItem {
  id: string; groupId: DepartmentId | null; workerIds: string[]; status: WorkStatus;
  createdAt: number | null; startedAt: number | null; finishedAt: number | null; waitingSince: number | null;
  approverRole?: Message | null; approverId?: string; workflowId?: string | null; ambient?: boolean;
}
type FeedField = "runs" | "approvals" | "summary" | "stream" | "slaTargets" | "delayRates" | "teamCost" | "setupCost" | "waitData";
const ASSUMABLE_FIELDS = ["slaTargets", "delayRates", "teamCost", "setupCost"];
interface WorkFeed {
  mode: "demo" | "live"; asOf: number /* 0 = nothing read yet */; items: WorkItem[];
  missing: ReadonlySet<FeedField>; historyFrom: number | null; assumptions: AssumptionSet | null /* Demo: always null */;
}
interface AssumptionSet {
  version: number; savedAt: string /* YYYY-MM-DD, Vietnam time */; enteredByRole: string;
  slaTarget: Partial<Record<DepartmentId, string /* "HH:mm" */>>;
  delayRatePerHourUsd: Partial<Record<DepartmentId, number>>;
  teamCostUsdPerMonth: Partial<Record<DepartmentId, number>>;
  setupCostUsdPerWorker: number | null;
}
type XrayLens = "wip" | "backlog" | "overload" | "cost" | "bottleneck";
type PulseStatus = "healthy" | "slow" | "abnormal" | "resting" | "unknown";
type AskIntent = "slow" | "longest-approval" | "busiest" | "done-today" | "hours-saved" | "failures" | "cost" | "sla-risk" | "waiting-cost" | "worker-status";
type AskTarget = { kind: "worker"; id: string } | { kind: "department"; id: DepartmentId } | { kind: "overview" };
interface Answer {
  kind: AskIntent | "unknown"; text: Message; target: AskTarget | null; source: Message | null;
  asOf: number; provenance: Provenance; suggestions: Message[];
}
interface WhatIfChange { groupId: DepartmentId; workers: number; capacity: number; budgetUsd: number }
interface Proposal { id: string; status: "open" | "accepted" | "declined" }

// src/domain/assumptions.ts (pure)
const ASSUMPTIONS_KEY = "le.assumptions.v1"; const ASSUMPTIONS_MAX = 10;
parseStoredAssumptions(raw: string | null): { history: AssumptionSet[]; corrupt: boolean }
  // null/"" ⇒ empty; any bad cell, unknown department, bad JSON, versions not rising ⇒ { [], corrupt: true }; keeps the 10 newest
nextAssumptionSet(history, draft, nowMs): AssumptionSet | null   // version last+1, savedAt = vnDate(now); null if role empty or a cell is bad
applyAssumptions(feed, set): WorkFeed   // Demo ⇒ same object; Live ⇒ filled fields leave `missing`, set rides on the feed
provenanceOf(mode, usedAssumption): Provenance   // demo ⇒ simulated; live ⇒ assumed | measured

// src/engine/feed.ts
selectFeed(state): WorkFeed   // Demo: demoFeedAt(snapshot), memo on snapshot · Live: applyAssumptions(liveFeed ?? EMPTY_LIVE_FEED, assumptions.current), memo on both
useFeed(): WorkFeed
EMPTY_LIVE_FEED   // live, asOf 0, no items, every FeedField missing

// src/engine/signals.ts (skeleton; T-9 fills)
SIGNAL_WINDOW_MS = { live: 3_600_000, demo: 600_000 }; COMPANY = "company"
interface GroupSignals { groupId: DepartmentId | "company"; wip; queue; waiting; waits: { itemId; kind: "approval" | "data" | "login"; since; waitMs }[];
  arrivalsPerHour: number | null; throughputPerHour: number | null; okInWindow; failedInWindow; errorRate: number | null;
  lastCompletionAt: number | null; capacity: number; overload: number | null }
signalsOf(feed, roster: readonly Actor[], now): Record<string, GroupSignals>

// src/engine/storeRound3.ts — state on useStore
liveFeed: WorkFeed | null
xray: { on: boolean; lens: XrayLens }                  // starts { false, "wip" }
ask: { text: string; answer: Answer | null }
day: { playing: boolean; startedAt: number | null; resume: { missionId; tMs; playback; autoPilot; camera } | null }
whatIf: WhatIfChange | null
split: boolean
proposals: Proposal[]
assumptions: { current: AssumptionSet | null; history: AssumptionSet[]; corrupt: boolean }   // loaded from localStorage at start, never null
// actions
setLiveFeed(feed | null) · setXray(on, lens?) · setAskText(text) · setAnswer(answer | null)
startDay(nowMs) · stopDay()   // stopDay restores mission, tMs, playback, autopilot, camera (seq + 1)
openWhatIf(change) · setWhatIf(patch) · closeWhatIf()  // close also turns split off
setSplit(on)   // ignored while whatIf is null
openProposal(id) · decideProposal(id, "accepted" | "declined")   // session only, nothing sent
saveAssumptions(draft, nowMs?) → AssumptionSet | null   // writes localStorage, keeps 10, becomes current
pickAssumptions(version)   // session only; a reload uses the newest

// src/scene/sharedUniforms.ts — pass the object itself to materials
SHARED_UNIFORMS = { uPulse: { value: 0 } /* 0..1 */, uXray: { value: 0 } /* 0..1 */, uDayHour: { value: 17.5 } /* today's dusk look */ }
XRAY_SCALE_HEX[5] · XRAY_WARM_HEX[5] · XRAY_NA_HEX · xrayScaleOf(lens) · PULSE_HEX: Record<PulseStatus, hex>

// src/scene/sceneDebug.ts — window.__le_scene (dev only)
render: { calls; triangles; frame } | null   // T-10
screens: Record<workerId, 0..1>              // T-15
xray: { on; lens: XrayLens; values: Record<deptId, number | null> }   // T-14
split: { on; extraDesks; extraPeople }       // T-16

// src/ui/common/provenanceLabels.ts — always on, not tied to the DEMO switch
assumedLabel(set) → "theo giả định · bản {n} · {date}" / "assumed · version {n} · {date}"
assumedSource(set) → "Bảng giả định bản {n}, {date}"
PROVENANCE_COPY.forecast / forecastShort → "Mô phỏng dự báo, không phải kết quả thực tế" / "Mô phỏng dự báo"
```

CSS tokens (Tailwind utilities `bg-xray-1`, `text-pulse-slow`, …): `--color-xray-1…5` #16324d #1d5582 #237db3 #3ca6dc #8fd6ff · `--color-xray-warm-1…5` #3d2417 #6e3516 #a64d18 #dc7424 #ffb067 · `--color-xray-na` #4b5568 · `--color-pulse-healthy` #34d399, `-slow` #fbbf24, `-abnormal` #fb7185, `-resting` #94a3b8, `-unknown` #64748b.

## Who fills what

| Agent (T) | Fills | Mount already in place |
|---|---|---|
| core (T-9) | `src/engine/signals.ts` `signalsOf` (keep the types), new `domain/{delay,forecast}.ts`, `codeHealth.test.ts` | — |
| perf (T-10) | `sceneDebug.render` (from `gl.info.render`), budget spec, probe | `Office3D.tsx` is in T-10's list; keep the three Round 3 mount lines |
| live (T-11) | new `adapters/{liveRuns,liveApprovals,liveFeed}.ts` → `useStore.getState().setLiveFeed(feed)` (always put the four `ASSUMABLE_FIELDS` and `waitData` in `missing`; `applyAssumptions` takes them out); `ui/settings/AssumptionsSection.tsx` using `assumptions`, `saveAssumptions`, `pickAssumptions`, `assumptions.corrupt`; extend `domain/assumptions.ts` without changing signatures | `SettingsPanel.tsx` (T-11 adds the mount) |
| demo (T-12) | `src/demo/feed.ts` `demoFeedAt(snapshot)` (keep the signature; `engine/feed.ts` memoises on the snapshot), `demo/{day,backlog}.ts` | — |
| ask (T-13) | `engine/ask/**` → `setAskText`, `setAnswer`, camera via `focusWorker` / `focusDepartment` / `setCameraPreset("executive-overview")`; answer card in `ui/mission/**`; "Nguồn" from `assumedSource` when the table was used | `CommandBar` already in `App.tsx` |
| xray (T-14) | `ui/xray/index.tsx` `XrayToggle` + `XrayOverlay`, `scene/xray/index.tsx` `XrayLayer`, `engine/xray.ts`; wire `SHARED_UNIFORMS.uXray` in `sceneMaterials`/building; write `sceneDebug.xray` | `Header.tsx`, `App.tsx`, `Office3D.tsx` |
| life (T-15) | `scene/life/index.tsx` `LifeLayer` (writes `uDayHour`, `uPulse`, `sceneDebug.screens`), `ui/pulse/index.tsx` `PulseHud`, `engine/{daylight,pulse}.ts` (`PulseStatus` from `domain/types`) | `App.tsx`, `Office3D.tsx` |
| forecast (T-16) | `ui/forecast/index.tsx` `ForecastOverlay`, `scene/parallel/index.tsx` `ParallelLayer` (writes `sceneDebug.split`), What-If in `ui/economy/**` → `openWhatIf`, `setWhatIf`, `closeWhatIf`, `setSplit` | `App.tsx`, `Office3D.tsx` |
| showcase (T-17) | `ui/day/index.tsx` `DayButton` + `DayOverlay` → `startDay(Date.now())`, `stopDay()`; `ui/watch/index.tsx` `WatchCard` → `openProposal`, `decideProposal`, `setXray(true, "bottleneck")` + `focusDepartment`, `openWhatIf` + `useNavigate("/economy")`; `engine/{dayReplay,watch}.ts` | `Header.tsx`, `App.tsx` |

Each stub's header comment repeats its row. Copy goes in the folder's own `messages.ts`; the shared "theo giả định" and "Mô phỏng dự báo" labels come from `ui/common/provenanceLabels.ts`.

## Freshness (G3, 2026-11-08, `npm view <pkg> version` vs `npm ls`)

| Package | Installed | Latest | Delta |
|---|---|---|---|
| three | 0.187.0 | 0.187.0 | equal |
| @react-three/fiber | 9.8.2 | 9.8.2 | equal |
| @react-three/drei | 10.7.9 | 10.7.9 | equal |
| postprocessing | 6.39.6 | 6.39.6 | equal |
| @react-three/postprocessing | 3.2.2 | 3.2.2 | equal |
| zustand | 5.0.16 | 5.1.0 (2026-11-06) | minor; only `persist` and `devtools` middleware changed, the app uses `subscribeWithSelector` only: not breaking here |
| vite | 8.3.6 | 8.3.6 | equal |
| vitest | 5.1.0 | 5.1.0 | equal |
| @playwright/test / playwright | 1.64.1 | 1.65.0 (2026-11-05) | **breaking**: actions wait for an element to stop being `inert` (AppShell sets `inert` on the chrome during the intro and the Value Reveal); `test.skip/fixme/fail/slow()` accept only a description; class fields follow `useDefineForClassFields`; Node 20 dropped. Not upgraded; rerun the full e2e first if anyone upgrades |

Nothing was upgraded. Sources: [zustand v5.1.0 release](https://github.com/pmndrs/zustand/releases/tag/v5.1.0), [Playwright v1.65.0 release](https://github.com/microsoft/playwright/releases/tag/v1.65.0). The same table is in the spec §Design "Độ mới công nghệ (G3)".

## Left for later stages
- `signalsOf` returns `{}` and `demoFeedAt` returns no items until T-9 / T-12 land; every consumer must treat a missing group as N/A.
- The Live adapter does not call `setLiveFeed` yet (T-11), so Live `selectFeed` is `EMPTY_LIVE_FEED` (all fields missing).
- No codeHealth test yet (T-9).
