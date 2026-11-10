/**
 * Stage 6B HUD: the calm default (R6-2/R6-4), the DEMO badges hidden by default (R6-6) and the
 * figure menu's geometry. Rendered through the real App so the layer wiring itself is tested.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { useStore } from "@/engine/store";
import { DISPLAY_KEY } from "@/engine/display";
import { setLocale } from "@/i18n";
import App from "@/App";
import { DemoBadge, useDemoLabels } from "@/ui/common";
import { DEMO_LABELS_KEY } from "@/ui/common/demoLabels";
import { actionOffset, MENU_RADIUS, menuCentre, useFigureMenu } from "./figureMenuStore";
import { FigureMenu } from "./FigureMenu";

const store = () => useStore.getState();

function reset() {
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  const s = store();
  s.setLive({ state: "disconnected" }, DEMO_WORKERS);
  s.setMode("demo");
  s.reset();
  s.setAutoPilot(false);
  s.setIntro("done");
  s.setPresentation({ active: false, scene: 0 });
  s.setDisplayPreset("watch");
  useDemoLabels.setState({ show: false });
  useFigureMenu.getState().close();
}

const renderOffice = () => render(<MemoryRouter initialEntries={["/office"]}><App /></MemoryRouter>);

describe("what is on screen", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); reset(); });
  afterEach(() => { cleanup(); reset(); });

  it("opens calm: the office, the slim header, the command pill and the display control, no strips", () => {
    renderOffice();
    expect(screen.getByTestId("header")).toBeTruthy();
    expect(screen.getByTestId("display-button")).toBeTruthy();
    expect(screen.getByTestId("walk-dock")).toBeTruthy();
    for (const id of ["kpi-bar", "pod-strip", "timeline-bar"]) expect(screen.queryByTestId(id), id).toBeNull();
  });

  it("shows every layer in full detail, and remembers the choice for the next visit", () => {
    renderOffice();
    act(() => store().setDisplayPreset("detail"));
    for (const id of ["kpi-bar", "pod-strip", "timeline-bar"]) expect(screen.getByTestId(id), id).toBeTruthy();
    expect(JSON.parse(localStorage.getItem(DISPLAY_KEY) ?? "{}")).toEqual({ preset: "detail" });
    act(() => store().setDisplay({ kpis: false }));
    expect(screen.queryByTestId("kpi-bar")).toBeNull();
    expect(store().displayPreset).toBe("custom");
  });

  it("opens the display popover from the header, keyboard reachable, and applies a preset", () => {
    renderOffice();
    const button = screen.getByTestId("display-button");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(screen.getByTestId("display-preset-lead"));
    expect(store().displayPreset).toBe("lead");
    expect(screen.getByTestId("kpi-bar")).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("display-menu")).toBeNull();
  });

  it("lifts the timeline for a mission the executive gives, even while just watching", () => {
    renderOffice();
    expect(screen.queryByTestId("timeline-bar")).toBeNull();
    act(() => store().giveMission(DEMO_MISSIONS[0].id, "Tóm tắt hôm nay"));
    expect(screen.getByTestId("timeline-bar")).toBeTruthy();
    act(() => store().reset());
    expect(screen.queryByTestId("timeline-bar")).toBeNull();
  });
});

describe("DEMO labels (R6-6)", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); reset(); });
  afterEach(() => { cleanup(); reset(); });

  it("are absent by default and all come back with the one switch", () => {
    renderOffice();
    expect(screen.queryAllByTestId("demo-badge")).toHaveLength(0);
    const hit = (document.body.textContent ?? "").match(/.{0,60}\bDEMO\b.{0,30}/);
    expect(hit?.[0] ?? null).toBeNull();
    act(() => useDemoLabels.getState().setShow(true));
    expect(screen.getAllByTestId("demo-badge").length).toBeGreaterThan(0);
    expect(localStorage.getItem(DEMO_LABELS_KEY)).toBe("on");
  });

  it("render nothing at all while off", () => {
    const { container } = render(<DemoBadge />);
    expect(container.innerHTML).toBe("");
  });
});

describe("figure menu", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); reset(); });
  afterEach(() => { cleanup(); reset(); });

  it("keeps every action on screen wherever it is opened", () => {
    for (const [x, y] of [[0, 0], [1440, 900], [720, 450], [5, 880]]) {
      const c = menuCentre(x, y, 1440, 900);
      for (let i = 0; i < 4; i++) {
        const { dx, dy } = actionOffset(i, 4);
        expect(c.x + dx - 22).toBeGreaterThanOrEqual(0);
        expect(c.x + dx + 22).toBeLessThanOrEqual(1440);
        expect(c.y + dy - 22).toBeGreaterThanOrEqual(0);
        expect(c.y + dy + 22).toBeLessThanOrEqual(900);
      }
    }
    expect(Math.hypot(actionOffset(1, 4).dx, actionOffset(1, 4).dy)).toBeCloseTo(MENU_RADIUS);
  });

  it("opens the profile, follows, prefills the command bar, and closes on Escape", () => {
    const w = DEMO_WORKERS[0];
    render(<FigureMenu />);
    act(() => useFigureMenu.getState().open(w.id, 400, 300));
    fireEvent.click(screen.getByTestId("figure-menu-assign"));
    expect(store().commandBar.open).toBe(true);
    expect(store().commandBar.draft).toBe(`Giao cho ${w.name}: `);
    act(() => { store().closeCommandBar(); useFigureMenu.getState().open(w.id, 400, 300); });
    fireEvent.click(screen.getByTestId("figure-menu-follow"));
    expect(store().camera).toMatchObject({ preset: "worker-closeup", workerId: w.id });
    expect(store().selectedWorkerId).toBeNull();
    act(() => useFigureMenu.getState().open(w.id, 400, 300));
    fireEvent.click(screen.getByTestId("figure-menu-profile"));
    expect(store().selectedWorkerId).toBe(w.id);
    act(() => useFigureMenu.getState().open(w.id, 400, 300));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("figure-menu")).toBeNull();
  });
});
