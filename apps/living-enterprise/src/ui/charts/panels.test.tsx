/**
 * Runtime smoke of the executive panels against the real store + scripted missions (jsdom).
 * Lives beside the chart tests because that is the only test location this stage owns.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useRef, type ReactNode } from "react";
import { useFocusTrap } from "@/ui/shell/useFocusTrap";
import { COMPANY, COMPANY_COPY } from "@/demo/company";
import scriptSource from "@/ui/presentation/script.ts?raw";
import { fmt, setLocale, t } from "@/i18n";
import { costUsd } from "@/ui/charts";
import { missionEconomy } from "@/domain/economics";
import { DEFAULT_SPEED, selectMission, useStore } from "@/engine/store";
import { MissionControlPanel } from "@/ui/MissionControlPanel";
import { CollaborationPanel } from "@/ui/CollaborationPanel";
import { PerformancePanel } from "@/ui/PerformancePanel";
import { EconomyPanel } from "@/ui/EconomyPanel";
import { TokenIntelligencePanel } from "@/ui/TokenIntelligencePanel";
import { TimeTravelPanel } from "@/ui/TimeTravelPanel";
import { SettingsPanel } from "@/ui/SettingsPanel";
import { PresentationMode } from "@/ui/PresentationMode";
import { COMMAND_AT_SEC, SCENES, SPOTLIGHT_WORKER_ID } from "@/ui/presentation/script";
import { MODEL_PRICING } from "@/domain/pricing";
import { ZERO_TOKENS, type HumanColleague, type Mission, type MissionEvent, type Worker } from "@/domain/types";
import { useDemoLabels } from "@/ui/common";

// These tests check where each DEMO badge sits, so the badges are switched on (Settings → "Hiện nhãn
// DEMO"); that they are hidden by default is tested in shell/displayLayers.test.tsx.
beforeEach(() => { useDemoLabels.setState({ show: true }); });


const wrap = (ui: ReactNode) => render(<MemoryRouter initialEntries={["/mission"]}>{ui}</MemoryRouter>);
const store = () => useStore.getState();

beforeEach(() => {
  const s = store();
  s.setMode("demo");
  s.setPresentation({ active: false, scene: 0 });
  s.selectMission(s.missions[0].id);
  s.selectWorker(null);
});
afterEach(() => { cleanup(); setLocale("vi"); });

describe("MissionControlPanel", () => {
  it("is the detail view: runs the selected scenario through the commission, shows the plan and final results", () => {
    wrap(<MissionControlPanel />);
    const m = selectMission(store());
    // Giving a mission happens on the stage: the panel offers that bar, and a direct run of the scenario.
    expect(screen.getByTestId("open-command-bar")).toBeTruthy();
    expect(screen.queryByTestId("mission-plan")).toBeNull();
    fireEvent.click(screen.getByTestId("start-mission"));
    expect(store().playback).toBe("running");
    expect(store().commission.phase).toBe("briefing");
    expect(store().commission.prompt).toBe(m.prompt.vi);
    expect(store().camera.preset).toBe("follow-workflow");
    // The reader keeps the panel they are looking at.
    expect(store().panelOpen).toBe(true);
    expect(screen.getByTestId("mission-progress").getAttribute("aria-valuenow")).toBe("0");
    // While running: the instruction stays in view, and the plan comes before the scenario list.
    expect(screen.getByTestId("mission-instruction").textContent).toContain(m.prompt.vi);
    const order = screen.getByTestId("mission-instruction").compareDocumentPosition(screen.getByTestId("mission-plan"));
    expect(order & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByTestId("mission-plan").compareDocumentPosition(screen.getByTestId("start-mission")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    act(() => { store().seek(m.durationMs); });
    expect(store().playback).toBe("finished");
    expect(store().commission.phase).toBe("done");
    expect(screen.getByTestId("mission-progress").getAttribute("aria-valuenow")).toBe(String(m.steps.length));
    const results = screen.getByTestId("mission-results");
    expect(within(results).getByText(m.summary.vi)).toBeTruthy();
    // Same value / cost reading as the stage HUD, not a six-digit percentage.
    const econ = missionEconomy(m, store().snapshot);
    expect(within(results).getByTestId("trace-cost").textContent).toContain(costUsd(econ.llmCostUsd));
    expect(within(results).getByText(`×${fmt.int(econ.valueUsd / econ.totalCostUsd)}`)).toBeTruthy();
    // another scenario selects that mission (and leaves the finished run)
    const other = store().missions[1];
    fireEvent.click(screen.getByTestId(`mission-template-${other.id}`));
    expect(store().missionId).toBe(other.id);
    expect(store().commission.phase).toBe("idle");
  });
  it("opens the stage command bar rather than composing here", () => {
    wrap(<MissionControlPanel />);
    expect(screen.queryByTestId("mission-composer")).toBeNull();
    fireEvent.click(screen.getByTestId("open-command-bar"));
    expect(store().commandBar.open).toBe(true);
    act(() => { store().closeCommandBar(); });
  });
  it("disables Start in Live Mode with the capability caveat", () => {
    act(() => { store().setMode("live"); });
    wrap(<MissionControlPanel />);
    expect((screen.getByTestId("start-mission") as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId("open-command-bar") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("mission-demo-note").textContent).toMatch(/ngôn ngữ tự nhiên/);
    // Scripted data stays labelled DEMO.
    expect(within(screen.getByTestId("mission-control")).getByTestId("demo-badge")).toBeTruthy();
  });
  it("leaves playback to the bottom bar: only mission-level actions here", () => {
    wrap(<MissionControlPanel />);
    expect(screen.queryByTestId("transport-toggle")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByTestId("start-mission")).toBeTruthy();
  });
  it("follows the header locale switch without a remount", () => {
    wrap(<MissionControlPanel />);
    expect(screen.getByText("Điều hành nhiệm vụ")).toBeTruthy();
    act(() => { setLocale("en"); });
    expect(screen.getByText("Mission Control")).toBeTruthy();
    expect(screen.getByTestId("open-command-bar").textContent).toContain("Give a mission on the stage");
  });
});

/** A small script with one failing step, one approval decided by a person, one person handing work over. */
function scriptedMission(failing: boolean): Mission {
  const [a, b, c] = store().workers;
  const msg = (x: string) => ({ vi: x, en: x });
  const steps = [
    { id: "s1", name: msg("Bước đầu"), workerId: a.id, inputs: [] },
    { id: "s2", name: msg("Bước hai"), workerId: b.id, inputs: ["s1"], requiresApproval: true },
    { id: "s3", name: msg("Bước ba"), workerId: c.id, inputs: ["s2"] },
  ];
  const events: MissionEvent[] = [
    { t: 0, type: "mission.started" },
    { t: 1000, type: "handoff", stepId: "s1", from: "h_lead", to: a.id, label: msg("giao việc") },
    { t: 1000, type: "step.started", stepId: "s1" },
    { t: 5000, type: "tokens", stepId: "s1", model: "gemma-4-26b", usage: { input: 1000, output: 100, cached: 0 }, latencyMs: 10 },
    { t: 6000, type: "step.completed", stepId: "s1" },
    { t: 6000, type: "step.started", stepId: "s2" },
    { t: 7000, type: "approval.requested", stepId: "s2", title: msg("Duyệt"), risk: "high", approverId: "h_lead" },
    { t: 60000, type: "approval.decided", stepId: "s2", decision: "approved", by: "h_lead" },
    ...(failing
      ? [{ t: 61000, type: "step.failed", stepId: "s2", error: msg("Hết thời gian chờ") } as MissionEvent]
      : [{ t: 61000, type: "step.completed", stepId: "s2" } as MissionEvent, { t: 61000, type: "step.started", stepId: "s3" } as MissionEvent, { t: 62000, type: "step.completed", stepId: "s3" } as MissionEvent]),
    { t: 70000, type: "mission.completed", outcome: msg(failing ? "Thất bại ở bước hai" : "Hoàn tất") },
  ];
  return { ...store().missions[0], id: failing ? "m_test_failed" : "m_test_ok", title: msg(failing ? "Lần thất bại" : "Lần thành công"), durationMs: 70000, steps, events };
}
const LEAD: HumanColleague = { id: "h_lead", role: { vi: "Trưởng nhóm AMS", en: "AMS team lead" }, department: "it_ops", responsibility: { vi: "Quyết định", en: "Decides" }, look: { skin: "#000000", hair: "#000000", outfit: "#000000", accent: "#000000", build: "a" }, workstation: { position: [0, 0, 0], rotationY: 0 }, baseState: "IDLE" };

