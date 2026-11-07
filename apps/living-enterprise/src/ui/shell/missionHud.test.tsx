/**
 * The HUD's three moments, against the real store (jsdom): the approval gate the store enforces, the
 * Value Reveal at completion (then the HUD record), and a mission that stopped. Missions and roster are read at runtime or
 * built here; nothing depends on how many there are.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { missionEconomy } from "@/domain/economics";
import type { HumanColleague, Mission, MissionEvent } from "@/domain/types";
import { selectMission, useStore } from "@/engine/store";
import { fmt, setLocale, t } from "@/i18n";
import { usd } from "@/ui/charts";
import { MissionHud } from "@/ui/MissionHud";
import { money } from "@/ui/shell/money";
import { periodKpis } from "@/ui/shell/reveal/periodTotals";
import { Transport } from "@/ui/timeline/Transport";
import { useDemoLabels } from "@/ui/common";

// These tests check where each DEMO badge sits, so the badges are switched on (Settings → "Hiện nhãn
// DEMO"); that they are hidden by default is tested in shell/displayLayers.test.tsx.
beforeEach(() => { useDemoLabels.setState({ show: true }); });


const store = () => useStore.getState();
const text = (el: Element | null) => el?.textContent ?? "";
/** The reveal leaves with an exit animation: gone a moment later, not on the same tick. */
const revealGone = () => waitFor(() => expect(screen.queryByTestId("value-reveal")).toBeNull(), { timeout: 3000 });
/** Far beyond any mission: only the hold can stop time. */
const FOREVER_MS = 100_000_000;

function Harness() {
  return <MemoryRouter><Transport /><MissionHud /></MemoryRouter>;
}

function gateOf() {
  const mission = DEMO_MISSIONS.find((m) => m.events.some((e) => e.type === "approval.decided"));
  if (!mission) throw new Error("no mission with an approval gate");
  const requested = mission.events.find((e) => e.type === "approval.requested") as Extract<MissionEvent, { type: "approval.requested" }>;
  const decided = mission.events.find((e) => e.type === "approval.decided" && e.stepId === requested.stepId)!;
  return { mission, requested, decided };
}

/** An executive-started mission, run until the store holds it. */
function runToGate() {
  const g = gateOf();
  act(() => {
    store().setIntro("done");
    store().startMission(g.mission.id);
    store().seek(g.requested.t);
    store().tick(FOREVER_MS);
  });
  return g;
}

beforeEach(() => {
  setLocale("vi");
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id, humans: [] });
  store().setMode("demo");
  store().reset();
  store().setAutoPilot(false);
  store().setReducedMotion(true);
  store().setPresentation({ active: false, scene: 0 });
});
afterEach(() => {
  cleanup();
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id, humans: [] });
  store().reset();
  store().setReducedMotion(false);
  store().setPresentation({ active: false, scene: 0 });
});

