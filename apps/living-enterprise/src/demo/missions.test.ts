import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import type { Message } from "@/i18n";
import type { Mission, MissionEvent } from "@/domain/types";
import { MODEL_PRICING, tokenCostUsd } from "@/domain/pricing";
import { findBottleneck, findFailure } from "@/ui/collab/insights";
import { COMPANY } from "./company";
import { DEMO_HUMANS, DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID, MISSION_TEMPLATES } from "./missions";
import { DEMO_WORKER_BY_ID } from "./workers";

const MIN = 60_000;
const BANNED_COPY = /\b(agent|archetype)s?\b/i; // naming-ignore: this regex IS the banned-copy check
/** Systems the snapshot does not show: naming one would assert an integration nobody confirmed. */
const UNCONFIRMED_SYSTEM = /\b(ERP|CRM|SAP|Prometheus|Zalo|TikTok|Google|Meta|Slack|Salesforce)\b/;
const HERO_PROMPT_VI = "Hãy phân tích tình hình xử lý công việc hôm nay và tổng hợp những vấn đề cần tôi quyết định.";
/** The one execution that truly fails, and the one with the visible bottleneck. */
const STOPPED = "m_finance";
const BOTTLENECK = "m_hr";

const isHuman = (id: string) => id in DEMO_HUMAN_BY_ID;

function messagesOf(m: Mission): Message[] {
  const out: Message[] = [m.title, m.prompt, m.summary, ...m.steps.map((s) => s.name)];
  for (const ev of m.events) {
    if ("label" in ev) out.push(ev.label);
    if ("text" in ev) out.push(ev.text);
    if ("title" in ev) out.push(ev.title);
    if ("error" in ev) out.push(ev.error);
    if ("outcome" in ev) out.push(ev.outcome);
  }
  return out;
}
const ofType = <T extends MissionEvent["type"]>(m: Mission, type: T) =>
  m.events.filter((e): e is Extract<MissionEvent, { type: T }> => e.type === type);

/** Which steps run in the script: all of them, except in the stopped execution. */
function expectedRun(m: Mission): { started: string[]; completed: string[]; pending: string[] } {
  const ids = m.steps.map((s) => s.id);
  if (m.id !== STOPPED) return { started: ids, completed: ids, pending: [] };
  return { started: ids.slice(0, -1), completed: ids.slice(0, -2), pending: ids.slice(-1) };
}

/** A published figure in any spelling: 2741, 2 741, 2.741, 2,741. */
function figurePattern(n: number): RegExp {
  const d = String(n);
  const body = d.length > 3 ? `${d.slice(0, -3)}[\\s.,_]?${d.slice(-3)}` : d;
  return new RegExp(`(?<![\\d.,])${body}(?!\\d)`);
}

