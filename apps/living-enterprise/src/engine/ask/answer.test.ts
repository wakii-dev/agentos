/**
 * Answers in Demo Mode against the real script (R-19): each number the answer shows equals the value of the
 * signal layer or src/domain, computed here independently, and appears in the text in both languages; the
 * same inputs give the same answer; an unknown question has no target and three suggestions.
 * Fixture: the hero mission `m_today` at 60 s (Finance holds the 2,000-invoice queue, R-27) and `m_finance`
 * after its failure.
 */
import { beforeEach, describe, expect, it } from "vitest";
import { DEPARTMENT_IDS, type AskIntent } from "@/domain/types";
import { useStore } from "@/engine/store";
import { selectFeed } from "@/engine/feed";
import { signalsOf, waitsOf } from "@/engine/signals";
import { detectRisks } from "@/domain/forecast";
import { delayRateOf, groupDelayUsd, MS_PER_HOUR } from "@/domain/delay";
import { workforceKpis } from "@/domain/economics";
import { DEMO_BACKLOG, scriptedInputsOf } from "@/demo/backlog";
import { demoDayCountersAt } from "@/demo/day";
import { findFailure } from "@/ui/collab/insights";
import { computeWorkforce } from "@/ui/economy/useWorkforceEconomy";
import { ASK_INTENTS, CATALOG } from "./catalog";
import { answerQuestion, askAnswerOf, sampleQuestion } from "./answer";
import { askContextOf } from "./session";
import { watchContextOf, watchOf } from "@/engine/watch";
import { num, usd } from "./format";

function at(missionId: string, tMs: number) {
  const s0 = useStore.getState();
  s0.setMode("demo");
  s0.selectMission(missionId);
  s0.seek(tMs);
  const s = useStore.getState();
  const feed = selectFeed(s);
  const ctx = askContextOf(s);
  const askIt = (intent: AskIntent, lang: "vi" | "en" = "vi") => answerQuestion(sampleQuestion(intent, s.workers)[lang], feed, s.workers, feed.asOf, ctx);
  return { s, feed, ctx, now: feed.asOf, ask: askIt };
}

/** The text says this number, in this language's digits. */
const says = (text: { vi: string; en: string }, n: number, digits = 0) => {
  const m = num(n, digits);
  expect(text.vi).toContain(m.vi);
  expect(text.en).toContain(m.en);
};

beforeEach(() => { useStore.getState().setMode("demo"); });

