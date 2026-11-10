/**
 * The default camera (owner, 2026-11-07 evening: the 13:37 captures are the minimum bar): inside one floor,
 * near eye level, the hero pods at hero size, the back windows in frame. The tower in section (on request)
 * holds every pod of every floor, none hidden behind the slab of the floor above. Each floor preset frames
 * that floor's pods. Computed from the geometry the scene uses (the preset pose, the Canvas fov, the
 * seats, the section line), not from a screenshot. Counts are read from the roster, never typed.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { DEFAULT_FRAME_ANGLE_DEG, DEFAULT_FRAME_MAX_FIGURE_PX, DEFAULT_FRAME_PITCH_MAX_DEG, DEFAULT_FRAME_MIN_FIGURE_PX, HERO_BACKDROP_PODS, HERO_PODS, PRESET_FLOOR, PRESET_POSE, SECTION_MIN_FIGURE_PX, type CameraPreset } from "@/engine/presets";
import { CEILING_CLEAR, FLOOR_COUNT, FLOORS, floorOf, floorY, SLAB_T, type FloorIndex } from "@/engine/levels";
import { MARGIN, RAIL_W } from "@/ui/shell/layout";
import { HEAD_Y } from "./anchors";
import { COLUMN_XY } from "./floorplan";
import { buildPods, type Pod } from "./pods";
import { atriumOpening, fixtureRect, fixturesOn, HALF_D, HALF_W, LIFT, rectContains, SECTION_Z, staticObstacles, type FixtureKind } from "./building/plan";
import type { PlateInput, Rect } from "./nameplateLayout";
import { layoutBanners } from "./PodBanner";

/** A pod banner as the browser lays it out with the lead display preset (wrapped title; e2e/scene.spec.ts round 1). */
const MEASURED_BANNER = { w: 340, h: 64 };

/** About half a seated figure's width on the screen at the frame's edge (px). */
const RAIL_BODY_PX = 22;

/** The Canvas camera (Office3D.tsx). */
const FOV = 48;
/** Floating UI kept clear: left rail, header + KPI strip, timeline, and the right panel when open. */
const SAFE = { l: 88, t: 120, r: 88, b: 150 };
const HERO_PX = DEFAULT_FRAME_MIN_FIGURE_PX;
/** A floor preset (overview of one floor) keeps the figures readable. */
const FLOOR_PRESET_PX = 36;
/** Fixtures one cannot see a seated person through (the low ones, sofas or planters, one sees over). */
const TALL_KINDS: ReadonlySet<FixtureKind> = new Set<FixtureKind>(["booth", "meetingPod", "bookshelf", "pantry", "mediaWall", "greenWall", "glassRoom", "storage"]);

function cameraFor(preset: Exclude<CameraPreset, "worker-closeup" | "follow-workflow">, w: number, h: number): THREE.PerspectiveCamera {
  const pose = PRESET_POSE[preset];
  const cam = new THREE.PerspectiveCamera(FOV, w / h, 0.25, 12000);
  cam.position.set(...pose.position);
  cam.lookAt(new THREE.Vector3(...pose.target));
  cam.updateMatrixWorld();
  return cam;
}

function px(cam: THREE.Camera, w: number, h: number, x: number, y: number, z: number): [number, number] {
  const v = new THREE.Vector3(x, y, z).project(cam);
  return [(v.x * 0.5 + 0.5) * w, (0.5 - v.y * 0.5) * h];
}

const pods = buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS);
const floorOfPod = (p: Pod): FloorIndex => floorOf(p.lead.workstation.position[1]);

/** Rug, every head and every pair of feet inside the clear stage; the names of those that are not. */
function outOfFrame(cam: THREE.Camera, w: number, h: number, list: Pod[]): string[] {
  const inside = ([x, y]: [number, number]) => x >= SAFE.l && x <= w - SAFE.r && y >= SAFE.t && y <= h - SAFE.b;
  const out: string[] = [];
  for (const p of list) {
    const y0 = floorY(floorOfPod(p));
    if (!inside(px(cam, w, h, p.rect.x, y0, p.rect.z))) out.push(`rug ${p.id}`);
    for (const m of [p.lead, ...p.members]) {
      const [x, y, z] = m.workstation.position;
      if (!inside(px(cam, w, h, x, y + HEAD_Y[m.look.build], z))) out.push(`head ${m.id}`);
      if (!inside(px(cam, w, h, x, y, z))) out.push(`feet ${m.id}`);
    }
  }
  return out;
}