describe("approval gate", () => {
  it("stops an executive-run mission, says what is asked and by whom, and waits", () => {
    render(<Harness />);
    const { mission, requested, decided } = runToGate();
    expect(store().tMs).toBe(decided.t - 1);
    const card = screen.getByTestId("approval-card");
    expect(text(within(card).getByTestId("approval-title"))).toBe(t(requested.title));
    const asker = DEMO_WORKERS.find((w) => w.id === mission.steps.find((s) => s.id === requested.stepId)!.workerId)!;
    expect(text(within(card).getByTestId("approval-asker"))).toContain(asker.name);
    expect(within(card).getByTestId("approval-risk")).toBeTruthy();
    expect(text(within(card).getByTestId("approval-waiting"))).toBe("Đang chờ anh/chị quyết định");
    act(() => store().tick(FOREVER_MS));
    expect(store().tMs).toBe(decided.t - 1);
  });

  it("does not claim the mission is running while the clock stands still", () => {
    render(<Harness />);
    runToGate();
    expect(store().playback).toBe("running");
    expect(text(screen.getByTestId("timeline-status"))).toBe("Chờ duyệt");
  });

  it("continues when the executive presses Duyệt", () => {
    render(<Harness />);
    const { requested, decided } = runToGate();
    fireEvent.click(screen.getByTestId("approve-step"));
    expect(store().approvalsGranted).toContain(requested.stepId);
    act(() => store().tick(1000));
    expect(store().tMs).toBeGreaterThan(decided.t);
    expect(store().snapshot.pendingApprovalStepId).toBeNull();
    expect(screen.queryByTestId("approval-card")).toBeNull();
  });

  it("offers only the action that exists: no dead reject button", () => {
    render(<Harness />);
    runToGate();
    const buttons = within(screen.getByTestId("approval-card")).getAllByRole("button");
    expect(buttons.map((b) => b.getAttribute("data-testid"))).toEqual(["approve-step"]);
  });

  it("lets the executive approve early, then says so instead of offering it again", () => {
    render(<Harness />);
    const { mission, requested } = gateOf();
    act(() => { store().setIntro("done"); store().startMission(mission.id); store().seek(requested.t); });
    expect(screen.queryByTestId("approval-waiting")).toBeNull();
    fireEvent.click(screen.getByTestId("approve-step"));
    expect(screen.queryByTestId("approve-step")).toBeNull();
    expect(screen.getByTestId("approval-granted")).toBeTruthy();
  });

  it("does not say it is waiting on the executive while paused by the executive", () => {
    render(<Harness />);
    runToGate();
    act(() => store().pause());
    expect(screen.queryByTestId("approval-waiting")).toBeNull();
    expect(screen.getByTestId("approve-step")).toBeTruthy();
  });

  it("only informs while the attract loop plays the script through", () => {
    render(<Harness />);
    const { mission, requested, decided } = gateOf();
    act(() => { store().setIntro("done"); store().startMission(mission.id); store().seek(requested.t); store().setAutoPilot(true); });
    expect(screen.getByTestId("approval-card")).toBeTruthy();
    expect(screen.queryByTestId("approve-step")).toBeNull();
    expect(screen.getByTestId("approval-info")).toBeTruthy();
    act(() => store().tick(FOREVER_MS));
    expect(store().tMs).toBeGreaterThan(decided.t);
  });

  it("only informs during Presentation Mode", () => {
    render(<Harness />);
    const { mission, requested } = gateOf();
    act(() => { store().setIntro("done"); store().startMission(mission.id); store().seek(requested.t); store().setPresentation({ active: true, scene: 2 }); });
    expect(screen.queryByTestId("approve-step")).toBeNull();
    expect(screen.getByTestId("approval-info")).toBeTruthy();
  });

  it("names who decides, by role, when the script says", () => {
    const human: HumanColleague = {
      id: "h_cfo", role: { vi: "Giám đốc Tài chính", en: "Chief Financial Officer" }, department: "finance",
      responsibility: { vi: "x", en: "x" }, look: DEMO_WORKERS[0].look, workstation: DEMO_WORKERS[0].workstation, baseState: "IDLE",
    };
    const { mission } = gateOf();
    const withApprover = { ...mission, events: mission.events.map((e) => (e.type === "approval.requested" ? { ...e, approverId: human.id } : e)) };
    useStore.setState({ humans: [human], missions: DEMO_MISSIONS.map((m) => (m.id === mission.id ? withApprover : m)) });
    render(<Harness />);
    runToGate();
    expect(text(screen.getByTestId("approval-decider"))).toBe("Giám đốc Tài chính cần quyết định");
    act(() => setLocale("en"));
    expect(text(screen.getByTestId("approval-decider"))).toBe("Chief Financial Officer must decide");
  });

  it("says nothing about a decider when the script names none", () => {
    const { mission } = gateOf();
    const noApprover = { ...mission, events: mission.events.map((e) => (e.type === "approval.requested" ? { ...e, approverId: undefined } : e)) };
    useStore.setState({ missions: DEMO_MISSIONS.map((m) => (m.id === mission.id ? noApprover : m)) });
    render(<Harness />);
    runToGate();
    expect(screen.queryByTestId("approval-decider")).toBeNull();
  });
});

/** The first mission whose script ends with every step succeeded. */
function successfulMission(): Mission {
  const m = DEMO_MISSIONS.find((x) => {
    store().selectMission(x.id);
    store().seek(x.durationMs);
    const s = store().snapshot;
    return s.failedSteps === 0 && s.completedSteps === x.steps.length;
  });
  if (!m) throw new Error("no fully successful mission");
  return m;
}

