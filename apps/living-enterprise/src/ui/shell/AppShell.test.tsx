/**
 * Render-level test of the full-bleed shell (jsdom): rail names + aria-current, five KPI tiles and
 * their provenance, panel closed on /office and open elsewhere (through the real App), roster →
 * drawer → Esc, one-line filters, transport + scrubber, the current step's prominence, the HUD not
 * repeating the timeline, and the intro hiding the chrome with its fail-safes. The 3D scene is not
 * rendered (jsdom has no WebGL). Geometry that needs real layout is covered in e2e/smoke.spec.ts.
 * Worker and department copy is read from the store: demo content is re-themed independently.
 * Plain DOM assertions on purpose — jest-dom matchers are not a dependency of this app.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { IDLE_COMMISSION, selectMission, selectWorkerState, useStore, VIEWS } from "@/engine/store";
import { rollCallOrder } from "@/ui/mission/commissionSequence";
import { workerEconomy, workforceKpis } from "@/domain/economics";
import { MODEL_PRICING, tokenCostUsd } from "@/domain/pricing";
import type { Worker } from "@/domain/types";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { t, setLocale } from "@/i18n";
import App from "@/App";
import { usd } from "@/ui/charts";
import { money } from "@/ui/shell/money";
import { PRODUCT } from "@/ui/labels";
import { AppShell } from "@/ui/AppShell";
import { KpiBar } from "@/ui/KpiBar";
import { ColleaguesPanel } from "@/ui/ColleaguesPanel";
import { TimelineBar } from "@/ui/TimelineBar";
import { WorkerProfilePanel } from "@/ui/WorkerProfilePanel";
import { IntroOverlay } from "@/ui/IntroOverlay";
import { MissionHud } from "@/ui/MissionHud";
import { useDemoLabels } from "@/ui/common";

// These tests check where each DEMO badge sits, so the badges are switched on (Settings → "Hiện nhãn
// DEMO"); that they are hidden by default is tested in shell/displayLayers.test.tsx.
beforeEach(() => { useDemoLabels.setState({ show: true }); });


const text = (el: Element | null): string => el?.textContent ?? "";
const attr = (el: Element | null, name: string): string | null => el?.getAttribute(name) ?? null;
const store = () => useStore.getState();
const SELF_HOSTED_MODEL = Object.values(MODEL_PRICING).find((m) => m.kind === "self-hosted")!.model;
const API_MODEL = Object.values(MODEL_PRICING).find((m) => m.kind === "api")!.model;
const LONG_NAME = "An Điều Tra Đơn Hàng Thanh Toán Liên Kênh";

/** Replace the roster the way the adapter does. `resetStore` restores it. */
function useRoster(map: (w: Worker) => Worker) {
  store().setLive({ state: "disconnected" }, DEMO_WORKERS.map(map));
}

/** A canvas placeholder keeps the intro in "pending"; without one the overlay moves on by itself. */
function Harness({ withCanvas = false }: { withCanvas?: boolean }) {
  return (
    <MemoryRouter initialEntries={["/colleagues"]}>
      <Routes>
        <Route
          path="/:view"
          element={
            <AppShell stage={withCanvas ? <div data-testid="office-canvas" /> : null} top={<KpiBar />} right={<ColleaguesPanel />} bottom={<TimelineBar />}>
              <MissionHud />
              <WorkerProfilePanel />
              <IntroOverlay />
            </AppShell>
          }
        />
      </Routes>
    </MemoryRouter>
  );
}

function resetStore() {
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  const s = store();
  s.setLive({ state: "disconnected" }, DEMO_WORKERS);
  s.reset();
  s.selectWorker(null);
  s.hoverWorker(null);
  s.focusDepartment(null);
  s.setIntro("pending");
  s.setMode("demo");
  s.setLiveSummary(null);
  s.setPanelOpen(true);
  s.setAutoPilot(false);
  s.setPresentation({ active: false, scene: 0 });
  s.setDisplayPreset("watch");
}

/** A moment when some step has already finished and another one is running. */
function midRunTime(): { t: number; runningId: string; finishedId: string } {
  const mission = selectMission(store());
  for (const ev of mission.events) {
    store().seek(ev.t);
    const steps = store().snapshot.steps;
    const running = mission.steps.find((s) => steps[s.id].status === "running");
    const finished = mission.steps.find((s) => steps[s.id].status === "succeeded");
    if (running && finished) return { t: ev.t, runningId: running.id, finishedId: finished.id };
  }
  throw new Error("mission has no moment with a finished and a running step");
}

