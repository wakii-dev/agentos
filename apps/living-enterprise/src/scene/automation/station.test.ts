import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { runProgress, staysAtStation, stepSpans } from "./station";

describe("an automation worker keeps to its seat", () => {
  it("is the only kind that never leaves it: AI workers and people do", () => {
    for (const w of DEMO_WORKERS) expect(staysAtStation(w), w.id).toBe(w.kind === "automation");
    for (const h of DEMO_HUMANS) expect(staysAtStation(h), h.id).toBe(false);
  });
});

describe("its progress", () => {
  const m = DEMO_MISSIONS[0];
  const spans = stepSpans(m);
  const [owner, list] = [...spans.entries()][0];
  const [a, b] = list[0];

  it("follows its own step on the mission clock: 0 at the start, half way at the middle", () => {
    expect(runProgress(spans, owner, a)).toBe(0);
    expect(runProgress(spans, owner, (a + b) / 2)).toBeCloseTo(0.5, 5);
  });

  // rings slice (owner 2026-11-08: "Live Mode: no invented percentage"): the old fallback made up a share of a
  // 24 s cycle for work outside any step, not even in step with the background work it stood for.
  it("makes nothing up outside its own steps: no share before, after, or for someone with no step", () => {
    expect(runProgress(spans, owner, a - 1)).toBeNull();
    expect(runProgress(spans, owner, list[list.length - 1][1])).toBeNull();
    expect(runProgress(spans, "nobody", 54_000)).toBeNull();
  });
});
