/**
 * Floor integrity on the real building and roster (owner, 2026-11-08: "tầng nào ra tầng đó"): what each
 * view draws on each floor, built by the same pure builders the renderer draws (shell.ts, floorInterior.ts,
 * PodMarkers.podFloorGeometry, Stair.flightParts, the seats), lies inside its own storey; the check itself
 * catches a part on the wrong floor, a part shown on a hidden floor, full detail on a shell floor and an
 * untagged mesh. The browser lane (e2e/floors.spec.ts) runs the same check on the live scene graph.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { FLOORS, floorOf, floorY } from "@/engine/levels";
import { CAMERA_PRESETS, type CameraPreset } from "@/engine/presets";
import { buildPods } from "../pods";
import { podFloorGeometry } from "../PodMarkers";
import { FINISHES, type Geometries } from "./batch";
import { checkFloors, entriesOf, type FloorEntry } from "./floorIntegrity";
import { floorView, isCut, keepsZ, type FloorView } from "./floorView";
import { interiorGeometry as floorInterior } from "./floorInterior";
import { plateShape, soffitShape, storeyGeometry } from "./shell";
import { flightParts } from "./Stair";
import { FLIGHTS, LIFT } from "./plan";

const people = [...DEMO_WORKERS, ...DEMO_HUMANS];
const pods = buildPods(people, DEPARTMENTS);

function extentOf(g: Geometries, y0: number): { minY: number; maxY: number } | null {
  let minY = Infinity;
  let maxY = -Infinity;
  for (const f of FINISHES) {
    const geo = g[f];
    if (!geo) continue;
    geo.computeBoundingBox();
    minY = Math.min(minY, geo.boundingBox!.min.y + y0);
    maxY = Math.max(maxY, geo.boundingBox!.max.y + y0);
  }
  return minY <= maxY ? { minY, maxY } : null;
}

/** Each floor's geometry is built once per (floor, cut, detail) and read by every view that draws it. */
const built = new Map<string, unknown>();
function once<T>(key: string, make: () => T): T {
  if (!built.has(key)) built.set(key, make());
  return built.get(key) as T;
}

const entry = (name: string, floor: number, level: string, ext: { minY: number; maxY: number } | null, spans = 1): FloorEntry =>
  ({ name, floor, spans, level, visible: ext !== null, minY: ext?.minY ?? null, maxY: ext?.maxY ?? null });

/** What the building draws in a view, floor by floor, as entries (the same rule as OfficeBuilding and its parts). */
function drawn(view: FloorView): FloorEntry[] {
  const out: FloorEntry[] = [];
  for (const f of FLOORS) {
    const show = view.show[f];
    if (show === "hidden") continue;
    const cut = isCut(view, f);
    const s = once(`storey|${f}|${cut}|${show}`, () => storeyGeometry(f, cut, show === "full" ? "full" : "shell"));
    out.push(entry(`storey-${f}`, f, show, extentOf(s.main, floorY(f))));
    out.push(entry(`storey-${f}-front`, f, show, extentOf(s.front, floorY(f))));
    if (show !== "full") continue;
    out.push(entry(`ceiling-${f}`, f, "full", extentOf(s.ceiling, floorY(f))));
    out.push(entry(`interior-${f}`, f, "full", extentOf(once(`interior|${f}|${cut}`, () => floorInterior(f, cut, people, DEPARTMENTS)), floorY(f))));
    const mine = pods.filter((p) => floorOf(p.floorY) === f && keepsZ(view, f, p.rect.z));
    if (mine.length) out.push(entry(`pod-markers-${f}`, f, "full", extentOf(podFloorGeometry(mine), floorY(f))));
    const seats = people.filter((p) => floorOf(p.workstation.position[1]) === f).map((p) => p.workstation.position[1]);
    if (seats.length) out.push(entry(`desks-${f}`, f, "full", { minY: Math.min(...seats), maxY: Math.max(...seats) + 1.45 }));
  }
  const flights = FLIGHTS.filter((fl) => view.show[fl.from] !== "hidden" && !isCut(view, fl.from));
  for (const fl of flights) {
    const ys = Object.values(flightParts(fl)).flat().flatMap((p) => [p.y - (p.s?.[1] ?? 1) / 2, p.y + (p.s?.[1] ?? 1) / 2]);
    out.push(entry(`stair-${fl.from}`, fl.from, "shell", { minY: Math.min(...ys), maxY: Math.max(...ys) }, 2));
  }
  return out;
}