describe("full-bleed shell", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); resetStore(); });
  afterEach(() => { cleanup(); resetStore(); });

  it("gives every rail link an accessible name and marks the active view", () => {
    render(<Harness />);
    const links = within(screen.getByTestId("nav-rail")).getAllByRole("link");
    expect(links).toHaveLength(VIEWS.length);
    expect(attr(links[0], "href")).toBe("/office");
    expect(attr(links[1], "aria-current")).toBe("page");
    expect(attr(links[0], "aria-current")).toBeNull();
    expect(screen.getByRole("link", { name: "Kinh tế nhân lực số" })).toBeTruthy();
    expect(text(screen.getByTestId("nav-tooltip-economy"))).toBe("Kinh tế nhân lực số");
  });

  it("re-opens a closed panel when the current view is selected again in the rail", () => {
    render(<Harness />);
    act(() => store().setPanelOpen(false));
    fireEvent.click(screen.getByRole("link", { name: "Đồng nghiệp" }));
    expect(store().panelOpen).toBe(true);
  });

  // final-fix review (overview, floor-0): in the calm "watch" display the rail sat at 60 % and the people showed through it.
  it("keeps the rail solid in every display, the calm watch one included", () => {
    render(<Harness />);
    for (const preset of ["watch", "lead", "detail"] as const) {
      act(() => store().setDisplayPreset(preset));
      const slot = screen.getByTestId("nav-rail-slot");
      const rail = screen.getByTestId("nav-rail");
      expect(slot.className, preset).not.toMatch(/opacity-/);
      expect(rail.className, preset).toContain("bg-card-solid");
      expect(rail.className, preset).not.toMatch(/\bglass\b|opacity-/);
    }
  });

  it("shows exactly five headline tiles with full values and a simulated tag", () => {
    render(<Harness />);
    const bar = screen.getByTestId("kpi-bar");
    const tiles = ["value", "hours", "cost", "success", "active"];
    expect(within(bar).getAllByRole("link")).toHaveLength(5);
    for (const id of tiles) expect(within(bar).getByTestId(`kpi-${id}`)).toBeTruthy();
    const s = store();
    const k = workforceKpis(s.workers.map((w) => workerEconomy(w, w.model ? tokenCostUsd(w.model, w.stats.tokens) : 0)), 0);
    expect(text(within(bar).getByTestId("kpi-value-value"))).toBe(money(k.businessValueUsd));
    expect(text(within(bar).getByTestId("kpi-value-label"))).toBe("Giá trị kinh doanh");
    expect(text(within(bar).getByTestId("kpi-provenance"))).toContain("Mô phỏng");
    // Tiles size to their content: the value must never be cut by CSS.
    for (const id of tiles) expect(within(bar).getByTestId(`kpi-${id}-value`).className).not.toMatch(/truncate|overflow-hidden/);
  });

  it("links each tile to the panel that holds its detail", () => {
    render(<Harness />);
    expect(attr(screen.getByTestId("kpi-value"), "href")).toBe("/economy");
    expect(attr(screen.getByTestId("kpi-hours"), "href")).toBe("/performance");
    expect(attr(screen.getByTestId("kpi-active"), "href")).toBe("/colleagues");
  });

  it("formats money like the panels, so one screen cannot show two notations", () => {
    render(<Harness />);
    const k = workforceKpis(store().workers.map((w) => workerEconomy(w, w.model ? tokenCostUsd(w.model, w.stats.tokens) : 0)), 0);
    setLocale("en");
    cleanup();
    render(<Harness />);
    expect(text(screen.getByTestId("kpi-cost-value"))).toBe(money(k.totalCostUsd));
    expect(text(screen.getByTestId("kpi-cost-value"))).toContain(new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 }).format(k.totalCostUsd));
    setLocale("vi");
    cleanup();
    render(<Harness />);
    expect(text(screen.getByTestId("kpi-cost-value"))).toContain(new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(k.totalCostUsd));
  });

  it("explains a self-hosted roster's $0 LLM line on the cost tile", () => {
    useRoster((w) => (w.model ? { ...w, model: SELF_HOSTED_MODEL } : w));
    render(<Harness />);
    expect(attr(screen.getByTestId("kpi-cost"), "title")).toContain("tự vận hành");
    expect(attr(screen.getByTestId("kpi-cost"), "aria-label")).toContain("tự vận hành");
  });

  it("keeps the LLM share on the cost tile when models are billed per token", () => {
    useRoster((w) => (w.model ? { ...w, model: API_MODEL } : w));
    render(<Harness />);
    expect(attr(screen.getByTestId("kpi-cost"), "title")).toMatch(/^LLM chiếm/);
  });

  it("shows where the demo is set, from the label, in both languages", () => {
    render(<Harness />);
    expect(text(screen.getByTestId("product-context"))).toBe(t(PRODUCT.context));
    act(() => setLocale("en"));
    expect(text(screen.getByTestId("product-context"))).toBe(PRODUCT.context.en);
  });

  it("shows the headcount at rest, and how many are busy only while a mission runs", () => {
    render(<Harness />);
    const total = store().workers.length;
    expect(text(screen.getByTestId("kpi-active-value"))).toBe(String(total));
    expect(text(screen.getByTestId("kpi-active-label"))).toBe("Nhân viên số");
    act(() => { store().setIntro("done"); store().startMission(); store().seek(60_000); });
    expect(text(screen.getByTestId("kpi-active-value"))).toMatch(new RegExp(`^\\d+/${total}$`));
    expect(text(screen.getByTestId("kpi-active-label"))).toBe("Nhân viên số đang làm");
    act(() => store().seek(selectMission(store()).durationMs));
    expect(text(screen.getByTestId("kpi-active-value"))).toBe(String(total));
  });

  it("counts the roll call, not the busy fraction, while the coordinator mobilises the team (one number with the panel)", () => {
    render(<Harness />);
    act(() => { store().setIntro("done"); store().startMission(); store().seek(5_000); });
    const mission = selectMission(store());
    const team = rollCallOrder(mission);
    const called = team.slice(0, 1).map((e) => e.workerId);
    act(() => useStore.setState({ commission: { ...store().commission, phase: "mobilizing", workerIds: called } }));
    expect(text(screen.getByTestId("kpi-active-value"))).toBe(`1/${team.length}`);
    expect(text(screen.getByTestId("kpi-active-label"))).toBe("Nhân viên số được huy động");
    act(() => useStore.setState({ commission: { ...store().commission, phase: "running" } }));
    expect(text(screen.getByTestId("kpi-active-value"))).toMatch(new RegExp(`^\\d+/${store().workers.length}$`));
    act(() => useStore.setState({ commission: IDLE_COMMISSION }));
  });

  it("dims the whole chrome, rail included, while the Value Reveal has the stage, and brings it back on Tiếp tục", () => {
    render(<Harness />);
    const mission = DEMO_MISSIONS.find((m) => { store().selectMission(m.id); store().seek(m.durationMs); return store().snapshot.failedSteps === 0; })!;
    act(() => { store().setReducedMotion(true); store().setIntro("done"); store().reset(); });
    const dimmable = screen.getByTestId("chrome-dimmable");
    expect(attr(dimmable, "data-dimmed")).toBe("false");
    expect(dimmable.hasAttribute("inert")).toBe(false);
    act(() => store().seek(mission.durationMs));
    expect(screen.getByTestId("value-reveal")).toBeTruthy();
    expect(attr(dimmable, "data-dimmed")).toBe("true");
    expect(dimmable.hasAttribute("inert")).toBe(true);
    // The KPI strip, the timeline and the rail are all in the dimmed part; the panel toggle dims on its own.
    expect(dimmable.contains(screen.getByTestId("kpi-bar"))).toBe(true);
    expect(dimmable.contains(screen.getByTestId("timeline-bar"))).toBe(true);
    expect(dimmable.contains(screen.getByTestId("nav-rail"))).toBe(true);
    expect(attr(screen.getByTestId("panel-toggle"), "data-dimmed")).toBe("true");
    fireEvent.click(screen.getByTestId("reveal-continue"));
    expect(attr(dimmable, "data-dimmed")).toBe("false");
    expect(dimmable.hasAttribute("inert")).toBe(false);
    expect(attr(screen.getByTestId("panel-toggle"), "data-dimmed")).toBe("false");
    act(() => store().setReducedMotion(false));
  });

  it("never shows a demo number in Live Mode", () => {
    render(<Harness />);
    const demoValue = text(screen.getByTestId("kpi-value-value"));
    const demoCost = text(screen.getByTestId("kpi-cost-value"));
    act(() => store().setMode("live"));
    const bar = screen.getByTestId("kpi-bar");
    for (const id of ["value", "hours", "cost", "success", "active"]) expect(text(within(bar).getByTestId(`kpi-${id}-value`))).toBe("N/A");
    expect(text(bar)).not.toContain(demoValue);
    expect(text(within(bar).getByTestId("kpi-provenance"))).not.toContain("Mô phỏng");
    expect(text(within(bar).getByTestId("kpi-provenance"))).not.toContain("Đo được");

    act(() => store().setLiveSummary({
      window: { from: "2026-10-01", to: "2026-10-31" }, costUsd: 12.5, inputTokens: 1000, outputTokens: 500,
      hoursSaved: 3, valueUsd: null, netValueUsd: null, roiRatio: null,
    }));
    expect(text(within(bar).getByTestId("kpi-cost-value"))).toBe(money(12.5));
    expect(text(within(bar).getByTestId("kpi-cost-label"))).toBe("Chi phí đo được");
    expect(text(within(bar).getByTestId("kpi-cost"))).not.toContain(demoCost);
    expect(text(within(bar).getByTestId("kpi-value-value"))).toBe("N/A");
    expect(text(within(bar).getByTestId("kpi-success-value"))).toBe("N/A");
    expect(text(within(bar).getByTestId("kpi-provenance"))).toContain("Đo được");
  });

  it("does not run the scripted timeline in Live Mode", () => {
    render(<Harness />);
    act(() => store().setMode("live"));
    const bar = screen.getByTestId("timeline-bar");
    expect(within(bar).getByTestId("timeline-live")).toBeTruthy();
    expect(within(bar).queryByTestId("scrubber")).toBeNull();
    expect(within(bar).queryByTestId("demo-badge")).toBeNull();
  });

  it("opens the drawer from the roster, switches tabs and closes with Escape", () => {
    render(<Harness />);
    expect(screen.queryByRole("dialog")).toBeNull();
    const worker = store().workers[0];
    fireEvent.click(within(screen.getByTestId(`colleague-${worker.id}`)).getByRole("button", { name: `Mở hồ sơ ${worker.name}` }));
    expect(store().selectedWorkerId).toBe(worker.id);
    const dialog = screen.getByRole("dialog");
    expect(attr(dialog, "aria-modal")).toBe("true");
    expect(text(within(dialog).getByRole("heading", { level: 2 }))).toBe(worker.baseName ?? worker.name);
    for (const tab of ["Hoạt động", "Năng suất", "Kinh tế", "Lịch sử", "Tổng quan"]) {
      fireEvent.click(within(dialog).getByRole("tab", { name: tab }));
    }
    fireEvent.click(within(dialog).getByRole("tab", { name: "Kinh tế" }));
    expect(within(dialog).getAllByRole("meter")).toHaveLength(5);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(store().selectedWorkerId).toBeNull();
  });

  it("filters the roster by kind, by state and by search, with states in one control", () => {
    render(<Harness />);
    const panel = screen.getByTestId("colleagues-panel");
    const filters = within(panel).getByTestId("roster-filters");
    // Kind chips + one select is what fits one line of a 400 px panel; seven state chips did not.
    expect(within(filters).getAllByRole("button")).toHaveLength(store().humans.length > 0 ? 4 : 3);
    expect(filters.className).not.toContain("flex-wrap");

    const rows = () => within(panel).queryAllByTestId(/^colleague-w/).map((el) => attr(el, "data-testid"));
    const ids = (list: Worker[]) => list.map((w) => `colleague-${w.id}`).sort();
    const workers = store().workers;

    fireEvent.click(within(panel).getByRole("button", { name: "Tự động hoá" }));
    const automation = workers.filter((w) => w.kind === "automation");
    expect(rows().sort()).toEqual(ids(automation));

    // The state shown, not the base state: the office's background work (Stage 5) moves idle colleagues to WORKING.
    const shown = (w: Worker) => selectWorkerState(store(), w.id);
    const state = shown(automation[0]);
    fireEvent.change(within(panel).getByRole("combobox", { name: "Lọc theo trạng thái" }), { target: { value: state } });
    expect(rows().sort()).toEqual(ids(automation.filter((w) => shown(w) === state)));

    fireEvent.change(within(panel).getByRole("combobox", { name: "Lọc theo trạng thái" }), { target: { value: "all" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Tất cả" }));
    const target = workers[workers.length - 1];
    fireEvent.change(within(panel).getByRole("searchbox"), { target: { value: t(target.role) } });
    expect(rows()).toContain(`colleague-${target.id}`);
    expect(rows().length).toBeLessThan(workers.length);
  });

  it("focuses a department from its header (toggle); a department with nobody in it is not listed", () => {
    render(<Harness />);
    const { workers, humans, departments } = store();
    const occupied = (id: string) => workers.some((w) => w.department === id) || humans.some((h) => h.department === id);
    const dept = departments.find((d) => occupied(d.id))!;
    expect(dept).toBeTruthy();
    const header = within(screen.getByTestId(`dept-${dept.id}`)).getByRole("button", { name: new RegExp(t(dept.name)) });
    fireEvent.click(header);
    expect(store().focusedDepartment).toBe(dept.id);
    expect(attr(header, "aria-pressed")).toBe("true");
    fireEvent.click(header);
    expect(store().focusedDepartment).toBeNull();
    // The executive zone holds no desks (src/demo/workers.ts): an empty group would be a header over nothing.
    for (const d of departments.filter((d) => !occupied(d.id))) expect(screen.queryByTestId(`dept-${d.id}`)).toBeNull();
  });

  it("drives playback from the transport and keeps scrubber + step strip", () => {
    render(<Harness />);
    const bar = screen.getByTestId("timeline-bar");
    const play = within(bar).getByTestId("play-button");
    fireEvent.click(play);
    expect(store().playback).toBe("running");
    expect(text(within(bar).getByTestId("timeline-status"))).toBe("Đang chạy");
    expect(within(bar).getByTestId("timeline-status").className).toContain("whitespace-nowrap");
    expect(within(bar).getByTestId("clock").className).toContain("whitespace-nowrap");
    fireEvent.click(play);
    expect(store().playback).toBe("paused");
    const scrubber = within(bar).getByTestId("scrubber") as HTMLInputElement;
    const mission = selectMission(store());
    expect(Number(scrubber.max)).toBe(mission.durationMs);
    fireEvent.change(scrubber, { target: { value: "60000" } });
    expect(store().tMs).toBe(60_000);
    expect(within(bar).getByTestId("step-strip").querySelectorAll("li")).toHaveLength(mission.steps.length);
    fireEvent.click(within(bar).getByTestId("reset-button"));
    expect(store().tMs).toBe(0);
  });

  it("makes the running step the most prominent chip", () => {
    render(<Harness />);
    let moment!: ReturnType<typeof midRunTime>;
    act(() => { moment = midRunTime(); });
    const strip = screen.getByTestId("step-strip");
    const running = strip.querySelector(`[data-step-id="${moment.runningId}"]`) as HTMLElement;
    const finished = strip.querySelector(`[data-step-id="${moment.finishedId}"]`) as HTMLElement;
    expect(attr(running, "data-current")).toBe("true");
    expect(attr(finished, "data-current")).toBeNull();
    // Solid fill + glow against an outline; the old chip pulsed its whole opacity below the finished ones.
    expect(running.className).toContain("bg-status-info");
    expect(running.className).toContain("shadow-");
    expect(running.className).not.toContain("animate-pulse");
    expect(finished.className).not.toMatch(/\bbg-status/);
    expect(text(running)).toContain("Đang chạy");
  });

  it("keeps long worker names whole: on the running chip, and named on every other", () => {
    useRoster((w) => ({ ...w, name: LONG_NAME }));
    render(<Harness />);
    let moment!: ReturnType<typeof midRunTime>;
    act(() => { moment = midRunTime(); });
    const strip = screen.getByTestId("step-strip");
    const running = strip.querySelector(`[data-step-id="${moment.runningId}"]`) as HTMLElement;
    const finished = strip.querySelector(`[data-step-id="${moment.finishedId}"]`) as HTMLElement;
    expect(text(running)).toContain(LONG_NAME);
    expect(running.className).not.toMatch(/truncate|max-w/);
    expect(attr(finished, "aria-label")).toContain(LONG_NAME);
    expect(attr(finished, "title")).toContain(LONG_NAME);
  });

  it("gives a long worker name its own line in the roster and the drawer", () => {
    useRoster((w) => ({ ...w, name: LONG_NAME, baseName: undefined }));
    render(<Harness />);
    const id = store().workers[0].id;
    const row = screen.getByTestId(`colleague-${id}`);
    const name = within(row).getByTestId("colleague-name");
    expect(text(name)).toBe(LONG_NAME);
    expect(name.className).not.toContain("truncate");
    const open = within(row).getByRole("button", { name: `Mở hồ sơ ${LONG_NAME}` });
    expect(attr(open, "title")).toContain(LONG_NAME);
    fireEvent.click(open);
    const heading = within(screen.getByRole("dialog")).getByRole("heading", { level: 2 });
    expect(text(heading)).toBe(LONG_NAME);
    expect(heading.className).not.toContain("truncate");
  });

  it("says why a self-hosted worker's LLM cost is $0 in the drawer", () => {
    useRoster((w) => (w.kind === "ai" ? { ...w, model: SELF_HOSTED_MODEL } : w));
    render(<Harness />);
    const ai = store().workers.find((w) => w.kind === "ai")!;
    act(() => store().selectWorker(ai.id));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("tab", { name: "Kinh tế" }));
    expect(text(screen.getByTestId("salary-breakdown"))).toContain("không có phí theo token");
    expect(text(screen.getByTestId("token-economics"))).toContain("tự vận hành");
  });

  it("does not explain away the LLM cost of a worker billed per token", () => {
    useRoster((w) => (w.kind === "ai" ? { ...w, model: API_MODEL } : w));
    render(<Harness />);
    const ai = store().workers.find((w) => w.kind === "ai")!;
    act(() => store().selectWorker(ai.id));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("tab", { name: "Kinh tế" }));
    expect(text(screen.getByTestId("salary-breakdown"))).not.toContain("không có phí theo token");
  });

  it("captions the newest event, in full, without the token noise", () => {
    render(<Harness />);
    const mission = selectMission(store());
    const tokenIdx = mission.events.findIndex((ev, i) => ev.type === "tokens" && mission.events[i - 1]?.type !== "tokens");
    expect(screen.queryByTestId("activity-ticker")).toBeNull();
    act(() => store().seek(mission.events[tokenIdx].t));
    const caption = text(screen.getByTestId("activity-ticker"));
    expect(caption.length).toBeGreaterThan(0);
    expect(caption).not.toMatch(/token/i);
    expect(screen.getByTestId("activity-ticker").innerHTML).not.toMatch(/truncate|line-clamp/);
  });

  it("leaves the DEMO badge to the numbers it tags: not on the timeline", () => {
    render(<Harness />);
    expect(within(screen.getByTestId("timeline-bar")).queryByTestId("demo-badge")).toBeNull();
    expect(within(screen.getByTestId("header")).getByTestId("demo-badge")).toBeTruthy();
  });

  it("names the autopilot in the timeline only while it is on", () => {
    render(<Harness />);
    expect(screen.queryByTestId("autopilot-chip")).toBeNull();
    act(() => store().setAutoPilot(true));
    expect(screen.getByTestId("autopilot-chip")).toBeTruthy();
    act(() => store().pause());
    act(() => store().setAutoPilot(false));
    expect(screen.queryByTestId("autopilot-chip")).toBeNull();
  });

  it("keeps the HUD to what the timeline does not show", () => {
    store().setPanelOpen(false);
    render(<Harness />);
    act(() => { store().setIntro("done"); store().startMission(); store().seek(60_000); });
    const hud = screen.getByTestId("mission-hud");
    const mission = selectMission(store());
    // The HUD names nobody, so long worker names cannot clip anything in it.
    for (const w of store().workers) expect(text(hud)).not.toContain(w.name);
    expect(text(hud)).not.toContain(text(screen.getByTestId("timeline-status")));
    expect(text(hud)).not.toContain(mission.title.vi);
    expect(within(hud).queryByRole("progressbar")).toBeNull();
    expect(text(hud)).toContain("Token");
    expect(within(hud).getByTestId("demo-badge")).toBeTruthy();
  });

  it("shows the value on the HUD when the mission finishes", () => {
    render(<Harness />);
    const mission = DEMO_MISSIONS.find((m) => {
      store().selectMission(m.id);
      store().seek(m.durationMs);
      return store().snapshot.failedSteps === 0;
    })!;
    act(() => { store().setReducedMotion(true); store().setIntro("done"); store().reset(); store().seek(mission.durationMs); });
    // The reveal has the stage first; Tiếp tục settles it into the HUD record.
    expect(text(screen.getByTestId("reveal-value"))).toBe(usd(mission.estimatedValueUsd, 0));
    fireEvent.click(screen.getByTestId("reveal-continue"));
    expect(text(screen.getByTestId("hud-value"))).toBe(usd(mission.estimatedValueUsd, 0));
    act(() => store().setReducedMotion(false));
  });

  it("labels the HUD's costs plainly when the whole mission runs on self-hosted models", () => {
    store().setPanelOpen(false);
    const original = selectMission(store());
    const hosted = { ...original, events: original.events.map((ev) => (ev.type === "tokens" ? { ...ev, model: SELF_HOSTED_MODEL } : ev)) };
    useStore.setState({ missions: DEMO_MISSIONS.map((m) => (m.id === original.id ? hosted : m)) });
    render(<Harness />);
    act(() => { store().setIntro("done"); store().seek(original.durationMs / 2); });
    const hud = text(screen.getByTestId("mission-hud"));
    expect(hud).toContain("Chi phí AI");
    expect(hud).toContain("Hạ tầng");
    expect(hud).not.toContain("Tổng");
    // The number itself says why it is $0 (review: "$0 AI" read as a stuck counter).
    expect(text(screen.getByTestId("hud-run-ai"))).toBe("$0 (mô hình tự vận hành)");
    expect(store().snapshot.llmCostUsd).toBe(0);
    // Money on the HUD never shows more than two decimals ("$0,2667" was read as a glitch).
    expect(text(screen.getByTestId("hud-run-infra"))).not.toMatch(/[.,]\d{3,}/);
  });

  it("hides the running cost beside an open panel or profile, keeping what asks for attention", () => {
    store().setPanelOpen(true);
    render(<Harness />);
    act(() => { store().setIntro("done"); store().startMission(); store().seek(60_000); });
    expect(screen.queryByTestId("hud-run-tokens")).toBeNull();
    act(() => store().setPanelOpen(false));
    expect(screen.getByTestId("hud-run-tokens")).toBeTruthy();
    act(() => store().selectWorker(store().workers[0].id));
    expect(screen.queryByTestId("hud-run-tokens")).toBeNull();
    act(() => store().selectWorker(null));
  });

  it("does not call it self-hosted when any call is billed per token", () => {
    store().setPanelOpen(false);
    const original = selectMission(store());
    const billed = { ...original, events: original.events.map((ev) => (ev.type === "tokens" ? { ...ev, model: API_MODEL } : ev)) };
    useStore.setState({ missions: DEMO_MISSIONS.map((m) => (m.id === original.id ? billed : m)) });
    render(<Harness />);
    act(() => { store().setIntro("done"); store().seek(original.durationMs / 2); });
    expect(text(screen.getByTestId("mission-hud"))).not.toContain("tự vận hành");
  });
});

