/**
 * The company must not look empty (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): at the tower-section
 * camera, every floor has at least 70 % of the floor area the frame shows under people, furniture or a workplace zone.
 * Computed from the geometry the scene draws (the preset pose, the stage's lens, the roster's seats, the plan's fixtures and
 * zones), not from a screenshot; the blind read of the captures is the other half (tmp/r3/density/).
 */
import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_LOBBY_STAFF } from "@/demo/lobby";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { FLOORS, floorOf, type FloorIndex } from "@/engine/levels";
import { PRESET_POSE } from "@/engine/presets";
import { STAGE_FOV_DEG } from "../cameraShots";
import { floorObstacles } from "../floorplan";
import { buildPods } from "../pods";
import { DENSITY_MIN, floorCoverage, seenFromSection, type Covers, type View } from "./density";
import { SECTION_Z } from "./plan";
import { zonesOn } from "./zones";

const people = [...DEMO_WORKERS, ...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];
const pods = buildPods(people, DEPARTMENTS);

const viewAt = (w: number, h: number): View => ({ position: PRESET_POSE["tower-section"].position, target: PRESET_POSE["tower-section"].target, fovDeg: STAGE_FOV_DEG, aspect: w / h });

function coversOf(floor: FloorIndex): Covers {
  return {
    pods: pods.filter((p) => floorOf(p.lead.workstation.position[1]) === floor).map((p) => p.rect),
    boxes: floorObstacles(people, DEPARTMENTS, floor),
    zones: zonesOn(floor),
  };
}

describe.each([[1440, 900], [1280, 720]])("floor density at the tower-section camera, %ix%i", (w, h) => {
  const view = viewAt(w, h);

  it.each(FLOORS.map((f) => [f] as const))(`floor %i: at least ${DENSITY_MIN * 100} % of the visible floor lies under people, furniture or a zone`, (floor) => {
    const c = floorCoverage(view, floor, coversOf(floor));
    expect(c.seen, "the frame shows this floor").toBeGreaterThan(200);
    expect(c.share, `${c.covered} of ${c.seen} cells`).toBeGreaterThanOrEqual(DENSITY_MIN);
  });
});

describe("the measure itself", () => {
  const view = viewAt(1440, 900);

  it("reads 0 on bare floor and 1 where everything is covered", () => {
    for (const f of FLOORS) {
      expect(floorCoverage(view, f, { pods: [], boxes: [], zones: [] }).share).toBe(0);
      expect(floorCoverage(view, f, { pods: [{ x: 0, z: 0, w: 200, d: 200 }], boxes: [], zones: [] }).share).toBe(1);
    }
  });

  it("sees upper floors only behind the section line, and the ground floor all the way to the front", () => {
    expect(seenFromSection(view, 2, 0, SECTION_Z + 1)).toBe(false);
    expect(seenFromSection(view, 1, 0, SECTION_Z + 1)).toBe(false);
    expect(seenFromSection(view, 0, 0, SECTION_Z + 6)).toBe(true);
    expect(seenFromSection(view, 2, 0, -8)).toBe(true);
  });

  it("hides the part of a lower floor that the slab above covers, as the section shows it", () => {
    // Deep into floor 0, the sight line from the street meets floor 1's slab before the cut: that floor is not seen there.
    const deepSeen = [-19, -15, -10].filter((z) => seenFromSection(view, 0, 0, z));
    expect(deepSeen.length).toBeLessThan(3);
    // Straight in front of the cut it is seen.
    expect(seenFromSection(view, 0, 0, SECTION_Z - 0.5)).toBe(true);
  });

  it("an extra pod on a bare floor raises the share (it measures what is there)", () => {
    const bare: Covers = { pods: [], boxes: [], zones: [] };
    const one = floorCoverage(view, 0, { ...bare, pods: [{ x: 5, z: 2, w: 8, d: 7 }] });
    expect(one.share).toBeGreaterThan(0);
    expect(one.share).toBeLessThan(0.2);
  });
});
