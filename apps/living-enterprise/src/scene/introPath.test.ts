// @vitest-environment node
/**
 * The fixed parts of the intro tour (introPath.ts): the opening on the tower, the approach and the dive
 * through the entrance, the atrium column, the panes of the front wall, the section and the overview.
 * The tour that strings them together with the mission's moments is tested in intro/tour.test.ts.
 */
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { BUILDING_HEIGHT, FLOOR_COUNT, FLOOR_HEIGHT, SLAB_T, floorY, type FloorIndex } from "@/engine/levels";
import { PRESET_POSE } from "@/engine/presets";
import { ATRIUM, FLIGHTS, FLIGHT_W, HALF_D, HALF_W, LIFT, atriumOpening, rectContains } from "./building/plan";
import { LETTERBOX } from "./intro/moments";
import { buildTrack } from "./intro/spline";
import { ENTRANCE_HALF, ENTRANCE_T, ENTRY_CLEAR, EXTERIOR_KEYS, OVERVIEW_KEY, SECTION_KEY, gateHalf, gateInside, gateOutside, gateX, shaftAt, shaftExit } from "./introPath";
import { TOWER_D, TOWER_W } from "./WorldBackdrop";

const FPS = 60;
const track = buildTrack(EXTERIOR_KEYS.map((k) => ({ t: k.t, v: k.pos, rest: k.rest })), ["free", "monotone", "free"]);
const samples = Array.from({ length: Math.round(ENTRANCE_T * FPS) + 1 }, (_, i) => {
  const t = i / FPS;
  const [x, y, z] = track.sample(t);
  return { t, x, y, z };
});

describe("the opening and the approach", () => {
  it("is timed in order and opens at rest on the whole tower, from far out and with a long lens", () => {
    for (let i = 1; i < EXTERIOR_KEYS.length; i++) expect(EXTERIOR_KEYS[i].t).toBeGreaterThan(EXTERIOR_KEYS[i - 1].t);
    const first = EXTERIOR_KEYS[0];
    expect(first.t).toBe(0);
    expect(first.rest).toBe(true);
    expect(Math.hypot(...first.pos)).toBeGreaterThan(200);
    expect(first.fov).toBeLessThanOrEqual(40);
    // It looks at the tower, at the height of its middle (the tower stands 125 m to the spire).
    expect(Math.hypot(first.tgt[0], first.tgt[2])).toBeLessThan(5);
    expect(first.tgt[1]).toBeGreaterThan(BUILDING_HEIGHT);
    expect(first.tgt[1]).toBeLessThan(80);
  });

  it("frames the whole tower, ground to spire tip, between the letterbox bars", () => {
    const k = EXTERIOR_KEYS[0];
    const cam = new THREE.PerspectiveCamera(k.fov, 1440 / 900, 0.25, 12000);
    cam.position.set(...k.pos);
    cam.lookAt(...k.tgt);
    cam.updateMatrixWorld();
    // IntroExterior: the office floors, the sign band, the 62 m upper tower, the crown and the spire, 125 m in all.
    const inside = 1 - 2 * LETTERBOX - 0.04;
    for (const y of [0, 125]) expect(Math.abs(new THREE.Vector3(0, y, 0).project(cam).y), `y ${y}`).toBeLessThan(inside);
  });

  it("is still outside at 9.2 s and inside the ground floor from ENTRANCE_T (the look lane holds both)", () => {
    const at = (t: number) => samples[Math.round(t * FPS)];
    expect(at(9.2).z).toBeGreaterThan(TOWER_D / 2);
    const end = EXTERIOR_KEYS[EXTERIOR_KEYS.length - 1];
    expect(end.t).toBe(ENTRANCE_T);
    expect(Math.abs(end.pos[0])).toBeLessThan(HALF_W);
    expect(Math.abs(end.pos[2])).toBeLessThan(HALF_D);
    expect(end.pos[1]).toBeGreaterThan(floorY(0) + 1);
    expect(end.pos[1]).toBeLessThan(floorY(1) - SLAB_T - 0.5);
  });

  it("flies into the ground floor through the entrance gap, under floor 1", () => {
    const inside = samples.find((s) => Math.abs(s.z) < TOWER_D / 2 + 0.6 && Math.abs(s.x) < TOWER_W / 2);
    expect(inside).toBeDefined();
    expect(inside!.y).toBeLessThan(FLOOR_HEIGHT - 0.5);
    expect(inside!.y).toBeGreaterThan(0.8);
    expect(Math.abs(inside!.x)).toBeLessThan(Math.min(ENTRY_CLEAR, ENTRANCE_HALF) - 0.3);
  });

  it("never cuts through a slab, the stair or the lift on the way in", () => {
    const M = 0.4;
    const inRect = (r: { minX: number; maxX: number; minZ: number; maxZ: number }, x: number, z: number, pad: number) =>
      x > r.minX - pad && x < r.maxX + pad && z > r.minZ - pad && z < r.maxZ + pad;
    const plate = { minX: -HALF_W, maxX: HALF_W, minZ: -HALF_D, maxZ: HALF_D };
    const hits = new Set<string>();
    for (const { x, y, z } of samples) {
      for (let f = 1; f <= FLOOR_COUNT; f++) {
        const top = floorY(f);
        const open = f < FLOOR_COUNT && inRect(ATRIUM, x, z, -M);
        if (y > top - SLAB_T - M && y < top + M && inRect(plate, x, z, M) && !open) hits.add(`slab ${f}`);
      }
      for (const fl of FLIGHTS) {
        const r = { minX: fl.x - FLIGHT_W / 2, maxX: fl.x + FLIGHT_W / 2, minZ: Math.min(fl.zBottom, fl.zTop), maxZ: Math.max(fl.zBottom, fl.zTop) };
        if (inRect(r, x, z, M) && y > floorY(fl.from) && y < floorY(fl.from) + FLOOR_HEIGHT + 1.2) hits.add(`stair ${fl.from}`);
      }
      if (inRect(LIFT, x, z, M) && y > -0.5 && y < BUILDING_HEIGHT) hits.add("lift");
    }
    expect([...hits]).toEqual([]);
  });
});

