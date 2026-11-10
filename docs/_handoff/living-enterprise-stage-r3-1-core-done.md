# living-enterprise — Stage R3-1 "core" done (T-9: cost of waiting, forecast, SLA, daily averages, signal layer, code health)

> Spec: docs/specs/living-enterprise.html (Round 3, approved 2026-11-08) · Orchestrator prompt: docs/_handoff/living-enterprise-r3.md · Reads: living-enterprise-stage-r3-0-done.md
> Date: 2026-11-08 · Machine: Windows, Intel UHD 630 · No commit, no push.
> File name follows the dispatch (`living-enterprise-stage-r3-1-<row>-done.md`); the orchestrator prompt spells it `living-enterprise-r3-stage-1-core-done.md`.

Harness component (G0): Validation (deterministic formulas, null = N/A, never a made-up number) and Context (one signal layer over the one `WorkFeed`). No model, no network, no store change.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` | 105 files / 1500 tests passed, twice in a row (full suite, other R3-1 workers running); 0 timeouts. My 6 files alone: 163/163 in 1.6 s |

No e2e is listed for this row.

## Files (exactly the T-9 FILES TO WRITE)

| File | Change | Tests |
|---|---|---|
| `src/engine/signals.ts` | filled the R3-0 skeleton: `signalsOf`, new `waitsOf`; types and `SIGNAL_WINDOW_MS`, `COMPANY` unchanged | `src/engine/signals.test.ts` new, 17 |
| `src/domain/delay.ts` | new: `MS_PER_HOUR`, `waitHours`, `costOfDelayUsd`, `groupDelayUsd`, `delayRateOf` | `src/domain/delay.test.ts` new, 20 |
| `src/domain/forecast.ts` | new: constants, `clampChange`, `throughputOf`, `clearTimeOf`, `forecastTeam`, `backlogAfterDays`, `provenanceFor`, input helpers `ratePerWorkerPerHour`, `okRuns`, `costPerWorkerPerMonthUsd`, SLA `vnDeadlineMs`, `slaTargetsOf`, `slaCheck`, `detectRisks` | `src/domain/forecast.test.ts` new, 61 |
| `src/domain/economics.ts` | add (nothing existing changed): `DAY_MS`, `VN_OFFSET_MS`, `DAY_START_HOUR`, `DAY_END_HOUR`, `periodDays`, `perDay`, `impliedRatePerHourUsd`, `dayLoad`, `dailyTotals`, `dayCountersAt`, `vnDayStartMs`, `tasksDoneToday` | `src/domain/economics.test.ts` 19 → 42 (+23) |
| `src/codeHealth.test.ts` | new: tsx ≤ 300 lines, banned copy words, vi + en on every message, no VND / ₫ / USD_VND, one money formatter; legacy list that may only shrink | 10 |
| `src/engine/feed.test.ts` | outside the row, approved by the orchestrator: the expiring skeleton test now asserts the real empty-Live result | 13 (unchanged count) |

Line counts: signals.ts 177, delay.ts 77, forecast.ts 375, economics.ts 334 (budget 500); tests ≤ 283 (budget 800). No `.tsx` written.

## Contracts (shapes)

```ts
// src/engine/signals.ts — pure; roster = the DIGITAL workers (state.workers): capacity counts every actor it is given
SIGNAL_WINDOW_MS = { live: 3_600_000, demo: 600_000 }; COMPANY = "company"
signalsOf(feed: WorkFeed, roster: readonly Actor[], now: number): Record<string, GroupSignals>
  // one row per department that has a worker (actor.department) or an item (item.groupId), plus COMPANY (all items, incl.
  // groupId null, and all workers). An absent department ⇒ consumer shows N/A.
waitsOf(feed: { items; missing }, now): WaitSignal[]
  // waiting_approval → "approval", waiting_data → "data", waiting_login → "login"; longest first, ties by id.
  // Leaves out: ambient items, waitingSince null, kinds whose source is missing ("approvals" for approval, "waitData" for data).
GroupSignals (unchanged): { groupId; wip; queue; waiting; waits; arrivalsPerHour|null; throughputPerHour|null; okInWindow;
  failedInWindow; errorRate|null; lastCompletionAt|null; capacity; overload|null }

// src/domain/delay.ts — USD
waitHours(waitingSince | null, now) → number | null
costOfDelayUsd(hours | null, ratePerHourUsd | null) → number | null
groupDelayUsd(hours: (number|null)[], rate | null) → { usd: number|null; naCount; count; atLeast }   // atLeast ⇒ show "≥ x"
delayRateOf(feed: { mode, assumptions }, groupId, scriptedRate | null) → { ratePerHourUsd: number|null; provenance }
  // demo: scripted (from demo/backlog.ts), "simulated" · live: assumptions.delayRatePerHourUsd[g] ⇒ "assumed", else null