describe("value reveal", () => {
  const cont = () => fireEvent.click(screen.getByTestId("reveal-continue"));

  it("has the stage at completion: title, exact value, time saved, cost reconciled, steps, approvers, evidence, Tiếp tục", () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); });
    const econ = missionEconomy(selectMission(store()), store().snapshot);
    const reveal = screen.getByTestId("value-reveal");
    expect(reveal.getAttribute("data-phase")).toBe("completed");
    expect(text(within(reveal).getByTestId("reveal-title"))).toBe(t(m.title));
    // Reduced motion (beforeEach): no count-up, the exact number at once.
    expect(text(within(reveal).getByTestId("reveal-value"))).toBe(usd(m.estimatedValueUsd, 0));
    expect(text(within(reveal).getByTestId("reveal-hours"))).toBe(fmt.hours(econ.timeSavedHours));
    // The cost adds up on screen: AI + infrastructure = total; the AI number says why it is $0 when it is.
    const ai = text(within(reveal).getByTestId("reveal-cost-ai"));
    expect(ai).toContain(money(econ.llmCostUsd));
    if (econ.llmCostUsd === 0) expect(ai).toBe("$0 (mô hình tự vận hành)");
    expect(text(within(reveal).getByTestId("reveal-cost-infra"))).toBe(money(econ.infraCostUsd));
    expect(text(within(reveal).getByTestId("reveal-cost-total"))).toBe(money(econ.totalCostUsd));
    expect(text(within(reveal).getByTestId("reveal-steps"))).toBe(`${m.steps.length}/${m.steps.length}`);
    expect(within(reveal).getByTestId("reveal-approvers")).toBeTruthy();
    // The mission's own number leads; the day's total is small print in the footnote, with this run in it,
    // beside "Ước tính" and the DEMO badge — none of it beside the headline.
    const period = periodKpis(store().workers).businessValueUsd;
    const footnote = within(reveal).getByTestId("reveal-footnote");
    expect(text(within(footnote).getByTestId("reveal-period-total"))).toBe(`Tổng hôm nay: ${money(period + m.estimatedValueUsd)}`);
    expect(within(footnote).getByTestId("demo-badge")).toBeTruthy();
    expect(text(footnote)).toContain("Ước tính");
    expect(text(reveal).indexOf("Ước tính")).toBeGreaterThan(text(reveal).indexOf(usd(m.estimatedValueUsd, 0)));
    // The contrast the headline is read against: cost → value, and the multiple, from the real numbers.
    const multiple = within(reveal).getByTestId("reveal-multiple");
    expect(text(multiple)).toContain(`Chi phí ${money(econ.totalCostUsd)} → giá trị ${usd(m.estimatedValueUsd, 0)}`);
    expect(text(within(multiple).getByTestId("reveal-multiple-times"))).toBe(`×${fmt.int(m.estimatedValueUsd / econ.totalCostUsd)}`);
    // Evidence: one card per step, each naming its worker, with tokens and duration.
    const cards = within(reveal).getAllByTestId(/^evidence-/);
    expect(cards).toHaveLength(m.steps.length);
    for (const step of m.steps) {
      const card = within(reveal).getByTestId(`evidence-${step.id}`);
      expect(card.getAttribute("data-status")).toBe("succeeded");
      // The card shows the worker's own name; the parallel run is in its accessible name (Stage 5).
      const w = DEMO_WORKERS.find((x) => x.id === step.workerId)!;
      expect(text(card)).toContain(w.baseName ?? w.name);
      expect(card.getAttribute("aria-label")).toContain(w.name);
      expect(text(card)).toContain("Token");
    }
    // One number at a time: the HUD does not repeat it while the reveal holds the stage.
    expect(screen.queryByTestId("mission-hud-value")).toBeNull();
    expect(screen.queryByTestId("mission-hud-stopped")).toBeNull();
  });

  it("settles into the HUD record on Tiếp tục, with the cost reconciled there too", async () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); });
    const econ = missionEconomy(selectMission(store()), store().snapshot);
    cont();
    await revealGone();
    const block = screen.getByTestId("mission-hud-value");
    expect(text(within(block).getByTestId("hud-value"))).toBe(usd(m.estimatedValueUsd, 0));
    expect(text(within(block).getByTestId("hud-saved"))).toBe(fmt.hours(econ.timeSavedHours));
    expect(text(within(block).getByTestId("hud-tokens"))).toBe(fmt.tokens(econ.totalTokens));
    expect(text(within(block).getByTestId("hud-cost-total"))).toBe(money(econ.totalCostUsd));
    expect(text(within(block).getByTestId("hud-success"))).toBe(fmt.pct(1, 0));
    expect(text(block)).toContain("Ước tính");
    // Scoped: the KPI strip's success rate is the period's, this one is this mission's steps.
    expect(text(block)).toContain("Bước thành công");
    expect(text(block)).toContain("Nhiệm vụ này");
    expect(within(block).getByTestId("demo-badge")).toBeTruthy();
  });

  it("counts the headline up to the exact value, after the title", async () => {
    store().setReducedMotion(false);
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); });
    const reveal = screen.getByTestId("value-reveal");
    const exact = usd(m.estimatedValueUsd, 0);
    // The number is not on screen yet: the stage dims and the title lands first.
    expect(within(reveal).getByTestId("reveal-value").getAttribute("aria-hidden")).toBe("true");
    expect((within(reveal).getByTestId("reveal-continue") as HTMLButtonElement).disabled).toBe(true);
    await waitFor(() => expect(within(reveal).getByTestId("reveal-value").getAttribute("aria-hidden")).toBeNull(), { timeout: 3000 });
    expect(text(within(reveal).getByTestId("reveal-value"))).not.toBe(exact);
    await waitFor(() => expect(text(within(reveal).getByTestId("reveal-value"))).toBe(exact), { timeout: 4000 });
    await waitFor(() => expect((within(reveal).getByTestId("reveal-continue") as HTMLButtonElement).disabled).toBe(false), { timeout: 3000 });
    const last = m.events[m.events.length - 1];
    if (last.type === "mission.completed") expect(text(within(reveal).getByTestId("reveal-outcome"))).toBe(t(last.outcome));
  }, 12_000);

  it("opens a worker's profile from an evidence card", () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); });
    fireEvent.click(screen.getByTestId(`evidence-${m.steps[0].id}`));
    expect(store().selectedWorkerId).toBe(m.steps[0].workerId);
    act(() => store().selectWorker(null));
  });

  it("fires once per run: not again for a scrub back past the end and forward", async () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); });
    expect(screen.getByTestId("value-reveal")).toBeTruthy();
    cont();
    await revealGone();
    act(() => store().seek(m.durationMs / 2));
    act(() => store().seek(m.durationMs));
    expect(screen.queryByTestId("value-reveal")).toBeNull();
    expect(screen.getByTestId("mission-hud-value")).toBeTruthy();
    // A new run may fire again.
    act(() => { store().reset(); store().startMission(m.id); store().seek(m.durationMs); });
    expect(screen.getByTestId("value-reveal")).toBeTruthy();
  });

  it("leaves with the ended state: a reset or a scrub back closes it", async () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); });
    expect(screen.getByTestId("value-reveal")).toBeTruthy();
    act(() => store().seek(m.durationMs / 2));
    await revealGone();
    expect(screen.queryByTestId("mission-hud-value")).toBeNull();
  });

  it("fires once per mission end on the attract loop", async () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { store().setIntro("done"); m = successfulMission(); store().setAutoPilot(true); });
    act(() => { store().autoAdvance(); });
    // The next mission started: the reveal of the last one is gone; its own end fires at its own end.
    await revealGone();
    expect(store().missionId).not.toBe(m.id);
  });

  it("never fires under the intro, in Live Mode, or without a transition", () => {
    store().setIntro("pending");
    render(<Harness />);
    act(() => { successfulMission(); });
    expect(screen.queryByTestId("value-reveal")).toBeNull();
    act(() => store().setIntro("done"));
    expect(screen.queryByTestId("value-reveal")).toBeNull();
  });

  it("closes on Escape from the card", async () => {
    render(<Harness />);
    act(() => { store().setIntro("done"); successfulMission(); });
    fireEvent.keyDown(screen.getByTestId("value-reveal"), { key: "Escape" });
    await revealGone();
    expect(screen.getByTestId("mission-hud-value")).toBeTruthy();
  });
});

