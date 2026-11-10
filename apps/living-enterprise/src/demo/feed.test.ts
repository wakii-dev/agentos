/**
 * Demo Mode's WorkFeed (demo/feed.ts, T-12, spec R-28): what each mission step, background handoff, desk
 * work, lobby visit and queue becomes, on the script's clock.
 */
import { describe, expect, it } from "vitest";
import type { Actor, MissionSnapshot, WorkFeed } from "@/domain/types";
import { projectMission } from "@/engine/projection";
import { AMBIENT_LINK_MS } from "@/engine/ambient";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "./missions";
import { DEMO_WORKERS, DEMO_WORKER_BY_ID } from "./workers";
import { DEMO_HUMANS, DEMO_HUMAN_BY_ID } from "./humans";
import { DEMO_BACKLOG, DEMO_HISTORY_MS, flowItemsAt, scriptedInputsOf } from "./backlog";
import { lobbyVisitsOf } from "./lobby";
import { demoFeedAt } from "./feed";
import { signalsOf } from "@/engine/signals";
import { detectRisks, slaTargetsOf, type SlaContext } from "@/domain/forecast";

const actors: Actor[] = [...DEMO_WORKERS, ...DEMO_HUMANS];
const today = DEMO_MISSION_BY_ID.m_today;
const finance = DEMO_MISSION_BY_ID.m_finance;
const snap = (missionId: string, tMs: number, ambient = true): MissionSnapshot => projectMission(DEMO_MISSION_BY_ID[missionId], actors, tMs, { ambient });
const at = (missionId: string, tMs: number, ambient = true): WorkFeed => demoFeedAt(snap(missionId, tMs, ambient));
const item = (feed: WorkFeed, id: string) => feed.items.find((i) => i.id === id);

describe("demoFeedAt", () => {
  it("is empty, with nothing read, for a mission the script does not know", () => {
    const feed = demoFeedAt({ ...snap("m_today", 0), missionId: "m_nope" });
    expect(feed).toMatchObject({ mode: "demo", asOf: 0, items: [], historyFrom: null, assumptions: null });
  });

  it("reads the script's clock, keeps the last 30 minutes, misses nothing and never carries the assumption table", () => {
    const feed = at("m_today", 90_000);
    expect(feed.mode).toBe("demo");
    expect(feed.asOf).toBe(Date.parse(today.startedAt) + 90_000);
    expect(feed.historyFrom).toBe(feed.asOf - DEMO_HISTORY_MS);
    expect(feed.missing.size).toBe(0);
    expect(feed.assumptions).toBeNull();
  });

  it("is deterministic: the same snapshot gives the same feed", () => {
    expect(at("m_today", 333_000)).toEqual(at("m_today", 333_000));
  });

  it("lists no mission step before the mission starts, but the day's queues are already there", () => {
    const feed = at("m_today", 0);
    expect(feed.items.some((i) => i.id.startsWith("m_today:"))).toBe(false);
    expect(feed.items.filter((i) => i.groupId === "finance" && i.status === "queued")).toHaveLength(2_000);
  });

  it("maps each step once handed over: queued, running, awaiting approval → waiting (since the request, approver by role), succeeded → done", () => {
    const t0 = Date.parse(today.startedAt);
    const feed = at("m_today", 100_000);
    expect(item(feed, "m_today:plan")).toMatchObject({ status: "done", startedAt: t0 + 3_000, finishedAt: t0 + 52_000, createdAt: t0 + 1_000 });
    expect(item(feed, "m_today:export")).toMatchObject({
      status: "waiting_approval", waitingSince: t0 + 90_000, approverId: "h_ops_director", approverRole: DEMO_HUMAN_BY_ID.h_ops_director.role,
      workerIds: ["w_export"], groupId: "business_ops", workflowId: "m_today",
    });
    expect(item(feed, "m_today:orders")).toBeUndefined(); // not handed over yet: nobody's work
    expect(item(at("m_today", 196_000), "m_today:orders")).toMatchObject({ status: "queued", createdAt: t0 + 194_000, startedAt: null, finishedAt: null, waitingSince: null });
    const running = at("m_today", 200_000);
    expect(item(running, "m_today:orders")).toMatchObject({ status: "running", startedAt: t0 + 198_000 });
    expect(item(running, "m_today:export")).toMatchObject({ status: "done", waitingSince: null });
    expect(item(running, "m_today:export")!.approverId).toBeUndefined();
  });

  it("puts every step on its worker's department", () => {
    for (const i of at("m_today", 400_000).items.filter((x) => x.id.startsWith("m_today:"))) {
      expect(i.groupId).toBe(DEMO_WORKER_BY_ID[i.workerIds[0]].department);
    }
  });

  it("maps a failed step to failed, at the moment it failed", () => {
    const t0 = Date.parse(finance.startedAt);
    expect(item(at("m_finance", 600_000), "m_finance:settle")).toMatchObject({ status: "failed", finishedAt: t0 + 522_000 });
  });

  it("lists every background handoff and every worker at background desk work as ambient, never as a mission step", () => {
    const s = snap("m_today", 300_000);
    const feed = demoFeedAt(s);
    const ambientLinks = s.links.filter((l) => l.ambient);
    expect(ambientLinks.length).toBeGreaterThan(0);
    for (const l of ambientLinks) {
      expect(item(feed, l.stepId)).toMatchObject({ ambient: true, status: "running", workerIds: [l.from, l.to], startedAt: feed.asOf - l.progress * AMBIENT_LINK_MS });
    }
    const desk = (s.ambientWorkerIds ?? []).filter((id) => s.workerStates[id] === "WORKING" && !ambientLinks.some((l) => l.from === id || l.to === id));
    expect(desk.length).toBeGreaterThan(0);
    for (const id of desk) expect(item(feed, `ambient:desk:${id}`)).toMatchObject({ ambient: true, workerIds: [id], startedAt: null });
    expect(feed.items.filter((i) => i.ambient && !i.id.startsWith("lobby:")).length).toBe(ambientLinks.length + desk.length);
  });

  it("has no background item when the snapshot has no background work", () => {
    expect(at("m_today", 300_000, false).items.some((i) => i.id.startsWith("ambient:"))).toBe(false);
  });

  it("traces every handoff on the floor to an item (R-22): a mission step or the background handoff itself", () => {
    for (const t of [60_000, 200_000, 400_000, 655_000]) {
      const s = snap("m_today", t);
      const feed = demoFeedAt(s);
      for (const l of s.links) expect(item(feed, l.ambient ? l.stepId : `m_today:${l.stepId}`), `${l.stepId} @${t}`).toBeDefined();
    }
  });

  it("lists each lobby visit while the visitor is on the floor, then as done", () => {
    const v = lobbyVisitsOf(today)[0];
    const t0 = Date.parse(today.startedAt);
    expect(item(at("m_today", v.tEnter - 1), v.id)).toBeUndefined();
    expect(item(at("m_today", v.tEnter + 1), v.id)).toMatchObject({ status: "running", ambient: true, groupId: v.groupId, workerIds: [v.workerId], startedAt: t0 + v.tEnter });
    expect(item(at("m_today", v.tOut + 1), v.id)).toMatchObject({ status: "done", finishedAt: t0 + v.tOut });
  });

  it("carries the day's queues as they stand at the clock", () => {
    const feed = at("m_today", 300_000);
    const queues = flowItemsAt(feed.asOf);
    expect(feed.items.slice(feed.items.length - queues.length)).toEqual(queues);
  });

  it("gives every item a known status and unique id", () => {
    for (const [m, t] of [["m_today", 120_000], ["m_incident", 140_000], ["m_hr", 400_000], ["m_vaccine", 360_000]] as const) {
      const feed = at(m, t);
      expect(new Set(feed.items.map((i) => i.id)).size, m).toBe(feed.items.length);
    }
  });
});

