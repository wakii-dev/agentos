/**
 * Answers about value, money and deadlines (R-19 catalogue). Every number comes from src/domain or the signal
 * layer, never computed here: USD only (R-29). Live reads what the platform returns and the assumption table
 * (R-32, then "theo giả định"); anything else is N/A. Pure.
 *
 *   done-today    Demo tasks(τ) = demoDayCountersAt(now) (R-20) · Live tasksDoneToday(items, now)
 *   hours-saved   Demo hours(τ), usd(τ) · Live summary.hoursSaved with its window
 *   cost          Demo workforceKpis(computeWorkforce(roster)).totalCostUsd for the period · Live summary.costUsd
 *   sla-risk      detectRisks(signalsOf(...), slaTargetsOf(feed, scripted), now, ctx) (R-27)
 *   waiting-cost  Σ groupDelayUsd(wait hours, delayRateOf(feed, g, scripted)) (R-21), department with most hours
 */
import { DEPARTMENT_IDS, type DepartmentId, type WorkFeed, type Worker } from "@/domain/types";
import { tasksDoneToday, vnDayStartMs, workforceKpis } from "@/domain/economics";
import { detectRisks, okRuns, ratePerWorkerPerHour, slaCheck, slaTargetsOf, type SlaContext, type SlaGroupInputs } from "@/domain/forecast";
import { delayRateOf, groupDelayUsd, MS_PER_HOUR } from "@/domain/delay";
import { DEMO_BACKLOG, DEMO_BACKLOG_BY_GROUP, scriptedInputsOf } from "@/demo/backlog";
import { demoDayCountersAt } from "@/demo/day";
import { signalsOf } from "@/engine/signals";
import { computeWorkforce } from "@/ui/economy/useWorkforceEconomy";
import { assumedSourceMessage } from "./provenance";
import type { AnswerBody, AskInput } from "./types";
import { deptName, OVERVIEW, sources } from "./common";
import { clockVn, dateVn, fill, hours, NA, num, usd, type Part } from "./format";
import { ASK } from "./messages";
import { naBody } from "./answerWork";

const dateOf = (iso: string): string => { const t = Date.parse(iso); return Number.isFinite(t) ? dateVn(t) : iso; };
const atLeast = (p: Part, yes: boolean): Part => (yes ? fill(ASK.atLeast, { value: p }) : p);

export function answerDoneToday(i: AskInput): AnswerBody {
  const clock = clockVn(i.now);
  if (i.feed.mode === "demo") {
    const c = demoDayCountersAt(i.now);
    const period = i.roster[0]?.stats.period;
    const source = fill(ASK.srcDemoDay, { from: period ? dateOf(period.from) : NA, to: period ? dateOf(period.to) : NA });
    if (c.tasks === null) return naBody(fill(ASK.doneDemo, { clock, tasks: NA }), source);
    return { text: fill(ASK.doneDemo, { clock, tasks: num(c.tasks) }), figure: num(c.tasks), figureLabel: ASK.doneLabel, target: OVERVIEW, source, numbers: { tasks: c.tasks } };
  }
  if (i.feed.missing.has("runs")) return naBody(ASK.naRuns, ASK.srcLiveRuns);
  const n = tasksDoneToday(i.feed.items, i.now);
  // The read reaches back only so far: when it does not reach midnight the count is a minimum ("≥").
  const partial = i.feed.historyFrom !== null && i.feed.historyFrom > vnDayStartMs(i.now);
  const text = fill(ASK.doneLive, { clock, tasks: atLeast(num(n), partial) });
  const note = partial && i.feed.historyFrom !== null ? fill(ASK.doneLivePartial, { from: clockVn(i.feed.historyFrom) }) : null;
  return {
    text: note ? { vi: `${text.vi} ${note.vi}`, en: `${text.en} ${note.en}` } : text,
    figure: fill({ vi: "{v}", en: "{v}" }, { v: atLeast(num(n), partial) }), figureLabel: ASK.doneLabel, target: OVERVIEW, source: ASK.srcLiveRuns,
    numbers: { tasks: n },
  };
}

export function answerHoursSaved(i: AskInput): AnswerBody {
  if (i.feed.mode === "demo") {
    const c = demoDayCountersAt(i.now);
    const period = i.roster[0]?.stats.period;
    const source = fill(ASK.srcDemoDay, { from: period ? dateOf(period.from) : NA, to: period ? dateOf(period.to) : NA });
    const text = fill(ASK.hoursDemo, { clock: clockVn(i.now), h: c.hours === null ? NA : num(c.hours, 1), usd: c.usd === null ? NA : usd(c.usd) });
    return { text, figure: c.hours === null ? NA : hours(c.hours), figureLabel: ASK.hoursLabel, target: OVERVIEW, source, numbers: { hours: c.hours, usd: c.usd } };
  }
  const s = i.ctx.summary;
  if (!s || i.feed.missing.has("summary")) return naBody(ASK.naSummary, null);
  const window = { from: dateOf(s.window.from), to: dateOf(s.window.to) };
  const source = fill(ASK.srcLiveSummary, window);
  if (s.hoursSaved === null) return naBody(fill(ASK.hoursLiveNa, window), source);
  return { text: fill(ASK.hoursLive, { ...window, h: num(s.hoursSaved, 1) }), figure: hours(s.hoursSaved), figureLabel: ASK.hoursLabel, target: OVERVIEW, source, numbers: { hours: s.hoursSaved } };
}

