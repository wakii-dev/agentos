// @vitest-environment node
import { describe, expect, it } from "vitest";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { CHAIR_PARTS, hasChair } from "./chairs";

describe("chairs: automation workers stand at their desk, everyone else sits", () => {
  it("an automation worker has no chair; AI workers and people do", () => {
    const automation = DEMO_WORKERS.filter((w) => w.kind === "automation");
    expect(automation.length).toBeGreaterThan(0);
    for (const w of automation) expect(hasChair(w), w.id).toBe(false);
    for (const w of DEMO_WORKERS.filter((x) => x.kind !== "automation")) expect(hasChair(w), w.id).toBe(true);
    for (const h of DEMO_HUMANS) expect(hasChair(h), h.id).toBe(true);
  });
  it("the chair is the seat, its back, arms and base; the desk, monitor and keyboard stay", () => {
    expect([...CHAIR_PARTS].sort()).toEqual(["armPosts", "arms", "back", "base", "column", "seat"]);
    for (const keep of ["deskTop", "deskLegs", "monitor", "stand", "foot", "keyboard", "mug", "notebook"]) expect(CHAIR_PARTS.has(keep)).toBe(false);
  });
});