describe("R-27 through the one signal layer: Accounting's 2 000 invoices give exactly one proposal", () => {
  const ctx: SlaContext = {
    mode: "demo",
    inputs: Object.fromEntries(DEMO_BACKLOG.map((f) => {
      const inp = scriptedInputsOf(f.groupId)!;
      const skillTypes = [...new Set(DEMO_WORKERS.filter((w) => w.department === f.groupId).flatMap((w) => w.skillTypes))];
      return [f.groupId, { c0: inp.perWorkerPerHour, q: inp.approvalShare, A: inp.approvalsPerHour, skillTypes }];
    })),
  };
  const scripted = Object.fromEntries(DEMO_BACKLOG.flatMap((f) => (f.slaTarget.value ? [[f.groupId, f.slaTarget.value]] : [])));

  it.each(Array.from({ length: 76 }, (_, i) => i * 10_000))("during the hero mission m_today (t = %i ms): exactly one risk, Finance, 2 more digital workers, not blocked at approval", (t) => {
    const feed = at("m_today", t);
    const signals = signalsOf(feed, DEMO_WORKERS, feed.asOf);
    const risks = detectRisks(signals, slaTargetsOf(feed, scripted), feed.asOf, ctx);
    expect(risks.map((r) => r.groupId)).toEqual(["finance"]);
    expect(risks[0]).toMatchObject({ slaTarget: "17:30", extraWorkers: 2, approvalBottleneck: false, provenance: "simulated" });
    if (t === 0) expect(risks[0].backlog).toBe(2_000);
  });

  it("raises no risk before the supplier batch lands", () => {
    const feed = at("m_hr", 100_000);
    expect(detectRisks(signalsOf(feed, DEMO_WORKERS, feed.asOf), scripted, feed.asOf, ctx)).toEqual([]);
  });

  it("anywhere else in the day, any other risk is the approver's bottleneck, never a case for more digital workers", () => {
    let others = 0;
    for (const m of DEMO_MISSIONS) {
      for (let t = 0; t <= m.durationMs; t += 10_000) {
        const feed = at(m.id, t);
        for (const r of detectRisks(signalsOf(feed, DEMO_WORKERS, feed.asOf), scripted, feed.asOf, ctx)) {
          if (r.groupId === "finance") { expect(r.approvalBottleneck, `${m.id}@${t}`).toBe(false); continue; }
          others++;
          expect(r.approvalBottleneck, `${m.id}@${t} ${r.groupId}`).toBe(true);
        }
      }
    }
    // Mission C hands HR three steps in ten minutes against an approver at 12 per hour: a real, approval-bound signal.
    expect(others).toBeGreaterThan(0);
  });
});