describe("people, failed runs and tracing", () => {
  let restore: () => void = () => {};
  beforeEach(() => {
    const s = store();
    const original = { missions: s.missions, humans: s.humans };
    const missions = [scriptedMission(false), scriptedMission(true), ...s.missions];
    act(() => { useStore.setState({ humans: [LEAD], missions }); });
    act(() => { store().selectMission("m_test_ok"); });
    restore = () => act(() => { useStore.setState(original); store().selectMission(original.missions[0].id); });
  });
  afterEach(() => restore());

  it("shows people by role with a tag, never by raw id, across every surface", () => {
    act(() => { store().startMission("m_test_ok"); store().seek(70000); });
    wrap(<CollaborationPanel />);
    const panel = screen.getByTestId("collaboration-panel");
    expect(panel.textContent).toContain("Trưởng nhóm AMS");
    expect(panel.textContent).toContain("Nhân viên");
    expect(panel.textContent).not.toContain("h_lead");
    expect(screen.getByTestId("collab-handoffs").textContent).toContain("Trưởng nhóm AMS");
    expect(screen.getByTestId("dag-gate-s2").textContent).toMatch(/Duyệt: /);
    cleanup();
    wrap(<TimeTravelPanel />);
    expect(screen.getByTestId("time-travel-panel").textContent).not.toContain("h_lead");
    const people = screen.getByTestId("time-travel-people");
    expect(people.textContent).toContain("Trưởng nhóm AMS");
    expect(within(screen.getByTestId("time-travel-state-grid")).queryByText("Trưởng nhóm AMS")).toBeNull();
    cleanup();
    wrap(<MissionControlPanel />);
    fireEvent.click(screen.getByTestId("trace-hours"));
    expect(screen.getByTestId("mission-trace").textContent).toContain("Trưởng nhóm AMS");
    expect(screen.getByTestId("mission-control").textContent).not.toContain("h_lead");
  });
  it("never counts people in workforce numbers, and hides their section when there are none", () => {
    wrap(<EconomyPanel />);
    const withPeople = screen.getByTestId("econ-total-cost").textContent;
    expect(screen.getByTestId("economy-panel").textContent).not.toContain("Trưởng nhóm AMS");
    cleanup();
    act(() => { useStore.setState({ humans: [] }); });
    wrap(<EconomyPanel />);
    expect(screen.getByTestId("econ-total-cost").textContent).toBe(withPeople);
    cleanup();
    wrap(<PerformancePanel />);
    expect(screen.getByTestId("performance-panel").textContent).not.toContain("Trưởng nhóm AMS");
    cleanup();
    wrap(<TimeTravelPanel />);
    expect(screen.queryByTestId("time-travel-people")).toBeNull();
  });
  it("a failed mission states it, shows no value, and everywhere agrees", () => {
    act(() => { store().startMission("m_test_failed"); store().seek(70000); });
    wrap(<MissionControlPanel />);
    expect(screen.getByTestId("mission-failed").textContent).toContain("Bước hai");
    expect(screen.getByTestId("mission-results").textContent).toContain("33%"); // 1 of 3 steps
    expect(screen.getByTestId("mission-results").textContent).toContain("1/3 bước");
    expect(screen.getByTestId("trace-value").textContent).toContain("N/A");
    expect(screen.getByTestId("trace-hours").textContent).toContain("N/A");
    expect(screen.queryByText(/^×/)).toBeNull();
    fireEvent.click(screen.getByTestId("trace-value"));
    expect(screen.getByTestId("mission-trace").textContent).toMatch(/không ghi nhận giá trị/);
    cleanup();
    wrap(<TimeTravelPanel />);
    expect(screen.getByTestId("transport-status").textContent).toBe("Thất bại");
    expect(screen.getByTestId("execution-m_test_failed").textContent).toContain("Thất bại");
    expect(screen.getByTestId("execution-m_test_ok").textContent).toContain("Hoàn tất");
  });
  it("Time Travel answers where it got stuck and why it failed, and jumps there", () => {
    act(() => { store().selectMission("m_test_failed"); });
    wrap(<TimeTravelPanel />);
    const stuck = screen.getByTestId("insight-bottleneck");
    expect(stuck.textContent).toMatch(/Chờ phê duyệt/);
    expect(stuck.textContent).toContain("Bước hai");
    fireEvent.click(stuck);
    expect(store().tMs).toBe(7000);
    const why = screen.getByTestId("insight-failure");
    expect(why.textContent).toContain("Hết thời gian chờ");
    expect(why.textContent).toContain("Bước ba"); // left unfinished
    fireEvent.click(why);
    expect(store().tMs).toBe(61000);
    cleanup();
    act(() => { store().selectMission("m_test_ok"); });
    wrap(<TimeTravelPanel />);
    expect(screen.getByTestId("insight-failure").tagName).toBe("DIV");
    expect(screen.getByTestId("insight-failure").textContent).toMatch(/Không có bước nào thất bại/);
  });
  it("every traced figure opens its events, labelled simulated, and a row rewinds there", () => {
    act(() => { store().startMission("m_test_ok"); store().seek(70000); });
    wrap(<MissionControlPanel />);
    expect(screen.queryByTestId("mission-trace")).toBeNull();
    fireEvent.click(screen.getByTestId("trace-tokens"));
    const trace = screen.getByTestId("mission-trace");
    expect(trace.textContent).toContain("Mô phỏng");
    expect(trace.textContent).toContain("Bước đầu");
    fireEvent.click(within(trace).getByRole("button", { name: /Tua tới/ }));
    expect(store().tMs).toBe(5000);
  });
  it("a started mission waiting at its gate says so instead of looking stuck", () => {
    act(() => { store().startMission("m_test_ok"); store().seek(8000); useStore.setState({ playback: "running" }); });
    wrap(<MissionControlPanel />);
    expect(screen.getByTestId("step-held").textContent).toMatch(/được duyệt/);
    act(() => { useStore.setState({ playback: "paused" }); });
  });
  it("Rewind shows the failed execution at walking speed: it seeks to the moments, the clock stays calm", () => {
    act(() => { store().setSpeed(16); });
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 4 }); });
    expect(store().missionId).toBe("m_test_failed");
    expect(store().playback).toBe("running");
    expect(store().speed).toBe(DEFAULT_SPEED);
    expect(store().tMs).toBe(7000); // opens on the bottleneck: the approval wait
    const rewind = SCENES[4].beats ?? [];
    expect(rewind).toHaveLength(1);
    act(() => { rewind[0].run(store()); });
    expect(store().tMs).toBe(59000); // just before the failure
    expect(store().speed).toBe(DEFAULT_SPEED);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(store().speed).toBe(16); // the presenter's own speed comes back
  });
  it("Mission scene types the words first, then hands over, then reaches the approval moments by seeking", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 2 }); });
    // The command moment: the bar is open with the hero's words, nothing runs yet.
    expect(store().commandBar.open).toBe(true);
    expect(store().commandBar.draft).toBe(store().missions[0].prompt.vi);
    expect(store().playback).toBe("idle");
    expect(store().speed).toBe(DEFAULT_SPEED);
    const beats = SCENES[2].beats ?? [];
    expect(beats[0].atSec).toBe(COMMAND_AT_SEC);
    act(() => { beats[0].run(store()); });
    expect(store().missionId).toBe("m_test_ok"); // the hero is the first mission
    expect(store().commission.phase).toBe("briefing");
    expect(store().camera.preset).toBe("follow-workflow");
    expect(store().commandBar.open).toBe(false);
    expect(store().panelOpen).toBe(true); // the show keeps the plan beside the stage
    act(() => { beats[1].run(store()); });
    expect(store().tMs).toBe(5000); // lead-in before the gate at 7 s
    expect(store().commission.phase).toBe("briefing"); // a forward seek keeps the commission
    act(() => { beats[2].run(store()); });
    expect(store().tMs).toBe(58000); // lead-in before the decision at 60 s
    expect(store().speed).toBe(DEFAULT_SPEED);
    act(() => { beats[1].run(store()); });
    expect(store().tMs).toBe(58000); // already past the gate: never jumps back
    fireEvent.keyDown(window, { key: "Escape" });
    expect(store().commandBar.open).toBe(false);
  });
  it("closes on the hero's finished run", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 4 }); });
    fireEvent.click(screen.getByTestId("presentation-next"));
    expect(store().missionId).toBe(store().missions[0].id);
    expect(store().playback).toBe("finished");
    fireEvent.keyDown(window, { key: "Escape" });
  });
});

