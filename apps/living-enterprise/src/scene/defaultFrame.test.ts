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
import { DEFAULT_FRAME_MIN_FIGURE_PX, HERO_BACKDROP_PODS, HERO_PODS, PRESET_FLOOR, PRESET_POSE, SECTION_MIN_FIGURE_PX, type CameraPreset } from "@/engine/presets";
import { CEILING_CLEAR, FLOOR_COUNT, FLOORS, floorOf, floorY, SLAB_T, type FloorIndex } from "@/engine/levels";
import { HEAD_Y } from "./anchors";
import { buildPods, type Pod } from "./pods";
import { HALF_W, SECTION_Z } from "./building/plan";

/** The Canvas camera (Office3D.tsx). */
const FOV = 48;
/** Floating UI kept clear: left rail, header + KPI strip, timeline, and the right panel when open. */
const SAFE = { l: 88, t: 120, r: 88, b: 150 };
const HERO_PX = DEFAULT_FRAME_MIN_FIGURE_PX;
/** A floor preset (overview of one floor) keeps the figures readable. */
const FLOOR_PRESET_PX = 36;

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

function shortFigures(cam: THREE.Camera, w: number, h: number, list: Pod[], floorPx: number): string[] {
  const short: string[] = [];
  for (const p of list) for (const m of [p.lead, ...p.members]) {
    const [x, y, z] = m.workstation.position;
    const tall = px(cam, w, h, x, y, z)[1] - px(cam, w, h, x, y + HEAD_Y[m.look.build] + 0.12, z)[1];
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
    expect(pitch * 180 / Math.PI).toBeLessThan(12);
  });

  it(`shows the hero pods whole, every figure at least ${HERO_PX * (h / 900)} px tall, and the pods behind them`, () => {
    const hero = byId(HERO_PODS);
    expect(hero.every((p) => floorOfPod(p) === floor)).toBe(true);
    expect(outOfFrame(cam, w, h, hero)).toEqual([]);
    expect(shortFigures(cam, w, h, hero, HERO_PX)).toEqual([]);
    expect(heads(cam, w, h, byId(HERO_BACKDROP_PODS))).toEqual([]);
  });

  it("has the back windows in frame, between the ceiling and the heads", () => {
    const back = -20 + 0.1;
    const top = px(cam, w, h, 0, floorY(floor) + CEILING_CLEAR - 0.3, back)[1];
    const sill = px(cam, w, h, 0, floorY(floor) + 1.6, back)[1];
    expect(top).toBeGreaterThan(SAFE.t);
    expect(sill - top).toBeGreaterThan(60 * (h / 900));
  });
});

describe.each([[1440, 900], [1280, 720]])("tower in section at %ix%i", (w, h) => {
  const cam = cameraFor("tower-section", w, h);

  it("shows the whole tower: no floor in focus", () => {
    expect(PRESET_FLOOR["tower-section"]).toBeUndefined();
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