describe("intro and chrome", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); resetStore(); });
  afterEach(() => { cleanup(); resetStore(); });

  const chromeHidden = () => {
    const chrome = screen.getByTestId("chrome");
    return chrome.style.visibility === "hidden" && chrome.hasAttribute("inert");
  };

  it("gives the screen to the intro, then brings the chrome back", () => {
    render(<Harness withCanvas />);
    expect(store().intro).toBe("pending");
    expect(chromeHidden()).toBe(true);
    act(() => store().setIntro("playing"));
    expect(chromeHidden()).toBe(true);
    expect(screen.getByTestId("right-panel").closest("[data-open]")?.getAttribute("data-open")).toBe("false");
    fireEvent.click(screen.getByTestId("skip-intro"));
    expect(store().intro).toBe("done");
    expect(chromeHidden()).toBe(false);
    // The closing card no longer repeats the product's name (IntroOverlay.test.tsx): it says what the visitor is about to see.
    expect(text(screen.getByTestId("intro-title-card"))).toContain("Gặp đồng nghiệp số");
  });

  it("does not strand the app in pending when there is no canvas (no WebGL)", () => {
    render(<Harness />);
    expect(store().intro).toBe("done");
    expect(chromeHidden()).toBe(false);
  });

  it("keeps the chrome during presentation, which places its card around it by test id", () => {
    render(<Harness />);
    act(() => store().setPresentation({ active: true, scene: 1 }));
    expect(chromeHidden()).toBe(false);
    // The contract of ui/presentation/useChromeRect.ts (worker-profile only exists while a drawer is open).
    for (const id of ["stage", "nav-rail", "header", "kpi-bar", "timeline-bar", "right-panel"]) expect(screen.getByTestId(id)).toBeTruthy();
    expect(attr(screen.getByTestId("right-panel").closest("[data-open]"), "data-open")).toBe("true");
  });

  it("exposes the drawer under the test id the presentation card avoids", () => {
    render(<Harness />);
    act(() => store().selectWorker("w_incident"));
    expect(attr(screen.getByRole("dialog"), "data-testid")).toBe("worker-profile");
  });
});

