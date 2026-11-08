/**
 * Status has ONE derivation, so nothing on screen can disagree. Each of these is a contradiction the
 * real-GPU review saw: "Đang chạy" after the mission finished, and "waiting" after it was approved.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import type { Mission, MissionEvent, MissionSnapshot } from "@/domain/types";
import { selectMission, useStore, type PlaybackStatus } from "@/engine/store";
import { fmt, setLocale, t } from "@/i18n";
import { ColleaguesPanel } from "@/ui/ColleaguesPanel";
import { MissionHud } from "@/ui/MissionHud";
import { IntroOverlay } from "@/ui/IntroOverlay";
import { TimelineBar } from "@/ui/TimelineBar";
import { BEAT_FADE_MS, BEAT_HIDE_MS, BEAT_RECEIVER_MS, BEAT_TEAM_MS } from "./MissionBeat";
import { effectiveStepStatus, isMissionStart, missionPhase } from "./missionStatus";

const store = () => useStore.getState();
const text = (el: Element | null) => el?.textContent ?? "";
const FOREVER_MS = 100_000_000;

function Harness() {
  return <MemoryRouter><TimelineBar /><MissionHud /><ColleaguesPanel /></MemoryRouter>;
}

const pill = () => text(screen.getByTestId("timeline-status"));

/** A script whose last event comes well before `durationMs`: the tail in which playback stays "running". */
const withTail: Mission = (() => {
  const m = DEMO_MISSIONS.find((x) => {
    const last = x.events[x.events.length - 1];
    return last.t < x.durationMs && !x.events.some((e) => e.type === "step.failed");
  });
  if (!m) throw new Error("no mission with a tail and no failure");
  return m;
})();

function failing(): Mission {
  const m = DEMO_MISSIONS[0];
  const first = m.steps[0];
  return {
    ...m, id: "m_failing",
    events: [
      { t: 0, type: "mission.started" },
      { t: 1000, type: "step.started", stepId: first.id },
      { t: 2000, type: "step.failed", stepId: first.id, error: { vi: "Lỗi", en: "Error" } },
      { t: 3000, type: "mission.completed", outcome: { vi: "Dừng", en: "Stopped" } },
    ],
  };
}

beforeEach(() => {
  setLocale("vi");
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id, workers: DEMO_WORKERS });
  store().setMode("demo");
  store().setIntro("done");
  store().reset();
  store().setAutoPilot(false);
  store().setPanelOpen(false);
  store().setReducedMotion(true);
  store().setPresentation({ active: false, scene: 0 });
});
afterEach(() => {
  cleanup();
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  store().reset();
  store().setReducedMotion(false);
  store().setPresentation({ active: false, scene: 0 });
});

describe("missionPhase", () => {
  const mission = { steps: [{ id: "a" }, { id: "b" }] } as unknown as Mission;
  const snap = (over: Partial<MissionSnapshot>) => ({ status: "running", completedSteps: 0, failedSteps: 0, ...over }) as MissionSnapshot;
  const phase = (s: Partial<MissionSnapshot>, playback: PlaybackStatus, held = false) => missionPhase({ mission, snapshot: snap(s), playback, held });

  it("reads the mission, not the transport: finished means finished while playback still runs", () => {
    expect(phase({ status: "finished", completedSteps: 2 }, "running")).toBe("completed");
    expect(phase({ status: "finished", completedSteps: 1, failedSteps: 1 }, "running")).toBe("stopped");
  });
  it("calls a run with unfinished steps stopped, even with no failure on record", () => {
    expect(phase({ status: "finished", completedSteps: 1 }, "finished")).toBe("stopped");
    expect(phase({ status: "running", completedSteps: 1 }, "finished")).toBe("stopped");
  });
  it("tells a clock stopped at a gate from a mission running", () => {
    expect(phase({}, "running", true)).toBe("held");
    expect(phase({}, "running", false)).toBe("running");
  });
  it("reads 'awaiting a new mission' while the composer holds the office, before anything else", () => {
    expect(missionPhase({ mission, snapshot: snap({}), playback: "paused", held: false, awaiting: true })).toBe("awaiting");
    expect(missionPhase({ mission, snapshot: snap({}), playback: "running", held: true, awaiting: true })).toBe("awaiting");
  });
  it("covers the rest", () => {
    expect(phase({ status: "idle" }, "idle")).toBe("idle");
    expect(phase({}, "paused")).toBe("paused");
    expect(phase({ failedSteps: 1 }, "running")).toBe("failing");
  });
});

