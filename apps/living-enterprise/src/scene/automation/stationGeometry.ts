/**
 * The automation station, procedural (no asset): a brushed-metal kiosk standing where a chair would be,
 * with a status light ring, a progress arc that fills with its run, a lit sensor strip in the kind's
 * colour, and a small stamping arm reaching over the front of the desk. Local frame = the seat's
 * (workstation.position, rotationY): +z towards the desk, whose top is at 0.76 m and front edge at 0.42 m.
 *
 * ONE material for the whole kind (`stationMaterial`), shared by the two instanced meshes a floor draws
 * (the static body and the moving arm). What glows, and how, is per vertex (`emit`):
 *   0 metal / paper (vertex colour)   1 kind light   2 status ring (per instance `iStatus`)
 *   3 progress arc: lit up to the instance's `iRun.x` along `arc` (0..1 round the ring)
 *   4 the stamp's face: flashes with `iRun.y` (pressed)
 * Opaque throughout.
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { KIND_HEX } from "@/ui/labels";

/** Where the arm is hinged, in the seat's frame. */
export const ARM_PIVOT: readonly [number, number, number] = [0, 1.04, 0.2];
export const ARM_REACH_M = 0.28;
const COL_Z = 0.08;

type Part = { g: THREE.BufferGeometry; color: string; emit?: number; arc?: boolean };

function finish({ g, color, emit = 0, arc = false }: Part): THREE.BufferGeometry {
  const ng = g.index ? g.toNonIndexed() : g;
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", ng.getAttribute("position"));
  out.setAttribute("normal", ng.getAttribute("normal"));
  const n = out.getAttribute("position").count;
  const c = new THREE.Color(color);
  const col = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { col[i * 3] = c.r; col[i * 3 + 1] = c.g; col[i * 3 + 2] = c.b; }
  out.setAttribute("color", new THREE.BufferAttribute(col, 3));
  out.setAttribute("emit", new THREE.BufferAttribute(new Float32Array(n).fill(emit), 1));
  const arcs = new Float32Array(n);
  if (arc) {
    const p = out.getAttribute("position");
    // Flat rings lie in the XZ plane: the fraction of the way round, starting at the back (aisle side).
    for (let i = 0; i < n; i++) arcs[i] = (Math.atan2(p.getX(i), -(p.getZ(i) - COL_Z)) + Math.PI) / (Math.PI * 2);
  }
  out.setAttribute("arc", new THREE.BufferAttribute(arcs, 1));
  return out;
}

const at = (g: THREE.BufferGeometry, x: number, y: number, z: number) => g.translate(x, y, z);
const flatRing = (r: number, tube: number, seg: number) => new THREE.TorusGeometry(r, tube, 8, seg).rotateX(-Math.PI / 2);

function merged(parts: Part[], what: string): THREE.BufferGeometry {
  const g = mergeGeometries(parts.map(finish));
  if (!g) throw new Error(`stationGeometry: the ${what} parts could not be joined`);
  g.computeBoundingSphere();
  return g;
}

let body: THREE.BufferGeometry | null = null;
/** The static station: base, column, rings, head unit, lights, the pages on the desk. */
export function stationBodyGeometry(): THREE.BufferGeometry {
  body ??= merged([
    { g: at(new THREE.CircleGeometry(0.34, 28).rotateX(-Math.PI / 2), 0, 0.004, COL_Z), color: "#0d0f13" },
    { g: at(new RoundedBoxGeometry(0.5, 0.05, 0.44, 2, 0.015), 0, 0.025, COL_Z), color: "#3a3f48" },
    { g: at(new THREE.CylinderGeometry(0.155, 0.18, 0.9, 28), 0, 0.5, COL_Z), color: "#c9ced6" },
    { g: at(flatRing(0.172, 0.016, 48), 0, 0.955, COL_Z), color: "#111111", emit: 2 },
    { g: at(flatRing(0.168, 0.009, 64), 0, 0.915, COL_Z), color: "#111111", emit: 3, arc: true },
    { g: at(new RoundedBoxGeometry(0.3, 0.18, 0.28, 3, 0.04), 0, 1.06, 0.1), color: "#e6e8ec" },
    // The sensor strip facing the desk, and a tall light down the back: the kind's colour from the aisle.
    { g: at(new THREE.BoxGeometry(0.2, 0.026, 0.012), 0, 1.075, 0.243), color: "#111111", emit: 1 },
    { g: at(new THREE.BoxGeometry(0.044, 0.56, 0.012), 0, 0.52, COL_Z - 0.163), color: "#111111", emit: 1 },
    // In-tray, page being stamped, out-tray: lying on the desk's front edge.
    { g: at(new THREE.BoxGeometry(0.1, 0.012, 0.07), -0.14, 0.766, 0.45), color: "#e9e6de" },
    { g: at(new THREE.BoxGeometry(0.1, 0.004, 0.07), 0, 0.762, 0.45), color: "#f3f1ea" },
    { g: at(new THREE.BoxGeometry(0.1, 0.016, 0.07), 0.14, 0.768, 0.45), color: "#e9e6de" },
  ], "body");
  return body;
}