describe("the atrium column", () => {
  it("runs inside the atrium, clear of the stair and the lift", () => {
    const [x, , z] = shaftAt(5);
    expect(rectContains(ATRIUM, x, z, -0.5)).toBe(true);
    expect(rectContains(LIFT, x, z, 0.4)).toBe(false);
    for (const fl of FLIGHTS) expect(Math.abs(x - fl.x)).toBeGreaterThan(FLIGHT_W / 2 + 0.4);
  });

  it("is left onto an upper floor over its slab, just behind the opening", () => {
    for (const f of [1, 2] as FloorIndex[]) {
      const [x, y, z] = shaftExit(f);
      const o = atriumOpening(f);
      expect(o).not.toBeNull();
      expect(rectContains(o!, x, z, 0)).toBe(false);
      expect(z).toBeLessThan(o!.minZ);
      expect(z).toBeGreaterThan(-HALF_D);
      expect(y - floorY(f)).toBeGreaterThan(2);
    }
  });
});

describe("the front wall's panes", () => {
  it("are crossed in the middle of a pane, inside the entrance gap on the ground floor", () => {
    expect(gateX(0, 0.7)).toBe(0);
    expect(gateHalf(0, 0)).toBeGreaterThan(1);
    for (const f of [0, 1, 2] as FloorIndex[]) {
      for (const x of [-20, -7.3, 3.1, 15.5]) {
        const g = gateX(f, x);
        expect(Math.abs(g)).toBeLessThan(HALF_W);
        // The nearest pane: never further than about a pane width away (the entrance gap is wider).
        expect(Math.abs(g - x)).toBeLessThan(ENTRANCE_HALF + 1.5);
        const gin = gateInside(f, x);
        const gout = gateOutside(f, x);
        expect(gin[2]).toBeLessThan(HALF_D);
        expect(gout[2]).toBeGreaterThan(HALF_D);
        expect(gin[0]).toBe(g);
        expect(gin[1]).toBe(gout[1]);
        expect(gin[1] - floorY(f)).toBeGreaterThan(1);
      }
    }
  });
});

describe("the section and the overview", () => {
  it("sees all floors from outside the front, and settles on the orbit rig's own overview", () => {
    expect(SECTION_KEY.pos[2]).toBeGreaterThan(HALF_D);
    expect(OVERVIEW_KEY.pos).toEqual(PRESET_POSE["executive-overview"].position);
    expect(OVERVIEW_KEY.tgt).toEqual(PRESET_POSE["executive-overview"].target);
  });
});