describe("what if we invest more", () => {
  it("shows an estimate with its assumptions, per department or worker, and never a forecast", () => {
    wrap(<EconomyPanel />);
    const section = screen.getByTestId("economy-what-if");
    expect(within(section).getByTestId("what-if-assumptions").textContent).toMatch(/không phải dự báo/);
    const result = within(section).getByTestId("what-if-result");
    // One tag for the section, not one per tile.
    expect(section.textContent?.match(/Ước tính/g)?.length).toBe(1);
    expect(result.textContent).not.toContain("Ước tính");
    const before = result.textContent;
    fireEvent.click(within(section).getByRole("tab", { name: "+50%" }));
    expect(within(section).getByTestId("what-if-result").textContent).not.toBe(before);
    const first = store().workers[0];
    fireEvent.change(within(section).getByTestId("what-if-scope"), { target: { value: `worker:${first.id}` } });
    expect(within(section).getByTestId("what-if-result").textContent).toContain("+");
    expect(within(section).getByTestId("what-if-result").textContent).not.toMatch(/NaN|Infinity/);
  });
});

describe("self-hosted roster with long names", () => {
  const NAMES = ["An Điều Phối Ticket AMS", "An Điều Tra Đơn Hàng Thanh Toán", "Bảo Thu Thập Log Trung Tâm Vận Hành", "Chi Đối Soát Hoá Đơn Điện Tử"];
  let restore: () => void = () => {};
  beforeEach(() => {
    const s = store();
    const original = { workers: s.workers, missions: s.missions, prices: Object.values(MODEL_PRICING).map((m) => ({ ...m })) };
    // The coming data: 4 AI + 8 automation, one self-hosted model, no per-token price anywhere.
    const workers: Worker[] = s.workers.map((w, i) => ({
      ...w, name: NAMES[i % NAMES.length] + ` ${i}`, kind: i < 4 ? "ai" : "automation", model: i < 4 ? "gemma-4-26b" : undefined,
      stats: { ...w.stats, tokens: i < 4 ? { input: 900_000, output: 90_000, cached: 100_000 } : ZERO_TOKENS },
    }));
    for (const m of Object.values(MODEL_PRICING)) { m.inputPer1M = 0; m.outputPer1M = 0; m.cachedInputPer1M = 0; }
    act(() => { useStore.setState({ workers, missions: s.missions.map((m) => ({ ...m })) }); });
    act(() => { const st = store(); st.selectMission(st.missions[0].id); });
    restore = () => {
      original.prices.forEach((p) => Object.assign(MODEL_PRICING[p.model], p));
      act(() => { useStore.setState({ workers: original.workers, missions: original.missions }); store().selectMission(original.missions[0].id); });
    };
  });
  afterEach(() => restore());

  it("Tokens shows usage instead of an empty cost chart and says why cost is $0", () => {
    wrap(<TokenIntelligencePanel />);
    const panel = screen.getByTestId("token-intelligence-panel");
    expect(screen.getByTestId("zero-cost-why").textContent).toMatch(/tự vận hành/);
    expect(panel.textContent).toContain("Token theo mô hình");
    expect(panel.textContent).toContain("Token theo nhân viên số");
    expect(panel.textContent).not.toMatch(/NaN|Infinity|Chưa có dữ liệu để vẽ/);
    expect(screen.queryByTestId("chart-cost-by-model")).toBeNull(); // one model: a tile, not a lone ring
    fireEvent.click(screen.getByRole("tab", { name: "Nhiệm vụ hiện tại" }));
    act(() => { const m = selectMission(store()); store().startMission(); store().seek(m.durationMs); });
    const mission = screen.getByTestId("tokens-mission");
    expect(mission.textContent).toMatch(/tự vận hành/);
    expect(mission.textContent).toContain("Token tích luỹ");
    expect(mission.textContent).not.toMatch(/NaN|Infinity|Chưa có dữ liệu để vẽ/);
    expect(screen.queryByTestId("chart-mission-cost-by-worker")).toBeNull();
  });
  it("Economy drops the empty LLM series, keeps entity colours and explains the $0", () => {
    wrap(<EconomyPanel />);
    const salary = screen.getByTestId("chart-salary");
    const legend = within(salary).getByRole("list").textContent ?? "";
    expect(legend).not.toMatch(/\bAI\b/);
    expect(legend).toContain("Hạ tầng");
    expect(salary.querySelector('[fill="var(--color-series-1)"]')).toBeNull();
    expect(salary.querySelector('[fill="var(--color-series-2)"]')).not.toBeNull();
    expect(screen.getByTestId("economy-salary").textContent).toMatch(/tự vận hành/);
  });
  it("Mission results skip the empty donut, and the panels stay readable", () => {
    wrap(<MissionControlPanel />);
    act(() => { const m = selectMission(store()); store().startMission(); store().seek(m.durationMs); });
    expect(screen.queryByTestId("chart-results-cost")).toBeNull();
    expect(screen.getByTestId("zero-cost-why")).toBeTruthy();
    expect(screen.getByTestId("mission-results").textContent).not.toMatch(/NaN|Infinity/);
    cleanup();
    wrap(<PerformancePanel />);
    expect(screen.getAllByTitle(new RegExp(NAMES[1])).length).toBeGreaterThan(0); // full name on hover in the table
    cleanup();
    wrap(<TimeTravelPanel />);
    expect(screen.getByTestId("time-travel-panel").textContent).not.toMatch(/NaN|Infinity/);
  });
});

