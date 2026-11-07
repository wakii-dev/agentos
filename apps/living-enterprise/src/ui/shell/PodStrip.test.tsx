/** The legend and the team chips: from the data, only on the Living Office, never in Live Mode. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import type { HumanColleague, Worker } from "@/domain/types";
import { useStore } from "@/engine/store";
import { setLocale } from "@/i18n";
import { AppShell } from "@/ui/AppShell";
import { MARGIN, PODS_BAND_H, TOP_BAND_BOTTOM } from "./layout";
import { PodStrip } from "./PodStrip";

const store = () => useStore.getState();
const text = (el: Element | null) => el?.textContent ?? "";

const [w1, w2, w3, w4] = DEMO_WORKERS;
const person = (id: string, vi: string, en: string): HumanColleague => ({
  id, role: { vi, en }, department: w1.department, responsibility: { vi: "x", en: "x" }, look: w1.look, workstation: w1.workstation, baseState: "IDLE",
});
const BIG = person("h_big", "Trưởng nhóm Thử", "Test Lead");
const SMALL = person("h_small", "Giám đốc Thử", "Test Director");
const NONE = person("h_none", "Không ai", "Nobody");

/** BIG leads three, SMALL leads one, NONE leads nobody. */
function cast(over: (w: Worker) => string | undefined = (w) => (w === w1 || w === w2 || w === w3 ? BIG.id : w === w4 ? SMALL.id : undefined)) {
  useStore.setState({ humans: [BIG, SMALL, NONE], workers: DEMO_WORKERS.map((w) => ({ ...w, supervisorId: over(w) })) });
}

beforeEach(() => {
  setLocale("vi");
  store().setMode("demo");
  store().setView("office");
  store().selectWorker(null);
  cast();
});
afterEach(() => {
  cleanup();
  store().selectWorker(null);
  store().setMode("demo");
  useStore.setState({ humans: DEMO_HUMANS, workers: DEMO_WORKERS });
});

const open = () => render(<PodStrip />);

describe("the team chips", () => {
  it("has one chip per person who leads a team, with the size of the team from the data", () => {
    open();
    const chips = screen.getByTestId("pod-chips");
    expect(within(chips).getAllByRole("button")).toHaveLength(2);
    expect(text(screen.getByTestId(`pod-${BIG.id}`))).toBe("Trưởng nhóm Thử · 3 nhân viên số");
    expect(text(screen.getByTestId(`pod-${SMALL.id}`))).toBe("Giám đốc Thử · 1 nhân viên số");
    expect(screen.queryByTestId(`pod-${NONE.id}`)).toBeNull();
  });

  it("follows the data: move a worker and both counts move", () => {
    open();
    act(() => cast((w) => (w === w1 || w === w2 ? BIG.id : w === w3 || w === w4 ? SMALL.id : undefined)));
    expect(text(screen.getByTestId(`pod-${BIG.id}`))).toBe("Trưởng nhóm Thử · 2 nhân viên số");
    expect(text(screen.getByTestId(`pod-${SMALL.id}`))).toBe("Giám đốc Thử · 2 nhân viên số");
  });

  it("reads in English with the right number agreement", () => {
    setLocale("en");
    open();
    expect(text(screen.getByTestId(`pod-${BIG.id}`))).toBe("Test Lead · 3 digital workers");
    expect(text(screen.getByTestId(`pod-${SMALL.id}`))).toBe("Test Director · 1 digital worker");
  });

  it("moves the camera to the person at the head, whose card lists the team", () => {
    open();
    fireEvent.click(screen.getByTestId(`pod-${BIG.id}`));
    expect(store().selectedWorkerId).toBe(BIG.id);
    expect(store().camera.preset).toBe("worker-closeup");
    expect(store().camera.workerId).toBe(BIG.id);
  });

  it("marks the open team: when its head or any member is selected", () => {
    open();
    const big = screen.getByTestId(`pod-${BIG.id}`);
    const small = screen.getByTestId(`pod-${SMALL.id}`);
    expect(big.getAttribute("aria-pressed")).toBe("false");
    act(() => store().selectWorker(BIG.id));
    expect(big.getAttribute("aria-pressed")).toBe("true");
    act(() => store().selectWorker(w2.id));
    expect(big.getAttribute("aria-pressed")).toBe("true");
    expect(small.getAttribute("aria-pressed")).toBe("false");
    act(() => store().selectWorker(w4.id));
    expect(small.getAttribute("aria-pressed")).toBe("true");
  });

  it("names its chips for what they do, and lists members only as a tooltip: it does not repeat the roster", () => {
    open();
    expect(screen.getByTestId(`pod-${BIG.id}`).getAttribute("aria-label")).toBe("Đưa camera tới đội: Trưởng nhóm Thử · 3 nhân viên số");
    expect(screen.getByTestId(`pod-${BIG.id}`).getAttribute("title")).toBe([w1, w2, w3].map((w) => w.name).join(", "));
    for (const w of DEMO_WORKERS) expect(text(screen.getByTestId("pod-chips"))).not.toContain(w.name);
  });
});

