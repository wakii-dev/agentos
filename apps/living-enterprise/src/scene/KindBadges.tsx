/**
 * Who is a digital colleague, readable from across the floor without reading a tag (owner 2026-11-07,
 * R6-3: "logo trên đầu DW nhìn chưa AI lắm, đổi logo led hoặc gì đó art hơn"): a small floating LED
 * hologram over the head, joined to it by a faint thread of light, and a kind-coloured halo at the
 * feet. AI: two thin rings turning slowly round a glowing core, crossed like a gyroscope, with a soft
 * shimmer. Automation: a small LED hexagon chip with a light running round its edge. Humans carry
 * none of it.
 *
 * Calm by default: the hologram only on people near the camera and on whoever is hovered, selected,
 * followed or handing work over (emblem.ts `emblemShown`), and the halo only on the latter (`haloShown`,
 * Gate 6B: a ring under every desk read as clutter). Everything follows the figure (liveAnchor)
 * and hides with it: behind a column or a plant, on a floor not drawn in full, offline.
 * `display.emblems` off hides the hologram and its thread (the halo stays).
 * Reduced motion stops the turning, the running light and the shimmer.
 *
 * One set per floor drawn in full (Stage 6B r2, owner: "tầng nào ra tầng đó"): each group carries its
 * floor (`userData.floor`) and the ids of its digital workers in instance order (`userData.ids`).
 * Instanced and allocation-free per frame; a mesh with nothing to show this frame is not drawn, so a
 * floor costs two draw calls (halo and its fill) plus the hologram's only while one is up close.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { selectWorkerState, useStore } from "@/engine/store";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { KIND_HEX } from "@/ui/labels";
import { currentFloorView, useFloorView } from "./building/floorView";
import { emblemShown, emblemSize, HEAD_TOP_M, haloShown, stemLength } from "./emblem";
import { followFocus } from "./followFocus";
import { floorHidden, liveAnchor, markerExempt, personFloor } from "./liveAnchor";
import { geo, makeRadialTexture } from "./sceneMaterials";
import { sceneDebug } from "./sceneDebug";
import type { Worker } from "@/domain/types";
import { isHuman, usePeople } from "./people";
import { headHidden } from "./sightline";
import { inStream, landingAt } from "./streams";
import { AutomationStations } from "./automation/AutomationStations";

const STEM_WIDTH_PER_METRE = 0.0018;
/** The halo at the feet: around the chair's base when seated, around the shoes when standing. */
const HALO_IN_M = 0.42;
const HALO_OUT_M = 0.5;
const HALO_Y = 0.028;
/** The AI core: a pale heart in the AI colour's own hue, rings in the AI colour (KINDS: the automation violet is never on an AI). */
const CORE_HEX = "#d8fbff";
const SPIN_RAD_S = 0.55;
const RUN_LAPS_S = 0.45;
const RING_TILT_A = THREE.MathUtils.degToRad(72);
const RING_TILT_B = THREE.MathUtils.degToRad(-58);
/** The floor halo is a quiet cue, not a spotlight (Stage 6B r2): thin, half-lit, a faint fill. */
const HALO_GAIN = 1.15;
const HALO_OPACITY = 0.55;
const FILL_GAIN = 1.0;
const FILL_OPACITY = 0.1;

const glow = (hex: string, gain: number, opacity = 1, additive = false) => new THREE.MeshBasicMaterial({
  color: new THREE.Color(hex).multiplyScalar(gain), toneMapped: false, side: THREE.DoubleSide,
  transparent: opacity < 1 || additive, opacity, depthWrite: !(opacity < 1 || additive), blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
});
/** Per-instance colour (the kind's) for the threads and halos. */
const tinted = (opacity = 1) => new THREE.MeshBasicMaterial({ toneMapped: false, side: THREE.DoubleSide, transparent: opacity < 1, opacity, depthWrite: opacity >= 1 });

const _m = new THREE.Matrix4();
const _s = new THREE.Vector3();
const _p = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _q2 = new THREE.Quaternion();
const _right = new THREE.Vector3();
const _up = new THREE.Vector3();
const _Y = new THREE.Vector3(0, 1, 0);
const _X = new THREE.Vector3(1, 0, 0);
const _Z = new THREE.Vector3(0, 0, 1);
const _flat = new THREE.Quaternion().setFromAxisAngle(_X, -Math.PI / 2);
const _c = new THREE.Color();
/** Who is hidden behind something, per floor, and all of them (read by the e2e through sceneDebug). */
const HIDDEN_BY = new Map<FloorIndex, string[]>();
const HIDDEN: string[] = [];

