/**
 * The three.js side of work packets drawn as light (glow.ts says where each dot is): ONE instanced
 * mesh of camera-facing glow sprites per floor, so every packet, trail and docking flash on a floor
 * costs one draw call and a floor that is not in view costs none. Each mesh carries
 * `userData.floor` (the floor-integrity check reads it) and only ever holds dots of its own floor.
 * Additive, unlit, depth-tested (a wall or a slab hides the light behind it), no depth write.
 * Created once, driven per frame without allocating.
 */
import * as THREE from "three";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { makeRadialTexture } from "../sceneMaterials";
import { HEAD_M, TAIL_DOTS } from "./glow";
import { MAX_PACKETS } from "./timeline";

/** The packet's height on screen (m): its head's glow sprite (read by src/scene/humanDigital.test.ts). */
export const CARD_H = HEAD_M;

/** Dots one floor can hold: every packet's head, trail and flash. */
export const DOTS_PER_FLOOR = MAX_PACKETS * (TAIL_DOTS + 2);

export interface FloorLights {
  floor: FloorIndex;
  mesh: THREE.InstancedMesh;
  /** Dots written this frame. */
  n: number;
}

export interface PacketLights {
  floors: Record<FloorIndex, FloorLights>;
  material: THREE.MeshBasicMaterial;
  geometry: THREE.PlaneGeometry;
}

export function createPacketLights(): PacketLights {
  const geometry = new THREE.PlaneGeometry(1, 1);
  const material = new THREE.MeshBasicMaterial({ map: makeRadialTexture(), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
  const floors = {} as Record<FloorIndex, FloorLights>;
  for (const floor of FLOORS) {
    const mesh = new THREE.InstancedMesh(geometry, material, DOTS_PER_FLOOR);
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(DOTS_PER_FLOOR * 3), 3);
    mesh.instanceColor.setUsage(THREE.DynamicDrawUsage);
    mesh.count = 0;
    mesh.visible = false;
    // Instances move every frame: the mesh's own bounds would be stale.
    mesh.frustumCulled = false;
    mesh.renderOrder = 4;
    mesh.name = `packet-lights-${floor}`;
    mesh.userData.floor = floor;
    floors[floor] = { floor, mesh, n: 0 };
  }
  return { floors, material, geometry };
}

export function disposePacketLights(l: PacketLights): void {
  for (const f of FLOORS) l.floors[f].mesh.dispose();
  l.material.map?.dispose();
  l.material.dispose();
  l.geometry.dispose();
}

export function beginFrame(l: PacketLights): void {
  for (const f of FLOORS) l.floors[f].n = 0;
}

const _m = new THREE.Matrix4();
const _p = new THREE.Vector3();
const _s = new THREE.Vector3();

/** One dot on `floor`, facing the camera, `color` × `gain` (linear HDR). False when the floor is full. */
export function addDot(l: PacketLights, floor: FloorIndex, x: number, y: number, z: number, size: number, color: THREE.Color, gain: number, facing: THREE.Quaternion): boolean {
  const f = l.floors[floor];
  if (f.n >= DOTS_PER_FLOOR) return false;
  _m.compose(_p.set(x, y, z), facing, _s.setScalar(size));
  f.mesh.setMatrixAt(f.n, _m);
  const c = f.mesh.instanceColor!;
  c.setXYZ(f.n, color.r * gain, color.g * gain, color.b * gain);
  f.n++;
  return true;
}

/** Publish the frame's dots: a floor with none is not drawn at all. */
export function endFrame(l: PacketLights): void {
  for (const fl of FLOORS) {
    const f = l.floors[fl];
    f.mesh.count = f.n;
    f.mesh.visible = f.n > 0;
    if (f.n > 0) {
      f.mesh.instanceMatrix.needsUpdate = true;
      f.mesh.instanceColor!.needsUpdate = true;
    }
  }
}