function heads(cam: THREE.Camera, w: number, h: number, list: Pod[]): string[] {
  const inside = ([x, y]: [number, number]) => x >= SAFE.l && x <= w - SAFE.r && y >= SAFE.t && y <= h - SAFE.b;
  return list.flatMap((p) => [p.lead, ...p.members]).filter((m) => {
    const [x, y, z] = m.workstation.position;
    return !inside(px(cam, w, h, x, y + HEAD_Y[m.look.build], z));
  }).map((m) => m.id);
}

/** Screen height of a seated figure, feet to the top of the head. */
function figurePx(cam: THREE.Camera, w: number, h: number, m: Pod["lead"] | Pod["members"][number]): number {
  const [x, y, z] = m.workstation.position;
  return px(cam, w, h, x, y, z)[1] - px(cam, w, h, x, y + HEAD_Y[m.look.build] + 0.12, z)[1];
}

function shortFigures(cam: THREE.Camera, w: number, h: number, list: Pod[], floorPx: number): string[] {
  const short: string[] = [];
  for (const p of list) for (const m of [p.lead, ...p.members]) {
    const tall = figurePx(cam, w, h, m);
    if (tall < floorPx * (h / 900)) short.push(`${m.id}: ${tall.toFixed(1)} px`);
  }
  return short;
}

const byId = (ids: readonly string[]) => ids.map((id) => { const p = pods.find((q) => q.id === id); if (!p) throw new Error(`no pod ${id}`); return p; });

