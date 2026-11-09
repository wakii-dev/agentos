/**
 * The commission phase machine (Executive God Mode): what giving a mission sets, which moves are legal,
 * what leaves the commission, and how it ends.
 */
import { beforeEach, describe, expect, it } from "vitest";
import { canAdvanceCommission, COMMISSION_PHASES, IDLE_COMMISSION, useStore, type CommissionPhase } from "./store";

const store = () => useStore.getState();
const hero = () => store().missions[0];

function gated() {
  const m = store().missions.find((x) => x.events.some((e) => e.type === "approval.decided"));
  if (!m) throw new Error("test needs a mission with an approval gate");
  const ev = m.events.find((e) => e.type === "approval.decided");
  if (!ev || ev.type !== "approval.decided") throw new Error("no approval.decided event");
  return { m, ev };
}

function runToEnd() {
  for (let i = 0; i < 6000 && store().playback === "running"; i++) {
    const before = store().tMs;
    store().tick(250);
    if (store().tMs === before) break; // held at a gate
  }
}

beforeEach(() => {
  store().setPresentation({ active: false, scene: 0 });
  store().setMode("demo");
  store().selectMission(hero().id);
  store().setPanelOpen(true);
  store().setAutoPilot(true);
  store().closeCommandBar();
});

describe("canAdvanceCommission", () => {
  it("moves forward only, one or several phases, never back and never out of idle", () => {
    const order = COMMISSION_PHASES.filter((p) => p !== "idle");
    for (let i = 0; i < order.length; i++) {
      for (let j = 0; j < order.length; j++) expect(canAdvanceCommission(order[i], order[j])).toBe(j > i);
      expect(canAdvanceCommission("idle", order[i])).toBe(false);
      expect(canAdvanceCommission(order[i], "idle")).toBe(false);
    }
  });
});

describe("giveMission", () => {
  it("starts the mission as the executive: briefing, follow camera, panel closed, attract loop off", () => {
    const before = store().camera.seq;
    store().giveMission(hero().id, "  Hôm nay có việc gì cần tôi quyết định không?  ");
    const s = store();
    expect(s.playback).toBe("running");
    expect(s.tMs).toBe(0);
    expect(s.missionId).toBe(hero().id);
    expect(s.commission).toMatchObject({ phase: "briefing", prompt: "Hôm nay có việc gì cần tôi quyết định không?", workerIds: [] });
    expect(s.commission.startedAt).not.toBeNull();
    expect(s.camera.preset).toBe("follow-workflow");
    expect(s.camera.seq).toBe(before + 1);
    expect(s.panelOpen).toBe(false);
    expect(s.autoPilot).toBe(false);
    expect(s.commandBar.open).toBe(false);
    expect(s.approvalsGranted).toEqual([]);
  });
  it("fails loud on an unknown mission", () => {
    expect(() => store().giveMission("m_nope", "x")).toThrow(/unknown mission/);
  });
});

describe("the phase machine on the store", () => {
  it("advances forward only and summons workers once each, only while mobilising", () => {
    store().giveMission(hero().id, "x");
    store().summonWorker("w_export");
    expect(store().commission.workerIds).toEqual([]); // not yet mobilising
    store().advanceCommission("briefing");
    expect(store().commission.phase).toBe("briefing");
    store().advanceCommission("planning");
    store().advanceCommission("mobilizing");
    store().summonWorker("w_export");
    store().summonWorker("w_export");
    store().summonWorker("w_incident");
    expect(store().commission.workerIds).toEqual(["w_export", "w_incident"]);
    store().advanceCommission("briefing");
    expect(store().commission.phase).toBe("mobilizing"); // never back
    store().advanceCommission("running");
    expect(store().commission.phase).toBe("running");
    store().summonWorker("w_hrbp");
    expect(store().commission.workerIds).toEqual(["w_export", "w_incident"]);
  });
  it("does nothing while idle", () => {
    store().advanceCommission("planning");
    store().summonWorker("w_export");
    expect(store().commission).toEqual(IDLE_COMMISSION);
  });
  it("ends as done when the mission finishes under the executive, after the approval", () => {
    const { m, ev } = gated();
    store().giveMission(m.id, "x");
    store().advanceCommission("running");
    runToEnd();
    expect(store().commission.phase).toBe("running");
    expect(store().snapshot.pendingApprovalStepId).toBe(ev.stepId);
    store().grantApproval(ev.stepId);
    for (let guard = 0; guard < 20 && store().playback === "running"; guard++) {
      runToEnd();
      const p = store().snapshot.pendingApprovalStepId;
      if (p) store().grantApproval(p);
    }
    expect(store().playback).toBe("finished");
    expect(store().commission.phase).toBe("done");
  });
  it("a forward seek keeps the commission and ends it at the end; a seek back leaves it", () => {
    store().giveMission(hero().id, "x");
    store().advanceCommission("running");
    store().seek(10_000);
    expect(store().commission.phase).toBe("running");
    store().seek(hero().durationMs);
    expect(store().commission.phase).toBe("done");
    store().seek(5_000);
    expect(store().commission).toEqual(IDLE_COMMISSION);
  });
});