describe("the legend", () => {
  it("names the three kinds of colleague, the way the roster does, and the one-leads-many rule", () => {
    open();
    const legend = screen.getByTestId("pod-legend");
    expect(text(legend)).toBe("Nhân viên (con người)Nhân viên số AINhân viên số tự động1 người phụ trách cả đội");
    expect(legend.querySelector('[data-legend="human"] span')?.className).toContain("bg-human");
    expect(legend.querySelector('[data-legend="ai"] span')?.className).toContain("bg-ai");
    expect(legend.querySelector('[data-legend="automation"] span')?.className).toContain("bg-automation");
  });

  it("only names kinds that are in the office, and the rule only when someone leads a team", () => {
    cast(() => undefined);
    open();
    expect(screen.queryByText("1 người phụ trách cả đội")).toBeNull();
    expect(screen.queryByTestId("pod-chips")).toBeNull();
    expect(screen.getByTestId("pod-legend")).toBeTruthy();
  });

  it("reads in English", () => {
    setLocale("en");
    open();
    expect(text(screen.getByTestId("pod-legend"))).toContain("Employee (human)");
    expect(text(screen.getByTestId("pod-legend"))).toContain("1 person leads a whole team");
  });
});

describe("where it shows", () => {
  it("shows nothing in Live Mode: no people, no teams, no counts", () => {
    open();
    act(() => store().setMode("live"));
    expect(screen.queryByTestId("pod-strip")).toBeNull();
    expect(screen.queryByTestId("pod-legend")).toBeNull();
  });

  it("shows only on the Living Office: elsewhere the roster panel is the place for this", () => {
    open();
    act(() => store().setView("economy"));
    expect(screen.queryByTestId("pod-strip")).toBeNull();
    act(() => store().setView("office"));
    expect(screen.getByTestId("pod-strip")).toBeTruthy();
  });

  it("is part of the chrome: out of reach and out of sight during the intro", () => {
    store().setIntro("playing");
    render(
      <MemoryRouter>
        <AppShell stage={null} top={null} pods={<PodStrip />} right={null} bottom={null}>{null}</AppShell>
      </MemoryRouter>,
    );
    const chrome = screen.getByTestId("chrome");
    expect(chrome.contains(screen.getByTestId("pod-strip"))).toBe(true);
    expect(chrome.hasAttribute("inert")).toBe(true);
    act(() => store().setIntro("done"));
    expect(chrome.hasAttribute("inert")).toBe(false);
  });

  it("does not take the pointer outside its own pills", () => {
    open();
    expect(screen.getByTestId("pod-strip").className).toContain("pointer-events-none");
    expect(screen.getByTestId("pod-legend").className).toContain("pointer-events-auto");
    expect(screen.getByTestId("pod-chips").className).toContain("pointer-events-auto");
  });

  it("reports the whole band to the scene: from the KPI strip's bottom edge, the gap and both rows, at full width", () => {
    open();
    const band = screen.getByTestId("pod-strip");
    expect(band.style.top).toBe(`${TOP_BAND_BOTTOM}px`);
    expect(band.style.height).toBe(`${PODS_BAND_H + 8}px`);
    expect(band.style.left).toBe(`${MARGIN}px`);
    expect(band.style.right).toBe(`${MARGIN}px`);
    // The legend reads at 11 px or more (the review found 10 px too small).
    expect(screen.getByTestId("pod-legend").className).toMatch(/text-\[1[1-9]px\]/);
  });
});