export function answerCost(i: AskInput): AnswerBody {
  if (i.feed.mode === "demo") {
    const k = workforceKpis(computeWorkforce(i.roster).map((r) => r.econ), 0);
    const period = i.roster[0]?.stats.period;
    const window = { from: period ? dateOf(period.from) : NA, to: period ? dateOf(period.to) : NA };
    return {
      text: fill(ASK.costDemo, { ...window, total: usd(k.totalCostUsd), n: num(k.totalWorkers), llm: usd(k.llmCostUsd) }),
      figure: usd(k.totalCostUsd), figureLabel: ASK.costLabel, target: OVERVIEW, source: fill(ASK.srcDemoCost, window),
      numbers: { totalCostUsd: k.totalCostUsd, llmCostUsd: k.llmCostUsd, workers: k.totalWorkers },
    };
  }
  const s = i.ctx.summary;
  if (!s || i.feed.missing.has("summary")) return naBody(ASK.naSummary, null);
  const window = { from: dateOf(s.window.from), to: dateOf(s.window.to) };
  return {
    text: fill(ASK.costLive, { ...window, total: usd(s.costUsd) }), figure: usd(s.costUsd), figureLabel: ASK.costLabel,
    target: OVERVIEW, source: fill(ASK.srcLiveSummary, window), numbers: { totalCostUsd: s.costUsd },
  };
}

/** The scripted SLA targets of Demo (demo/backlog.ts); Live reads only the assumption table (slaTargetsOf). */
export const DEMO_SLA_TARGETS: Partial<Record<DepartmentId, string>> = Object.fromEntries(
  DEMO_BACKLOG.flatMap((f) => (f.slaTarget.value ? [[f.groupId, f.slaTarget.value]] : [])),
);

/** Per-department inputs of the SLA check: Demo from the script, Live c0 from the roster's runs (q, A unknown ⇒ N/A). */
export function slaContextOf(feed: Pick<WorkFeed, "mode">, roster: readonly Worker[]): SlaContext {
  const inputs: Partial<Record<DepartmentId, SlaGroupInputs>> = {};
  for (const id of DEPARTMENT_IDS) {
    const team = roster.filter((w) => w.department === id);
    const skillTypes = [...new Set(team.flatMap((w) => w.skillTypes))];
    if (feed.mode === "demo") {
      const s = scriptedInputsOf(id);
      if (s) inputs[id] = { c0: s.perWorkerPerHour, q: s.approvalShare, A: s.approvalsPerHour, skillTypes };
    } else if (team.length > 0) {
      // ok runs of the last 30 days: the roster's tasksCompleted is runs_30d × ok_rate (adapters/liveMapping.ts).
      const usage = team.map((w) => { const runs = w.stats.tasksCompleted + w.stats.tasksFailed; return { runs, okRate: runs > 0 ? w.stats.tasksCompleted / runs : null }; });
      inputs[id] = { c0: ratePerWorkerPerHour(okRuns(usage), team.length, 30), q: null, A: null, skillTypes };
    }
  }
  return { mode: feed.mode, inputs };
}