/** Where a point at fraction `f` of the hexagon's perimeter is, in the chip's plane (radius 1, flat top). */
function hexPoint(f: number, out: { x: number; y: number }): void {
  const side = Math.floor(f * 6) % 6;
  const u = f * 6 - Math.floor(f * 6);
  const a0 = (side / 6) * Math.PI * 2;
  const a1 = ((side + 1) / 6) * Math.PI * 2;
  out.x = Math.cos(a0) + (Math.cos(a1) - Math.cos(a0)) * u;
  out.y = Math.sin(a0) + (Math.sin(a1) - Math.sin(a0)) * u;
}
const _hp = { x: 0, y: 0 };

interface Spots { x: Float32Array; y: Float32Array; z: Float32Array; floor: Float32Array; fx: Float32Array; fz: Float32Array; size: Float32Array; stem: Float32Array; shown: Uint8Array; halo: Uint8Array }
const spotsFor = (n: number): Spots => ({
  x: new Float32Array(n), y: new Float32Array(n), z: new Float32Array(n), floor: new Float32Array(n), fx: new Float32Array(n), fz: new Float32Array(n),
  size: new Float32Array(n), stem: new Float32Array(n), shown: new Uint8Array(n), halo: new Uint8Array(n),
});

function useBadgeMaterials() {
  const radial = useMemo(() => makeRadialTexture(), []);
  const mats = useMemo(() => {
    const auraMat = glow(KIND_HEX.ai, 1.4, 0.55, true);
    auraMat.map = radial;
    return {
      ringA: glow(KIND_HEX.ai, 2.4), ringB: glow(KIND_HEX.ai, 1.7), core: glow(CORE_HEX, 2.6), aura: auraMat,
      hex: glow(KIND_HEX.automation, 2.3), chip: glow(KIND_HEX.automation, 0.9, 0.28), runner: glow("#fdf0ff", 3.0),
      stem: tinted(0.35), halo: tinted(HALO_OPACITY), fill: tinted(FILL_OPACITY),
    };
  }, [radial]);
  useEffect(() => () => { radial.dispose(); Object.values(mats).forEach((m) => m.dispose()); }, [radial, mats]);
  return mats;
}
type Mats = ReturnType<typeof useBadgeMaterials>;

export function KindBadges() {
  const people = usePeople();
  const view = useFloorView();
  const mats = useBadgeMaterials();
  const byFloor = useMemo(() => {
    const digital = people.filter((p): p is Worker => !isHuman(p));
    return FLOORS.map((f) => digital.filter((w) => personFloor(w).floor === f));
  }, [people]);
  return (
    <>
      <group name="kind-badges">
        {FLOORS.map((f) => (view.show[f] === "full" && byFloor[f].length > 0 ? <FloorBadges key={f} floor={f} digital={byFloor[f]} mats={mats} /> : null))}
      </group>
      <AutomationStations />
    </>
  );
}

