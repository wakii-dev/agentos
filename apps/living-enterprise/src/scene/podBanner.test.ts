/**
 * Round 3, S11 (Stage 5: ten pods): the pod banners never sit on one another or on the floating UI; at
 * the default camera every one hangs near its pod, full size except a two-seat pod, which may go compact.
 * The DOM sizes are stood in for by the banner's measured size class (≈300×40 full, ≈220×26 compact).
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { HERO_BACKDROP_PODS, HERO_PODS, PRESET_FLOOR, PRESET_POSE } from "@/engine/presets";
import { floorOf } from "@/engine/levels";
import { CHROME_REFRESH_MS, chromeDue, overlaps, type PlateInput, type Rect } from "./nameplateLayout";
import { BANNER_MAX_SHIFT_PX, COMPACT_BELOW_PX, layoutBanners } from "./PodBanner";
import { buildPods } from "./pods";

const W = 1440;
const H = 900;
const BANNER = { w: 300, h: 40 };
/** The floating UI at 1440×900, generously: rail, header + KPI strip, timeline, mission card. */
const CHROME: Rect[] = [
  { l: 0, t: 0, r: 72, b: H },
  { l: 0, t: 0, r: W, b: 112 },
  { l: 0, t: H - 140, r: W, b: H },
  { l: 88, t: 124, r: 440, b: 250 },
];
const BOUNDS: Rect = { l: 8, t: 8, r: W - 8, b: H - 8 };

const pods = buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS);
function cameraAt(preset: "executive-overview" | "tower-section"): THREE.PerspectiveCamera {
  const c = new THREE.PerspectiveCamera(48, W / H, 0.25, 12000);
  c.position.set(...PRESET_POSE[preset].position);
  c.lookAt(new THREE.Vector3(...PRESET_POSE[preset].target));
  c.updateMatrixWorld();
  return c;
}
const cam = cameraAt("executive-overview");
const project = (c: THREE.Camera, x: number, y: number, z: number): [number, number] => {
  const v = new THREE.Vector3(x, y, z).project(c);
  return [(v.x * 0.5 + 0.5) * W, (0.5 - v.y * 0.5) * H];
};
const px = (x: number, y: number, z: number): [number, number] => project(cam, x, y, z);
/**
 * Stage 6B premise (coordinator-approved): the default camera is the owner's one-floor, eye-level hero
 * view (defaultFrame.test.ts), so it shows the pods of its floor; the floors below are under its slab and
 * their banners are hidden (PodBanner.projectBanners). Every pod of every floor is shown by the tower in
 * section, which is where all of them must be placed.
 */
const onDefaultFloor = pods.filter((p) => floorOf(p.floorY) === PRESET_FLOOR["executive-overview"]);

function noOverlaps(placed: Map<string, Rect>): void {
  const rects = [...placed.values()];
  for (let i = 0; i < rects.length; i++) {
    for (const c of CHROME) expect(overlaps(rects[i], c), `banner ${i} on the UI`).toBe(false);
    for (let j = i + 1; j < rects.length; j++) expect(overlaps(rects[i], rects[j]), `banners ${i}/${j}`).toBe(false);
  }
}

