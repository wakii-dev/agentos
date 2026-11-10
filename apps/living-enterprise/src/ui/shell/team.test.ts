import { describe, expect, it } from "vitest";
import { DEMO_WORKERS } from "@/demo/workers";
import type { HumanColleague, Worker } from "@/domain/types";
import { groupDepartment, hasAnyRelation, supervisorOf, teamOf } from "./team";

const base = DEMO_WORKERS[0];
const w = (id: string, department: Worker["department"], supervisorId?: string): Worker => ({ ...base, id, department, supervisorId });
const h = (id: string, department: HumanColleague["department"]): HumanColleague => ({
  id, department, role: { vi: id, en: id }, responsibility: { vi: "x", en: "x" }, look: base.look, workstation: base.workstation, baseState: "IDLE",
});

describe("teamOf and supervisorOf", () => {
  const people = [h("lead", "finance")];
  const workers = [w("a", "finance", "lead"), w("b", "legal", "lead"), w("c", "finance")];

  it("gives one person many workers", () => {
    expect(teamOf("lead", workers).map((x) => x.id)).toEqual(["a", "b"]);
    expect(teamOf("nobody", workers)).toEqual([]);
  });
  it("resolves a worker's person", () => {
    expect(supervisorOf(workers[0], people)?.id).toBe("lead");
  });
  it("has no answer rather than an empty one, as in Live Mode", () => {
    expect(supervisorOf(workers[2], people)).toBeNull();
    expect(supervisorOf(workers[0], [])).toBeNull();
    expect(supervisorOf(w("x", "finance", "gone"), people)).toBeNull();
  });
  it("knows whether there is any relation to label", () => {
    expect(hasAnyRelation(workers, people)).toBe(true);
    expect(hasAnyRelation(workers, [])).toBe(false);
    expect(hasAnyRelation([workers[2]], people)).toBe(false);
  });
});

describe("groupDepartment", () => {
  const people = [h("fin", "finance"), h("leg", "legal"), h("idle", "finance")];
  const workers = [w("a", "finance", "fin"), w("b", "finance", "fin"), w("c", "finance", "leg"), w("d", "legal", "fin"), w("e", "finance")];
  const shape = (r: ReturnType<typeof groupDepartment>) => ({ teams: r.teams.map((t) => [t.lead.id, t.members.map((m) => m.id)]), unassigned: r.unassigned.map((x) => x.id) });

  it("puts each person over their team, own people first, then a lead from elsewhere", () => {
    expect(shape(groupDepartment("finance", workers, people))).toEqual({
      teams: [["fin", ["a", "b"]], ["idle", []], ["leg", ["c"]]],
      unassigned: ["e"],
    });
  });
  it("shows a person in another department only where they lead someone", () => {
    expect(shape(groupDepartment("legal", workers, people))).toEqual({ teams: [["leg", []], ["fin", ["d"]]], unassigned: [] });
    expect(shape(groupDepartment("hr", workers, people))).toEqual({ teams: [], unassigned: [] });
  });
  it("loses nobody when a filter removes the lead", () => {
    expect(shape(groupDepartment("finance", workers, []))).toEqual({ teams: [], unassigned: ["a", "b", "c", "e"] });
  });
  it("keeps every worker exactly once", () => {
    for (const dept of ["finance", "legal"] as const) {
      const r = groupDepartment(dept, workers, people);
      const ids = [...r.teams.flatMap((t) => t.members.map((m) => m.id)), ...r.unassigned.map((x) => x.id)];
      expect(ids.sort()).toEqual(workers.filter((x) => x.department === dept).map((x) => x.id).sort());
    }
  });
  it("is flat with no people, as in Live Mode", () => {
    expect(shape(groupDepartment("finance", workers.map((x) => ({ ...x, supervisorId: undefined })), []))).toEqual({ teams: [], unassigned: ["a", "b", "c", "e"] });
  });
});