describe("App: panel defaults per view", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); resetStore(); store().setPanelOpen(false); });
  afterEach(() => { cleanup(); resetStore(); });

  const panel = () => screen.getByTestId("right-panel");
  const isClosed = () => panel().style.visibility === "hidden" && panel().hasAttribute("inert");

  function renderAt(path: string) {
    render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
  }

  it("starts closed on /office, with a labelled toggle that opens the roster", () => {
    renderAt("/office");
    expect(store().panelOpen).toBe(false);
    expect(isClosed()).toBe(true);
    const toggle = screen.getByTestId("panel-toggle");
    expect(attr(toggle, "aria-expanded")).toBe("false");
    expect(text(toggle)).toContain("Đồng nghiệp");
    fireEvent.click(toggle);
    expect(store().panelOpen).toBe(true);
    expect(isClosed()).toBe(false);
    expect(attr(toggle, "aria-expanded")).toBe("true");
    expect(within(panel()).getByTestId("colleagues-panel")).toBeTruthy();
  });

  it("opens when navigating to another view and closes on the way back to /office", () => {
    renderAt("/office");
    fireEvent.click(screen.getByRole("link", { name: "Kinh tế nhân lực số" }));
    expect(store().view).toBe("economy");
    expect(store().panelOpen).toBe(true);
    expect(within(panel()).getByTestId("economy-panel")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Văn phòng sống" }));
    expect(store().view).toBe("office");
    expect(store().panelOpen).toBe(false);
  });

  it("opens on a deep link to a view, and closing it leaves the view usable", () => {
    // Full detail: the KPI strip and the timeline are layers the calm default leaves out.
    act(() => store().setDisplayPreset("detail"));
    renderAt("/economy");
    expect(store().panelOpen).toBe(true);
    fireEvent.click(screen.getByTestId("panel-toggle"));
    expect(isClosed()).toBe(true);
    expect(store().view).toBe("economy");
    // The way back stays on screen and says what it opens; the rest of the chrome is untouched.
    expect(text(screen.getByTestId("panel-toggle"))).toContain("Kinh tế nhân lực số");
    expect(screen.getByTestId("kpi-bar")).toBeTruthy();
    expect(screen.getByTestId("timeline-bar")).toBeTruthy();
    fireEvent.click(screen.getByTestId("panel-toggle"));
    expect(isClosed()).toBe(false);
  });

  it("steps aside for a profile instead of stacking under it, and comes back", async () => {
    renderAt("/colleagues");
    expect(isClosed()).toBe(false);
    act(() => store().selectWorker(store().workers[0].id));
    expect(panel().style.visibility).toBe("hidden");
    // No delay: a delayed `visibility` waits for a rendered frame, which left it showing for seconds.
    expect(panel().style.transition).toContain("0ms");
    expect(panel().hasAttribute("inert")).toBe(true);
    expect(screen.getByTestId("panel-toggle").style.visibility).toBe("hidden");
    act(() => store().selectWorker(null));
    expect(panel().style.visibility).toBe("visible");
    expect(screen.getByTestId("panel-toggle").style.visibility).toBe("");
    expect(store().panelOpen).toBe(true);
  });

  it("is not lost behind a selection that no longer resolves to anyone", () => {
    renderAt("/colleagues");
    act(() => store().selectWorker("nobody-here"));
    expect(panel().style.visibility).toBe("visible");
    expect(screen.queryByRole("dialog")).toBeNull();
    act(() => store().selectWorker(null));
  });

  it("keeps panel state across closing (it stays mounted)", () => {
    renderAt("/colleagues");
    const search = within(panel()).getByRole("searchbox") as HTMLInputElement;
    fireEvent.change(search, { target: { value: "abc" } });
    fireEvent.click(screen.getByTestId("panel-toggle"));
    fireEvent.click(screen.getByTestId("panel-toggle"));
    expect((within(panel()).getByRole("searchbox") as HTMLInputElement).value).toBe("abc");
  });
});