describe("Demo answers equal the signal layer and src/domain", () => {
  it("sla-risk: exactly Finance, with the evidence of detectRisks", () => {
    const { s, feed, now, ask } = at("m_today", 60_000);
    const targets = Object.fromEntries(DEMO_BACKLOG.flatMap((f) => (f.slaTarget.value ? [[f.groupId, f.slaTarget.value]] : [])));
    const ctx = watchContextOf(feed, s.workers);
    expect(ctx.scriptedTargets).toEqual(targets);
    const risks = detectRisks(signalsOf(feed, s.workers, now), targets, now, ctx.sla);
    expect(risks.map((r) => r.groupId)).toEqual(["finance"]);
    const e = risks[0];
    const a = ask("sla-risk");
    expect(a.kind).toBe("sla-risk");
    expect(a.target).toEqual({ kind: "department", id: "finance" });
    expect(a.numbers).toMatchObject({ risks: 1, backlog: e.backlog, throughputPerHour: e.throughputPerHour, arrivalsPerHour: e.arrivalsPerHour, breachAt: e.breachAt, extraWorkers: e.extraWorkers });
    expect(e.extraWorkers).toBe(2);
    says(a.text, e.backlog);
    says(a.text, e.throughputPerHour);
    expect(a.text.vi).toContain("Cần thêm 2 nhân viên số");
    expect(a.text.vi).toContain("hoá đơn");
    expect(a.provenance).toBe("simulated");
  });

  it.each([0, 60_000, 300_000, 700_000])("sla-risk and the proposal card read one SLA context: same department, same numbers (t = %i ms)", (t) => {
    const { s, feed, ask } = at("m_today", t);
    const [p] = watchOf(feed, s.workers, watchContextOf(feed, s.workers)).proposals;
    const a = ask("sla-risk");
    expect(a.target).toEqual({ kind: "department", id: p.groupId });
    expect(a.numbers).toMatchObject({
      backlog: p.evidence.backlog, throughputPerHour: p.evidence.throughputPerHour, arrivalsPerHour: p.evidence.arrivalsPerHour,
      breachAt: p.evidence.breachAt, extraWorkers: p.evidence.approvalBottleneck ? null : p.evidence.extraWorkers, donorWorkers: p.evidence.donor?.workers ?? null,
    });
    expect(a.text.vi).toContain(p.unit!.vi);
  });

  it("busiest: the department with the largest wip + queue, with its overload", () => {
    const { s, feed, now, ask } = at("m_today", 60_000);
    const sig = signalsOf(feed, s.workers, now);
    const best = DEPARTMENT_IDS.map((id) => sig[id]).filter(Boolean).reduce((a, b) => (b.wip + b.queue > a.wip + a.queue ? b : a));
    const a = ask("busiest");
    expect(a.target).toEqual({ kind: "department", id: best.groupId });
    expect(a.numbers).toEqual({ total: best.wip + best.queue, wip: best.wip, queue: best.queue, capacity: best.capacity, overload: best.overload });
    says(a.text, best.queue);
    says(a.text, best.capacity);
  });

  it("waiting-cost: Σ groupDelayUsd over every department, the scripted rates, the department with most hours", () => {
    const { s, feed, now, ask } = at("m_today", 60_000);
    const sig = signalsOf(feed, s.workers, now);
    let total = 0, items = 0, top: { id: string; h: number } | null = null;
    for (const id of DEPARTMENT_IDS) {
      const g = sig[id];
      if (!g || g.waiting === 0) continue;
      const hours = g.waits.map((w) => w.waitMs / MS_PER_HOUR);
      const d = groupDelayUsd([...hours, ...Array<null>(g.waiting - g.waits.length).fill(null)], delayRateOf(feed, id, scriptedInputsOf(id)?.delayRatePerHourUsd ?? null).ratePerHourUsd);
      total += d.usd ?? 0; items += d.count;
      const h = hours.reduce((x, y) => x + y, 0);
      if (!top || h > top.h) top = { id, h };
    }
    const a = ask("waiting-cost");
    expect(a.numbers.usd).toBeCloseTo(total, 9);
    expect(a.numbers.items).toBe(items);
    expect(a.target).toEqual({ kind: "department", id: top?.id });
    expect(a.text.vi).toContain(usd(total).vi);
    expect(a.text.vi).toContain("bước kiểm soát");
  });

  it("longest-approval: the earliest approval wait; the camera goes to the approver (by role, never a name)", () => {
    const { s, feed, now, ask } = at("m_today", 60_000);
    const first = waitsOf(feed, now).filter((w) => w.kind === "approval")[0];
    const item = feed.items.find((it) => it.id === first.itemId)!;
    const a = ask("longest-approval");
    expect(a.numbers.waitMs).toBe(first.waitMs);
    expect(a.target).toEqual({ kind: "worker", id: item.approverId });
    const role = s.humans.find((h) => h.id === item.approverId)!.role;
    expect(a.text.vi).toContain(role.vi);
    expect(a.text.en).toContain(role.en);
    expect(a.text.vi).toContain("bước kiểm soát");
  });

  it("done-today and hours-saved: the R-20 day counters at the script's clock", () => {
    const { now, ask } = at("m_today", 60_000);
    const c = demoDayCountersAt(now);
    const done = ask("done-today");
    expect(done.numbers.tasks).toBe(c.tasks);
    says(done.text, c.tasks as number);
    const hours = ask("hours-saved");
    expect(hours.numbers).toEqual({ hours: c.hours, usd: c.usd });
    says(hours.text, c.hours as number, 1);
    expect(hours.text.vi).toContain(usd(c.usd as number).vi);
  });

  it("cost: the workforce KPIs of the reporting period (USD)", () => {
    const { s, ask } = at("m_today", 60_000);
    const k = workforceKpis(computeWorkforce(s.workers).map((r) => r.econ), 0);
    const a = ask("cost");
    expect(a.numbers).toEqual({ totalCostUsd: k.totalCostUsd, llmCostUsd: k.llmCostUsd, workers: k.totalWorkers });
    expect(a.figure).toEqual(usd(k.totalCostUsd));
    says(a.text, k.totalWorkers);
  });

  it("failures: the failed step, its worker, and the reason from the script", () => {
    const { s, ask } = at("m_finance", 560_000);
    const cause = findFailure(s.missions.find((m) => m.id === "m_finance")!)!;
    const a = ask("failures");
    expect(a.numbers.count).toBe(1);
    expect(a.target).toEqual({ kind: "worker", id: cause.workerId });
    expect(a.text.vi).toContain(cause.error.vi);
    expect(a.text.en).toContain(cause.error.en);
  });

  it("slow: elapsed over the median of done work of the same process", () => {
    const { ask } = at("m_finance", 560_000);
    const a = ask("slow");
    expect(a.numbers.ratio).toBeCloseTo((a.numbers.elapsedMs as number) / (a.numbers.medianMs as number), 12);
    expect(a.target?.kind).toBe("worker");
  });

  it("worker-status: the named worker, its state and its work", () => {
    const { s, ask } = at("m_today", 60_000);
    const a = ask("worker-status");
    const w = s.workers[0];
    expect(a.target).toEqual({ kind: "worker", id: w.id });
    expect(a.text.vi).toContain(w.name);
  });
});

describe("every intent", () => {
  it.each(ASK_INTENTS)("%s: same inputs, same answer; both languages; source, time and two follow-ups", (intent) => {
    const { ask, feed } = at("m_today", 60_000);
    const a = ask(intent);
    expect(ask(intent)).toEqual(a);
    expect(ask(intent, "en")).toEqual(a);
    expect(a.kind).toBe(intent);
    expect(a.text.vi && a.text.en).toBeTruthy();
    expect(a.text.vi).not.toBe(a.text.en);
    expect(a.source).not.toBeNull();
    expect(a.asOf).toBe(feed.asOf);
    expect(a.target).not.toBeNull();
    expect(a.suggestions).toHaveLength(2);
    expect(a.suggestions.map((m) => m.vi)).toEqual(CATALOG[intent].follow.map((f) => sampleQuestion(f, useStore.getState().workers).vi));
    expect(askAnswerOf(a)).toBe(a);
  });
});

describe("not understood", () => {
  it("no target, the camera stays: three suggestions", () => {
    const { s, feed, ctx } = at("m_today", 60_000);
    const a = answerQuestion("Thời tiết Sài Gòn thế nào?", feed, s.workers, feed.asOf, ctx);
    expect(a.kind).toBe("unknown");
    expect(a.target).toBeNull();
    expect(a.text.vi).toMatch(/^Chưa trả lời được câu này/);
    expect(a.suggestions).toHaveLength(3);
    expect(a.figure).toBeNull();
  });
});
