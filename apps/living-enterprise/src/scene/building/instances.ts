/**
 * One way to lay out the building's repeated parts (glazing panes, mullions, rails, stair treads,
 * fixtures): a list of placements written into an InstancedMesh, so each kind of part costs one draw
 * call however many there are (owner, 2026-11-07: "siêu thực nhưng nhẹ"). Placements are world
 * metres; a unit geometry is scaled per instance, so one geometry serves every size of rail or pane.
 */
import { useLayoutEffect, type RefObject } from "react";
import * as THREE from "three";

export interface Place {
  x: number;
  y: number;
  z: number;
  /** Turn about +y. */
  ry?: number;
  /** Tilt about +x after the turn (a stair stringer). */
  rx?: number;
  /** Scale of the unit geometry, per axis. */
  s?: readonly [number, number, number];
}

const _m = new THREE.Matrix4();
const _q = new THREE.Quaternion();
const _e = new THREE.Euler(0, 0, 0, "YXZ");
const _p = new THREE.Vector3();
const _s = new THREE.Vector3();

export function writeInstances(mesh: THREE.InstancedMesh | null, places: readonly Place[]): void {
  if (!mesh) return;
  places.forEach((pl, i) => {
    _e.set(pl.rx ?? 0, pl.ry ?? 0, 0);
    _q.setFromEuler(_e);
    _s.set(...(pl.s ?? [1, 1, 1]));
    _m.compose(_p.set(pl.x, pl.y, pl.z), _q, _s);
    mesh.setMatrixAt(i, _m);
  });
  mesh.count = places.length;
  mesh.instanceMatrix.needsUpdate = true;
  mesh.computeBoundingSphere();
}

export function useInstances(ref: RefObject<THREE.InstancedMesh | null>, places: readonly Place[]): void {
  useLayoutEffect(() => writeInstances(ref.current, places), [ref, places]);
}

/** Local offset (lx, lz) of a part turned by `ry` about a footprint centred on (x, z): world plan point. */
export function turned(x: number, z: number, ry: number, lx: number, lz: number): [number, number] {
  const c = Math.cos(ry);
  const s = Math.sin(ry);
  return [x + lx * c + lz * s, z - lx * s + lz * c];
}

/** Unit box and plane shared by every scaled part. */
export const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1);