describe("WorkflowDag handoffs", () => {
  it("animates a live handoff along its edge, at any mission speed", () => {
    wrap(<CollaborationPanel />);
    const dag = () => screen.getByTestId("workflow-dag");
    const m = selectMission(store());
    const withEdge = m.events.find((e) => e.type === "handoff" && (m.steps.find((st) => st.id === e.stepId)?.inputs.length ?? 0) > 0);
    expect(withEdge).toBeTruthy();
    expect(dag().querySelector("path[stroke-dasharray]")).toBeNull();
    act(() => { store().seek((withEdge?.t ?? 0) + 1000); });
    expect(dag().querySelector("path[stroke-dasharray]")).not.toBeNull();
  });
});

describe("any number of missions", () => {
  it("Mission Control and Time Travel list every mission, with no fixed count", () => {
    const original = store().missions;
    const extra = Array.from({ length: 4 }, (_, i) => ({ ...original[0], id: `m_extra_${i}` }));
    act(() => { useStore.setState({ missions: [...original, ...extra] }); });
    const expected = original.length + extra.length;
    wrap(<MissionControlPanel />);
    expect(screen.getAllByTestId(/^mission-template-/)).toHaveLength(expected);
    cleanup();
    wrap(<TimeTravelPanel />);
    expect(screen.getAllByTestId(/^execution-/)).toHaveLength(expected);
    fireEvent.click(screen.getByTestId("execution-m_extra_3"));
    expect(store().missionId).toBe("m_extra_3");
    cleanup();
    act(() => { store().selectMission(original[0].id); useStore.setState({ missions: original }); });
  });
});