describe("the end of a mission", () => {
  it("reads Hoàn tất as soon as the mission completes, not when the script's tail runs out", () => {
    render(<Harness />);
    const last = withTail.events[withTail.events.length - 1];
    act(() => { store().startMission(withTail.id); store().seek(last.t); });
    expect(store().playback).toBe("running");
    expect(pill()).toBe("Hoàn tất");
  });

  it("reads Đã dừng for a failed run, and shows no value", () => {
    const m = failing();
    useStore.setState({ missions: [m, ...DEMO_MISSIONS], missionId: m.id });
    render(<Harness />);
    act(() => { store().startMission(m.id); store().seek(3000); });
    expect(store().playback).toBe("running");
    expect(pill()).toBe("Đã dừng");
    // The reveal says it first, on the stage; the HUD keeps the record once the executive continues.
    expect(screen.getByTestId("value-reveal").getAttribute("data-phase")).toBe("stopped");
    fireEvent.click(screen.getByTestId("reveal-continue"));
    expect(screen.getByTestId("mission-hud-stopped")).toBeTruthy();
    expect(screen.queryByTestId("mission-hud-value")).toBeNull();
  });

  it("stops the clock where the mission ended", () => {
    render(<Harness />);
    const last = withTail.events[withTail.events.length - 1];
    act(() => { store().startMission(withTail.id); store().seek(last.t); });
    const atEnd = text(screen.getByTestId("clock"));
    act(() => store().tick(1000));
    expect(store().tMs).toBeGreaterThan(last.t);
    expect(text(screen.getByTestId("clock"))).toBe(atEnd);
    expect(atEnd).toContain(fmt.clock(withTail.startedAt, last.t));
  });

  it("offers a restart, not a pause, on a mission that is over", () => {
    render(<Harness />);
    const last = withTail.events[withTail.events.length - 1];
    act(() => { store().startMission(withTail.id); store().seek(last.t + 1); });
    const play = screen.getByTestId("play-button");
    expect(play.getAttribute("aria-label")).toBe("Chạy lại từ đầu");
    fireEvent.click(play);
    expect(store().tMs).toBe(0);
    expect(store().playback).toBe("running");
  });

  it("agrees with the HUD: value only when the pill says Hoàn tất", () => {
    render(<Harness />);
    const last = withTail.events[withTail.events.length - 1];
    act(() => { store().startMission(withTail.id); store().seek(last.t); });
    expect(pill()).toBe("Hoàn tất");
    expect(screen.getByTestId("value-reveal").getAttribute("data-phase")).toBe("completed");
    fireEvent.click(screen.getByTestId("reveal-continue"));
    expect(screen.getByTestId("mission-hud-value")).toBeTruthy();
  });
});

