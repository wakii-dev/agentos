import { describe, expect, it } from "vitest";
import { DEMO_WORKERS } from "@/demo/workers";
import type { HumanColleague, Worker } from "@/domain/types";
import { inPod, podsOf } from "./pods";

const base = DEMO_WORKERS[0];
const w = (id: string, supervisorId?: string): Worker => ({ ...base, id, supervisorId });
const h = (id: string): HumanColleague => ({
  id, department: base.department, role: { vi: id, en: id }, responsibility: { vi: "x", en: "x" }, look: base.look, workstation: base.workstation, baseState: "IDLE",
});

describe("podsOf", () => {
  const humans = [h("a"), h("b"), h("c")];
  const workers = [w("1", "a"), w("2", "b"), w("3", "a"), w("4"), w("5", "gone")];

  it("makes a pod of each person who leads someone, in the order of the cast", () => {
    expect(podsOf(workers, humans).map((p) => [p.lead.id, p.members.map((m) => m.id)])).toEqual([["a", ["1", "3"]], ["b", ["2"]]]);
  });
  it("does not make a pod of someone who leads nobody, nor of workers without a lead", () => {
    expect(podsOf(workers, humans).some((p) => p.lead.id === "c")).toBe(false);
    expect(podsOf(workers, humans).flatMap((p) => p.members).map((m) => m.id)).not.toContain("4");
    expect(podsOf(workers, humans).flatMap((p) => p.members).map((m) => m.id)).not.toContain("5");
  });
  it("has no pods without people, as in Live Mode", () => {
    expect(podsOf(workers, [])).toEqual([]);
  });
  it("counts what the data says, whatever it says", () => {
    const real = podsOf(DEMO_WORKERS, [...new Set(DEMO_WORKERS.flatMap((x) => (x.supervisorId ? [x.supervisorId] : [])))].map(h));
    expect(real.reduce((n, p) => n + p.members.length, 0)).toBe(DEMO_WORKERS.filter((x) => x.supervisorId).length);
  });
});

describe("inPod", () => {
  const pod = { lead: h("a"), members: [w("1", "a")] };
  it("is true for the head and for a member, false for anyone else and for nobody", () => {
    expect(inPod(pod, "a")).toBe(true);
    expect(inPod(pod, "1")).toBe(true);
    expect(inPod(pod, "2")).toBe(false);
    expect(inPod(pod, null)).toBe(false);
  });
});