const VIEWS: [string, FloorView][] = [
  ...CAMERA_PRESETS.map((p): [string, FloorView] => [p, floorView({ viewFloor: null, mode: "orbit", preset: p as CameraPreset, intro: false })]),
  ...FLOORS.map((f): [string, FloorView] => [`walking on floor ${f}`, floorView({ viewFloor: f, mode: "walk", preset: "executive-overview", intro: false })]),
  ["the intro", floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: true })],
];

describe("floor integrity of the building", () => {
  // Building a floor's merged geometry takes a second or two on a loaded machine: a generous timeout, same assertions.
  it.each(VIEWS)("draws every part inside its own storey, nothing on a hidden floor: %s", { timeout: 60_000 }, (_, view) => {
    const entries = drawn(view);
    expect(entries.length).toBeGreaterThan(3);
    expect(checkFloors(entries, view)).toEqual([]);
  });
});

describe("the lift shaft through the slabs (WALK round 2: a slab crossed the riding car)", () => {
  /** Is plan point (x, z) on the solid part of a shape laid with y = sign · z? */
  const solidAt = (shape: THREE.Shape, x: number, z: number, sign: 1 | -1) => {
    const inPoly = (pts: THREE.Vector2[]) => {
      let inside = false;
      for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
        const a = pts[i], b = pts[j];
        if ((a.y > sign * z) !== (b.y > sign * z) && x < ((b.x - a.x) * (sign * z - a.y)) / (b.y - a.y) + a.x) inside = !inside;
      }
      return inside;
    };
    return inPoly(shape.getPoints()) && !shape.holes.some((h) => inPoly(h.getPoints()));
  };
  const cx = (LIFT.minX + LIFT.maxX) / 2;
  const cz = (LIFT.minZ + LIFT.maxZ) / 2;

  it.each([1, 2] as const)("floor %i's slab is open over the lift shaft", (f) => {
    expect(solidAt(plateShape(f, false), cx, cz, -1)).toBe(false);
    expect(solidAt(plateShape(f, false), cx, LIFT.maxZ + 1, -1)).toBe(true);
  });

  it.each([0, 1] as const)("floor %i's ceiling is open over the lift shaft (a floor above it)", (f) => {
    expect(solidAt(soffitShape(f, false), cx, cz, 1)).toBe(false);
    expect(solidAt(soffitShape(f, false), cx, LIFT.maxZ + 1, 1)).toBe(true);
  });
});

describe("the floor-integrity check", () => {
  const view = floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: false });
  const f2 = floorY(2);

  it("flags a part that stands on the wrong floor, or pokes through its slab", () => {
    const wrong = entry("interior of floor 1 tagged 2", 2, "full", { minY: floorY(1), maxY: floorY(1) + 2 });
    const poking = entry("lamp through the ceiling", 2, "full", { minY: f2, maxY: f2 + 5 });
    expect(checkFloors([wrong, poking], view).map((v) => v.rule)).toEqual(["bounds", "bounds"]);
  });

  it("flags a part shown on a hidden floor and full detail on a shell floor", () => {
    const top = floorView({ viewFloor: 0, mode: "walk", preset: "executive-overview", intro: false });
    expect(checkFloors([entry("desk on floor 2", 2, "full", { minY: f2, maxY: f2 + 1 })], top).map((v) => v.rule)).toEqual(["hidden"]);
    expect(checkFloors([entry("sofa on floor 1", 1, "full", { minY: floorY(1), maxY: floorY(1) + 1 })], view).map((v) => v.rule)).toEqual(["shell"]);
  });

  it("reads a scene graph: untagged meshes under the building fail, tagged children are their own entries, exterior parts are skipped", () => {
    const scene = new THREE.Scene();
    const building = new THREE.Group();
    building.name = "building";
    const storey = new THREE.Group();
    storey.userData = { floor: 2, level: "full" };
    storey.position.y = f2;
    storey.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1)));
    const stray = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1));
    stray.name = "stray";
    const outside = new THREE.Mesh(new THREE.BoxGeometry(1, 100, 1));
    outside.userData = { exterior: true };
    building.add(storey, stray);
    scene.add(building, outside);
    const { entries } = entriesOf(scene);
    const v = checkFloors(entries, view);
    expect(v.map((x) => `${x.rule} ${x.name}`).sort()).toEqual(["bounds building/Group", "untagged building/stray"]);
  });
});
