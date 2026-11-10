// @vitest-environment node
/**
 * A digital worker's character (owner 2026-11-08), as pure rules: what it shows comes only from its real state and
 * its own beats in the mission (a step finished, work handed over, approval asked, a failure), and at most three
 * prominent reactions play on screen at once.
 */
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { WORKER_STATES, type WorkerState } from "@/domain/types";
import { beatsOf, cueAt, MAX_PROMINENT, NO_CUE, pickProminent, PROMINENT, REACT_S, SCRATCH_S, type Beat } from "./figureProfile";

const MS = 1000;
const beat = (t: number, kind: Beat["kind"], other: string | null = null): Beat => ({ t, kind, other });

describe("cueAt: never says what is not so", () => {
  it("a finished step gives a small cheer and a smile, for about a second, then nothing", () => {
    const b = [beat(10_000, "finish")];
    const c = cueAt(b, "COMPLETED", 10_400, MS);
    expect([c.reaction, c.face]).toEqual(["cheer", "smile"]);
    expect(cueAt(b, "COMPLETED", 10_000 + REACT_S * MS + 1, MS).reaction).toBeNull();
  });

  it("a handover waves to the receiver", () => {
    const c = cueAt([beat(5_000, "handover", "w_next")], "WORKING", 5_300, MS);
    expect([c.reaction, c.towards]).toEqual(["wave", "w_next"]);
  });

  it("waiting for approval looks to the approver and waits for as long as the state lasts", () => {
    const b = [beat(2_000, "ask", "h_lead")];
    for (const t of [2_000, 60_000, 600_000]) {
      const c = cueAt(b, "WAITING_APPROVAL", t, MS);
      expect([c.reaction, c.towards, c.u], `${t}`).toEqual(["await", "h_lead", 1]);
    }
  });

  it("a failure scratches the head once, and only while failed", () => {
    const b = [beat(3_000, "fail")];
    expect(cueAt(b, "FAILED", 3_500, MS).reaction).toBe("scratch");
    expect(cueAt(b, "FAILED", 3_000 + SCRATCH_S * MS + 1, MS)).toEqual(NO_CUE);
  });

  it("the state comes first: a cue never contradicts it, whatever the beats", () => {
    const all = [beat(1_000, "finish"), beat(1_000, "handover", "x"), beat(1_000, "fail"), beat(1_000, "ask", "h")];
    const allowed: Record<WorkerState, (string | null)[]> = {
      OFFLINE: [null], FAILED: ["scratch", null], WAITING_APPROVAL: ["await"],
      IDLE: ["cheer", "wave", null], WORKING: ["cheer", "wave", null], COLLABORATING: ["cheer", "wave", null], COMPLETED: ["cheer", "wave", null],
    };
    for (const st of WORKER_STATES) for (const t of [1_000, 1_500, 30_000]) expect(allowed[st], `${st} at ${t}`).toContain(cueAt(all, st, t, MS).reaction);
    expect(cueAt(all, "OFFLINE", 1_200, MS)).toEqual(NO_CUE);
  });

  it("is pure: the same mission, time and state always give the same cue; beats come from the mission's own events", () => {
    const m = DEMO_MISSIONS[0];
    const beats = beatsOf(m);
    expect(beatsOf(m)).toBe(beats);
    const [id, list] = [...beats.entries()].find(([, l]) => l.some((b) => b.kind === "finish"))!;
    const t = list.find((b) => b.kind === "finish")!.t + 200;
    expect(cueAt(list, "WORKING", t, MS)).toEqual(cueAt(beatsOf(m).get(id)!, "WORKING", t, MS));
    const steps = new Set(m.steps.filter((s) => s.workerId === id).map((s) => s.id));
    const completed = m.events.filter((e) => e.type === "step.completed" && steps.has(e.stepId)).length;
    expect(list.filter((b) => b.kind === "finish")).toHaveLength(completed);
  });
});

describe("pickProminent: at most three at once", () => {
  const bids = Array.from({ length: 9 }, (_, i) => ({ id: `w${i}`, relevant: i === 7, dist: 10 + i }));

  it("never grants more than MAX_PROMINENT (3), and only to bidders", () => {
    expect(MAX_PROMINENT).toBe(3);
    const got = pickProminent(bids, new Set());
    expect(got.size).toBe(3);
    for (const id of got) expect(bids.map((b) => b.id)).toContain(id);
    expect(pickProminent([], new Set()).size).toBe(0);
  });

  it("puts the story first, then whoever is already playing, then the nearest", () => {
    expect([...pickProminent(bids, new Set(["w5"]))].sort()).toEqual(["w0", "w5", "w7"]);
  });

  it("counts only the arm gestures: waiting is a turn of the head, not a slot", () => {
    expect([...PROMINENT].sort()).toEqual(["cheer", "scratch", "wave"]);
  });
});