// src/domain/forecast.ts
WORK_HOURS_PER_MONTH 176 · WORK_HOURS_PER_DAY 8 · DAYS_PER_MONTH 30.4375 · MAX_WORKERS_FACTOR 3 · CAPACITY_MIN 0.5 · CAPACITY_MAX 2
FUTURE_DAYS_MAX 20 · DONOR_MAX_OVERLOAD 0.5
interface ForecastBase { mode; n0; c0|null; lambda|null; B|null; k|null; v|null; q|null; A|null; S|null;
  assumed?: ForecastInput[]; estimated?: ForecastInput[] }        // ForecastInput = "c0"|"lambda"|"B"|"k"|"v"|"q"|"A"|"S"
forecastTeam(base, { workers, capacity, budgetUsd }) → TeamForecast {
  change (after limits); clamped; now: ForecastSide; next: ForecastSide; demandPerHour|null; overBudget|null;
  addedValueUsdPerMonth|null; addedCostUsdPerMonth|null; paybackMonths|null; paysBack: boolean|null;
  provenance: Record<"throughput"|"cost"|"clear"|"value"|"payback", Provenance> }
ForecastSide { workers; capacity; throughputPerHour|null; approvalBound|null; costUsdPerMonth|null; clearHours|null; clears: boolean|null }
  // clears: true ⇒ clearHours is the time · false ⇒ "không xử lý hết" · null ⇒ N/A. Same split for paysBack / paybackMonths.
clampChange(n0, change) · throughputOf(n, c0, m, q, A) · clearTimeOf(x, λ, B) · backlogAfterDays(base, side, d)
provenanceFor(base, inputs) // demo ⇒ simulated; any assumed input ⇒ assumed; any estimated ⇒ estimated; else measured
ratePerWorkerPerHour(okTasks, workers, days) · okRuns([{ runs, okRate }]) · costPerWorkerPerMonthUsd(periodCostUsd, periodDays, workers)
vnDeadlineMs(now, "HH:mm") · slaTargetsOf(feed, scripted)       // demo ⇒ scripted; live ⇒ assumptions.slaTarget ?? {}
interface RiskSignals { groupId; wip; queue; waiting; arrivalsPerHour|null; capacity; overload|null }   // GroupSignals fits
interface SlaContext { mode; inputs: Partial<Record<DepartmentId, { c0; q; A; skillTypes: string[] }>> }
slaCheck(groupId, signals, slaTargets, now, ctx) → { status: "no-target" } | { status: "na"; slaTarget } | { status: "ok" | "risk"; evidence: SlaEvidence }
detectRisks(signals, slaTargets, now, ctx) → SlaEvidence[]       // risks only, never-clears first, then most hours late, then id
SlaEvidence { groupId; slaTarget; deadlineMs; hoursLeft; backlog (= queue + waiting); arrivalsPerHour; throughputPerHour;
  clearHours|null; breach; breachAt|null; lateHours|null; requiredPerHour|null; extraWorkers|null; approvalBottleneck;
  donor: { groupId; workers } | null; provenance }               // live ⇒ "assumed" (the target is from the table)