describe.each([[1440, 900], [1280, 720]])("default camera at %ix%i", (w, h) => {
  const cam = cameraFor("executive-overview", w, h);
  const floor = PRESET_FLOOR["executive-overview"] as FloorIndex;
  const pose = PRESET_POSE["executive-overview"];

  it("has one pod per person, every desk in one, and pods on every floor", () => {
    expect(pods).toHaveLength(DEMO_HUMANS.length);
    expect(pods.reduce((n, p) => n + p.members.length, 0)).toBe(DEMO_WORKERS.length);
    expect(new Set(pods.map(floorOfPod)).size).toBe(FLOOR_COUNT);
  });

  it("stands inside one floor near eye level, under its ceiling, looking almost level", () => {
    const eye = pose.position[1] - floorY(floor);
    expect(eye).toBeGreaterThan(1.6);
    expect(eye).toBeLessThan(CEILING_CLEAR - 0.6);
    const pitch = Math.atan2(pose.position[1] - pose.target[1], Math.hypot(pose.position[0] - pose.target[0], pose.position[2] - pose.target[2]));
    expect(pitch * 180 / Math.PI).toBeLessThan(DEFAULT_FRAME_PITCH_MAX_DEG);
  });

  it(`shows the hero pods whole, every figure at least ${HERO_PX * (h / 900)} px tall, and the pods behind them`, () => {
    const hero = byId(HERO_PODS);
    expect(hero.every((p) => floorOfPod(p) === floor)).toBe(true);
    expect(outOfFrame(cam, w, h, hero)).toEqual([]);
    expect(shortFigures(cam, w, h, hero, HERO_PX)).toEqual([]);
    expect(heads(cam, w, h, byId(HERO_BACKDROP_PODS))).toEqual([]);
  });

  // Round 2 (the 13:37 bar, "80–150 px"): hero size is a band, not a floor. A camera pushed into the
  // nearest desk would pass the floor above and still read as a close-up of one person.
  it(`draws no hero figure taller than ${DEFAULT_FRAME_MAX_FIGURE_PX * (h / 900)} px`, () => {
    const tall = byId(HERO_PODS).flatMap((p) => [p.lead, ...p.members]).filter((m) => figurePx(cam, w, h, m) > DEFAULT_FRAME_MAX_FIGURE_PX * (h / 900));
    expect(tall.map((m) => `${m.id}: ${figurePx(cam, w, h, m).toFixed(1)} px`)).toEqual([]);
  });

  it(`looks across the floor at an angle (${DEFAULT_FRAME_ANGLE_DEG.min}–${DEFAULT_FRAME_ANGLE_DEG.max}° off the desks' axis), towards the back windows`, () => {
    const dx = pose.target[0] - pose.position[0];
    const dz = pose.target[2] - pose.position[2];
    expect(dz).toBeLessThan(0);
    const angle = Math.abs(Math.atan2(dx, -dz)) * 180 / Math.PI;
    expect(angle).toBeGreaterThanOrEqual(DEFAULT_FRAME_ANGLE_DEG.min);
    expect(angle).toBeLessThanOrEqual(DEFAULT_FRAME_ANGLE_DEG.max);
  });

  // Round 2 premise (coordinator, option A kept with an angled view): every pod of the floor stays
  // identifiable, part of its rug in frame; whole rugs of every floor are the tower in section's job. Its banner
  // (shown in the "lead" and "detail" displays only): placed at the size the browser measures for the hero group and
  // the pods behind it. final-look (2026-11-09: a clear hero group at the reference's size): the floor's other pods,
  // at the frame's edges, keep their rug in frame; their banners show when they fit (PodBanner hides one that cannot).
  it("keeps every pod of its floor identifiable: part of its rug in frame; the hero and backdrop pods' banners placed at their measured size", () => {
    const mine = pods.filter((p) => floorOfPod(p) === floor);
    const hidden = mine.filter((p) => ![[0, 0], [-1, -1], [1, -1], [-1, 1], [1, 1]].some(([sx, sz]) => {
      const [x, y] = px(cam, w, h, p.rect.x + sx * p.rect.w / 2, floorY(floor), p.rect.z + sz * p.rect.d / 2);
      return x >= 0 && x <= w && y >= 0 && y <= h;
    }));
    expect(hidden.map((p) => p.id)).toEqual([]);
    const s = h / 900;
    const chrome: Rect[] = [{ l: 0, t: 0, r: 72, b: h }, { l: 0, t: 0, r: w, b: 112 * s }, { l: 0, t: h - 140 * s, r: w, b: h }];
    const input: PlateInput[] = mine.map((p) => {
      const [x, y] = px(cam, w, h, ...p.banner);
      return { id: p.id, active: true, rect: { l: x - MEASURED_BANNER.w / 2, r: x + MEASURED_BANNER.w / 2, t: y - MEASURED_BANNER.h, b: y } };
    });
    const placed = layoutBanners(input, chrome, { l: 8, t: 8, r: w - 8, b: h - 8 });
    expect([...HERO_PODS, ...HERO_BACKDROP_PODS].filter((id) => !placed.has(id))).toEqual([]);
  });

  it("has people in the middle of the frame, not empty floor", () => {
    const pts = byId(HERO_PODS).flatMap((p) => [p.lead, ...p.members]).flatMap((m) => {
      const [x, y, z] = m.workstation.position;
      return [px(cam, w, h, x, y, z), px(cam, w, h, x, y + HEAD_Y[m.look.build], z)];
    });
    const xs = pts.map((q) => q[0]);
    const ys = pts.map((q) => q[1]);
    expect(Math.min(...xs)).toBeLessThan(w / 2);
    expect(Math.max(...xs)).toBeGreaterThan(w / 2);
    expect(Math.min(...ys)).toBeLessThan(h / 2);
    expect(Math.max(...ys)).toBeGreaterThan(h / 2);
  });

  it("stands clear of furniture, the lift and the columns, with nothing tall between it and a hero", () => {
    const [x, , z] = pose.position;
    // An orbit camera may hang over the atrium void (it is not a walker); it may not stand inside anything.
    const opening = atriumOpening(floor);
    const solid = staticObstacles(floor).filter((r) => !opening || !(r.minX === opening.minX && r.maxX === opening.maxX && r.minZ === opening.minZ && r.maxZ === opening.maxZ));
    expect(solid.filter((r) => rectContains(r, x, z, 0.5))).toEqual([]);
    expect(COLUMN_XY.filter(([cx, cz]) => Math.hypot(cx - x, cz - z) < 1.2)).toEqual([]);
    const tall = [LIFT, ...fixturesOn(floor).filter((f) => TALL_KINDS.has(f.kind)).map(fixtureRect)];
    const blocked: string[] = [];
    for (const m of byId(HERO_PODS).flatMap((p) => [p.lead, ...p.members])) {
      const [mx, , mz] = m.workstation.position;
      for (let i = 0; i <= 40; i++) {
        const u = i / 40;
        if (tall.some((r) => rectContains(r, x + (mx - x) * u, z + (mz - z) * u, 0.1))) { blocked.push(m.id); break; }
      }
    }
    expect(blocked).toEqual([]);
  });

  it("has the back windows in frame, between the ceiling and the heads", () => {
    const back = -20 + 0.1;
    const top = px(cam, w, h, 0, floorY(floor) + CEILING_CLEAR - 0.3, back)[1];
    const sill = px(cam, w, h, 0, floorY(floor) + 1.6, back)[1];
    expect(top).toBeGreaterThan(SAFE.t);
    expect(sill - top).toBeGreaterThan(60 * (h / 900));
  });

  // Gate 6B blind review (round 2b): the round-2 view stood behind the atrium's back rail, the empty shell
  // of the floors below filling the lower third, a column close in the foreground.
  it("keeps the atrium's balustrade below the clear stage and the void out of the lower frame", () => {
    const o = atriumOpening(floor);
    expect(o).not.toBeNull();
    const rails: [number, number][] = [];
    for (let i = 0; i <= 40; i++) {
      const u = i / 40;
      rails.push([o!.minX + (o!.maxX - o!.minX) * u, o!.minZ], [o!.minX, o!.minZ + (o!.maxZ - o!.minZ) * u], [o!.maxX, o!.minZ + (o!.maxZ - o!.minZ) * u]);
    }
    const inStage = rails.filter(([x, z]) => {
      const v = new THREE.Vector3(x, floorY(floor) + 1.07, z).project(cam);
      const [sx, sy] = [(v.x * 0.5 + 0.5) * w, (0.5 - v.y * 0.5) * h];
      return v.z < 1 && sx >= 0 && sx <= w && sy >= 0 && sy <= h - SAFE.b;
    });
    expect(inStage.map(([x, z]) => `${x.toFixed(1)},${z.toFixed(1)}`)).toEqual([]);
    // Every ray through the lower half of the frame lands on this floor's slab, none in the opening.
    const ray = new THREE.Raycaster();
    const voids: string[] = [];
    for (let sy = h / 2; sy < h; sy += 25) for (let sx = 0; sx <= w; sx += 40) {
      ray.setFromCamera(new THREE.Vector2((sx / w) * 2 - 1, -(sy / h) * 2 + 1), cam);
      const d = ray.ray.direction;
      if (d.y >= 0) continue;
      const t = (floorY(floor) - pose.position[1]) / d.y;
      if (rectContains(o!, pose.position[0] + d.x * t, pose.position[2] + d.z * t)) voids.push(`${sx},${sy}`);
    }
    expect(voids).toEqual([]);
  });

  it("has no column or lift shaft close in the foreground", () => {
    const near = COLUMN_XY.filter(([cx, cz]) => {
      const v = new THREE.Vector3(cx, floorY(floor) + 1, cz).project(cam);
      return v.z < 1 && Math.abs(v.x) <= 1 && Math.hypot(cx - pose.position[0], cz - pose.position[2]) < 9;
    });
    expect(near).toEqual([]);
    // Polish after Gate 6B: the glass lift's dark frame stood at the edge of a candidate view, 4 m away.
    const corners: [number, number][] = [[LIFT.minX, LIFT.minZ], [LIFT.maxX, LIFT.minZ], [LIFT.minX, LIFT.maxZ], [LIFT.maxX, LIFT.maxZ]];
    const lift = corners.filter(([cx, cz]) => [0.2, 1.5, 3].some((y) => {
      const v = new THREE.Vector3(cx, floorY(floor) + y, cz).project(cam);
      return v.z < 1 && Math.abs(v.x) <= 1 && Math.abs(v.y) <= 1 && Math.hypot(cx - pose.position[0], cz - pose.position[2]) < 9;
    }));
    expect(lift).toEqual([]);
  });
});