describe("after approval", () => {
  function gate() {
    const mission = DEMO_MISSIONS.find((m) => m.events.some((e) => e.type === "approval.decided"))!;
    const requested = mission.events.find((e) => e.type === "approval.requested") as Extract<MissionEvent, { type: "approval.requested" }>;
    return { mission, requested };
  }
  const chip = (stepId: string) => screen.getByTestId("step-strip").querySelector(`[data-step-id="${stepId}"]`) as HTMLElement;

  function approveEarly() {
    const g = gate();
    act(() => { store().startMission(g.mission.id); store().seek(g.requested.t); });
    return g;
  }

  it("before it: card, chip, caption and pill all say waiting at the gate", () => {
    render(<Harness />);
    const g = gate();
    act(() => { store().startMission(g.mission.id); store().seek(g.requested.t); store().tick(FOREVER_MS); });
    expect(pill()).toBe("Chờ duyệt");
    expect(chip(g.requested.stepId).getAttribute("data-step-status")).toBe("awaiting_approval");
    expect(text(screen.getByTestId("activity-ticker"))).toContain(t(g.requested.title));
    expect(screen.getByTestId("approval-waiting")).toBeTruthy();
  });

  it("the card, the chip, the caption and the roster all say approved at once", () => {
    render(<Harness />);
    const g = approveEarly();
    const workerId = g.mission.steps.find((s) => s.id === g.requested.stepId)!.workerId;
    expect(chip(g.requested.stepId).getAttribute("data-step-status")).toBe("awaiting_approval");
    fireEvent.click(screen.getByTestId("approve-step"));
    // The script has not reached the decision yet: the raw snapshot still says waiting.
    expect(store().snapshot.steps[g.requested.stepId].status).toBe("awaiting_approval");
    expect(screen.getByTestId("approval-granted")).toBeTruthy();
    expect(chip(g.requested.stepId).getAttribute("data-step-status")).toBe("running");
    expect(text(screen.getByTestId("activity-ticker"))).toContain("Đã duyệt");
    expect(text(screen.getByTestId("activity-ticker"))).not.toContain("xin phê duyệt");
    expect(pill()).toBe("Đang chạy");
    expect(within(screen.getByTestId(`colleague-${workerId}`)).queryByText("Chờ phê duyệt")).toBeNull();
  });

  it("does not treat a step nobody approved as approved", () => {
    expect(effectiveStepStatus("awaiting_approval", false)).toBe("awaiting_approval");
    expect(effectiveStepStatus("awaiting_approval", true)).toBe("running");
    expect(effectiveStepStatus("succeeded", true)).toBe("succeeded");
  });
});

describe("isMissionStart", () => {
  const at = (playback: PlaybackStatus, tMs: number, missionId = "a") => ({ playback, tMs, missionId });

  it("fires when a mission begins or restarts", () => {
    expect(isMissionStart(at("idle", 0), at("running", 0))).toBe(true);
    expect(isMissionStart(at("finished", 700_000), at("running", 0))).toBe(true);
    expect(isMissionStart(at("running", 300_000), at("running", 0))).toBe(true);
    expect(isMissionStart(at("finished", 700_000, "a"), at("running", 0, "b"))).toBe(true);
  });
  it("does not fire on a resume, a tick or a scrub through the middle", () => {
    expect(isMissionStart(at("paused", 1000), at("running", 1000))).toBe(false);
    expect(isMissionStart(at("running", 1000), at("running", 1250))).toBe(false);
    expect(isMissionStart(at("running", 100_000), at("running", 50_000))).toBe(false);
    expect(isMissionStart(at("idle", 0), at("paused", 0))).toBe(false);
  });
});