// src/domain/economics.ts (added)
periodDays({ from, to }) → number | null    // calendar days, both ends included
perDay(x, days) → number | null · impliedRatePerHourUsd([{ savingsUsd, timeSavedHours }]) → number | null
dayLoad(hour) → 0..1 · dailyTotals(stats[]) → { tasks|null; hours|null } · dayCountersAt(daily, rate|null, hour) → { tasks; hours; usd }
vnDayStartMs(ms) · tasksDoneToday(items, at) → number        // Live R-20: done with finishedAt ∈ [00:00 VN, at]
```

## Formulas with worked examples

**Signals** (Demo W = 10 min): items created at now−5 min and now, one at exactly now−10 min ⇒ λ = 2 / (10/60 h) = **12 /h**. A Live history read that starts 30 min ago with 3 arrivals ⇒ λ = 3 / 0.5 h = **6 /h** (the window is shortened to what was read; it is never counted as "nothing happened"). Finance with 2 workers not OFFLINE, 1 running and 2 queued ⇒ overload = 3 / 2 = **1.5**.

**Cost of waiting:** an approval waiting since 90 min, Live table rate $42.50/h ⇒ 1.5 h × 42.5 = **$63.75**, provenance "assumed". No table cell ⇒ **N/A**. Two waits of 1 h and 3 h plus one with an unknown start at $10/h ⇒ **≥ $40**, 1 item N/A.

**What-If** (`forecastTeam`, Demo base n0 4 · c0 10/h · λ 60/h · B 200 · k $500 · v $2 · q 0.1 · A 10/h · S $1,000; change n1 8, ×1, budget $5,000):
- X0 = min(4·10·1, 10/0.1 = 100) = 40/h ≤ λ ⇒ **never clears**; C0 = 4 × 500 = $2,000/month.
- X1 = min(80, 100) = 80/h ⇒ T1 = 200 / (80 − 60) = **10 h**; C1 = $4,000 ≤ $5,000 ⇒ not over budget.
- D = 60 + 200/176 = 61.14/h; ΔV = (61.14 − 40) × 176 × 2 = **$7,440/month**; ΔC = **$2,000/month**.
- payback = 1,000 × 4 / (7,440 − 2,000) = **0.74 months**. Scrubber: backlog after 1 day = max(0, 200 − 20·8·1) = 40.
- n1 12 ⇒ X1 = min(120, 100) = 100/h, `approvalBound: true`.

**SLA** (Kế toán = `finance`, now 13:00 Vietnam time, target 17:30 ⇒ L = 4.5 h; B = 2,000; λ 100/h; 4 workers × c0 60/h, q 0.1, A 60/h):
- X0 = min(240, 600) = 240/h ⇒ T0 = 2,000 / 140 = **14.29 h > 4.5 h ⇒ risk**, 9.79 h late, breach at 03:17 the next day.
- μ* = 100 + 2,000 / 4.5 = 544.4/h ⇒ extra = ceil((544.4 − 240) / 60) = **6 workers**; μ* ≤ A/q = 600 ⇒ no approval bottleneck (A = 30/h ⇒ 300 < 544 ⇒ "Nghẽn ở khâu duyệt").
- Donor: `it_ops` shares the skill type "reconciliation", overload 0.3 < 0.5, 10 − 3 = 7 idle ⇒ **moves 6**.

**Day in 60 s:** L(10:00) = 0.225, L(12:30) = 0.475, L(15:30) = 0.75, L(18:00) = 1. A worker with 310 tasks and 62 h saved over October (31 days) ⇒ 10 tasks, 2 h per day; at 13:00 with a $15/h implied rate ⇒ counters 50 % of the day: e.g. totals 100 tasks / 20 h ⇒ **50 tasks, 10 h, $150**. Over the demo roster the counters never decrease and at 18:00 equal the daily totals exactly (unit test).

## Autonomous decisions (G1; to be copied into spec §Design by the orchestrator, I did not edit §Design)

1. **Window shortened to the history read.** `start = max(now − W, feed.historyFrom)`: Live reads at most 10 × 100 runs, so a window older than the oldest run read is not known; dividing by the full W would understate λ and μ (silent-wrong). With `historyFrom` null or older than W it is exactly the spec formula. Pulse (T-15) still applies its own "< 30 min ⇒ unknown".
2. **Background work** (`ambient`) counts in wip, queue and the rates (pulse), never in `waits` / `waiting` (money, R-21), per the `WorkItem.ambient` contract.
3. **A wait kind whose source is missing is not listed** (`approvals` → approval waits, `waitData` → data waits), so Live never shows a "waiting for data" it cannot know.
4. **N/A split from "never".** `ForecastSide.clears` and `TeamForecast.paysBack` are `boolean | null` beside the number, because the spec's "null = không xử lý hết / không hoàn vốn" would be indistinguishable from N/A in Live.
5. **B = 0 and X ≥ λ ⇒ T = 0** (nothing to clear and it does not grow), instead of the formula's "never" at X = λ.
6. **No added worker ⇒ payback does not need S** (setup term is 0).
7. **SLA deadline is today's** "HH:mm" in Vietnam time; once passed, a remaining backlog is a risk with `hoursLeft ≤ 0` and no required rate / extra workers. B for the SLA is `queue + waiting`. A donor lends at most its idle workers `floor(capacity − (wip + queue))`; the most idle donor wins, ties by id.
8. **Months:** a period's cost becomes monthly with 365.25/12 = 30.4375 days per month; `periodDays` counts calendar days with both ends included (October = 31).
9. **Live c0** = Σ(runs_30d × ok_rate) over the workers with a known ok_rate (ok_rate null = never ran = 0 tasks) / (n0 × 30 × 8); null only when no worker has a rate.
10. **Invalid inputs** (negative, not finite, q outside 0..1) are treated as N/A, never clamped into a number.
11. **codeHealth scope of "display copy":** values of `vi`/`en` properties, JSX text, and the `aria-label`/`title`/`placeholder`/`alt` attributes. An object with keys other than vi/en (e.g. `{ term, vi }`) is not a message for the bilingual rule; `{ vi: "", en: "" }` (explicit blank) passes, one blank beside a non-empty one fails. Mission lines passed positionally stay covered by `demo/missions.test.ts`. The "one money formatter" rule also counts a hand-built `` `$${…}` `` template outside `src/i18n/index.ts` (non-test files).

## Found, outside this row (cross-row needs, not changed)

| What | Where | Owner | Status |
|---|---|---|---|
| Scripted lines quote VND with a USD conversion ("86,4 triệu VND (≈ 3 300 USD)", "7,8 triệu VND"), against OQ-5 / R-29 | `src/demo/missions/missionB.ts` (4), `missionToday.ts` (4) | demo/missions — T-12 may only add fields, so the orchestrator decides who rewrites the copy in USD | in `LEGACY.vnd`; the test fails if it grows, and fails until the entry is removed once clean |
| Second money formatter `usd()` (hand-built "$" in the active locale) used by every chart panel | `src/ui/charts/messages.ts` | no Round 3 row owns `ui/charts/**`; fold into `fmt.usd` (add a locale option there, R-29 says "add a parameter to fmt.usd") | in `LEGACY.moneyFormatter` |
| Money math in `src/ui` (R-29 "no money calc in ui/scene"): `ui/economy/whatIf.ts` (T-16 removes it and reads `domain/forecast.ts`), `ui/economy/valueBasis.ts` (`ratePerHour` = savings / hours, same as `impliedRatePerHourUsd`) | `src/ui/economy/**` | T-16 | not enforced by codeHealth (no reliable source check); T-16 should switch to `forecastTeam` / `impliedRatePerHourUsd` |
| `scene/nameplateInfo.ts` `dailyOutput` divides by `round(span / day)` (October = 30), while `periodDays` counts both ends (31) | `src/scene/nameplateInfo.ts` | no Round 3 row | 3 % apart; align when touched |
| `engine/feed.test.ts` "signals skeleton … returns no group until T-9 implements it" asserted `signalsOf(...) === {}`; it was meant to expire with T-9 | `src/engine/feed.test.ts` (R3-0, orchestrator) | orchestrator | **changed with the orchestrator's approval (msg_c2b550ebf89d)**, that test only: keys are `["company"]` and every company rate, the error rate, `lastCompletionAt` and the overload are null; waits are empty |

## How the R3-2 rows use this

- **xray (T-14):** `signalsOf` per department: wip, `queue + waiting` (backlog), overload; cost of waiting with `groupDelayUsd(waits.map(w => w.waitMs / MS_PER_HOUR), delayRateOf(feed, g, backlog.rate).ratePerHourUsd)`, plus `waiting − waits.length` items N/A. Live Cost lens: `feed.assumptions.teamCostUsdPerMonth[g]` or N/A.
- **life (T-15):** `throughputPerHour`, `wip`, `queue`, `capacity`, `lastCompletionAt`, `failedInWindow`, `errorRate` per group; `null` ⇒ `unknown`.
- **forecast (T-16):** build `ForecastBase` (Demo: n0 from roster, c0/λ/B/q/A/S from `demo/backlog.ts`, k = `costPerWorkerPerMonthUsd(period cost, periodDays(period), n0)`, v = `valuePerTask`; Live: c0 = `ratePerWorkerPerHour(okRuns(usage), n0, 30)`, k from the summary with `estimated: ["k"]`, S from the table with `assumed: ["S"]`), then `forecastTeam` and `backlogAfterDays`.
- **showcase (T-17):** `detectRisks(signalsOf(...), slaTargetsOf(feed, backlog.sla), now, ctx)`; `slaCheck(...).status === "no-target"` ⇒ "Chưa có mục tiêu SLA cho khối này"; `approvalBottleneck` ⇒ "Nghẽn ở khâu duyệt: thêm nhân viên số không đủ". Day: `dailyTotals`, `impliedRatePerHourUsd`, `dayCountersAt`; Live `tasksDoneToday`.
- **ask (T-13):** every number from the functions above; `provenance` "assumed" ⇒ source `assumedSource(set)`.
- **demo (T-12):** for the Kế toán scenario to yield exactly one proposal, `finance` needs T0 > L at the demo clock (see the worked example).

## Freshness (G3)
No dependency added. `typescript` 5.9.3 (already a devDependency) is used by `codeHealth.test.ts` through `ts.createSourceFile`, a stable API.