describe("CollaborationPanel", () => {
  it("draws one DAG node per step and focuses the worker on click; the Gantt follows tMs", () => {
    wrap(<CollaborationPanel />);
    const m = selectMission(store());
    const dag = screen.getByTestId("workflow-dag");
    for (const s of m.steps) expect(within(dag as unknown as HTMLElement).getByTestId(`dag-node-${s.id}`)).toBeTruthy();
    fireEvent.click(screen.getByTestId(`dag-node-${m.steps[0].id}`));
    expect(store().selectedWorkerId).toBe(m.steps[0].workerId);
    expect(store().camera.preset).toBe("worker-closeup");
    act(() => { store().startMission(); store().seek(m.durationMs / 2); });
    expect(screen.getByTestId("collab-event-log").querySelectorAll("li").length).toBeGreaterThan(0);
  });
  it("has a legend entry for every bar colour the Gantt can draw", () => {
    wrap(<CollaborationPanel />);
    const legend = screen.getByRole("list", { name: "Dòng thời gian thực thi" }).textContent ?? "";
    for (const label of ["Đang chạy", "Xong", "Chờ phê duyệt", "Lỗi"]) expect(legend).toContain(label);
  });
});

describe("Period panels", () => {
  it("Performance renders the sortable roster, charts and the trend table twin", () => {
    wrap(<PerformancePanel />);
    expect(screen.getByTestId("chart-hours-by-worker")).toBeTruthy();
    expect(screen.getByTestId("chart-outcomes")).toBeTruthy();
    const header = screen.getByRole("button", { name: /Sắp xếp theo Nhân viên số/ });
    fireEvent.click(header);
    expect(header.closest("th")?.getAttribute("aria-sort")).toBe("descending");
    const trends = screen.getByTestId("chart-trends");
    fireEvent.click(within(trends).getByRole("button", { name: /Xem dạng bảng/ }));
    expect(within(within(trends).getByRole("table")).getAllByRole("columnheader").length).toBe(13);
  });
  it("Live Mode shows N/A and hides the seeded trend instead of presenting zeros as measured", () => {
    act(() => { store().setMode("live"); });
    wrap(<PerformancePanel />);
    expect(screen.getByTestId("live-notice")).toBeTruthy();
    expect(screen.queryByTestId("chart-trends")).toBeNull();
    expect(screen.queryByTestId("chart-hours-by-worker")).toBeNull();
    cleanup();
    wrap(<EconomyPanel />);
    expect(screen.getByTestId("live-notice")).toBeTruthy();
    expect(screen.queryByTestId("chart-salary")).toBeNull();
    cleanup();
    wrap(<TokenIntelligencePanel />);
    expect(screen.getByTestId("live-notice")).toBeTruthy();
    expect(screen.queryByTestId("chart-cost-by-model")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Nhiệm vụ hiện tại" }));
    expect(within(screen.getByTestId("token-intelligence-panel")).getByTestId("demo-badge")).toBeTruthy();
  });
  it("Economy renders the summary, department rollup and five sections", () => {
    wrap(<EconomyPanel />);
    // One number format: the same grouping as "12.254" and "4.149%", in the active locale.
    expect(screen.getByTestId("econ-total-cost").textContent).toMatch(/\$\d{1,3}\.\d{3}/);
    expect(screen.getByTestId("econ-value").textContent).toMatch(/\$\d{1,3}\.\d{3}/);
    expect(screen.getByTestId("chart-cost-by-dept")).toBeTruthy();
    expect(screen.getByTestId("chart-salary")).toBeTruthy();
    expect(screen.getByText("Tin cậy số")).toBeTruthy();
    // One provenance statement; exceptions tagged, not a badge on everything.
    const panel = screen.getByTestId("economy-panel");
    expect(screen.getByTestId("economy-provenance").textContent).toMatch(/mô phỏng/);
    expect(within(panel).getByTestId("econ-value").textContent).toContain("Ước tính");
    expect(within(panel).getByTestId("econ-total-cost").textContent).not.toMatch(/Mô phỏng|Ước tính/);
    // The conversion can be challenged: hours × rate, with the assumption stated.
    expect(within(panel).getByTestId("econ-value").textContent).toMatch(/\d+h × \$[\d,]+\/h/);
    expect(screen.getByTestId("value-basis-note").textContent).toMatch(/không phải định mức/);
    // Fully labelled bars carry no axis numbers in a second format.
    const axis = [...screen.getByTestId("chart-value-by-dept").querySelectorAll("svg text")].map((x) => x.textContent ?? "");
    expect(axis.filter((x) => /\dK$/.test(x))).toEqual([]);
    // The success rate is not repeated on the section rows.
    const rows = [...panel.querySelectorAll("summary")].map((x) => x.textContent ?? "");
    const pct = fmt.pct(1 - store().workers.reduce((a, w) => a + w.stats.tasksFailed, 0) / store().workers.reduce((a, w) => a + w.stats.tasksFailed + w.stats.tasksCompleted, 0));
    expect(rows.filter((x) => x.includes(pct))).toEqual([]);
  });
  it("Token Intelligence switches between period and mission scopes", () => {
    wrap(<TokenIntelligencePanel />);
    expect(screen.getByTestId("tokens-period")).toBeTruthy();
    expect(screen.getByTestId("token-model-breakdown")).toBeTruthy();
    // Rules are in plain language now, behind a disclosure.
    const rules = screen.getByTestId("token-rules");
    expect(rules.tagName).toBe("DETAILS");
    expect(rules.hasAttribute("open")).toBe(false);
    expect(screen.getByTestId("tokens-period").textContent).not.toContain("⊂");
    fireEvent.click(screen.getByRole("tab", { name: "Nhiệm vụ hiện tại" }));
    expect(screen.getByTestId("tokens-mission")).toBeTruthy();
    act(() => { const m = selectMission(store()); store().startMission(); store().seek(m.durationMs); });
    expect(screen.getByTestId("chart-mission-cumulative")).toBeTruthy();
  });
});

describe("TimeTravelPanel", () => {
  it("lists executions, selects one at t=0 and steps between events, with one scrubber on screen", () => {
    wrap(<TimeTravelPanel />);
    const second = store().missions[1];
    fireEvent.click(screen.getByTestId(`execution-${second.id}`));
    expect(store().missionId).toBe(second.id);
    expect(store().tMs).toBe(0);
    expect(store().playback).toBe("paused");
    // One scrubber on screen: the bottom bar's. This panel only steps between events.
    expect(screen.getByTestId("time-travel-panel").querySelector("input[type=range]")).toBeNull();
    expect((screen.getByTestId("event-prev") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByTestId("event-next"));
    expect(store().tMs).toBeGreaterThan(0);
    // The two questions come first.
    const headings = [...screen.getByTestId("time-travel-panel").querySelectorAll("h3")].map((h) => h.textContent);
    expect(headings[0]).toBe("Phân tích lần thực thi");
    expect(screen.getByTestId("time-travel-state-grid").querySelectorAll("li").length).toBe(store().workers.length);
    expect(screen.getByTestId("time-travel-events").querySelectorAll("li").length).toBe(second.events.length);
  });
  it("keeps its DEMO badge in Live Mode, because a replay is scripted", () => {
    act(() => { store().setMode("live"); });
    wrap(<TimeTravelPanel />);
    expect(within(screen.getByTestId("time-travel-panel")).getByTestId("demo-badge")).toBeTruthy();
  });
  it("reads worker state from the replay snapshot, even in Live Mode", () => {
    const m = selectMission(store());
    const first = m.steps[0];
    const started = m.events.find((e) => e.type === "step.started" && e.stepId === first.id);
    act(() => { store().seek(started?.t ?? 0); });
    const expected = store().snapshot.workerStates[first.workerId];
    act(() => { store().setMode("live"); store().setLive({ state: "connected" }, undefined, { [first.workerId]: "OFFLINE" }); });
    wrap(<TimeTravelPanel />);
    const name = store().workers.find((w) => w.id === first.workerId)?.name ?? "";
    const row = within(screen.getByTestId("time-travel-state-grid")).getByRole("button", { name: new RegExp(name) });
    expect(expected).not.toBe("OFFLINE");
    expect(row.textContent).not.toMatch(/Ngoại tuyến/);
    act(() => { store().setLive({ state: "disconnected" }, undefined, {}); });
  });
});

describe("SettingsPanel", () => {
  it("switches mode, shows the live endpoints and toggles display settings", () => {
    wrap(<SettingsPanel />);
    fireEvent.click(screen.getByRole("tab", { name: /Trực tiếp/ }));
    expect(store().mode).toBe("live");
    expect(screen.getByTestId("live-status").textContent).toContain("/bff/api/workers");
    expect(screen.getByTestId("live-status").textContent).toContain("sse.run");
    const before = store().bloom;
    fireEvent.click(screen.getByRole("switch", { name: /phát sáng/ }));
    expect(store().bloom).toBe(!before);
    // Restyled controls stay real controls: no native select or checkbox left, role and state intact.
    const panel = screen.getByTestId("settings-panel");
    expect(panel.querySelector("select, input[type=checkbox]")).toBeNull();
    const motion = screen.getByRole("switch", { name: /Giảm chuyển động/ });
    expect(motion.tagName).toBe("BUTTON");
    expect(motion.getAttribute("aria-checked")).toBe(String(store().reducedMotion));
    act(() => { store().setMode("demo"); });
    expect(screen.getByRole("switch", { name: /Tự chạy các nhiệm vụ mẫu/ })).toBeTruthy();
    expect(within(screen.getByTestId("published-source")).getByRole("link").getAttribute("href")).toBe(COMPANY.sourceUrl);
    // R6-6: the DEMO-label switch is off by default and flips the one shared choice; the disclosure is there.
    act(() => { useDemoLabels.setState({ show: false }); });
    const labels = screen.getByTestId("settings-demo-labels");
    expect(labels.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(labels);
    expect(useDemoLabels.getState().show).toBe(true);
    expect(screen.getByTestId("simulated-disclosure").textContent).toBe("Số liệu vận hành là mô phỏng");
    // The display form is the header's: picking a preset there is the store's choice.
    fireEvent.click(screen.getByTestId("settings-display-preset-detail"));
    expect(store().displayPreset).toBe("detail");
    fireEvent.click(screen.getByTestId("settings-replay-intro"));
    expect(store().intro).toBe("pending");
  });
});

describe("PresentationMode", () => {
  it("mounts only when active, advances scenes with Next/keys and exits on Escape", () => {
    wrap(<PresentationMode />);
    expect(screen.queryByTestId("presentation-mode")).toBeNull();
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    expect(screen.getByTestId("presentation-mode")).toBeTruthy();
    expect(store().view).toBe("office");
    fireEvent.click(screen.getByTestId("presentation-next"));
    expect(store().presentation.scene).toBe(1);
    expect(store().view).toBe("colleagues");
    expect(store().selectedWorkerId).toBe(SPOTLIGHT_WORKER_ID);
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(store().presentation.scene).toBe(2);
    // Act 3 opens with the command bar; the mission runs once its beat hands the words over.
    expect(store().commandBar.open).toBe(true);
    act(() => { (SCENES[2].beats ?? [])[0].run(store()); });
    expect(store().playback).toBe("running");
    expect(store().speed).toBe(DEFAULT_SPEED);
    for (let i = 2; i < SCENES.length; i++) fireEvent.click(screen.getByTestId("presentation-next"));
    expect(store().presentation.scene).toBe(SCENES.length);
    const closing = screen.getByTestId("presentation-caption");
    expect(closing.querySelectorAll("span.block")).toHaveLength(2); // breaks between its sentences
    expect(closing.textContent).toContain("HÃY XÂY DỰNG");
    expect(store().playback).toBe("finished");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(store().presentation.active).toBe(false);
    expect(screen.queryByTestId("presentation-mode")).toBeNull();
  });
  it("Next during the replayed intro ends it, so the stage is never left covered", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    expect(store().intro).toBe("pending");
    fireEvent.click(screen.getByTestId("presentation-next"));
    expect(store().intro).toBe("done");
  });
  it("Esc exits even when the profile drawer's focus trap would swallow it", () => {
    let trapClosed = 0;
    function Drawer() {
      const ref = useRef<HTMLDivElement>(null);
      useFocusTrap(ref, true, () => { trapClosed++; });
      return <div ref={ref}><button type="button">inside</button></div>;
    }
    wrap(<><Drawer /><PresentationMode /></>);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    fireEvent.keyDown(screen.getByRole("button", { name: "inside" }), { key: "Escape" });
    expect(store().presentation.active).toBe(false);
    expect(trapClosed).toBe(0);
  });
  it("exit leaves no drawer or close-up from scene 2 behind", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    fireEvent.click(screen.getByTestId("presentation-next"));
    expect(store().selectedWorkerId).toBe(SPOTLIGHT_WORKER_ID);
    expect(store().camera.preset).toBe("worker-closeup");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(store().presentation.active).toBe(false);
    expect(store().selectedWorkerId).toBeNull();
    expect(store().camera.preset).toBe("executive-overview");
  });
  it("follows the store: the header's Present button restarts a running show", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    fireEvent.click(screen.getByTestId("presentation-next"));
    expect(store().view).toBe("colleagues");
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    expect(store().view).toBe("office");
    expect(screen.getByTestId("presentation-chrome").textContent).toContain("Cảnh 1/5");
  });
  it("shows FPT Retail's published figures only in the opening scene, read from the company facts", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    act(() => { store().setIntro("done"); });
    const box = screen.getByTestId("presentation-published");
    for (const n of Object.values(COMPANY.network)) expect(box.textContent).toContain(fmt.int(n));
    expect(box.textContent).toContain(t(COMPANY_COPY.asOf));
    // Separate from anything simulated: no DEMO styling inside the published block.
    expect(within(box).queryByTestId("demo-badge")).toBeNull();
    fireEvent.click(screen.getByTestId("presentation-next"));
    expect(screen.queryByTestId("presentation-published")).toBeNull();
  });
  it("never retypes a published figure and labels simulated numbers as simulated", () => {
    for (const n of [...Object.values(COMPANY.network), COMPANY.revenueNineMonthsBillionVnd]) {
      expect(scriptSource).not.toContain(String(n));
      expect(scriptSource).not.toContain(fmt.int(n));
    }
    const withNumbers = SCENES.filter((s) => ["reveal", "team", "mission", "value"].includes(s.id));
    for (const s of withNumbers) { expect(s.caption.vi).toMatch(/mô phỏng/); expect(s.caption.en).toMatch(/simulat/i); }
    // Where the names come from is stated, next to what is simulated.
    const team = SCENES.find((s) => s.id === "team")?.caption;
    expect(team?.vi).toMatch(/người giao định hướng, nhân viên số làm việc lặp lại, người ra quyết định/);
    expect(team?.vi).toMatch(/minh hoạ/);
    expect(team?.en).toMatch(/illustrative/);
    // The owner's message, plainly, with the team split marked illustrative too.
    expect(team?.vi).toMatch(/Một người phụ trách cả đội nhân viên số/);
    expect(team?.vi).toMatch(/cách chia đội là minh hoạ/);
    expect(team?.en).toMatch(/One person leads a whole team of digital workers/);
    // No caption names a person in the cast: the cast is data and can change.
    expect(SCENES.map((s) => s.caption.vi).join(" ")).not.toMatch(/Giám đốc|ban điều hành/i);
    expect(scriptSource).not.toMatch(/\bh_[a-z_]+/);
    expect(SCENES.map((s) => s.title.en)).toEqual(["The Living Headquarters", "Meet Your Digital Colleagues", "Give the Workforce a Mission", "Watch Business Value Materialize", "Rewind the Enterprise"]);
    for (const id of ["reveal", "team"]) {
      const c = SCENES.find((s) => s.id === id)?.caption;
      expect(c?.vi).toMatch(/nền tảng/);
      expect(c?.en).toMatch(/platform/);
    }
  });
  it("gives way to the intro's own captions while it plays", () => {
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    act(() => { store().setIntro("playing"); });
    expect(screen.queryByTestId("presentation-caption")).toBeNull();
    expect(screen.getByTestId("presentation-next")).toBeTruthy();
    act(() => { store().setIntro("done"); });
    expect(screen.getByTestId("presentation-caption").textContent).toBe(SCENES[0].caption.vi);
  });
  it("leaves arrows and Space to a focused field", () => {
    wrap(<><textarea aria-label="field" /><PresentationMode /></>);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    const field = screen.getByLabelText("field");
    fireEvent.keyDown(field, { key: "ArrowRight" });
    fireEvent.keyDown(field, { key: " " });
    expect(store().presentation.scene).toBe(0);
    fireEvent.keyDown(field, { key: "Escape" });
    expect(store().presentation.active).toBe(false);
  });
  it("suspends Live Mode for the simulated script and restores it on exit", () => {
    act(() => { store().setMode("live"); });
    wrap(<PresentationMode />);
    act(() => { store().setPresentation({ active: true, scene: 0 }); });
    expect(store().mode).toBe("demo");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(store().mode).toBe("live");
  });
});
