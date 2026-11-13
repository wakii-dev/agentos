import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { fmt, setLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import type { HumanColleague, Worker } from "@/domain/types";
import { usd } from "@/ui/charts";
import { EconomyPanel } from "@/ui/EconomyPanel";
import { CollaborationPanel } from "@/ui/CollaborationPanel";
import { computeWorkforce } from "./useWorkforceEconomy";
import { teamRollups } from "./teams";

const store = () => useStore.getState();
const person = (id: string, vi: string): HumanColleague => ({ ...store().humans[0], id, role: { vi, en: vi } });
const lead = (w: Worker, supervisorId?: string): Worker => ({ ...w, supervisorId });

/** The real roster, led by two people, with one worker left unassigned. */
function ledRoster() {
  const humans = [person("h_x", "Người dẫn X"), person("h_y", "Người dẫn Y")];
  const workers = store().workers.map((w, i) => lead(w, i === 0 ? undefined : i % 2 ? "h_x" : "h_y"));
  return { humans, workers };
}

describe("teamRollups", () => {
  it("adds every worker to exactly one team, so the teams sum to the workforce", () => {
    const { humans, workers } = ledRoster();
    const rows = computeWorkforce(workers);
    const teams = teamRollups(rows, humans);
    const total = (pick: (r: (typeof rows)[number]) => number) => rows.reduce((a, r) => a + pick(r), 0);
    expect(teams.reduce((a, x) => a + x.workerCount, 0)).toBe(workers.length);
    expect(teams.reduce((a, x) => a + x.costUsd, 0)).toBeCloseTo(total((r) => r.econ.totalCostUsd), 6);
    expect(teams.reduce((a, x) => a + x.valueUsd, 0)).toBeCloseTo(total((r) => r.econ.businessValueUsd), 6);
    expect(teams.reduce((a, x) => a + x.hours, 0)).toBeCloseTo(total((r) => r.econ.humanHoursSaved), 6);
  });
  it("ranks by value and keeps unassigned workers visible, last", () => {
    const { humans, workers } = ledRoster();
    const teams = teamRollups(computeWorkforce(workers), humans);
    expect(teams[teams.length - 1].person).toBeNull();
    expect(teams[teams.length - 1].workerCount).toBe(1);
    expect(teams[0].valueUsd).toBeGreaterThanOrEqual(teams[1].valueUsd);
  });
  it("treats a lead who is not in the cast as unassigned, instead of dropping the worker", () => {
    const { humans, workers } = ledRoster();
    const teams = teamRollups(computeWorkforce(workers.map((w) => (w.supervisorId === "h_y" ? { ...w, supervisorId: "h_removed" } : w))), humans);
    expect(teams.map((x) => x.person?.id ?? null)).toEqual(["h_x", null]);
    expect(teams.reduce((a, x) => a + x.workerCount, 0)).toBe(workers.length);
  });
  it("is empty when nobody leads anyone", () => {
    const { workers } = ledRoster();
    expect(teamRollups(computeWorkforce(workers), [])).toEqual([]);
    expect(teamRollups(computeWorkforce(workers.map((w) => lead(w))), [person("h_x", "X")])).toEqual([]);
  });
});

describe("led teams on screen", () => {
  const wrap = (ui: React.ReactNode) => render(<MemoryRouter>{ui}</MemoryRouter>);
  let restore: () => void = () => {};
  beforeEach(() => {
    const s = store();
    s.setMode("demo");
    const original = { workers: s.workers, humans: s.humans };
    act(() => { useStore.setState(ledRoster()); });
    restore = () => act(() => { useStore.setState(original); });
  });
  afterEach(() => { restore(); cleanup(); setLocale("vi"); });

  it("rolls cost, value and hours up to each person's team, and gives the person no number of their own", () => {
    wrap(<EconomyPanel />);
    const section = screen.getByTestId("economy-teams");
    const table = within(section).getByRole("table");
    expect(within(table).getByText("Người dẫn X")).toBeTruthy();
    expect(within(table).getByText("Chưa gán người phụ trách")).toBeTruthy();
    expect(within(table).getAllByText("Nhân viên").length).toBe(2);
    expect(section.textContent).not.toMatch(/h_x|h_y/);
    expect(section.textContent).toMatch(/không có lương hay chỉ số riêng/);
    expect(section.textContent).toMatch(/minh hoạ/);
    // No salary column, and the columns are the team's.
    const heads = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads[0]).toBe("Đội của");
    expect(heads.join(" ")).not.toMatch(/Lương/);
    // The footer reconciles with the workforce totals shown above it.
    const k = computeWorkforce(store().workers);
    const foot = table.querySelector("tfoot")?.textContent ?? "";
    expect(foot).toContain(usd(k.reduce((a, r) => a + r.econ.totalCostUsd, 0), 0));
    expect(foot).toContain(usd(k.reduce((a, r) => a + r.econ.businessValueUsd, 0), 0));
    expect(foot).toContain(fmt.hours(k.reduce((a, r) => a + r.econ.humanHoursSaved, 0)));
  });
  it("adding people changes no workforce number", () => {
    wrap(<EconomyPanel />);
    const led = screen.getByTestId("econ-total-cost").textContent;
    cleanup();
    act(() => { useStore.setState({ humans: [] }); });
    wrap(<EconomyPanel />);
    expect(screen.queryByTestId("economy-teams")).toBeNull();
    expect(screen.getByTestId("econ-total-cost").textContent).toBe(led);
  });
  it("groups a mission's workers by person in Collaboration, and a name focuses the worker", () => {
    const mission = store().missions[0];
    wrap(<CollaborationPanel />);
    const people = screen.getByTestId("collab-people");
    expect(people.textContent).toMatch(/Phụ trách: \d+ · Nhân viên số: \d+/);
    const teams = within(people).getByTestId("collab-teams");
    expect(teams.textContent).toContain("Người dẫn X");
    const worker = store().workers.find((w) => w.id === mission.steps[0].workerId);
    if (!worker) throw new Error("the mission's first worker is on the roster");
    fireEvent.click(within(teams).getByRole("button", { name: worker.name }));
    expect(store().selectedWorkerId).toBe(worker.id);
  });
  it("shows no teams in Live Mode, where there are no people", () => {
    act(() => { store().setMode("live"); });
    wrap(<CollaborationPanel />);
    expect(screen.queryByTestId("collab-teams")).toBeNull();
    act(() => { store().setMode("demo"); });
  });
});
