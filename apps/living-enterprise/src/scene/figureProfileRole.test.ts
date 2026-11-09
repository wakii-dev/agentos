// @vitest-environment node
/**
 * The role a digital worker's shoulder icon and badge show, and its staff number (owner design sheet 2026-11-08),
 * from the data only: a coordinator is whoever opens and closes a mission, never a name; nothing in Live Mode,
 * where the kind is a guess and there is no staff number.
 */
import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import type { Mission } from "@/domain/types";
import { badgeCodes, badgeOf, BADGE_CHARS, BADGE_LEN, GLYPH_BITS } from "./figureShaderBadge";
import { coordinatorsOf, roleOf, staffNoOf } from "./figureProfileRole";

const DEMO = { mode: "demo" as const, missions: DEMO_MISSIONS, workers: DEMO_WORKERS };
const LIVE = { ...DEMO, mode: "live" as const };

describe("the coordinator", () => {
  it("is whoever owns a mission's opening step (no inputs) and its closing step", () => {
    const m = DEMO_MISSIONS[0];
    const opener = m.steps[0].workerId;
    expect(coordinatorsOf(DEMO_MISSIONS).has(opener)).toBe(true);
    // Swap the closing step's owner: it no longer gathers the work back, so it no longer coordinates that mission.
    const other: Mission = { ...m, steps: [...m.steps.slice(0, -1), { ...m.steps[m.steps.length - 1], workerId: "someone-else" }] };
    expect(coordinatorsOf([other]).has(opener)).toBe(false);
  });

  it("carries over to the coordinator's parallel runs, and nobody else in the roster is one", () => {
    const coordinators = DEMO_WORKERS.filter((w) => roleOf(w, DEMO) === "coordinator");
    expect(coordinators.length).toBeGreaterThan(0);
    const roots = new Set(coordinators.map((w) => w.instanceOf ?? w.id));
    expect([...roots].every((id) => coordinatorsOf(DEMO_MISSIONS).has(id))).toBe(true);
    for (const w of DEMO_WORKERS.filter((x) => !roots.has(x.instanceOf ?? x.id))) expect(roleOf(w, DEMO), w.id).toBe(w.kind);
  });
});

describe("role and staff number", () => {
  it("are nothing for a person", () => {
    for (const h of DEMO_HUMANS) { expect(roleOf(h, DEMO)).toBeNull(); expect(staffNoOf(h, DEMO)).toBeNull(); }
  });

  it("are stable in Demo: DW-001 upwards in roster order, unique, the same on every call", () => {
    const nos = DEMO_WORKERS.map((w) => staffNoOf(w, DEMO));
    expect(nos[0]).toBe("DW-001");
    expect(new Set(nos).size).toBe(DEMO_WORKERS.length);
    expect(DEMO_WORKERS.map((w) => staffNoOf(w, DEMO))).toEqual(nos);
    for (const n of nos) expect(n).toMatch(/^DW-\d{3}$/);
  });

  it("are never made up in Live Mode: no role, no number, and the badge reads DW alone with no icon", () => {
    for (const w of DEMO_WORKERS.slice(0, 10)) {
      expect(roleOf(w, LIVE)).toBeNull();
      expect(staffNoOf(w, LIVE)).toBeNull();
      expect(badgeOf(roleOf(w, LIVE), staffNoOf(w, LIVE))).toEqual({ top: "DW", number: "", icon: 0 });
    }
  });
});

describe("the badge font", () => {
  it("prints every Demo badge: DW over the staff number, each line with its glyphs, and the role's icon", () => {
    for (const w of DEMO_WORKERS) {
      const b = badgeOf(roleOf(w, DEMO), staffNoOf(w, DEMO));
      expect(`${b.top}-${b.number}`).toBe(staffNoOf(w, DEMO));
      for (const line of [b.top, b.number]) expect(badgeCodes(line)).toHaveLength(BADGE_LEN);
      expect(b.icon, w.id).toBeGreaterThan(0);
    }
    expect(new Set(DEMO_WORKERS.map((w) => badgeOf(roleOf(w, DEMO), null).icon))).toEqual(new Set([1, 2, 3]));
  });

  it("centres a short line and fails loudly on what it cannot print", () => {
    expect(badgeCodes("DW")).toEqual([BADGE_CHARS.indexOf("D"), BADGE_CHARS.indexOf("W"), -1]);
    expect(badgeCodes("7")).toEqual([-1, BADGE_CHARS.indexOf("7"), -1]);
    expect(() => badgeCodes("dw")).toThrow();
    expect(() => badgeCodes("1000")).toThrow();
    expect(() => badgeOf("ai", "W-1")).toThrow();
  });

  it("has a different 5×5 pattern for every glyph, within the shader's 31-bit ints", () => {
    expect(new Set(GLYPH_BITS).size).toBe(BADGE_CHARS.length);
    for (const bits of GLYPH_BITS) { expect(bits).toBeGreaterThan(0); expect(bits).toBeLessThan(2 ** 25); }
  });
});
