/**
 * Executive God Mode on the stage, against the real store and scripted missions (jsdom): the pill and
 * its hint, the shortcut, the composer (typed, spoken, templates), the mobilisation roll call, the
 * running strip with its approval wait, Live Mode, and the sequence timing helpers.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { setLocale } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { useReveal } from "@/ui/shell/reveal/revealStore";
import { useIntroCard } from "@/ui/introCard";
import { CommandBar } from "./CommandBar";
import { RollCall } from "./RollCall";
import { isCommandKey } from "./useCommandShortcut";
import {
  BRIEFING_MS, coordinatorOf, PLAN_HOLD_MS, PLAN_LINE_MS, planningDurationMs, ROLL_CALL_GAP_MS, ROLL_CALL_HOLD_MS, rollCallDurationMs, rollCallOrder, summonAtMs, visiblePlanLines,
} from "./commissionSequence";

const wrap = (ui: ReactNode) => render(<MemoryRouter initialEntries={["/office"]}>{ui}</MemoryRouter>);
const store = () => useStore.getState();
const hero = () => store().missions[0];

beforeEach(() => {
  const s = store();
  s.setMode("demo");
  s.setPresentation({ active: false, scene: 0 });
  s.setIntro("done");
  s.selectMission(hero().id);
  s.selectWorker(null);
  s.setPanelOpen(false);
  s.setReducedMotion(false);
  s.closeCommandBar();
  s.setAnswer(null);
});
afterEach(() => { cleanup(); setLocale("vi"); vi.useRealTimers(); useReveal.setState({ end: null, dismissedSeq: 0 }); });

describe("the pill", () => {
  it("waits for the intro's closing title card to go before it shows, so the two never share the bottom centre", () => {
    useIntroCard.getState().set(true);
    wrap(<CommandBar />);
    expect(screen.queryByTestId("command-pill")).toBeNull();
    act(() => { useIntroCard.getState().set(false); });
    expect(screen.getByTestId("command-pill")).toBeTruthy();
    expect(screen.getByTestId("command-hint")).toBeTruthy();
  });

  it("waits for the intro, then invites the executive with a hint, and opens the bar", () => {
    act(() => { store().setIntro("playing"); });
    wrap(<CommandBar />);
    expect(screen.queryByTestId("command-pill")).toBeNull();
    act(() => { store().setIntro("done"); });
    // The pill gives work (owner 2026-11-08): asking is a secondary feature, in the "Thêm" menu.
    expect(screen.getByTestId("command-pill").textContent).toContain("Giao việc");
    expect(screen.getByTestId("command-pill").textContent).not.toMatch(/Hỏi/);
    expect(screen.getByTestId("command-hint").textContent).toMatch(/Điều phối viên AI/);
    expect(screen.getByTestId("command-hint").textContent).not.toMatch(/Hỏi/);
    fireEvent.click(screen.getByTestId("command-pill"));
    expect(store().commandBar.open).toBe(true);
    expect(screen.getByTestId("command-composer")).toBeTruthy();
    expect(screen.queryByTestId("command-hint")).toBeNull();
  });
  it("opens on / and ⌘K, but not from inside a field, and Esc closes it", () => {
    wrap(<><input aria-label="field" /><CommandBar /></>);
    fireEvent.keyDown(screen.getByLabelText("field"), { key: "/" });
    expect(store().commandBar.open).toBe(false);
    fireEvent.keyDown(window, { key: "/" });
    expect(store().commandBar.open).toBe(true);
    fireEvent.keyDown(screen.getByTestId("command-composer"), { key: "Escape" });
    expect(store().commandBar.open).toBe(false);
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    expect(store().commandBar.open).toBe(true);
    expect(isCommandKey({ key: "k", ctrlKey: true, metaKey: false, altKey: false, shiftKey: false })).toBe(true);
    expect(isCommandKey({ key: "/", ctrlKey: false, metaKey: false, altKey: false, shiftKey: true })).toBe(false);
    expect(isCommandKey({ key: "k", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false })).toBe(false);
  });
  it("in Live Mode shows no pill (it cannot give work); opened to ask, it takes questions only, says why, and never gives a mission", () => {
    act(() => { store().setMode("live"); });
    wrap(<CommandBar />);
    expect(screen.queryByTestId("command-pill")).toBeNull();
    expect(screen.queryByTestId("command-live-note")).toBeNull();
    // The "Thêm" menu's Ask-and-fly; `/` opens the same composer, for questions only.
    act(() => { store().openCommandBar("", "ask"); });
    expect(store().commandBar.open).toBe(true);
    expect(screen.getByTestId("command-composer").textContent).toMatch(/chỉ đọc: hỏi được, không giao việc/);
    const input = screen.getByTestId("command-input") as HTMLTextAreaElement;
    expect(input.value).toBe("");
    expect(screen.queryByTestId("command-template-" + hero().id)).toBeNull();
    fireEvent.change(input, { target: { value: "xyzzy qwerty" } });
    expect(screen.getByTestId("scenario-map").textContent).toContain("chỉ hỏi được, không giao việc");
    fireEvent.click(screen.getByTestId("command-start"));
    expect(store().commission.phase).toBe("idle");
    expect(screen.queryByTestId("mobilisation")).toBeNull();
    expect(screen.queryByTestId("command-bar")).toBeNull();
    expect(screen.getByTestId("ask-answer").getAttribute("data-ask-kind")).toBe("unknown");
    expect(screen.getByTestId("ask-text").textContent).toContain("chỉ hỏi được, không giao việc");
    act(() => { store().setAnswer(null); });
  });
  it("yields to the show outside act 3 and closes a bar left open", () => {
    wrap(<CommandBar />);
    act(() => { store().openCommandBar(); });
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    expect(screen.queryByTestId("command-pill")).toBeNull();
    expect(store().commandBar.open).toBe(false);
    act(() => { store().setPresentation({ active: true, scene: 2 }); store().openCommandBar("x"); });
    expect(screen.getByTestId("command-composer")).toBeTruthy();
  });
});

describe("the composer", () => {
  it("starts with the selected scenario's words, maps free text honestly, and hands the mission to the team", () => {
    wrap(<CommandBar />);
    act(() => { store().openCommandBar(); });
    const input = screen.getByTestId("command-input") as HTMLTextAreaElement;
    expect(input.value).toBe(hero().prompt.vi);
    expect(screen.getByTestId("scenario-map").textContent).toMatch(/^Kịch bản: /);
    fireEvent.change(input, { target: { value: "xyzzy qwerty" } });
    expect(screen.getByTestId("scenario-map").textContent).toMatch(/chưa hiểu/);
    const other = store().missions[1];
    fireEvent.click(screen.getByTestId(`command-template-${other.id}`));
    expect((screen.getByTestId("command-input") as HTMLTextAreaElement).value).toBe(other.prompt.vi);
    fireEvent.change(screen.getByTestId("command-input"), { target: { value: "xyzzy qwerty" } });
    fireEvent.click(screen.getByTestId("command-start"));
    const s = store();
    expect(s.commandBar.open).toBe(false);
    expect(s.commission.phase).toBe("briefing");
    expect(s.commission.prompt).toBe("xyzzy qwerty");
    expect(s.camera.preset).toBe("follow-workflow");
    expect(s.panelOpen).toBe(false);
    expect(s.autoPilot).toBe(false);
    expect(screen.getByTestId("mobilisation")).toBeTruthy();
    expect(screen.getByTestId("mobilisation-prompt").textContent).toBe("xyzzy qwerty");
  });
  it("⌘Enter hands it over too", () => {
    wrap(<CommandBar />);
    act(() => { store().openCommandBar(); });
    fireEvent.keyDown(screen.getByTestId("command-input"), { key: "Enter", metaKey: true });
    expect(store().commission.phase).toBe("briefing");
    expect(store().commission.prompt).toBe(hero().prompt.vi);
  });
  it("listens in vi-VN only when asked, warns about the provider, and fills the text", () => {
    const started: { lang: string }[] = [];
    let instance: { onresult: ((e: unknown) => void) | null; onend: (() => void) | null } | null = null;
    class FakeRecognition {
      lang = ""; continuous = true; interimResults = false;
      onresult: ((e: unknown) => void) | null = null; onerror = null; onend: (() => void) | null = null;
      start() { started.push({ lang: this.lang }); instance = this; }
      stop() { this.onend?.(); }
      abort() {}
    }
    (window as unknown as Record<string, unknown>).webkitSpeechRecognition = FakeRecognition;
    try {
      wrap(<CommandBar />);
      act(() => { store().openCommandBar(); });
      expect(started).toHaveLength(0);
      expect(screen.getByTestId("command-mic-note").textContent).toMatch(/nhà cung cấp/);
      fireEvent.click(screen.getByTestId("command-mic"));
      expect(started).toEqual([{ lang: "vi-VN" }]);
      act(() => { (instance as unknown as { onresult: (e: unknown) => void }).onresult({ results: [[{ transcript: "xyzzy qwerty" }]] }); });
      expect((screen.getByTestId("command-input") as HTMLTextAreaElement).value).toBe("xyzzy qwerty");
      expect(screen.getByTestId("scenario-map").textContent).toContain(selectMission(store()).title.vi);
    } finally {
      delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
    }
  });
  it("offers no microphone without a speech API", () => {
    wrap(<CommandBar />);
    act(() => { store().openCommandBar(); });
    expect(screen.queryByTestId("command-mic")).toBeNull();
  });
  it("dims the office behind the words and holds the attract loop; a click beside it closes and the loop resumes", () => {
    wrap(<CommandBar />);
    act(() => { store().setAutoPilot(true); store().autoAdvance(); });
    expect(store().playback).toBe("running");
    act(() => { store().openCommandBar(); });
    expect(screen.getByTestId("command-scrim")).toBeTruthy();
    expect(screen.getByTestId("command-hold").textContent).toMatch(/Đang chờ nhiệm vụ mới/);
    expect(store().playback).toBe("paused");
    fireEvent.click(screen.getByTestId("command-scrim"));
    expect(store().commandBar.open).toBe(false);
    expect(screen.queryByTestId("command-scrim")).toBeNull();
    expect(store().playback).toBe("running");
    expect(store().commission.phase).toBe("idle");
    // The executive's own run is not held, and the composer says nothing about a hold.
    act(() => { store().startMission(); store().openCommandBar(); });
    expect(store().playback).toBe("running");
    expect(screen.queryByTestId("command-hold")).toBeNull();
    // No scrim in the show: the presentation card and the detail panel stay readable.
    act(() => { store().closeCommandBar(); store().setPresentation({ active: true, scene: 2 }); store().openCommandBar("x"); });
    expect(screen.getByTestId("command-composer")).toBeTruthy();
    expect(screen.queryByTestId("command-scrim")).toBeNull();
  });
});

describe("the mobilisation", () => {
  it("plays briefing → planning → mobilizing (one name per beat) → running, in order, on real timers", () => {
    vi.useFakeTimers();
    const phases: string[] = [];
    const unsub = useStore.subscribe((s) => s.commission.phase, (p) => phases.push(p));
    wrap(<CommandBar />);
    act(() => { store().giveMission(hero().id, "x"); });
    const order = rollCallOrder(hero());
    expect(screen.getByTestId("mobilisation").getAttribute("data-phase")).toBe("briefing");
    act(() => { vi.advanceTimersByTime(BRIEFING_MS); });
    expect(store().commission.phase).toBe("planning");
    expect(screen.getAllByTestId("plan-line").length).toBeGreaterThanOrEqual(1);
    act(() => { vi.advanceTimersByTime(planningDurationMs(hero().steps.length)); });
    expect(store().commission.phase).toBe("mobilizing");
    expect(screen.getByTestId("roll-call")).toBeTruthy();
    // The plan folds into one mark per step so the roll call has the room (1280×720 fits whole).
    expect(screen.queryAllByTestId("plan-line")).toHaveLength(0);
    expect(screen.getAllByTestId("plan-mark")).toHaveLength(hero().steps.length);
    expect(screen.getByTestId("mobilisation-plan-folded").textContent).toContain(`${hero().steps.length} bước`);
    expect(screen.getByTestId("roll-call-count").textContent).toContain(`0/${order.length}`);
    act(() => { vi.advanceTimersByTime(0); }); // the first name is called at once
    expect(screen.getByTestId("roll-call-count").textContent).toContain(`1/${order.length}`);
    act(() => { vi.advanceTimersByTime(ROLL_CALL_GAP_MS); });
    expect(store().commission.workerIds).toEqual(order.slice(0, 2).map((e) => e.workerId));
    expect(screen.getByTestId(`roll-call-${order[1].workerId}`).getAttribute("data-summoned")).toBe("true");
    expect(screen.getByTestId(`roll-call-${order[2].workerId}`).getAttribute("data-summoned")).toBe("false");
    act(() => { vi.advanceTimersByTime(rollCallDurationMs(order.length)); });
    expect(store().commission.phase).toBe("running");
    expect(store().commission.workerIds).toEqual(order.map((e) => e.workerId));
    expect(phases).toEqual(["briefing", "planning", "mobilizing", "running"]);
    // The sequence collapses into the strip.
    expect(screen.queryByTestId("mobilisation")).toBeNull();
    expect(screen.getByTestId("command-bar").getAttribute("data-phase")).toBe("running");
    expect(screen.getByTestId("command-prompt").textContent).toBe("x");
    unsub();
  });
  it("is instant under reduced motion, still passing every phase", () => {
    vi.useFakeTimers();
    act(() => { store().setReducedMotion(true); });
    const phases: string[] = [];
    const unsub = useStore.subscribe((s) => s.commission.phase, (p) => phases.push(p));
    wrap(<CommandBar />);
    act(() => { store().giveMission(hero().id, "x"); });
    // Each phase schedules the next from its own render: flush a few zero-length rounds.
    for (let i = 0; i < 5; i++) act(() => { vi.advanceTimersByTime(1); });
    expect(store().commission.phase).toBe("running");
    expect(store().commission.workerIds).toEqual(rollCallOrder(hero()).map((e) => e.workerId));
    expect(phases).toEqual(["briefing", "planning", "mobilizing", "running"]);
    unsub();
  });
  it("names the coordinator, the executive's words and the status", () => {
    wrap(<CommandBar />);
    act(() => { store().giveMission(hero().id, "Việc gì cần tôi quyết định?"); });
    const coordinator = coordinatorOf(hero(), store().workers)!;
    const status = screen.getByTestId("mobilisation-status").textContent ?? "";
    expect(status).toContain(coordinator.name);
    expect(status).toMatch(/đang tiếp nhận/);
    expect(screen.getByTestId("mobilisation").textContent).toContain("Điều phối viên AI");
    expect(screen.getByTestId("mobilisation").textContent).not.toMatch(/agent|archetype|op-chain/i); // naming-ignore: asserts the banned words are absent
  });
});

describe("RollCall", () => {
  it("lights the called names in order, with what they do and the step they own", () => {
    const m = hero();
    const entries = rollCallOrder(m);
    const { rerender } = render(<RollCall mission={m} entries={entries} workers={store().workers} summoned={[]} />);
    expect(screen.getByTestId("roll-call-count").textContent).toContain(`0/${entries.length}`);
    for (const e of entries) expect(screen.getByTestId(`roll-call-${e.workerId}`).getAttribute("data-summoned")).toBe("false");
    const first = entries[0];
    rerender(<RollCall mission={m} entries={entries} workers={store().workers} summoned={[first.workerId]} />);
    const row = screen.getByTestId(`roll-call-${first.workerId}`);
    expect(row.getAttribute("data-summoned")).toBe("true");
    expect(row.getAttribute("aria-current")).toBe("true");
    const w = store().workers.find((x) => x.id === first.workerId)!;
    expect(row.textContent).toContain(w.name);
    expect(row.textContent).toContain(`Bước ${first.stepIndex}: ${m.steps[first.stepIndex - 1].name.vi}`);
    // Nothing on a row is cut mid-word: no truncation anywhere in the roll call.
    expect(screen.getByTestId("roll-call").querySelectorAll(".truncate, .line-clamp-1, .line-clamp-2")).toHaveLength(0);
    expect(within(row).queryByText("chờ gọi")).toBeNull();
    expect(screen.getByTestId("roll-call-count").textContent).toContain(`1/${entries.length}`);
  });
});

describe("the strip", () => {
  it("says who is on which step, that the camera follows, waits for the executive's approval and ends done", () => {
    const m = store().missions.find((x) => x.events.some((e) => e.type === "approval.decided"))!;
    const decided = m.events.find((e) => e.type === "approval.decided")!;
    if (decided.type !== "approval.decided") throw new Error("no gate");
    wrap(<CommandBar />);
    act(() => { store().giveMission(m.id, "x"); store().advanceCommission("running"); });
    const firstStart = m.events.find((e) => e.type === "step.started")!;
    act(() => { store().seek(firstStart.t + 1000); });
    const strip = screen.getByTestId("command-bar");
    expect(within(strip).getByTestId("command-status").textContent).toContain("Đội ngũ đang làm việc");
    expect(within(strip).getByTestId("command-camera").textContent).toMatch(/Camera/);
    expect(within(strip).getByTestId("command-step").textContent).toContain(m.steps[0].name.vi);
    // The gate: the clock stands still and the strip asks the executive.
    act(() => { store().seek(decided.t - 1); useStore.setState({ playback: "running" }); });
    expect(within(strip).getByTestId("command-status").textContent).toContain("Đang chờ anh/chị duyệt");
    fireEvent.click(within(strip).getByTestId("command-approve"));
    expect(store().approvalsGranted).toEqual([decided.stepId]);
    expect(within(strip).queryByTestId("command-approve")).toBeNull();
    act(() => { store().seek(m.durationMs); });
    expect(store().commission.phase).toBe("done");
    expect(screen.getByTestId("command-status").textContent).toContain("Nhiệm vụ hoàn tất");
    // The words and the step wrap whole; nothing on the strip is truncated.
    expect(strip.querySelectorAll(".truncate, .line-clamp-1, .line-clamp-2")).toHaveLength(0);
    // The shell's Value Reveal has the end of the story (its store is the one truth): the strip waits until the executive continues.
    act(() => { useReveal.setState({ end: { seq: 1, missionId: m.id, phase: "completed" }, dismissedSeq: 0 }); });
    expect(screen.queryByTestId("command-bar")).toBeNull();
    expect(screen.queryByTestId("command-pill")).toBeNull();
    act(() => { useReveal.getState().dismiss(); });
    expect(screen.getByTestId("command-status").textContent).toContain("Nhiệm vụ hoàn tất");
    fireEvent.click(screen.getByTestId("command-new"));
    expect(store().commandBar.open).toBe(true);
  });
  it("the reveal hides nothing while the office still runs", () => {
    wrap(<CommandBar />);
    act(() => { store().giveMission(hero().id, "x"); store().advanceCommission("running"); store().seek(60_000); });
    act(() => { useReveal.setState({ end: { seq: 7, missionId: hero().id, phase: "completed" }, dismissedSeq: 7 }); });
    expect(screen.getByTestId("command-bar")).toBeTruthy();
  });
  it("a scrub back shows the recorded phases, never the mobilisation again", () => {
    wrap(<CommandBar />);
    act(() => { store().giveMission(hero().id, "x"); store().advanceCommission("running"); store().seek(60_000); });
    expect(screen.getByTestId("command-bar")).toBeTruthy();
    act(() => { store().seek(30_000); });
    expect(store().commission.phase).toBe("idle");
    expect(screen.queryByTestId("command-bar")).toBeNull();
    expect(screen.queryByTestId("mobilisation")).toBeNull();
    expect(screen.getByTestId("command-pill")).toBeTruthy();
    expect(store().snapshot.tMs).toBe(30_000);
  });
});

describe("sequence helpers", () => {
  it("roll call: every worker but the coordinator, once, in plan order", () => {
    const m = hero();
    const order = rollCallOrder(m);
    const ids = order.map((e) => e.workerId);
    expect(ids).not.toContain(m.steps[0].workerId);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids).toEqual([...new Set(m.steps.slice(1).map((s) => s.workerId).filter((id) => id !== m.steps[0].workerId))]);
    for (const e of order) expect(m.steps[e.stepIndex - 1].workerId).toBe(e.workerId);
    expect(rollCallOrder({ steps: [] })).toEqual([]);
  });
  it("timing: 400–600 ms per name, holds at the end of plan and roll call", () => {
    expect(ROLL_CALL_GAP_MS).toBeGreaterThanOrEqual(400);
    expect(ROLL_CALL_GAP_MS).toBeLessThanOrEqual(600);
    expect(summonAtMs(0)).toBe(0);
    expect(summonAtMs(3)).toBe(3 * ROLL_CALL_GAP_MS);
    expect(rollCallDurationMs(1)).toBe(ROLL_CALL_HOLD_MS);
    expect(rollCallDurationMs(4)).toBe(3 * ROLL_CALL_GAP_MS + ROLL_CALL_HOLD_MS);
    expect(planningDurationMs(1)).toBe(PLAN_HOLD_MS);
    expect(planningDurationMs(8)).toBe(7 * PLAN_LINE_MS + PLAN_HOLD_MS);
  });
  it("plan lines follow the script or the brisk cadence, whichever is further", () => {
    const m = hero();
    expect(visiblePlanLines(m, 0, 0)).toBe(1);
    expect(visiblePlanLines(m, 0, PLAN_LINE_MS * 2)).toBe(3);
    expect(visiblePlanLines(m, 0, PLAN_LINE_MS * 100)).toBe(m.steps.length);
    expect(visiblePlanLines(m, m.durationMs, 0)).toBe(m.steps.length);
    expect(visiblePlanLines({ ...m, steps: [] }, 0, 1000)).toBe(0);
  });
});