describe("what leaves the commission", () => {
  const leave: [string, () => void][] = [
    ["reset", () => store().reset()],
    ["selectMission", () => store().selectMission(store().missions[1].id)],
    ["startMission (not the executive's)", () => store().startMission()],
    ["the attract loop", () => { store().setAutoPilot(true); store().seek(hero().durationMs); store().setAutoPilot(true); store().autoAdvance(); }],
  ];
  for (const [name, act] of leave) {
    it(name, () => {
      store().giveMission(hero().id, "x");
      store().advanceCommission("running");
      act();
      expect(store().commission).toEqual(IDLE_COMMISSION);
    });
  }
  it("pause and resume keep it", () => {
    store().giveMission(hero().id, "x");
    store().pause();
    store().resume();
    expect(store().commission.phase).toBe("briefing");
  });
});

describe("the command bar", () => {
  it("opens with a draft and a new seq, opens bare for the selected scenario's words, and closes idempotently", () => {
    store().setAutoPilot(false);
    const seq = store().commandBar.seq;
    store().openCommandBar("hello");
    expect(store().commandBar).toEqual({ open: true, draft: "hello", seq: seq + 1, heldPlayback: null, face: "work" });
    store().openCommandBar();
    expect(store().commandBar).toEqual({ open: true, draft: "", seq: seq + 2, heldPlayback: null, face: "work" });
    // The "Thêm" menu's Ask-and-fly opens the same bar for asking; the next plain open is for work again.
    store().openCommandBar("", "ask");
    expect(store().commandBar).toMatchObject({ open: true, seq: seq + 3, face: "ask" });
    store().openCommandBar();
    expect(store().commandBar.face).toBe("work");
    store().closeCommandBar();
    const closed = store().commandBar;
    store().closeCommandBar();
    expect(store().commandBar).toBe(closed);
    expect(closed.open).toBe(false);
  });
  it("holds a running attract loop while the executive composes, and resumes it when the bar closes unused", () => {
    store().setAutoPilot(true);
    store().autoAdvance();
    store().tick(1000);
    expect(store().playback).toBe("running");
    const t = store().tMs;
    store().openCommandBar();
    expect(store().playback).toBe("paused");
    expect(store().autoPilot).toBe(true);
    expect(store().commandBar.heldPlayback).toBe("running");
    store().tick(1000);
    expect(store().tMs).toBe(t); // the office stands still under the composer
    // Re-opening while open keeps what was held.
    store().openCommandBar("again");
    expect(store().commandBar.heldPlayback).toBe("running");
    store().closeCommandBar();
    expect(store().playback).toBe("running");
    expect(store().commandBar.heldPlayback).toBeNull();
    expect(store().commission).toEqual(IDLE_COMMISSION);
  });
  it("holds the loop about to start or about to move on, too, and gives those states back", () => {
    store().setAutoPilot(true);
    expect(store().playback).toBe("idle");
    store().openCommandBar();
    expect(store().playback).toBe("paused");
    store().closeCommandBar();
    expect(store().playback).toBe("idle");
    store().seek(hero().durationMs);
    store().setAutoPilot(true);
    expect(store().playback).toBe("finished");
    store().openCommandBar();
    expect(store().playback).toBe("paused");
    store().closeCommandBar();
    expect(store().playback).toBe("finished");
  });
  it("giving the mission replaces the held loop; a take-over in between is not undone on close", () => {
    store().setAutoPilot(true);
    store().autoAdvance();
    store().openCommandBar();
    store().giveMission(hero().id, "x");
    expect(store().playback).toBe("running");
    expect(store().autoPilot).toBe(false);
    expect(store().commandBar).toMatchObject({ open: false, heldPlayback: null });
    // Held, then the executive resets by hand: the loop is theirs no more, closing resumes nothing.
    store().setAutoPilot(true);
    store().autoAdvance();
    store().openCommandBar();
    store().reset();
    store().closeCommandBar();
    expect(store().playback).toBe("idle");
    expect(store().autoPilot).toBe(false);
  });
  it("does not hold when the executive already drives, nor in the show", () => {
    store().startMission();
    store().openCommandBar();
    expect(store().playback).toBe("running");
    expect(store().commandBar.heldPlayback).toBeNull();
    store().closeCommandBar();
    store().setAutoPilot(true);
    store().setPresentation({ active: true, scene: 2 });
    store().openCommandBar("show");
    expect(store().playback).toBe("running");
    expect(store().commandBar.heldPlayback).toBeNull();
  });
  it("every phase name is a known phase", () => {
    const phases: CommissionPhase[] = ["idle", "briefing", "planning", "mobilizing", "running", "done"];
    expect([...COMMISSION_PHASES]).toEqual(phases);
  });
});