let arm: THREE.BufferGeometry | null = null;
/** The arm, hinged at its own origin and pointing along +z: hub, forearm, stamp. */
export function stationArmGeometry(): THREE.BufferGeometry {
  arm ??= merged([
    { g: new THREE.SphereGeometry(0.045, 14, 10), color: "#3a3f48" },
    { g: at(new RoundedBoxGeometry(0.05, 0.04, ARM_REACH_M, 2, 0.012), 0, 0, ARM_REACH_M / 2), color: "#d5d9df" },
    { g: at(new THREE.CylinderGeometry(0.04, 0.04, 0.07, 18), 0, -0.04, ARM_REACH_M), color: "#262a32" },
    { g: at(new THREE.CylinderGeometry(0.034, 0.034, 0.01, 18), 0, -0.078, ARM_REACH_M), color: "#111111", emit: 4 },
  ], "arm");
  return arm;
}

let material: THREE.MeshStandardMaterial | null = null;
/** The kind's one material: brushed metal by vertex colour, lights by `emit`. */
export function stationMaterial(): THREE.MeshStandardMaterial {
  if (material) return material;
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.38, metalness: 0.35, envMapIntensity: 1 });
  const kind = { value: new THREE.Color(KIND_HEX.automation) };
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uKind = kind;
    shader.vertexShader = "attribute float emit;\nattribute float arc;\nattribute vec3 iStatus;\nattribute vec2 iRun;\nvarying float vEmit;\nvarying float vArc;\nvarying vec3 vStatus;\nvarying vec2 vRun;\n"
      + shader.vertexShader.replace("#include <begin_vertex>", "#include <begin_vertex>\n  vEmit = emit; vArc = arc; vStatus = iStatus; vRun = iRun;");
    shader.fragmentShader = "uniform vec3 uKind;\nvarying float vEmit;\nvarying float vArc;\nvarying vec3 vStatus;\nvarying vec2 vRun;\n"
      + shader.fragmentShader.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
  if (vEmit > 0.5) {
    vec3 glow = uKind * 2.2;
    if (vEmit < 2.5 && vEmit > 1.5) glow = vStatus;
    else if (vEmit > 2.5 && vEmit < 3.5) glow = uKind * (vArc <= vRun.x ? 2.8 : 0.16);
    else if (vEmit > 3.5) glow = uKind * (0.35 + vRun.y * 3.2);
    diffuseColor.rgb *= 0.15;
    totalEmissiveRadiance += glow;
  }`);
  };
  m.customProgramCacheKey = () => "automation-station-v1";
  material = m;
  return m;
}

/** A per-floor copy of a station geometry with its per-instance light attributes (status colour, run). */
export function withInstanceLights(base: THREE.BufferGeometry, count: number): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  for (const k of ["position", "normal", "color", "emit", "arc"]) g.setAttribute(k, base.getAttribute(k));
  g.boundingSphere = base.boundingSphere;
  g.setAttribute("iStatus", new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, count) * 3), 3).setUsage(THREE.DynamicDrawUsage));
  g.setAttribute("iRun", new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, count) * 2), 2).setUsage(THREE.DynamicDrawUsage));
  return g;
}
