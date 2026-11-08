/**
 * R3-1 perf (spec R-30): the roster re-rendered every department group, and so regrouped every team, on
 * every store tick in which any worker's state flipped: ~2.6 ms of the tower view's frame in the dev
 * build, with the panel not even open. A state change only matters to the list when it is filtered by
 * state, and each row already follows its own worker; the groups must render again only when what they
 * show changes. Counted through the one grouping call each group render makes (team.groupDepartment).
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { selectWorkerState, useStore } from "@/engine/store";
import { ColleaguesPanel } from "@/ui/ColleaguesPanel";

const calls = vi.hoisted(() => ({ n: 0 }));
vi.mock("./team", async (importOriginal) => {
  const real = await importOriginal<typeof import("./team")>();
  return { ...real, groupDepartment: (...a: Parameters<typeof real.groupDepartment>) => { calls.n++; return real.groupDepartment(...a); } };
});

const store = () => useStore.getState();
const states = () => store().workers.map((w) => selectWorkerState(store(), w.id)).join(",");

afterEach(() => { cleanup(); store().reset(); });

describe("the roster renders its department groups only when what they show changes", () => {
  it("does not regroup on ticks that only flip states, and does when the state filter needs them", () => {
    render(<MemoryRouter><ColleaguesPanel compact /></MemoryRouter>);
    const m = store().missions[0];
    act(() => { store().selectMission(m.id); store().startMission(m.id); store().pause(); store().seek(0); });
    const mounted = calls.n;
    const before = states();
    // Play the mission forward in ticks: workers start, hand off and finish.
    for (let t = 0; t <= m.durationMs; t += 2000) act(() => { store().seek(t); });
    expect(states(), "the mission changed some worker's state (the check is real)").not.toBe(before);
    expect(calls.n - mounted, "group renders while only states changed").toBe(0);
    // Filtering by state does depend on states: the groups follow.
    fireEvent.change(screen.getByTestId("roster-state-filter"), { target: { value: "COMPLETED" } });
    expect(calls.n).toBeGreaterThan(mounted);
  });
});
