/**
 * The KPI strip absorbs a completed mission's value: the period figures grow by it when the reveal
 * leaves the stage, the tile says what just arrived, then lets the label go; nothing for a run that
 * stopped; nothing twice for a scrub back and forth. Against the real store, the real KPI bar and the
 * real HUD (which hosts the reveal), in jsdom.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DEMO_MISSIONS } from "@/demo/missions";
import type { Mission } from "@/domain/types";
import { useStore } from "@/engine/store";
import { setLocale } from "@/i18n";
import { KpiBar } from "@/ui/KpiBar";
import { MissionHud } from "@/ui/MissionHud";
import { money } from "../money";
import { periodKpis } from "./periodTotals";
import { useReveal } from "./revealStore";

const store = () => useStore.getState();
const tile = () => screen.getByTestId("kpi-value");
const label = () => screen.getByTestId("kpi-value-label").textContent ?? "";
const value = () => screen.getByTestId("kpi-value-value").textContent ?? "";
const period = () => periodKpis(store().workers).businessValueUsd;

function successful(): Mission {
  const m = DEMO_MISSIONS.find((x) => {
    store().selectMission(x.id);
    store().seek(x.durationMs);
    return store().snapshot.failedSteps === 0 && store().snapshot.completedSteps === x.steps.length;
  });
  if (!m) throw new Error("no fully successful mission");
  return m;
}

const Harness = () => <MemoryRouter><KpiBar /><MissionHud /></MemoryRouter>;

beforeEach(() => {
  setLocale("vi");
  useStore.setState({ missions: DEMO_MISSIONS, missionId: DEMO_MISSIONS[0].id });
  store().setMode("demo");
  store().reset();
  store().setIntro("done");
  store().setAutoPilot(false);
  store().setReducedMotion(true);
});
afterEach(() => { cleanup(); store().reset(); store().setReducedMotion(false); });

describe("value landing on the KPI strip", () => {
  it("holds the period total while the reveal is up, then counts it up by the mission's value when the executive continues", async () => {
    render(<Harness />);
    const before = value();
    expect(before).toBe(money(period()));
    let m!: Mission;
    act(() => { m = successful(); });
    // The reveal has the stage and the chrome is dimmed: the strip does not move yet.
    expect(screen.getByTestId("value-reveal")).toBeTruthy();
    expect(tile().getAttribute("data-landing")).toBeNull();
    expect(value()).toBe(before);
    fireEvent.click(screen.getByTestId("reveal-continue"));
    await waitFor(() => expect(tile().getAttribute("data-landing")).toBe("true"));
    expect(label()).toBe(`+${money(m.estimatedValueUsd)} vừa ghi nhận`);
    // Reduced motion: the new total at once. One truth: what the reveal called "Tổng hôm nay".
    expect(value()).toBe(money(period() + m.estimatedValueUsd));
    // The label lets go after a while; the total stays grown.
    await waitFor(() => expect(tile().getAttribute("data-landing")).toBeNull(), { timeout: 8000 });
    expect(label()).toBe("Giá trị kinh doanh");
    expect(value()).toBe(money(period() + m.estimatedValueUsd));
  }, 12_000);

  it("lands when the office moves on by itself, and does not count a scrub back and forth twice", async () => {
    render(<Harness />);
    let m!: Mission;
    act(() => { m = successful(); });
    expect(useReveal.getState().recorded.valueUsd).toBe(m.estimatedValueUsd);
    // Scrubbing back leaves the ended state: the strip absorbs what was recorded; forward again records nothing new.
    act(() => store().seek(m.durationMs / 2));
    await waitFor(() => expect(tile().getAttribute("data-landing")).toBe("true"));
    act(() => store().seek(m.durationMs));
    // The reveal leaves with an exit animation: gone a moment later, and not back for the second end.
    await waitFor(() => expect(screen.queryByTestId("value-reveal")).toBeNull(), { timeout: 3000 });
    expect(useReveal.getState().recorded.valueUsd).toBe(m.estimatedValueUsd);
    expect(value()).toBe(money(period() + m.estimatedValueUsd));
    // A new run of the same mission is a new completion, and counts.
    act(() => { store().reset(); store().startMission(m.id); store().seek(m.durationMs); });
    expect(useReveal.getState().recorded.valueUsd).toBe(2 * m.estimatedValueUsd);
  });

  it("records nothing for a run that stopped", async () => {
    const stopped = DEMO_MISSIONS.find((x) => { store().selectMission(x.id); store().seek(x.durationMs); return store().snapshot.failedSteps > 0; });
    if (!stopped) throw new Error("no stopped mission in the demo");
    store().reset();
    render(<Harness />);
    const before = value();
    act(() => { store().seek(stopped.durationMs); });
    expect(screen.getByTestId("value-reveal").getAttribute("data-phase")).toBe("stopped");
    fireEvent.click(screen.getByTestId("reveal-continue"));
    await new Promise((r) => setTimeout(r, 30));
    expect(tile().getAttribute("data-landing")).toBeNull();
    expect(value()).toBe(before);
    expect(useReveal.getState().recorded.valueUsd).toBe(0);
  });
});