// Review (look/overview, intro 10): the nav rail cut a seated worker at x 0-15, and the frame's left edge the same desk.
describe("the default camera keeps the people clear of the nav rail", () => {
  it("lands no seated figure's head or feet under the rail or at the frame's left edge, at 1440x900", () => {
    const [w, h] = [1440, 900];
    const cam = cameraFor("executive-overview", w, h);
    const floor = PRESET_FLOOR["executive-overview"] as FloorIndex;
    const under: string[] = [];
    for (const p of pods.filter((q) => floorOfPod(q) === floor)) for (const m of [p.lead, ...p.members]) {
      const [x, y, z] = m.workstation.position;
      for (const yy of [y, y + HEAD_Y[m.look.build]]) {
        const v = new THREE.Vector3(x, yy, z).project(cam);
        const [sx, sy] = [(v.x * 0.5 + 0.5) * w, (0.5 - v.y * 0.5) * h];
        // A body's half width either side of the point, the rail's right edge and a little room.
        if (v.z < 1 && sy >= 0 && sy <= h && sx > -RAIL_BODY_PX && sx < MARGIN + RAIL_W + RAIL_BODY_PX) under.push(`${m.id} at ${sx.toFixed(0)},${sy.toFixed(0)}`);
      }
    }
    expect(under).toEqual([]);
  });
});

