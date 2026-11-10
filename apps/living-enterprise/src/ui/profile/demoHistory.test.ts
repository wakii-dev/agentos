import { describe, expect, it } from "vitest";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_MISSIONS } from "@/demo/missions";
import { demoExecutions } from "./demoHistory";

const titles = DEMO_MISSIONS.map((m) => m.title);

describe("demoExecutions", () => {
  it("is deterministic for a worker", () => {
    expect(demoExecutions(DEMO_WORKERS[0], titles)).toEqual(demoExecutions(DEMO_WORKERS[0], titles));
  });
  it("names only workflows that exist, inside the reporting period, newest first", () => {
    for (const w of DEMO_WORKERS) {
      const rows = demoExecutions(w, titles);
      expect(rows).toHaveLength(8);
      for (const r of rows) {
        expect(titles).toContain(r.workflow);
        expect(r.date >= w.stats.period.from && r.date <= w.stats.period.to).toBe(true);
      }
      expect(rows.map((r) => r.date)).toEqual([...rows.map((r) => r.date)].sort().reverse());
    }
  });
  it("has nothing to list without workflows", () => {
    expect(demoExecutions(DEMO_WORKERS[0], [])).toEqual([]);
  });
});
