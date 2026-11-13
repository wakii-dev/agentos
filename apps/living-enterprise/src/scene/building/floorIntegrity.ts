/**
 * Floor integrity (owner, 2026-11-08: "tầng nào ra tầng đó, không được lỗi"): every object sits on, and
 * shows with, its own floor. Each top-level object of the building and of the desks carries
 * `userData.floor` (its floor index), optionally `userData.spans` (floors it runs through: the stair, the
 * lift shaft) and `userData.level` ("shell" = drawn on a shell floor too, else full view only). The check:
 *
 *   bounds    its world box lies within its storey: from the underside of its own slab
 *             (floorY − SLAB_T, the storey owns the slab it stands on) to its ceiling
 *             (floorY + (spans − 1) · FLOOR_HEIGHT + CEILING_CLEAR), ± TOLERANCE_M (the skylight sits
 *             2 cm over the ceiling line, the stone top 2 mm over the walking surface);
 *   hidden    nothing of a floor the view hides is visible;
 *   shell     on a shell floor only parts tagged level "shell" are visible;
 *   untagged  every visible mesh under the building or desk roots belongs to a tagged object.
 *
 * Objects tagged `userData.exterior` (the backdrop, the intro tower) belong to no floor and are skipped.
 * Untagged meshes elsewhere in the scene are listed (`unowned`), not failed: other slices own them.
 * The rule is pure over entries; `entriesOf` reads them from a live scene graph.
 */
import * as THREE from "three";
import { CEILING_CLEAR, FLOOR_HEIGHT, floorY, SLAB_T } from "@/engine/levels";
import { currentFloorView, type FloorView } from "./floorView";

export const TOLERANCE_M = 0.06;
/** The roots whose every visible mesh must belong to a tagged object. */
export const FLOOR_ROOTS: readonly string[] = ["building", "workstations"];

export interface FloorEntry {
  name: string;
  /** null = an untagged visible mesh under a floor root. */
  floor: number | null;
  spans: number;
  level: string;
  /** Drawn: itself and every ancestor visible, with something to draw. */
  visible: boolean;
  /** World vertical extent of what it draws, null when it draws nothing. */
  minY: number | null;
  maxY: number | null;
}

export interface Violation { name: string; rule: "bounds" | "hidden" | "shell" | "untagged"; detail: string }

export function checkFloors(entries: readonly FloorEntry[], view: FloorView): Violation[] {
  const out: Violation[] = [];
  for (const e of entries) {
    if (e.floor === null) { if (e.visible) out.push({ name: e.name, rule: "untagged", detail: "visible mesh with no userData.floor" }); continue; }
    const f = e.floor as 0 | 1 | 2;
    const show = view.show[f] ?? "hidden";
    if (e.visible && show === "hidden") out.push({ name: e.name, rule: "hidden", detail: `visible on hidden floor ${f}` });
    if (e.visible && show === "shell" && e.level !== "shell") out.push({ name: e.name, rule: "shell", detail: `full-view part visible on shell floor ${f}` });
    if (e.minY === null || e.maxY === null) continue;
    const lo = floorY(f) - SLAB_T - TOLERANCE_M;
    const hi = floorY(f) + (Math.max(1, e.spans) - 1) * FLOOR_HEIGHT + CEILING_CLEAR + TOLERANCE_M;
    if (e.minY < lo || e.maxY > hi) out.push({ name: e.name, rule: "bounds", detail: `y ${e.minY.toFixed(2)}…${e.maxY.toFixed(2)} outside floor ${f} (${lo.toFixed(2)}…${hi.toFixed(2)})` });
  }
  return out;
}

const _box = new THREE.Box3();

function drawable(o: THREE.Object3D): o is THREE.Mesh | THREE.Sprite | THREE.Points | THREE.Line {
  return (o as THREE.Mesh).isMesh === true || (o as THREE.Sprite).isSprite === true || (o as THREE.Points).isPoints === true || (o as THREE.Line).isLine === true;
}