function FloorBadges({ floor, digital, mats }: { floor: FloorIndex; digital: Worker[]; mats: Mats }) {
  const aiIdx = useMemo(() => digital.flatMap((p, i) => (p.kind === "ai" ? [i] : [])), [digital]);
  const autoIdx = useMemo(() => digital.flatMap((p, i) => (p.kind === "automation" ? [i] : [])), [digital]);
  const spots = useMemo(() => spotsFor(digital.length), [digital]);
  const ids = useMemo(() => digital.map((w) => w.id), [digital]);
  const ringA = useRef<THREE.InstancedMesh>(null);
  const ringB = useRef<THREE.InstancedMesh>(null);
  const core = useRef<THREE.InstancedMesh>(null);
  const aura = useRef<THREE.InstancedMesh>(null);
  const hex = useRef<THREE.InstancedMesh>(null);
  const chip = useRef<THREE.InstancedMesh>(null);
  const runner = useRef<THREE.InstancedMesh>(null);
  const stem = useRef<THREE.InstancedMesh>(null);
  const halo = useRef<THREE.InstancedMesh>(null);
  const fill = useRef<THREE.InstancedMesh>(null);
  /** Every mesh, once: the frame loop walks this list instead of building one. */
  const meshes = useRef<THREE.InstancedMesh[]>([]);
  const hidden = useRef<string[]>([]);
  useLayoutEffect(() => {
    meshes.current = [ringA, ringB, core, aura, hex, chip, runner, stem, halo, fill].flatMap((r) => (r.current ? [r.current] : []));
    for (const m of meshes.current) m.frustumCulled = false;
    // The kind's colour per instance, once: the roster does not change under the frame loop.
    for (const m of [stem.current, halo.current, fill.current]) {
      if (!m) continue;
      digital.forEach((w, i) => m.setColorAt(i, _c.set(KIND_HEX[w.kind]).multiplyScalar(m === fill.current ? FILL_GAIN : m === halo.current ? HALO_GAIN : 2.0)));
      if (m.instanceColor) m.instanceColor.needsUpdate = true;
    }
    HIDDEN_BY.set(floor, hidden.current);
    return () => { HIDDEN_BY.delete(floor); };
  }, [digital, floor]);

  useFrame(({ camera, clock }) => {
    const s = useStore.getState();
    const cam: [number, number, number] = [camera.position.x, camera.position.y, camera.position.z];
    const emblemsOn = s.display.emblems;
    const t = s.reducedMotion ? 0 : clock.elapsedTime;
    const view = currentFloorView();
    const hid = hidden.current;
    hid.length = 0;
    let anyAi = false;
    let anyAuto = false;
    let anyHalo = false;
    for (let i = 0; i < digital.length; i++) {
      const w = digital[i];
      const a = liveAnchor(s, w);
      const offFloor = floorHidden(w, view);
      const streamed = inStream(s, w.id);
      const wanted = w.id === s.hoveredWorkerId || w.id === s.selectedWorkerId || w.id === followFocus.id || streamed;
      const concealed = !offFloor && !markerExempt(s, w.id, a.pose, streamed, followFocus.id) && headHidden(cam, a.head);
      if (concealed) hid.push(w.id);
      _p.set(a.head[0], a.head[1], a.head[2]);
      const dist = camera.position.distanceTo(_p);
      spots.x[i] = a.head[0]; spots.y[i] = a.head[1]; spots.z[i] = a.head[2];
      spots.floor[i] = a.floorY;
      spots.fx[i] = a.feet[0]; spots.fz[i] = a.feet[1];
      // A handoff landing on this person: the hologram swells with the pulse, then settles.
      spots.size[i] = emblemSize(dist) * (1 + landingAt(s, w.id) * 0.8);
      spots.stem[i] = stemLength(dist);
      const offline = selectWorkerState(s, w.id) === "OFFLINE";
      const drawable = !offFloor && !concealed && !offline;
      // The halo marks the one the visitor or the story is on, not every desk (Gate 6B blind review:
      // a ring under every desk read as clutter).
      spots.halo[i] = drawable && haloShown(wanted, landingAt(s, w.id) > 0) ? 1 : 0;
      if (spots.halo[i]) anyHalo = true;
      spots.shown[i] = drawable && emblemsOn && emblemShown(dist, wanted) ? 1 : 0;
      if (spots.shown[i]) { if (w.kind === "ai") anyAi = true; else anyAuto = true; }
    }
    HIDDEN.length = 0;
    for (const list of HIDDEN_BY.values()) for (const id of list) HIDDEN.push(id);
    sceneDebug.hidden = HIDDEN;
    _right.setFromMatrixColumn(camera.matrixWorld, 0);
    _up.setFromMatrixColumn(camera.matrixWorld, 1);
    const centre = (i: number) => _p.set(spots.x[i], spots.y[i] + HEAD_TOP_M + spots.stem[i] + spots.size[i] / 2, spots.z[i]);

    // AI: two crossed rings turning, a core, a soft aura that shimmers.
    for (let k = 0; k < aiIdx.length; k++) {
      const i = aiIdx[k];
      const size = spots.shown[i] ? spots.size[i] : 0;
      const ph = k * 0.7;
      centre(i);
      _q.setFromAxisAngle(_Y, t * SPIN_RAD_S + ph);
      _q2.setFromAxisAngle(_X, RING_TILT_A);
      _m.compose(_p, _q.multiply(_q2), _s.set(size, size, size));
      ringA.current?.setMatrixAt(k, _m);
      _q.setFromAxisAngle(_Y, -t * SPIN_RAD_S * 1.3 + ph);
      _q2.setFromAxisAngle(_Z, RING_TILT_B);
      _m.compose(_p, _q.multiply(_q2), _s.set(size, size, size));
      ringB.current?.setMatrixAt(k, _m);
      _m.compose(_p, camera.quaternion, _s.set(size, size, size));
      core.current?.setMatrixAt(k, _m);
      const shimmer = 1 + Math.sin(t * 2.6 + ph * 3) * 0.12;
      _m.compose(_p, camera.quaternion, _s.set(size * 1.25 * shimmer, size * 1.25 * shimmer, 1));
      aura.current?.setMatrixAt(k, _m);
    }
    // Automation: a hexagon chip facing the camera, one light running round its edge.
    for (let k = 0; k < autoIdx.length; k++) {
      const i = autoIdx[k];
      const size = spots.shown[i] ? spots.size[i] : 0;
      centre(i);
      _m.compose(_p, camera.quaternion, _s.set(size, size, size));
      hex.current?.setMatrixAt(k, _m);
      chip.current?.setMatrixAt(k, _m);
      hexPoint((t * RUN_LAPS_S + k * 0.17) % 1, _hp);
      const r = 0.44 * size;
      _p.addScaledVector(_right, _hp.x * r).addScaledVector(_up, _hp.y * r);
      _m.compose(_p, camera.quaternion, _s.set(size * 0.14, size * 0.14, 1));
      runner.current?.setMatrixAt(k, _m);
    }
    // The thread of light from the head, and the halo at the feet, for every digital worker.
    for (let i = 0; i < digital.length; i++) {
      const on = spots.shown[i];
      _p.set(spots.x[i], spots.y[i], spots.z[i]);
      const width = Math.max(0.008, camera.position.distanceTo(_p) * STEM_WIDTH_PER_METRE);
      // A thin upright facing the camera about Y only, so it stands on the head whatever the tilt.
      _q.setFromAxisAngle(_Y, Math.atan2(camera.position.x - spots.x[i], camera.position.z - spots.z[i]));
      _p.set(spots.x[i], spots.y[i] + HEAD_TOP_M + spots.stem[i] / 2, spots.z[i]);
      _m.compose(_p, _q, _s.set(width * on, spots.stem[i] * on, 1));
      stem.current?.setMatrixAt(i, _m);
      const h = spots.halo[i];
      _p.set(spots.fx[i], spots.floor[i] + HALO_Y, spots.fz[i]);
      _m.compose(_p, _flat, _s.set(h, h, h));
      halo.current?.setMatrixAt(i, _m);
      fill.current?.setMatrixAt(i, _m);
    }
    for (let j = 0; j < meshes.current.length; j++) meshes.current[j].instanceMatrix.needsUpdate = true;
    // Nothing to show on this floor this frame: no draw call for it.
    for (const m of [ringA.current, ringB.current, core.current, aura.current]) if (m) m.visible = anyAi;
    for (const m of [hex.current, chip.current, runner.current]) if (m) m.visible = anyAuto;
    if (stem.current) stem.current.visible = anyAi || anyAuto;
    for (const m of [halo.current, fill.current]) if (m) m.visible = anyHalo;
  });

  const n = Math.max(1, digital.length);
  const nAi = Math.max(1, aiIdx.length);
  const nAuto = Math.max(1, autoIdx.length);
  return (
    <group name={`kind-badges-floor-${floor}`} userData={{ floor, ids }}>
      <instancedMesh ref={ringA} name="emblem-ai-ring" args={[geo.torus(0.46, 0.022, 6, 48), mats.ringA, nAi]} count={aiIdx.length} />
      <instancedMesh ref={ringB} name="emblem-ai-ring-inner" args={[geo.torus(0.36, 0.016, 6, 40), mats.ringB, nAi]} count={aiIdx.length} />
      <instancedMesh ref={core} name="emblem-ai-core" args={[geo.sphere(0.14, 14, 10), mats.core, nAi]} count={aiIdx.length} />
      <instancedMesh ref={aura} name="emblem-ai-aura" args={[geo.plane(1, 1), mats.aura, nAi]} count={aiIdx.length} renderOrder={4} />
      <instancedMesh ref={hex} name="emblem-automation-chip" args={[geo.ring(0.4, 0.48, 6), mats.hex, nAuto]} count={autoIdx.length} />
      <instancedMesh ref={chip} name="emblem-automation-fill" args={[geo.ring(0, 0.4, 6), mats.chip, nAuto]} count={autoIdx.length} renderOrder={3} />
      <instancedMesh ref={runner} name="emblem-automation-runner" args={[geo.plane(1, 1), mats.runner, nAuto]} count={autoIdx.length} />
      <instancedMesh ref={stem} name="kind-stem" args={[geo.plane(1, 1), mats.stem, n]} count={digital.length} renderOrder={3} />
      <instancedMesh ref={halo} name="kind-halo" args={[geo.ring(HALO_IN_M, HALO_OUT_M, 56), mats.halo, n]} count={digital.length} renderOrder={3} />
      <instancedMesh ref={fill} name="kind-halo-fill" args={[geo.ring(0, HALO_IN_M, 40), mats.fill, n]} count={digital.length} renderOrder={3} />
    </group>
  );
}
