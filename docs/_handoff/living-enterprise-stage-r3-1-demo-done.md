# living-enterprise — Stage R3-1 "demo" done (T-12: Demo feed, the scripted day, queues, the lobby)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md · Reads: living-enterprise-stage-r3-0-done.md, living-enterprise-stage-r3-1-core-done.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 · No commit, no push. File name follows the dispatch (`living-enterprise-stage-r3-1-<row>-done.md`).

Harness component (G0): Context (Demo Mode's one `WorkFeed`, every number scripted with its reason) and Validation (the R-27 scenario checked through the real signal and SLA path, not through a copy of the formula). No model, no network.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` (my row: `src/demo`, `src/engine/signals.test.ts`, `src/domain/forecast.test.ts`, `src/codeHealth.test.ts`) | 11 files / 296 tests passed, 5 s |
| `npx vitest run` (full suite, run 3 times with other workers' processes running) | 110 files / 1684 tests: 1682 passed, 2 red, both outside this row (below) |

Reds that are not from this row:
- `src/adapters/liveAdapter.test.ts` "loads the roster + summary read-only…": expects the old list of 3 URLs, and `liveAdapter.ts` now fetches 5. LIVE (T-11) changed `liveAdapter.ts` at 09:06 and the test is still from 2026-11-07. LIVE's in-progress work. I did not touch either file.
- `src/engine/ambient.test.ts` "never involves the mission's people…": **5 s timeout under load**, the same case R3-0 reported. Full runs gave 3, then 1 timed-out case (different missions). **Alone it passes 31/31 (16.5 s and 17.1 s, two runs).** It does not import any file I wrote (it imports demo/humans, missions, workers, engine/ambient, projection, store). The only file it reaches that I changed is the mission copy (text only). This is a slow test near its limit under load, not a regression. It needs a G10 note: it recurs.

No e2e is listed for this row.

## Files

| File | Change | Tests |
|---|---|---|
| `src/demo/feed.ts` | filled the R3-0 stub: `demoFeedAt(snapshot)` (same signature) | `src/demo/feed.test.ts` new, 91 (incl. 76 hero-mission samples) |
| `src/demo/backlog.ts` | new: the day's queue per department, simulated once at load; scripted inputs with reasons | `src/demo/backlog.test.ts` new, 17 |
| `src/demo/day.ts` | new: the scripted day of "A day in 60 s": 6 moments, daily totals, implied rate, counters | `src/demo/day.test.ts` new, 8 |
| `src/demo/lobby.ts` | new (owner bar, Gate 6B): front-desk person + visitor schedule on the mission clock | `src/demo/lobby.test.ts` new, 23 |
| `src/demo/clock.ts` | new: the script's one date and Vietnam-time helpers, shared by the four files above (avoids a day ↔ backlog import cycle) | covered in day.test.ts |
| `src/demo/missions/missionB.ts`, `missionToday.ts` | copy only: VND amounts with USD conversion → USD (OQ-5): 3.300 USD, 200 USD, 300 USD (vi), USD 3,300 / 200 / 300 (en) | missions.test.ts unchanged, green |
| `src/codeHealth.test.ts` | `LEGACY.vnd` → `{}` and its comment dropped (coordinator approved, CORE had finished) | 10, green |
| `src/engine/signals.ts` | add `GroupSignals.workArrivalsPerHour` (non-ambient λ); `arrivalsPerHour` unchanged (coordinator approved, see the bug below) | `signals.test.ts` 17 → 19 |
| `src/domain/forecast.ts` | `RiskSignals.workArrivalsPerHour?`; `slaCheck` reads it when present, else `arrivalsPerHour` | forecast.test.ts 61, unchanged, green |
| `docs/specs/living-enterprise.html` | §Tasks: T-12 evidence paragraph | — |

Line counts: feed.ts 119, backlog.ts 365, day.ts 113, lobby.ts 194, clock.ts 44 (budget 500). Tests: backlog 212, feed 165, day 103, lobby 98 (budget 800). No `.tsx`. `src/demo/missions/**`: no field added (none was needed: per-mission data is keyed by mission id in day.ts and lobby.ts).

## Contracts (shapes)

```ts
// src/demo/feed.ts
demoFeedAt(snapshot: MissionSnapshot): WorkFeed
  // unknown mission ⇒ { mode: "demo", asOf: 0, items: [], missing: ∅, historyFrom: null, assumptions: null }
  // asOf = Date.parse(mission.startedAt) + snapshot.tMs · historyFrom = asOf − 30 min · missing = ∅ · assumptions = null
  // items (in this order):
  //   "<missionId>:<stepId>"   mission steps, from the first handoff to the step (or its start); before that the step is
  //                            nobody's work and is absent. pending→queued, running, awaiting_approval→waiting_approval
  //                            (waitingSince = request, approverId, approverRole = HumanColleague.role), succeeded→done
  //                            (finishedAt), failed→failed (finishedAt = the failure). groupId = the worker's department,
  //                            workflowId = mission id.
  //   "ambient:<k>"            each background handoff on the floor: ambient, running, workerIds [from, to],
  //                            createdAt = startedAt = asOf − progress × AMBIENT_LINK_MS
  //   "ambient:desk:<worker>"  each worker at background desk work: ambient, running, createdAt = startedAt = null
  //                            (the cycle start is internal to engine/ambient.ts: unknown, never guessed)
  //   "lobby:<missionId>:<n>"  each lobby visit: ambient, running on the floor, then done for 30 min
  //   "flow:<dept>:<k>"        the day's queues: queued, running, waiting_approval, done (last 30 min);
  //   "flow:<dept>:wait:<i>"   scripted waits: waiting_data / waiting_login, then done

// src/demo/backlog.ts
interface Scripted<T> { value: T; why: Message }                       // every number has one reason line
interface BacklogFlow { groupId; unit: Message; openQueue; arrivalsPerHour; batch: { at; queueAt; queueTarget } | null;
  perWorkerPerHour; approvalShare; approvalsPerHour; approverId; slaTarget: Scripted<"HH:mm" | null>;
  delayRatePerHourUsd; valuePerItemUsd: Scripted<number | null>; stuck: StuckWait[] }
DEMO_BACKLOG: BacklogFlow[]            // 8 departments (all but executive, which has no digital worker ⇒ N/A)
DEMO_BACKLOG_BY_GROUP                  // Partial<Record<DepartmentId, BacklogFlow>>
DEMO_SETUP_COST_USD_PER_WORKER         // Scripted<1200>
scriptedInputsOf(groupId) → { perWorkerPerHour, approvalShare, approvalsPerHour, slaTarget, delayRatePerHourUsd,
  valuePerItemUsd, setupCostUsdPerWorker, workers } | null            // plain numbers for forecast / SLA / delay
onlineWorkersOf(groupId)               // = signals' capacity (digital workers not OFFLINE)
flowStateAt(groupId, clock) → { queued, running, waitingApproval, done } | null
flowItemsAt(clock) → WorkItem[]        // same array while nothing changes (per-flow memo; item objects cached)
batchSizeOf(groupId) · DEMO_HISTORY_MS = 30 min · DAY_OPEN "08:00" · SIM_END "20:00" · WORK_HOURS_PER_MONTH (re-export of domain/forecast)

// src/demo/day.ts
DEMO_DAY: { date: "2026-11-06"; startMs (08:00); endMs (18:00); moments: DayMoment[6]; daily: DailyTotals; ratePerHourUsd }
interface DayMoment { id; missionId; tMs; at; focus: AskTarget; caption: Message; highlight: boolean }   // 3 highlighted
demoDayCountersAt(ms) → DayCounters   // dayCountersAt(daily, rate, hour of ms in Vietnam time)
MOMENT_LEAD_MS = 2000                 // a moment seeks 2 s before its beat

// src/demo/lobby.ts
FRONT_DESK: HumanColleague            // id "h_front_desk", "Lễ tân FPT Shop" / "FPT Shop front desk", fpt_shop, leads no pod
FRONT_DESK_SEAT = { position: [0.9, 0, 15.45], rotationY: 0 }   // RECEPTION (scene/building/plan.ts) + the reception chair at local [+0.9, −0.95]
DEMO_LOBBY_STAFF = [FRONT_DESK] · FRONT_DESK_ID
interface LobbyVisit { id; purpose: "warranty" | "pickup" | "papers"; visitor: "customer" | "staff"; groupId; workerId;
  hostId: string | null; tEnter; tAtDesk; tLeaveDesk; tAtHost; tLeaveHost; tOut /* mission ms */; says; reply: Message; look }
lobbyVisitsOf(mission) → LobbyVisit[]                     // memoised; pure of mission id + duration
lobbyAt(mission, tMs) → { visitors: { visit, phase: "arriving" | "at-desk" | "to-host" | "with-host" | "leaving", progress 0..1 }[];
  serving: visitId | null; greeting: visitId | null }
LOBBY_TIMING (mission ms) · LOBBY_MAX_ON_FLOOR = 3

// src/demo/clock.ts
DEMO_DAY_DATE · clockAt("HH:mm") · vnHourOf(ms) · vnDateOf(ms) · scriptClock(missionId, tMs) · MS_PER_HOUR · MS_PER_MINUTE

// src/engine/signals.ts (added) · src/domain/forecast.ts (added)
GroupSignals.workArrivalsPerHour: number | null    // λ without ambient items: what SLA and forecast read
RiskSignals.workArrivalsPerHour?: number | null    // slaCheck: present ⇒ used, absent ⇒ arrivalsPerHour
```

## Formulas, with worked examples

**Derived inputs** (all departments but Finance, from the roster's October numbers):
λ = Σ tasksCompleted / 176 h · c0 = 3 600 000 / mean avgExecutionMs · q = Σ approvalsRequested / Σ tasksCompleted ·
v = valuePerTask(Σ businessValueUsd, Σ tasksCompleted). Example IT (`it_ops`, 21 workers): 4,196 / 176 = **23.84 /h**, c0 **41.58 /h**, q **0.084**, v **$8.51**.

**Queue simulation** (once at load, deterministic): arrivals = open queue before 08:00 + steady λ from 08:00 + the batch; n servers (online workers), service 1/c0:
`start_k = max(created_k, 08:00, finish_{k−n})`, `finish_k = start_k + 1/c0`; item k needs approval when ⌊(k+1)q⌋ > ⌊kq⌋; `decided_j = max(finish_k, decided_{j−1}) + 1/A`.

**R-27, Accounting** (Finance, scripted, reasons in the file): n0 = 6, c0 = 300 invoices/h, X0 = **1,800 /h**, λ = 120 /h, q = 0.01, A = 30 /h, SLA 17:30.
The 15:45 batch is solved to **3,265** so that **2,000** are queued at 16:30 (test). L = 1 h, T0 = 2,000 / (1,800 − 120) = **1.19 h**, so it breaches at about 17:41. μ* = 120 + 2,000/1 = 2,120 /h, extra = ceil((2,120 − 1,800)/300) = **2**, and A/q = 3,000 ≥ μ*, so it is not approval-bound. Through the real path (`demoFeedAt` → `signalsOf` → `detectRisks`): exactly one risk, Finance, `extraWorkers: 2`, `approvalBottleneck: false`, at every 10 s of `m_today` (76 cases). 320 invoices are still queued at 17:30, and the queue is empty by 18:00.
v (Finance) = 19,410 / (120 × 176) = **$0.92 per invoice**. **Unit note for T-16/T-17:** the Finance queue counts invoices, not runs. Its forecast must take c0, v, q and A from `scriptedInputsOf("finance")`, not from WorkerStats (1,156 runs/month), or ΔV mixes units.

**Cost of waiting** (core's `costOfDelayUsd`, rate from here): a Finance invoice waiting 10 min for approval costs 10/60 h × $2.50/h = **$0.42**.

**Day** (core's formulas, demo inputs): daily = Σ perDay over each worker's October = **568.6 tasks, 142.7 h**. The rate is impliedRatePerHourUsd over the 5 missions run to their end = **$109.79/h**. At 13:00, L = 0.5: **284.3 tasks, 71.4 h, $7,836**. At 18:00: **568.6 tasks, 142.7 h, $15,671** (= the totals, tested). The counters never decrease (tested every 5 min).

**Lobby** (mission ms): visit n enters at 20 s + n × 80 s + jitter(0–20 s, seeded). Walk-in 12 s, desk 20 s, then out 12 s, or (papers) 40 s to the Legal & Labour lead, 24 s with them and 48 s out. The desk never has two visitors at once, at most 3 visitors are on the floor, and everyone is out 2 s before the mission ends. There are 7–9 visits per mission, and the purpose rotates (warranty → w_fs_warranty, pickup → w_fs_online, papers → w_reviewer or w_legal).

## Bug found and fixed in the signal layer (G4.3, coordinator approved)

- **Failure:** through the real path, Demo raised SLA risks for HR and Legal beside Finance in 162 of 380 samples (all 5 missions, every 10 s). R-27 asks for exactly one proposal.
- **Groups:** queue items alone gave 0. Mission steps all created at mission start gave 43. Background handoffs and lobby visits (ambient) gave the rest.
- **Root, layer 1 (my file, `demo/feed.ts`):** every mission step was "created" at mission start, which made a burst of arrivals. Now a step arrives at its first handoff or start (43 → 22).
- **Root, layer 2 (`engine/signals.ts` → `domain/forecast.ts` slaCheck):** λ for the SLA counted `ambient` items, which contradicts the `WorkItem.ambient` contract (pulse and wip, never money or a staffing proposal). HR and Legal are approval-bound (A/q = 13.3 and 15.9 /h), so 3 background arrivals in the 10-min Demo window became "never clears". Fixed once at the generic tier: `workArrivalsPerHour` (ambient left out), read by `slaCheck`. Red-without-fix test: `signals.test.ts` "background arrivals alone never raise an SLA risk" (20 ambient arrivals, approval-bound group ⇒ `detectRisks` = []).
- **Why not caught before:** CORE's tests built `RiskSignals` by hand, and my first backlog test checked SLA with the flow's own λ, not through `signalsOf`. Both missed the seam. The seam test now lives in `demo/feed.test.ts` "R-27 through the one signal layer".
- **Re-measured:** 162 → 22. The 22 left are all HR in mission C, 570–780 s: three HR steps in ten minutes against an approver at 12 an hour. That is real, approval-bound model output, kept by the coordinator's decision. The test asserts that every risk other than Finance in the whole day has `approvalBottleneck: true` (the proposal is "Nghẽn ở khâu duyệt", never "add digital workers"). Finance is never approval-bound.

## Autonomous decisions

1. **One flow per department, one unit each.** Finance counts invoices, scripted with reasons. Every other department counts its own runs, derived from the roster. Reason: 2,000 invoices against a 17:30 close need per-invoice capacity; the monthly run count (6.6 /h) would ask for hundreds of workers.
2. **The R-27 batch size is solved, not typed:** the anchor "2,000 queued at 16:30" is the scripted fact, and the simulation fails loud if it cannot hold it.
3. **SLA targets:** Finance 17:30 (spec). Every other department 18:00, the end of the working day, so the scenario gives exactly one proposal at the hero mission.
4. **Demo history is the last 30 min** (`historyFrom = asOf − 30 min`): finished work older than that is dropped. The pulse's 30-min rule holds and the feed stays at about 3,000 items (`flowItemsAt` costs about 0.07 ms per frame with the memo).
5. **Ambient desk work has `createdAt`/`startedAt` null:** the cycle start is internal to `engine/ambient.ts` (T-15's file), so it is never guessed.
6. **Lobby visits are feed items** (`ambient: true`), so every walk in the lobby traces to the feed (R-22) and names the digital worker whose work it starts.
7. **Front desk outside `DEMO_HUMANS`:** each person in `DEMO_HUMANS` leads a pod of 4–8 (R-5, roster.test, pods.test). A receptionist leads none, so she is exported separately (`DEMO_LOBBY_STAFF`). `buildPods` already skips a person who leads nobody.
8. **Mission money copy in USD:** amounts restated in USD (no rate, no "≈"), owner OQ-5.

## Cross-row needs (not done here, files not mine)

| Need | Where | Owner |
|---|---|---|
| Put the front desk on the floor: `humans: [...DEMO_HUMANS, ...DEMO_LOBBY_STAFF]` in the initial state and in `setMode("demo")`; update `src/engine/humans.test.ts` "restored in Demo Mode" to expect that list | `src/engine/store.ts` | orchestrator |
| Seat: `FRONT_DESK_SEAT` is already in `demo/lobby.ts` (RECEPTION + chair). If layout should own it, the one line is `export const RECEPTION_SEAT = { position: [RECEPTION.x + 0.9, floorY(0), RECEPTION.z - 0.95], rotationY: FACING }` and lobby.ts imports it | `src/demo/layout.ts` | POLISH / BUILDING |
| Do not draw a second desk for `FRONT_DESK_ID` (the reception desk is hers) and leave her out of the desk obstacles | `src/scene/Workstation.tsx`, `src/scene/floorplan.ts` | POLISH |
| Draw the visitors from `lobbyAt(mission, tMs)`: door (0, HALF_D) → in front of the desk (about RECEPTION.z + 1.0) → for papers the head seat of `h_labour` → door; the bubbles are `says` and `reply`; turn the front desk toward `greeting` / `serving` | new scene layer (e.g. `src/scene/life/**` T-15 or POLISH) | T-15 / POLISH |
| Forecast/What-If λ: use `workArrivalsPerHour` (as `slaCheck` now does), and for Finance use `scriptedInputsOf` (invoice unit) | `src/ui/economy/**`, `engine/watch.ts` | T-16, T-17 |
| `liveAdapter.test.ts` expects the old URL list | `src/adapters/**` | LIVE (T-11) |
| `ambient.test.ts` 5 s timeout under load, recurring (R3-0 and here) | `src/engine/ambient.test.ts` | G10 note (orchestrator) |

## Freshness (G3)

No library added or upgraded. APIs used: `Float64Array`, `Int32Array`, `Uint8Array`, `Intl.NumberFormat`, `Date.parse` with a `+07:00` offset (all ES2017+, in TS 5.9.3 `lib`). Versions as in the R3-0 table (vitest 5.1.0, typescript 5.9.3), checked with `npm ls` on 2026-11-08.