describe("pod banners", () => {
  // final-look (2026-11-09, the default camera frames one hero group at the reference's size, defaultFrame.test.ts): there
  // the hero and backdrop pods' banners must be placed, the floor's other pods (at the frame's edges) show theirs when they
  // fit; the tower in section still places every pod's.
  it.each([["executive-overview", onDefaultFloor, [...HERO_PODS, ...HERO_BACKDROP_PODS]], ["tower-section", pods, pods.map((p) => p.id)]] as const)("places the banners it must at %s, clear of each other and the UI, near their pods", (preset, list, must) => {
    const c = cameraAt(preset);
    expect(list.length).toBeGreaterThan(0);
    const input: PlateInput[] = list.map((p) => {
      const [x, y] = project(c, ...p.banner);
      return { id: p.id, active: true, rect: { l: x - BANNER.w / 2, r: x + BANNER.w / 2, t: y - BANNER.h, b: y } };
    });
    const placed = layoutBanners(input, CHROME, BOUNDS);
    expect(must.filter((id) => !placed.has(id))).toEqual([]);
    noOverlaps(placed);
    for (const p of input) {
      const r = placed.get(p.id);
      if (!r) continue;
      expect(Math.hypot((r.l + r.r - p.rect.l - p.rect.r) / 2, (r.t + r.b - p.rect.t - p.rect.b) / 2)).toBeLessThanOrEqual(BANNER_MAX_SHIFT_PX);
    }
  });

  it("is full size at the default camera for every pod wider than two seats; a two-seat pod may go compact", () => {
    // Stage 5: ten pods on a 48×40 floor. A pod of 4 sits two seats wide (src/demo/layout.ts rowsFor) and its rug
    // can fall under the compact threshold from the default camera; its banner then shows the compact form.
    // The pods of the default floor in frame (final-look: the camera frames the hero group close; the others sit at its
    // edges or behind it, and the floors below are under its slab).
    const inFrame = onDefaultFloor.filter((p) => { const v = new THREE.Vector3(p.rect.x, p.floorY, p.rect.z).project(cam); return v.z < 1 && Math.abs(v.x) < 1 && Math.abs(v.y) < 1; });
    expect(inFrame.map((p) => p.id)).toEqual(expect.arrayContaining([...HERO_PODS, ...HERO_BACKDROP_PODS]));
    for (const p of inFrame) {
      const { x, z, w } = p.rect;
      const wide = px(x + w / 2, 0, z)[0] - px(x - w / 2, 0, z)[0];
      if (p.members.length > 4) expect(wide, p.id).toBeGreaterThan(COMPACT_BELOW_PX);
      else expect(wide, p.id).toBeGreaterThan(COMPACT_BELOW_PX * 0.8);
    }
  });

  it("never stacks banners even when every anchor lands on the same spot: the ones that cannot fit are hidden", () => {
    const input: PlateInput[] = pods.map((p) => ({ id: p.id, active: true, rect: { l: 600, r: 900, t: 400, b: 440 } }));
    const placed = layoutBanners(input, CHROME, BOUNDS);
    expect(placed.size).toBeGreaterThan(0);
    noOverlaps(placed);
  });

  it("hides a banner whose only free place is under the UI rather than clamping it on top", () => {
    const placed = layoutBanners([{ id: "a", active: true, rect: { l: 100, r: 400, t: 150, b: 190 } }], [{ l: 0, t: 0, r: W, b: H }], BOUNDS);
    expect(placed.size).toBe(0);
  });
});

describe("pod banners and the measured floating UI", () => {
  it("never sit on the header or the KPI strip as measured, whatever the pod's anchor: moved below, or hidden", () => {
    const header: Rect = { l: 12, t: 12, r: W - 12, b: 64 };
    const kpi: Rect = { l: 12, t: 72, r: W - 12, b: 120 };
    // Every pod anchored under the header (a high camera puts the back row there).
    const input: PlateInput[] = pods.map((p, i) => {
      const x = 120 + i * 120;
      return { id: p.id, active: true, rect: { l: x - BANNER.w / 2, r: x + BANNER.w / 2, t: 30, b: 30 + BANNER.h } };
    });
    const placed = layoutBanners(input, [header, kpi], BOUNDS);
    expect(placed.size).toBeGreaterThan(0);
    for (const [id, r] of placed) {
      expect(overlaps(r, header), `${id} on the header`).toBe(false);
      expect(overlaps(r, kpi), `${id} on the KPI strip`).toBe(false);
    }
  });

  it("re-measure the floating UI by wall-clock, so a slow renderer never keeps rects from seconds ago", () => {
    expect(chromeDue(Number.NEGATIVE_INFINITY, 0)).toBe(true);
    expect(chromeDue(1_000, 1_000 + CHROME_REFRESH_MS - 1)).toBe(false);
    expect(chromeDue(1_000, 1_000 + CHROME_REFRESH_MS)).toBe(true);
    expect(CHROME_REFRESH_MS).toBeLessThanOrEqual(500);
  });
});
