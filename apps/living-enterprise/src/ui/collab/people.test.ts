import { describe, expect, it } from "vitest";
import type { HumanColleague, Mission, MissionEvent, Worker } from "@/domain/types";
import { actorText, approverOf, gateApprovers, handoffPairs, missionTeams, resolveActor, supervisorOf } from "./people";

const workers = [{ id: "w_a", name: "An" }] as unknown as Worker[];
const humans = [{ id: "h_a", role: { vi: "Trưởng nhóm", en: "Team lead" } }] as unknown as HumanColleague[];
const msg = { vi: "x", en: "x" };

describe("people", () => {
  it("resolves people by role and workers by name", () => {
    expect(resolveActor("h_a", workers, humans)).toEqual({ name: "Trưởng nhóm", human: true });
    expect(resolveActor("w_a", workers, humans)).toEqual({ name: "An", human: false });
    expect(actorText({ name: "Trưởng nhóm", human: true })).toBe("Trưởng nhóm (Nhân viên)");
  });
  it("treats an approver as a person, including a free-text role title, and copes with no people", () => {
    expect(approverOf({ approverId: "h_a", by: "ignored" }, workers, humans)).toEqual({ name: "Trưởng nhóm", human: true });
    expect(approverOf({ by: "Kế toán trưởng" }, workers, [])).toEqual({ name: "Kế toán trưởng", human: true });
    expect(approverOf({ by: "w_a" }, workers, humans)).toEqual({ name: "An", human: false });
    expect(approverOf({}, workers, humans)).toBeNull();
  });
  it("counts handoff pairs in first-seen order", () => {
    const ev = (t: number, from: string, to: string): MissionEvent => ({ t, type: "handoff", stepId: "s", from, to, label: msg });
    expect(handoffPairs([ev(1, "h_a", "w_a"), { t: 2, type: "mission.started" }, ev(3, "w_a", "h_a"), ev(4, "h_a", "w_a")])).toEqual([
      { from: "h_a", to: "w_a", count: 2, lastT: 4 },
      { from: "w_a", to: "h_a", count: 1, lastT: 3 },
    ]);
  });
  it("maps approval gates to their person", () => {
    const mission = { events: [{ t: 1, type: "approval.requested", stepId: "s", title: msg, risk: "low", approverId: "h_a" }, { t: 2, type: "approval.requested", stepId: "t", title: msg, risk: "low" }] } as unknown as Mission;
    expect([...gateApprovers(mission)]).toEqual([["s", "h_a"]]);
  });
});

describe("teams", () => {
  const lead = { id: "h_a", role: { vi: "Trưởng nhóm", en: "Team lead" } } as unknown as HumanColleague;
  const other = { id: "h_b", role: { vi: "Giám đốc", en: "Director" } } as unknown as HumanColleague;
  const staff = [
    { id: "w_1", name: "Một", supervisorId: "h_a" },
    { id: "w_2", name: "Hai", supervisorId: "h_b" },
    { id: "w_3", name: "Ba", supervisorId: "h_a" },
    { id: "w_4", name: "Bốn", supervisorId: "h_gone" },
    { id: "w_5", name: "Năm" },
  ] as unknown as Worker[];
  const onSteps = (...ids: string[]) => ({ steps: ids.map((workerId) => ({ workerId })) }) as unknown as Mission;

  it("resolves a lead from the data, and nobody for a missing or unknown id", () => {
    expect(supervisorOf(staff[0], [lead, other])).toBe(lead);
    expect(supervisorOf(staff[3], [lead, other])).toBeNull();
    expect(supervisorOf(staff[4], [lead, other])).toBeNull();
  });
  it("groups a mission's workers under their lead, once each, unassigned last", () => {
    const teams = missionTeams(onSteps("w_4", "w_1", "w_2", "w_3", "w_1"), staff, [lead, other]);
    expect(teams.map((x) => [x.person?.id ?? null, x.workers.map((w) => w.id)])).toEqual([["h_a", ["w_1", "w_3"]], ["h_b", ["w_2"]], [null, ["w_4"]]]);
  });
  it("is empty when nobody leads anyone, so Live Mode shows no teams", () => {
    expect(missionTeams(onSteps("w_1", "w_2"), staff, [])).toEqual([]);
    expect(missionTeams(onSteps("w_5"), staff, [lead])).toEqual([]);
  });
});