describe("the mission beat", () => {
  const start = () => act(() => { store().startMission(store().missionId); });

  it("shows the instruction, who takes it, and the team, from the mission's own data", () => {
    render(<Harness />);
    start();
    const m = selectMission(store());
    expect(text(screen.getByTestId("beat-prompt"))).toBe(t(m.prompt));
    const first = DEMO_WORKERS.find((w) => w.id === m.steps[0].workerId)!;
    expect(text(screen.getByTestId("beat-receiver"))).toBe(`${first.name} nhận nhiệm vụ`);
    expect(text(screen.getByTestId("beat-team"))).toContain(`${new Set(m.steps.map((s) => s.workerId)).size} nhân viên số vào việc`);
  });

  it("does not replay on a scrub or a resume", () => {
    render(<Harness />);
    act(() => { store().startMission(store().missionId); store().seek(200_000); });
    cleanup();
    render(<Harness />);
    act(() => { store().pause(); });
    act(() => { store().resume(); });
    expect(screen.queryByTestId("mission-beat")).toBeNull();
  });

  it("stays out of the pointer's way", () => {
    render(<Harness />);
    start();
    expect(screen.getByTestId("mission-beat").parentElement?.className).toContain("pointer-events-none");
  });

  it("does not play in Live Mode or under the intro", () => {
    render(<Harness />);
    act(() => store().setMode("live"));
    start();
    expect(screen.queryByTestId("mission-beat")).toBeNull();
    act(() => { store().setMode("demo"); store().reset(); store().setIntro("playing"); });
    start();
    expect(screen.queryByTestId("mission-beat")).toBeNull();
    act(() => store().setIntro("done"));
  });

  it.each([false, true])("leaves in the same render when Live Mode starts mid-beat, and never comes back (reduced motion %s)", async (reducedMotion) => {
    store().setReducedMotion(reducedMotion);
    render(<Harness />);
    start();
    expect(screen.getByTestId("mission-beat")).toBeTruthy();
    // R-28: Live never shows a simulated line, not even for the length of an exit fade.
    act(() => store().setMode("live"));
    expect(screen.queryByTestId("mission-beat")).toBeNull();
    expect(screen.queryByTestId("beat-prompt")).toBeNull();
    // Back in Demo, the interrupted beat's timers do not bring it back.
    act(() => store().setMode("demo"));
    await new Promise((r) => window.setTimeout(r, BEAT_RECEIVER_MS + 200));
    expect(screen.queryByTestId("mission-beat")).toBeNull();
  }, 8_000);

  it("the beat and the Demo HUD are hidden by the store write that switches to Live, before React re-renders", async () => {
    render(<Harness />);
    start();
    const beat = screen.getByTestId("mission-beat");
    const hud = screen.getByTestId("mission-hud-demo");
    const hidden = (el: HTMLElement) => !el.isConnected || el.closest('[style*="display: none"]') !== null;
    expect(hidden(beat)).toBe(false);
    // Outside act: React has not re-rendered yet, as in the browser while the Live office is being built.
    store().setMode("live");
    expect(hidden(beat)).toBe(true);
    expect(hidden(hud)).toBe(true);
    await act(async () => {});
    await waitFor(() => expect(screen.queryByTestId("mission-beat")).toBeNull());
    expect(screen.queryByTestId("mission-hud-demo")).toBeNull();
  });

  it("the Value Reveal's simulated figures leave in the same render when Live Mode starts", async () => {
    store().setReducedMotion(false);
    render(<Harness />);
    act(() => { store().startMission(store().missionId); });
    act(() => { store().seek(selectMission(store()).durationMs); });
    await waitFor(() => expect(screen.getByTestId("value-reveal")).toBeTruthy(), { timeout: 3000 });
    act(() => store().setMode("live"));
    expect(screen.queryByTestId("value-reveal")).toBeNull();
  }, 8_000);

  it("is timed to stay under four seconds", () => {
    expect(BEAT_RECEIVER_MS).toBeLessThan(BEAT_TEAM_MS);
    expect(BEAT_TEAM_MS).toBeLessThan(BEAT_HIDE_MS);
    expect(BEAT_HIDE_MS + BEAT_FADE_MS).toBeLessThan(4000);
  });

  it("builds up line by line, then leaves", async () => {
    store().setReducedMotion(false);
    render(<Harness />);
    start();
    expect(screen.getByTestId("mission-beat")).toBeTruthy();
    expect(screen.queryByTestId("beat-receiver")).toBeNull();
    expect(screen.queryByTestId("beat-team")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("beat-receiver")).toBeTruthy(), { timeout: 2000 });
    await waitFor(() => expect(screen.getByTestId("beat-team")).toBeTruthy(), { timeout: 2000 });
    // Generous: the exit fade runs on animation frames, which a loaded test machine stretches.
    await waitFor(() => expect(screen.queryByTestId("mission-beat")).toBeNull(), { timeout: 4000 });
  }, 12_000);
});

describe("the skip control during a presentation", () => {
  it("gives way to the presentation's own controls", () => {
    render(<MemoryRouter><IntroOverlay /></MemoryRouter>);
    act(() => store().setIntro("playing"));
    expect(screen.getByTestId("skip-intro")).toBeTruthy();
    act(() => store().setPresentation({ active: true, scene: 0 }));
    expect(screen.queryByTestId("skip-intro")).toBeNull();
    act(() => store().setPresentation({ active: false, scene: 0 }));
    expect(screen.getByTestId("skip-intro")).toBeTruthy();
    act(() => store().setIntro("done"));
  });
});