describe("DEMO_MISSIONS content", () => {
  it("opens with the hero, then one mission per department, with matching templates", () => {
    expect(DEMO_MISSIONS.map((m) => m.id)).toEqual(["m_today", "m_incident", "m_finance", "m_hr", "m_vaccine"]);
    expect(DEMO_MISSIONS.map((m) => m.department)).toEqual(["executive", "it_ops", "finance", "hr", "business_ops"]);
    expect(MISSION_TEMPLATES.map((t) => t.id)).toEqual(DEMO_MISSIONS.map((m) => m.id));
    MISSION_TEMPLATES.forEach((t, i) => expect(t.prompt).toEqual(DEMO_MISSIONS[i].prompt));
    for (const m of DEMO_MISSIONS) expect(DEMO_MISSION_BY_ID[m.id]).toBe(m);
  });

  describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("%s", (_id, m) => {
    it("has 6–8 steps forming a DAG over known digital workers", () => {
      expect(m.steps.length).toBeGreaterThanOrEqual(6);
      expect(m.steps.length).toBeLessThanOrEqual(8);
      const seen = new Set<string>();
      for (const s of m.steps) {
        expect(DEMO_WORKER_BY_ID[s.workerId]).toBeDefined();
        expect(DEMO_WORKER_BY_ID[s.workerId].baseState).not.toBe("OFFLINE");
        expect(seen.has(s.id)).toBe(false);
        for (const dep of s.inputs) expect(seen.has(dep)).toBe(true); // inputs come from earlier steps only
        seen.add(s.id);
      }
      expect(m.steps[0].inputs).toEqual([]);
      expect(m.steps.slice(1).every((s) => s.inputs.length > 0)).toBe(true);
      expect(m.steps[0].workerId).toBe("w_coordinator");
    });

    it("has exactly one gate: a worker that can ask, decided by a named human role", () => {
      const gated = m.steps.filter((s) => s.requiresApproval);
      expect(gated).toHaveLength(1);
      const req = ofType(m, "approval.requested");
      const dec = ofType(m, "approval.decided");
      expect(req).toHaveLength(1);
      expect(dec).toHaveLength(1);
      expect(req[0].stepId).toBe(gated[0].id);
      expect(dec[0].stepId).toBe(gated[0].id);
      expect(dec[0].decision).toBe("approved");
      expect(DEMO_WORKER_BY_ID[gated[0].workerId].skillTypes).toContain("approval");
      const approver = DEMO_HUMAN_BY_ID[req[0].approverId as string];
      expect(approver).toBeDefined();
      expect(dec[0].by).toBe(approver.role.vi);
      const wait = dec[0].t - req[0].t;
      if (m.id === BOTTLENECK) {
        expect(wait).toBeGreaterThanOrEqual(150_000);
      } else {
        expect(wait).toBeGreaterThanOrEqual(60_000);
        expect(wait).toBeLessThanOrEqual(100_000);
      }
    });

    it("runs its steps in order, each once; a step that never ran stays silent", () => {
      const started = ofType(m, "step.started");
      const completed = ofType(m, "step.completed");
      const plan = expectedRun(m);
      expect(started.map((e) => e.stepId)).toEqual(plan.started);
      expect(completed.map((e) => e.stepId)).toEqual(plan.completed);
      plan.completed.forEach((id, i) => {
        const st = started.find((e) => e.stepId === id)!;
        const en = completed.find((e) => e.stepId === id)!;
        expect(en.t).toBeGreaterThan(st.t);
        if (i > 0) expect(st.t).toBeGreaterThanOrEqual(completed.find((e) => e.stepId === plan.completed[i - 1])!.t);
      });
      for (const id of plan.pending) expect(m.events.filter((e) => "stepId" in e && e.stepId === id)).toEqual([]);
    });

    it("hands work between digital workers a few seconds before each step, from an input step's worker", () => {
      const between = ofType(m, "handoff").filter((h) => !isHuman(h.from) && !isHuman(h.to));
      expect(between).toHaveLength(expectedRun(m).started.length - 1);
      for (const h of between) {
        const step = m.steps.find((s) => s.id === h.stepId)!;
        const start = ofType(m, "step.started").find((e) => e.stepId === h.stepId)!;
        expect(h.to).toBe(step.workerId);
        expect(h.from).not.toBe(h.to);
        expect(step.inputs.map((d) => m.steps.find((s) => s.id === d)!.workerId)).toContain(h.from);
        expect(start.t - h.t).toBeGreaterThan(0);
        expect(start.t - h.t).toBeLessThanOrEqual(10_000);
      }
    });

    it("has a person open the request and a digital worker hand the result back to a person", () => {
      const all = ofType(m, "handoff");
      const opening = all.filter((h) => isHuman(h.from));
      expect(opening).toHaveLength(1);
      expect(all[0]).toBe(opening[0]);
      expect(opening[0].to).toBe("w_coordinator");
      expect(opening[0].stepId).toBe(m.steps[0].id);
      expect(opening[0].t).toBeLessThan(ofType(m, "step.started")[0].t);

      const back = all.filter((h) => isHuman(h.to));
      expect(back.length).toBeGreaterThanOrEqual(1);
      for (const h of back) {
        expect(h.from).toBe(m.steps.find((s) => s.id === h.stepId)!.workerId);
        expect(h.t).toBeGreaterThan(ofType(m, "step.started").find((e) => e.stepId === h.stepId)!.t);
        const done = ofType(m, "step.completed").find((e) => e.stepId === h.stepId);
        if (done) expect(h.t).toBeLessThanOrEqual(done.t); // handed over before the glow, not after
      }
    });

    it("writes every handoff as something a colleague would say: short, a full sentence", () => {
      for (const h of ofType(m, "handoff")) {
        for (const text of [h.label.vi, h.label.en]) {
          expect(text.length, text).toBeLessThanOrEqual(44);
          expect(text, text).toMatch(/[.?!]$/);
          expect(text, text).not.toMatch(/[→:]/);
        }
      }
    });

    it("AI steps that ran carry 2–4 token events on the self-hosted model; automation steps carry none", () => {
      const run = new Set(expectedRun(m).started);
      for (const s of m.steps) {
        const w = DEMO_WORKER_BY_ID[s.workerId];
        const toks = ofType(m, "tokens").filter((e) => e.stepId === s.id);
        const outs = ofType(m, "output").filter((e) => e.stepId === s.id);
        if (!run.has(s.id)) {
          expect(toks).toHaveLength(0);
          expect(outs).toHaveLength(0);
        } else if (w.kind === "ai") {
          expect(toks.length).toBeGreaterThanOrEqual(2);
          expect(toks.length).toBeLessThanOrEqual(4);
          for (const tk of toks) {
            expect(tk.model).toBe(w.model);
            expect(MODEL_PRICING[tk.model].kind).toBe("self-hosted");
            expect(tokenCostUsd(tk.model, tk.usage)).toBe(0);
            expect(tk.usage.cached).toBeLessThanOrEqual(tk.usage.input);
            expect(tk.usage.input).toBeGreaterThan(0);
            expect(tk.usage.output).toBeGreaterThan(0);
            expect(tk.latencyMs).toBeGreaterThan(0);
            expect(tk.usage.reasoning).toBeUndefined();
          }
          expect(outs.length).toBeGreaterThanOrEqual(1);
        } else {
          expect(toks).toHaveLength(0);
          expect(outs.length).toBeGreaterThanOrEqual(1);
        }
      }
    });

    it("all copy is bilingual, non-empty and free of banned words and unconfirmed systems", () => {
      for (const msg of messagesOf(m)) {
        expect(msg.vi.trim().length).toBeGreaterThan(0);
        expect(msg.en.trim().length).toBeGreaterThan(0);
        for (const text of [msg.vi, msg.en]) {
          expect(text).not.toMatch(BANNED_COPY);
          expect(text).not.toMatch(UNCONFIRMED_SYSTEM);
        }
      }
    });

    it("labels itself DEMO and reuses no published company figure", () => {
      expect(m.summary.vi).toContain("(DEMO)");
      expect(m.summary.en).toContain("(DEMO)");
      const figures = [...Object.values(COMPANY.network), COMPANY.revenueNineMonthsBillionVnd].map(figurePattern);
      for (const msg of messagesOf(m)) {
        for (const re of figures) {
          expect(msg.vi, msg.vi).not.toMatch(re);
          expect(msg.en, msg.en).not.toMatch(re);
        }
      }
    });

    it("runs 8–13 minutes, starts with mission.started and ends with mission.completed, no silence over 100 s", () => {
      expect(m.durationMs).toBeGreaterThanOrEqual(8 * MIN);
      expect(m.durationMs).toBeLessThanOrEqual(13 * MIN);
      expect(m.events[0].type).toBe("mission.started");
      expect(m.events[0].t).toBeGreaterThan(0);
      expect(m.events[m.events.length - 1].type).toBe("mission.completed");
      expect(m.events[m.events.length - 1].t).toBeLessThanOrEqual(m.durationMs);
      expect(Number.isNaN(Date.parse(m.startedAt))).toBe(false);
      let maxGap = 0;
      for (let i = 1; i < m.events.length; i++) {
        expect(m.events[i].t).toBeGreaterThanOrEqual(m.events[i - 1].t);
        maxGap = Math.max(maxGap, m.events[i].t - m.events[i - 1].t);
      }
      expect(maxGap).toBeLessThanOrEqual(100_000);
      expect(m.events.length).toBeGreaterThanOrEqual(30);
    });

    it("economics fields are coherent", () => {
      expect(m.prompt.vi.length).toBeGreaterThan(20);
      expect(m.prompt.en.length).toBeGreaterThan(20);
      expect(m.valueSplit.savings + m.valueSplit.revenue).toBeCloseTo(1, 9);
      expect(m.valueSplit.savings).toBeGreaterThanOrEqual(0);
      expect(m.valueSplit.revenue).toBeGreaterThanOrEqual(0);
      expect(m.estimatedValueUsd).toBeGreaterThan(0);
      expect(m.manualEffortHours).toBeGreaterThan(m.humanEffortHours);
      expect(m.humanEffortHours).toBeGreaterThan(0);
      expect(m.infraCostUsd).toBeGreaterThan(0);
    });
  });

  it("the figure gate is not vacuous: it catches a figure in any spelling, and only that figure", () => {
    const re = figurePattern(COMPANY.network.longChauPharmacies);
    for (const hit of ["2741 nhà thuốc", "2 741 nhà thuốc", "2.741 nhà thuốc", "2,741 pharmacies"]) expect(hit).toMatch(re);
    for (const miss of ["12741", "2740", "INC-27410"]) expect(miss).not.toMatch(re);
  });

  it("the hero asks the owner's exact question and ends in concrete decisions for the executive", () => {
    const hero = DEMO_MISSIONS[0];
    expect(hero.prompt.vi).toBe(HERO_PROMPT_VI);
    expect(hero.prompt.en).not.toBe(hero.prompt.vi);
    expect(findFailure(hero)).toBeNull();

    const helpers = new Set(hero.steps.map((s) => s.workerId).filter((id) => id !== "w_coordinator"));
    expect(helpers.size).toBeGreaterThanOrEqual(5);
    const last = hero.steps[hero.steps.length - 1];
    expect(last.workerId).toBe("w_coordinator");
    expect(last.inputs.length).toBeGreaterThanOrEqual(3);

    const outs = ofType(hero, "output").filter((e) => e.stepId === last.id);
    const decisions = outs.filter((e) => /^Quyết định \d:/.test(e.text.vi));
    expect(decisions.map((e) => e.text.vi.slice(0, 13))).toEqual(["Quyết định 1:", "Quyết định 2:", "Quyết định 3:"]);
    for (const d of decisions) {
      expect(d.text.en).toMatch(/^Decision \d:/);
      expect(d.text.vi).toContain("?"); // a choice to make, not a statement
    }
    const back = ofType(hero, "handoff").filter((h) => isHuman(h.to));
    expect(back.map((h) => h.to)).toEqual([ofType(hero, "handoff")[0].from]); // back to whoever asked
    expect(ofType(hero, "handoff")[0].from).toBe("h_ops_director");
    expect(ofType(hero, "approval.requested")[0].approverId).toBe("h_ops_director");
    // Its gate is the export, and the person deciding is that worker's own supervisor.
    expect(DEMO_WORKER_BY_ID[hero.steps.find((s) => s.requiresApproval)!.workerId].supervisorId).toBe("h_ops_director");
  });

  it("mission A is the AMS chain on the real workers, with one failure that recovers", () => {
    const a = DEMO_MISSION_BY_ID.m_incident;
    expect(a.steps.map((s) => DEMO_WORKER_BY_ID[s.workerId].baseName ?? DEMO_WORKER_BY_ID[s.workerId].name)).toEqual([
      "An Điều Phối Ticket AMS", "An Truy Vết Thao Tác", "An Điều Tra Đơn Hàng Thanh Toán",
      "An Quản Trị Truy Cập Cấu Hình", "An Kiểm Tra Kênh Tích Hợp", "An Điều Phối Ticket AMS",
    ]);
    expect(ofType(a, "step.failed")).toHaveLength(1);
    expect(ofType(a, "step.retried")).toHaveLength(1);
    expect(ofType(a, "step.failed")[0].stepId).toBe("collect");
    expect(DEMO_WORKER_BY_ID[a.steps.find((s) => s.id === "collect")!.workerId].kind).toBe("automation");
    expect(findFailure(a)).toBeNull(); // it recovered, so the mission did not fail
    expect(ofType(a, "mission.completed")[0].outcome.vi).toMatch(/^Hoàn tất/);
  });

  it("mission B truly fails: a clear cause, no retry, the rest pending, and an outcome that says it stopped", () => {
    const b = DEMO_MISSION_BY_ID[STOPPED];
    const failed = ofType(b, "step.failed");
    expect(failed).toHaveLength(1);
    expect(ofType(b, "step.retried")).toHaveLength(0);
    const detect = DEMO_WORKER_BY_ID[b.steps.find((s) => s.id === "detect")!.workerId];
    expect(detect.baseName ?? detect.name).toBe("An Đối Soát Tài Chính");
    expect(findFailure(b)).toEqual({
      stepId: "settle", workerId: "w_incident", at: failed[0].t, error: failed[0].error, pending: [{ stepId: "reply", workerId: "w_coordinator" }],
    });
    expect(failed[0].error.vi).toMatch(/không còn khớp/);
    expect(failed[0].error.en).toMatch(/no longer matches/);
    const outcome = ofType(b, "mission.completed")[0].outcome;
    expect(outcome.vi).toMatch(/^Đã dừng/);
    expect(outcome.en).toMatch(/^Stopped/);
    expect(b.summary.vi).toMatch(/đã dừng/);
    expect(b.summary.en).toMatch(/stopped/);
  });

  it("only A and B ever fail", () => {
    for (const m of DEMO_MISSIONS) {
      if (m.id === "m_incident" || m.id === STOPPED) continue;
      expect(ofType(m, "step.failed")).toHaveLength(0);
      expect(ofType(m, "step.retried")).toHaveLength(0);
      expect(findFailure(m)).toBeNull();
    }
  });

  it("mission C has the visible bottleneck: its approval wait is the longest delay of any mission", () => {
    const c = DEMO_MISSION_BY_ID[BOTTLENECK];
    const b = findBottleneck(c);
    expect(b).toMatchObject({ kind: "approval", stepId: "contract", workerId: "w_legal" });
    expect(b!.durationMs).toBeGreaterThanOrEqual(150_000);
    for (const m of DEMO_MISSIONS) {
      if (m.id !== BOTTLENECK) expect(findBottleneck(m)!.durationMs).toBeLessThan(b!.durationMs);
    }
  });

  it("mission D says plainly that it is an illustrative scenario for a future capability", () => {
    const d = DEMO_MISSION_BY_ID.m_vaccine;
    expect(d.summary.vi).toMatch(/minh hoạ cho năng lực tương lai/);
    expect(d.summary.vi).toMatch(/chưa có nhân viên số nào phụ trách/);
    expect(d.summary.en).toMatch(/illustrative scenario for a future capability/i);
    expect(d.summary.en).toMatch(/no digital worker owns/);
    expect(d.title.vi).toMatch(/minh hoạ/);
    expect(d.title.en).toMatch(/illustrative/);
  });

  it("approval risks and deciding roles match the script", () => {
    expect(DEMO_MISSIONS.map((m) => ofType(m, "approval.requested")[0].risk)).toEqual(["low", "med", "high", "med", "high"]);
    expect(DEMO_MISSIONS.map((m) => ofType(m, "approval.decided")[0].by)).toEqual([
      "Giám đốc Vận hành", "Giám đốc Vận hành", "Giám đốc Tài chính", "Giám đốc Nhân sự", "Giám đốc Vận hành",
    ]);
  });

  it("hands results back to the worker's own supervisor where that is natural", () => {
    const ownSupervisor = DEMO_MISSIONS.flatMap((m) => ofType(m, "handoff"))
      .filter((h) => isHuman(h.to) && DEMO_WORKER_BY_ID[h.from].supervisorId === h.to)
      .map((h) => `${h.from} → ${h.to}`);
    expect(ownSupervisor).toEqual(expect.arrayContaining(["w_coordinator → h_ams_lead", "w_legal → h_labour"]));
  });

  it("the five department heads take part in the missions; the Stage 5 leads run the office's own work", () => {
    // Stage 5 added five leads (two AMS/IT, three store-side) whose pods do background work (src/engine/ambient.ts);
    // the five missions were deliberately left unchanged (owner brief: "Missions keep working").
    const seen = new Set<string>();
    for (const m of DEMO_MISSIONS) {
      for (const h of ofType(m, "handoff")) for (const id of [h.from, h.to]) if (isHuman(id)) seen.add(id);
      for (const a of ofType(m, "approval.requested")) seen.add(a.approverId as string);
    }
    expect([...seen].sort()).toEqual(["h_ams_lead", "h_cfo", "h_hr_director", "h_labour", "h_ops_director"]);
    for (const id of seen) expect(DEMO_HUMANS.some((h) => h.id === id), id).toBe(true);
  });

  it("mission scripts contain no randomness, wall clock, paid model, banned word or unconfirmed system (source-level gate)", () => {
    const dir = join(process.cwd(), "src", "demo", "missions");
    const files = readdirSync(dir).filter((f) => f.endsWith(".ts"));
    expect(files).toEqual(expect.arrayContaining(["_builder.ts", "index.ts", "missionToday.ts", "missionA.ts", "missionB.ts", "missionC.ts", "missionD.ts"]));
    for (const f of files) {
      const src = readFileSync(join(dir, f), "utf8");
      expect(src, f).not.toMatch(/Math\.random|Date\.now|new Date\(\)/);
      expect(src, f).not.toMatch(BANNED_COPY);
      expect(src, f).not.toMatch(UNCONFIRMED_SYSTEM);
      expect(src, f).not.toMatch(/SONNET|HAIKU|claude-/);
    }
  });
});
