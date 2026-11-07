import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { teamOf, type Person } from "./people";

const lead = DEMO_HUMANS[0];
const [a, b, c] = DEMO_WORKERS;
const people: Person[] = [{ ...a, supervisorId: lead.id }, { ...b, supervisorId: lead.id }, { ...c, supervisorId: DEMO_HUMANS[1].id }, ...DEMO_HUMANS];

describe("who goes with the person selected", () => {
  it("is a person's team of digital workers", () => {
    expect(teamOf(lead, people).map((p) => p.id)).toEqual([a.id, b.id]);
  });
  it("is a worker's supervisor", () => {
    expect(teamOf(people[0], people).map((p) => p.id)).toEqual([lead.id]);
  });
  it("is nobody when nothing is selected or the roster has no such link", () => {
    expect(teamOf(undefined, people)).toEqual([]);
    expect(teamOf(a, [...DEMO_WORKERS.map((w) => ({ ...w, supervisorId: undefined }))])).toEqual([]);
  });
});
