/**
 * The proposal card on the office (spec R-27, jsdom, real store and script): it shows on the office view and
 * docks to a small chip while "Hai tương lai" splits the office, then comes back as it was (same proposal,
 * same choice). Geometry (inside the viewport, out of both halves) is in e2e/watch.spec.ts.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useStore } from "@/engine/store";
import { WatchCard } from "./index";

const store = () => useStore.getState();

beforeEach(() => {
  const s = store();
  s.setMode("demo");
  s.setPresentation({ active: false, scene: 0 });
  s.setIntro("done");
  s.setView("office");
  s.selectMission(s.missions[0].id);
  s.closeWhatIf();
  // A secondary feature (owner 2026-11-08): the card shows once the "Thêm" menu has turned it on.
  s.showCard("watch", true);
});
afterEach(() => { cleanup(); store().closeWhatIf(); store().showCard("watch", false); });

const wrap = () => render(<MemoryRouter initialEntries={["/office"]}><WatchCard /></MemoryRouter>);

describe("WatchCard and the two-futures split", () => {
  it("is off the main screen until the \"Thêm\" menu turns it on, and goes when turned off", () => {
    act(() => { store().showCard("watch", false); });
    wrap();
    expect(screen.queryByTestId("watch-card")).toBeNull();
    act(() => { store().showCard("watch", true); });
    expect(screen.getByTestId("watch-card")).toBeTruthy();
    act(() => { store().showCard("watch", false); });
    expect(screen.queryByTestId("watch-card")).toBeNull();
  });

  it("docks while the split is open and comes back, with the same proposal and its choice, when it closes", () => {
    wrap();
    const card = screen.getByTestId("watch-card");
    const group = card.getAttribute("data-group");
    const count = card.getAttribute("data-count");
    act(() => { screen.getByTestId("watch-accept").click(); });
    expect(screen.getByTestId("watch-card").getAttribute("data-status")).toBe("accepted");

    act(() => {
      store().openWhatIf({ groupId: "finance", workers: 6, capacity: 1, budgetUsd: 10_000 });
      store().setSplit(true);
    });
    expect(screen.queryByTestId("watch-card")).toBeNull();
    const docked = screen.getByTestId("watch-docked");
    expect(docked.getAttribute("role")).toBe("status");
    expect(docked.getAttribute("data-count")).toBe(count);
    expect(docked.textContent).toContain("Điều phối viên AI đề xuất");
    expect(docked.textContent).toContain("Hiện lại khi đóng hai tương lai");
    expect(docked.querySelector("button")).toBeNull();

    act(() => { store().setSplit(false); });
    expect(screen.queryByTestId("watch-docked")).toBeNull();
    const back = screen.getByTestId("watch-card");
    expect(back.getAttribute("data-group")).toBe(group);
    expect(back.getAttribute("data-status")).toBe("accepted");
  });

  it("Live with nothing to propose docks its quiet line too", () => {
    act(() => { store().setMode("live"); });
    wrap();
    expect(screen.getByTestId("watch-quiet")).toBeTruthy();
    act(() => {
      store().openWhatIf({ groupId: "finance", workers: 1, capacity: 1, budgetUsd: 0 });
      store().setSplit(true);
    });
    expect(screen.queryByTestId("watch-quiet")).toBeNull();
    const docked = screen.getByTestId("watch-docked");
    expect(docked.getAttribute("data-count")).toBe("0");
    expect(docked.textContent).toContain("Điều phối viên AI đang theo dõi");
    act(() => { store().setSplit(false); store().setMode("demo"); });
  });
});