const tagged = (o: THREE.Object3D) => typeof o.userData.floor === "number";

/** World box of what `o` draws, not counting children that carry their own floor tag. */
function extent(o: THREE.Object3D): { min: number; max: number; drawn: boolean } {
  let min = Infinity;
  let max = -Infinity;
  let drawn = false;
  const visit = (x: THREE.Object3D, top: boolean) => {
    if (!top && (tagged(x) || x.userData.exterior)) return;
    if (!x.visible) return;
    if (drawable(x)) {
      drawn = true;
      const inst = x as THREE.InstancedMesh;
      const skinned = x as THREE.SkinnedMesh;
      // Instanced and skinned meshes know their drawn bounds (every instance; the posed skeleton), not the geometry's.
      if (inst.isInstancedMesh) { if (inst.count === 0) return; inst.computeBoundingBox(); _box.copy(inst.boundingBox!); }
      else if (skinned.isSkinnedMesh) { skinned.computeBoundingBox(); _box.copy(skinned.boundingBox!); }
      else { const g = (x as THREE.Mesh).geometry; if (!g) return; if (!g.boundingBox) g.computeBoundingBox(); _box.copy(g.boundingBox!); }
      if (_box.isEmpty()) return;
      _box.applyMatrix4(x.matrixWorld);
      min = Math.min(min, _box.min.y);
      max = Math.max(max, _box.max.y);
    }
    for (const c of x.children) visit(c, false);
  };
  visit(o, true);
  return { min, max, drawn };
}

function shown(o: THREE.Object3D): boolean {
  for (let x: THREE.Object3D | null = o; x; x = x.parent) if (!x.visible) return false;
  return true;
}

/** The entries of a live scene: every tagged object, and every untagged drawable under a floor root. */
export function entriesOf(scene: THREE.Object3D): { entries: FloorEntry[]; unowned: string[] } {
  scene.updateMatrixWorld(true);
  const entries: FloorEntry[] = [];
  const unowned = new Set<string>();
  const label = (o: THREE.Object3D) => { const p: string[] = []; for (let x: THREE.Object3D | null = o; x && !(x as THREE.Scene).isScene; x = x.parent) p.unshift(x.name || x.type); return p.join("/"); };
  const walk = (o: THREE.Object3D, owned: boolean, underRoot: boolean) => {
    if (o.userData.exterior) return;
    const root = underRoot || FLOOR_ROOTS.includes(o.name);
    if (tagged(o)) {
      const e = extent(o);
      entries.push({ name: label(o), floor: o.userData.floor as number, spans: Number(o.userData.spans ?? 1), level: String(o.userData.level ?? "full"), visible: shown(o) && e.drawn, minY: e.drawn && e.min <= e.max ? e.min : null, maxY: e.drawn && e.min <= e.max ? e.max : null });
    } else if (!owned && drawable(o) && shown(o)) {
      if (root) entries.push({ name: label(o), floor: null, spans: 1, level: "", visible: true, minY: null, maxY: null });
      else unowned.add(label(o).replace(/__\d+/g, ""));
    }
    for (const c of o.children) walk(c, owned || tagged(o), root);
  };
  walk(scene, false, false);
  return { entries, unowned: [...unowned].sort() };
}

export interface FloorCheck { violations: Violation[]; unowned: string[]; entries: number; view: FloorView }

export function runFloorCheck(scene: THREE.Object3D, view: FloorView = currentFloorView()): FloorCheck {
  const { entries, unowned } = entriesOf(scene);
  return { violations: checkFloors(entries, view), unowned, entries: entries.length, view };
}

declare global {
  interface Window {
    /** Dev-only: run the floor-integrity check on the live scene (e2e/floors.spec.ts). */
    __le_floorCheck?: () => FloorCheck;
  }
}

/** DEV: hang the check on the window; returns the cleanup. */
export function installFloorCheck(scene: THREE.Object3D): () => void {
  window.__le_floorCheck = () => runFloorCheck(scene);
  return () => { delete window.__le_floorCheck; };
}