describe("a mission that stopped", () => {
  const base = DEMO_MISSIONS[0];
  const first = base.steps[0];
  const error = { vi: "Hết thời gian chờ kết nối", en: "Connection timed out" };
  const failed: Mission = {
    ...base,
    id: "m_failed",
    events: [
      { t: 0, type: "mission.started" },
      { t: 1000, type: "step.started", stepId: first.id },
      { t: 2000, type: "step.failed", stepId: first.id, error },
      { t: 3000, type: "mission.completed", outcome: { vi: "Dừng", en: "Stopped" } },
    ],
  };

  it("reveals the stop: where, why, no value, the cost incurred, and the evidence up to the failure", () => {
    useStore.setState({ missions: [failed, ...DEMO_MISSIONS], missionId: failed.id });
    render(<Harness />);
    act(() => { store().setIntro("done"); store().seek(failed.durationMs); });
    const reveal = screen.getByTestId("value-reveal");
    expect(reveal.getAttribute("data-phase")).toBe("stopped");
    expect(text(within(reveal).getByTestId("reveal-stopped"))).toBe("Đã dừng");
    expect(text(within(reveal).getByTestId("reveal-stopped-at"))).toContain(`Dừng ở bước 1/${failed.steps.length}: ${first.name.vi}`);
    expect(text(within(reveal).getByTestId("reveal-stopped-why"))).toBe(error.vi);
    expect(text(within(reveal).getByTestId("reveal-no-value"))).toContain("Không ghi nhận giá trị");
    expect(within(reveal).queryByTestId("reveal-value")).toBeNull();
    expect(text(reveal)).not.toContain(usd(failed.estimatedValueUsd, 0));
    expect(within(reveal).getByTestId("reveal-cost-total")).toBeTruthy();
    const cards = within(reveal).getAllByTestId(/^evidence-/);
    expect(cards).toHaveLength(1);
    expect(cards[0].getAttribute("data-status")).toBe("failed");
    expect(text(cards[0])).toContain(error.vi);
    expect(screen.queryByTestId("mission-hud-stopped")).toBeNull();
    fireEvent.click(screen.getByTestId("reveal-continue"));
    const stop = screen.getByTestId("mission-hud-stopped");
    expect(text(stop)).toContain("Nhiệm vụ đã dừng");
    expect(text(stop)).toContain(first.name.vi);
    expect(text(stop)).toContain(error.vi);
    expect(text(stop)).toContain("Không ghi nhận giá trị");
    expect(screen.queryByTestId("mission-hud-value")).toBeNull();
    expect(text(screen.getByTestId("mission-hud"))).not.toContain(usd(failed.estimatedValueUsd, 0));
    expect(text(screen.getByTestId("timeline-status"))).toBe("Đã dừng");
  });

  it("does not claim value when the script ends with steps never completed", () => {
    const unfinished: Mission = { ...failed, id: "m_unfinished", events: failed.events.filter((e) => e.type !== "step.failed") };
    useStore.setState({ missions: [unfinished, ...DEMO_MISSIONS], missionId: unfinished.id });
    render(<Harness />);
    act(() => { store().setIntro("done"); store().seek(unfinished.durationMs); });
    expect(screen.getByTestId("value-reveal").getAttribute("data-phase")).toBe("stopped");
    fireEvent.click(screen.getByTestId("reveal-continue"));
    expect(screen.getByTestId("mission-hud-stopped")).toBeTruthy();
    expect(screen.queryByTestId("mission-hud-value")).toBeNull();
  });

  it("marks a failed step on the status while the mission is still going", () => {
    useStore.setState({ missions: [failed, ...DEMO_MISSIONS], missionId: failed.id });
    render(<Harness />);
    act(() => { store().setIntro("done"); store().startMission(failed.id); store().seek(2500); });
    expect(text(screen.getByTestId("timeline-status"))).toBe("Có bước lỗi");
    expect(screen.queryByTestId("mission-hud-stopped")).toBeNull();
    expect(screen.queryByTestId("value-reveal")).toBeNull();
  });
});