export function answerSlaRisk(i: AskInput): AnswerBody {
  const live = i.feed.mode === "live";
  const set = i.feed.assumptions;
  const source = live ? (set ? sources(ASK.srcLiveRuns, assumedSourceMessage(set)) : ASK.srcLiveRuns) : ASK.srcDemoBacklog;
  const targets = slaTargetsOf(i.feed, DEMO_SLA_TARGETS);
  const ids = Object.keys(targets) as DepartmentId[];
  if (live && ids.length === 0) return { ...naBody(ASK.slaNoTargets, source), numbers: { risks: null } };
  if (live && i.feed.missing.has("runs")) return { ...naBody(ASK.naRuns, source), assumed: true };
  const sig = signalsOf(i.feed, i.roster, i.now);
  const ctx = slaContextOf(i.feed, i.roster);
  const risks = detectRisks(sig, targets, i.now, ctx);
  const e = risks[0];
  if (!e) {
    const checks = ids.map((id) => slaCheck(id, sig, targets, i.now, ctx));
    const ok = checks.filter((c) => c.status === "ok").length;
    const na = checks.filter((c) => c.status === "na").length;
    const parts = [fill(ASK.slaNone, { ok: num(ok) }), ...(na > 0 ? [fill(ASK.slaNa, { n: num(na) })] : [])];
    return {
      text: { vi: parts.map((p) => p.vi).join(" "), en: parts.map((p) => p.en).join(" ") },
      figure: ok === 0 && na > 0 ? NA : num(0), figureLabel: null, target: OVERVIEW, source, assumed: live, numbers: { risks: 0, ok, na },
    };
  }
  const unit = (live ? null : DEMO_BACKLOG_BY_GROUP[e.groupId]?.unit) ?? ASK.items;
  const at = e.breachAt === null ? ASK.slaNever : clockVn(e.breachAt);
  const parts = [fill(ASK.slaRisk, {
    dept: deptName(e.groupId, i.ctx), sla: e.slaTarget, backlog: num(e.backlog), unit,
    x: num(e.throughputPerHour), lambda: num(e.arrivalsPerHour), at,
  })];
  if (e.approvalBottleneck) parts.push(ASK.slaApproval);
  else if (e.extraWorkers) parts.push(fill(ASK.slaExtra, { extra: num(e.extraWorkers) }));
  if (!e.approvalBottleneck && e.donor) parts.push(fill(ASK.slaDonor, { k: num(e.donor.workers), donor: deptName(e.donor.groupId, i.ctx) }));
  if (risks.length > 1) parts.push(fill(ASK.slaOthers, { n: num(risks.length - 1) }));
  return {
    text: { vi: parts.map((p) => p.vi).join(" "), en: parts.map((p) => p.en).join(" ") },
    figure: e.breachAt === null ? ASK.slaNever : { vi: clockVn(e.breachAt), en: clockVn(e.breachAt) }, figureLabel: ASK.slaLabel,
    target: { kind: "department", id: e.groupId }, source, assumed: live,
    numbers: {
      risks: risks.length, backlog: e.backlog, throughputPerHour: e.throughputPerHour, arrivalsPerHour: e.arrivalsPerHour,
      breachAt: e.breachAt, extraWorkers: e.approvalBottleneck ? null : e.extraWorkers, donorWorkers: e.donor?.workers ?? null,
    },
  };
}

export function answerWaitingCost(i: AskInput): AnswerBody {
  const live = i.feed.mode === "live";
  if (live && i.feed.missing.has("approvals")) return naBody(ASK.naApprovals, ASK.srcLiveApprovals);
  const set = i.feed.assumptions;
  const base = live ? ASK.srcLiveApprovals : ASK.srcDemoBacklog;
  const sig = signalsOf(i.feed, i.roster, i.now);
  let usdSum = 0, priced = 0, items = 0, naItems = 0, waitHours = 0, assumed = false, control = false;
  let top: { id: DepartmentId; hours: number; usd: number | null; atLeast: boolean } | null = null;
  for (const id of DEPARTMENT_IDS) {
    const s = sig[id];
    if (!s || s.waiting === 0) continue;
    const known = s.waits.map((w) => w.waitMs / MS_PER_HOUR);
    const list: (number | null)[] = [...known, ...Array<null>(Math.max(0, s.waiting - s.waits.length)).fill(null)];
    const rate = delayRateOf(i.feed, id, scriptedInputsOf(id)?.delayRatePerHourUsd ?? null);
    const d = groupDelayUsd(list, rate.ratePerHourUsd);
    if (rate.provenance === "assumed") assumed = true;
    if (s.waits.some((w) => w.kind === "approval")) control = true;
    const h = known.reduce((a, b) => a + b, 0);
    items += d.count; naItems += d.naCount; waitHours += h;
    if (d.usd !== null) { usdSum += d.usd; priced++; }
    if (!top || h > top.hours) top = { id, hours: h, usd: d.usd, atLeast: d.atLeast };
  }
  const source = assumed && set ? sources(base, assumedSourceMessage(set)) : base;
  if (!top || items === 0) return { text: ASK.waitNone, figure: usd(0), figureLabel: ASK.waitLabel, target: OVERVIEW, source, assumed, numbers: { usd: 0, items: 0, hours: 0 } };
  const target = { kind: "department" as const, id: top.id };
  if (priced === 0) {
    return { text: fill(ASK.waitNoRate, { n: num(items), hours: hours(waitHours) }), figure: NA, figureLabel: ASK.waitLabel, target, source, assumed, numbers: { usd: null, items, hours: waitHours } };
  }
  const total = atLeast(usd(usdSum), naItems > 0);
  const parts = [fill(ASK.wait, {
    usd: total, n: num(items), hours: hours(waitHours), dept: deptName(top.id, i.ctx),
    deptUsd: top.usd === null ? NA : atLeast(usd(top.usd), top.atLeast), deptHours: hours(top.hours),
  })];
  if (control) parts.push(ASK.waitControl);
  if (naItems > 0) parts.push(fill(ASK.waitNa, { n: num(naItems) }));
  return {
    text: { vi: parts.map((p) => p.vi).join(" "), en: parts.map((p) => p.en).join(" ") },
    figure: fill({ vi: "{v}", en: "{v}" }, { v: total }), figureLabel: ASK.waitLabel, target, source, assumed,
    numbers: { usd: usdSum, items, hours: waitHours, naItems, topUsd: top.usd, topHours: top.hours },
  };
}
