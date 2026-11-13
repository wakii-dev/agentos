/**
 * The "Thêm" menu (owner 2026-11-08: fewer features on the main screen), through the real App (jsdom, real store):
 * the main screen keeps the office, the walk, the mission and the intro, and none of the secondary features shows
 * until it is opened from the one menu, which lists moreFeatures.ts as it is and opens each through its own entry.
 */
import { useEffect } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter, useLocation } from "react-router-dom";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { useStore } from "@/engine/store";
import { setLocale } from "@/i18n";
import App from "@/App";
import { stopDayReplay } from "@/ui/day/dayControl";
import { setXrayOn } from "@/ui/xray/XrayToggle";
import { MORE_FEATURES } from "./moreFeatures";

const store = () => useStore.getState();

function reset() {
  stopDayReplay();
  setXrayOn(false);
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  const s = store();
  s.setLive({ state: "disconnected" }, DEMO_WORKERS);
  s.setMode("demo");
  s.reset();
  s.setAutoPilot(false);
  s.setIntro("done");
  s.setPresentation({ active: false, scene: 0 });
  s.closeCommandBar();
  s.closeWhatIf();
  s.showCard("watch", false);
  s.showCard("pulse", false);
}

const where = { path: "" };
function Where() {
  const { pathname } = useLocation();
  useEffect(() => { where.path = pathname; }, [pathname]);
  return null;
}
const renderOffice = () => render(<MemoryRouter initialEntries={["/office"]}><App /><Where /></MemoryRouter>);
const openMenu = () => fireEvent.click(screen.getByTestId("more-button"));
const item = (id: string) => screen.getByTestId(`more-item-${id}`);

describe("the \"Thêm\" menu", () => {
  beforeEach(() => { localStorage.clear(); setLocale("vi"); reset(); });
  afterEach(() => { cleanup(); reset(); });

  it("the main screen shows none of the secondary features by default, and the header has one entry for them", () => {
    renderOffice();
    expect(screen.getByTestId("more-button").textContent).toContain("Thêm");
    for (const gone of ["xray-toggle", "day-button", "pulse-hud-slot", "watch-card", "xray-overlay", "day-overlay", "forecast-split", "ask-answer"]) {
      expect(screen.queryByTestId(gone), gone).toBeNull();
    }
    // The command pill stays for giving work, without the ask wording.
    expect(screen.getByTestId("command-pill").textContent).toContain("Giao việc");
    expect(store().cards).toEqual({ watch: false, pulse: false });
  });

  it("lists every secondary feature, in the list's order, toggles with their state", () => {
    renderOffice();
    openMenu();
    const items = screen.getByTestId("more-menu").querySelectorAll('[role^="menuitem"]');
    expect([...items].map((el) => el.getAttribute("data-testid"))).toEqual(MORE_FEATURES.map((f) => `more-item-${f.id}`));
    expect(MORE_FEATURES.map((f) => f.id)).toEqual(["ask", "xray", "whatIf", "day", "watch", "pulse"]);
    for (const f of MORE_FEATURES) {
      expect(item(f.id).getAttribute("role")).toBe(f.kind === "toggle" ? "menuitemcheckbox" : "menuitem");
      if (f.kind === "toggle") expect(item(f.id).getAttribute("aria-checked")).toBe("false");
    }
  });

  it("each item opens its feature through the feature's own entry, and a toggle turns it off again", () => {
    renderOffice();
    openMenu();
    fireEvent.click(item("watch"));
    expect(screen.queryByTestId("more-menu")).toBeNull();
    expect(screen.getByTestId("watch-card")).toBeTruthy();
    openMenu();
    expect(item("watch").getAttribute("aria-checked")).toBe("true");
    fireEvent.click(item("pulse"));
    expect(screen.getByTestId("pulse-hud")).toBeTruthy();
    openMenu();
    fireEvent.click(item("xray"));
    expect(store().xray.on).toBe(true);
    expect(screen.getByTestId("xray-overlay")).toBeTruthy();
    openMenu();
    fireEvent.click(item("xray"));
    expect(store().xray.on).toBe(false);
    openMenu();
    fireEvent.click(item("watch"));
    openMenu();
    fireEvent.click(item("pulse"));
    expect(screen.queryByTestId("watch-card")).toBeNull();
    expect(screen.queryByTestId("pulse-hud")).toBeNull();

    // Ask-and-fly: the command bar's ask face, empty, with the quick questions.
    openMenu();
    fireEvent.click(item("ask"));
    expect(store().commandBar).toMatchObject({ open: true, face: "ask" });
    expect((screen.getByTestId("command-input") as HTMLTextAreaElement).value).toBe("");
    expect(screen.getByTestId("ask-quick-longest-approval")).toBeTruthy();
    act(() => { store().closeCommandBar(); });

    // The day in 60 s plays, and the same item stops it.
    openMenu();
    fireEvent.click(item("day"));
    expect(store().day.playing).toBe(true);
    expect(screen.getByTestId("day-overlay")).toBeTruthy();
    openMenu();
    expect(item("day").getAttribute("aria-checked")).toBe("true");
    fireEvent.click(item("day"));
    expect(store().day.playing).toBe(false);

    // What-If: the Economy view, its section filled with today's team of the first department.
    openMenu();
    fireEvent.click(item("whatIf"));
    expect(where.path).toBe("/economy");
    const w = store().whatIf;
    expect(w).not.toBeNull();
    const n0 = store().workers.filter((x) => x.department === w!.groupId && x.baseState !== "OFFLINE").length;
    expect(w).toMatchObject({ workers: n0, capacity: 1 });
    expect(screen.getByTestId("economy-what-if")).toHaveProperty("open", true);
  });

  it("an item that cannot be used now says why and does nothing", () => {
    renderOffice();
    act(() => { store().giveMission(DEMO_MISSIONS[0].id, "x"); });
    openMenu();
    expect(item("day").getAttribute("aria-disabled")).toBe("true");
    expect(item("day").textContent).toContain("Đang có nhiệm vụ được giao");
    fireEvent.click(item("day"));
    expect(store().day.playing).toBe(false);
  });

  it("keyboard: ArrowDown opens on the first item, arrows move, Escape closes and gives focus back", () => {
    renderOffice();
    const button = screen.getByTestId("more-button");
    button.focus();
    fireEvent.keyDown(button, { key: "ArrowDown" });
    expect(document.activeElement).toBe(item("ask"));
    fireEvent.keyDown(item("ask"), { key: "ArrowDown" });
    expect(document.activeElement).toBe(item("xray"));
    fireEvent.keyDown(item("xray"), { key: "End" });
    expect(document.activeElement).toBe(item("pulse"));
    fireEvent.keyDown(item("pulse"), { key: "ArrowDown" });
    expect(document.activeElement).toBe(item("ask"));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("more-menu")).toBeNull();
    expect(document.activeElement).toBe(button);
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("English copy", () => {
    act(() => { setLocale("en"); });
    renderOffice();
    openMenu();
    expect(screen.getByTestId("more-button").getAttribute("aria-label")).toBe("More features");
    expect(item("ask").textContent).toContain("Ask and fly");
    expect(item("xray").textContent).toContain("X-Ray");
  });
});