describe.each([[1440, 900], [1280, 720]])("tower in section at %ix%i", (w, h) => {
  const cam = cameraFor("tower-section", w, h);

  it("shows the whole tower: no floor in focus", () => {
    expect(PRESET_FLOOR["tower-section"]).toBeUndefined();
  });

  // Polish after Gate 6B (blind review: tiny people, the top floor open to the sky): a dollhouse shot. The
  // eye is level with the top floor, under its ceiling (drawn, and closed at the cut, building/shell.ts),
  // and the frame runs from that cut ceiling, just under the header, to the ground floor's front edge.
  it("looks in level with the top floor, under its ceiling, framed from that ceiling to the ground floor's front", () => {
    const top = FLOOR_COUNT - 1;
    const eye = PRESET_POSE["tower-section"].position[1] - floorY(top);
    expect(eye).toBeGreaterThan(1.6);
    expect(eye).toBeLessThan(CEILING_CLEAR - 0.3);
    const s = h / 900;
    const ceiling = px(cam, w, h, 0, floorY(top) + CEILING_CLEAR, SECTION_Z)[1];
    const heads = pods.filter((p) => floorOfPod(p) === top).flatMap((p) => [p.lead, ...p.members]).map((m) => px(cam, w, h, m.workstation.position[0], m.workstation.position[1] + HEAD_Y[m.look.build], m.workstation.position[2])[1]);
    expect(ceiling).toBeGreaterThan(112 * s);
    expect(ceiling).toBeLessThan(Math.min(...heads));
    expect(px(cam, w, h, 0, 0, HALF_D)[1]).toBeGreaterThan(h);
  });

  it("keeps every pod's rug centre and every occupant of every floor inside the clear stage", () => {
    expect(outOfFrame(cam, w, h, pods)).toEqual([]);
  });

  it(`draws every seated figure at least ${SECTION_MIN_FIGURE_PX * (h / 900)} px tall`, () => {
    expect(shortFigures(cam, w, h, pods, SECTION_MIN_FIGURE_PX)).toEqual([]);
  });

  it("sees every head and every pair of feet past the cut slab of the floor above", () => {
    const hidden: string[] = [];
    for (const p of pods) {
      const f = floorOfPod(p);
      if (f === FLOOR_COUNT - 1) continue;
      const under = floorY(f + 1) - SLAB_T;
      for (const m of [p.lead, ...p.members]) {
        const [x, y, z] = m.workstation.position;
        for (const yy of [y + 0.2, y + HEAD_Y[m.look.build]]) {
          const u = (under - yy) / (cam.position.y - yy);
          const xx = x + (cam.position.x - x) * u;
          const zz = z + (cam.position.z - z) * u;
          if (u > 0 && u < 1 && zz < SECTION_Z && Math.abs(xx) < HALF_W) hidden.push(`${m.id} @${yy.toFixed(1)}`);
        }
      }
    }
    expect(hidden).toEqual([]);
  });
});

describe.each(FLOORS.map((f) => [f] as const))("floor preset floor-%i", (floor) => {
  const preset = `floor-${floor}` as const;
  const mine = pods.filter((p) => floorOfPod(p) === floor);

  it("names the floor it shows, and that floor has pods", () => {
    expect(PRESET_FLOOR[preset]).toBe(floor);
    expect(mine.length).toBeGreaterThan(0);
    expect(PRESET_POSE[preset].target[1]).toBeCloseTo(floorY(floor));
  });

  it.each([[1440, 900], [1280, 720]])(`frames all of that floor's pods at %ix%i, each figure at least ${FLOOR_PRESET_PX} px tall at 900 px`, (w, h) => {
    const cam = cameraFor(preset, w, h);
    expect(outOfFrame(cam, w, h, mine)).toEqual([]);
    expect(shortFigures(cam, w, h, mine, FLOOR_PRESET_PX)).toEqual([]);
  });
});
