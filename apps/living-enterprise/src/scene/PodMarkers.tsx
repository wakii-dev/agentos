/**
 * The floor language of the office: each team pod sits on its own low rug in the lead's department
 * colour, edged with a hairline of light. Always on. No beams, nothing animated. The lead's double
 * ring shows only while the lead is in focus or in the story (hovered, selected, followed, handing
 * work over or receiving it): Gate 6B blind review, a ring under every desk read as clutter. It is
 * theirs, not the chair's: it goes with them when they get up (round 3: a ring pulsing on an empty
 * chair read as a marker with no owner). No rod from the ceiling to the banner any more (Gate 6B: thin
 * coloured lines hanging into the room read as artefacts; the banner's leader line names the pod).
 *
 * Round 3 (R-23): the rims blink in their team's heartbeat, in the colour of its status (scene/life/podGlow.ts). The rim keeps
 * the one merged mesh per floor it always had, now with its own material that reads the pod's tint from a uniform: no
 * new mesh, no new draw call.
 *
 * Round 2 (draw calls): per floor in full view the rugs are one merged mesh, the edges another,
 * the head rings one instanced mesh, three draws however many pods. Each pod keeps an empty group
 * `pod-<id>` on its floor (child 0 at the rug's centre, `pod-head-ring` under the lead) that the
 * browser lanes and the floor-integrity check read; nothing is drawn from it.
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { floorOf, floorY, FLOORS, type FloorIndex } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { keepsZ, type FloorView } from "./building/floorView";
import { followFocus } from "./followFocus";
import { liveAnchor } from "./liveAnchor";
import { inFocus } from "./markerRules";
import { mix } from "./sceneMaterials";
import { usePods, type Pod } from "./pods";
import { Batch, pieceAt } from "./building/batch";
import { BatchMeshes } from "./building/BatchMeshes";
import { disposeAll, type Geometries } from "./building/batch";
import { beatAt } from "@/engine/pulse";
import { LIFE } from "./life/lifeState";
import { BEAT_STRENGTH, podGlowMaterial, setPodRects, setPodTint, STILL_STRENGTH } from "./life/podGlow";

const RUG_Y = 0.016;
const EDGE_Y = 0.03;
const CORNER_M = 0.6;
const EDGE_M = 0.045;
/** Charcoal with a warm cast: a rug dark enough to read on pale stone, quiet enough not to shout. */
const RUG_BASE = "#34302c";

function roundedRect(w: number, d: number, r: number): THREE.Shape {
  const x = w / 2;
  const z = d / 2;
  const s = new THREE.Shape();
  s.moveTo(-x + r, -z);
  s.lineTo(x - r, -z);
  s.absarc(x - r, -z + r, r, -Math.PI / 2, 0, false);
  s.lineTo(x, z - r);
  s.absarc(x - r, z - r, r, 0, Math.PI / 2, false);
  s.lineTo(-x + r, z);
  s.absarc(-x + r, z - r, r, Math.PI / 2, Math.PI, false);
  s.lineTo(-x, -z + r);
  s.absarc(-x + r, -z + r, r, Math.PI, Math.PI * 1.5, false);
  return s;
}

/** A rounded rectangle lying on the floor, optionally as a frame of the given width. */
export function floorShape(w: number, d: number, r: number, frame = 0): THREE.ShapeGeometry {
  const outer = roundedRect(w, d, r);
  if (frame > 0) outer.holes.push(new THREE.Path(roundedRect(w - frame * 2, d - frame * 2, Math.max(0.01, r - frame)).getPoints(10)));
  return new THREE.ShapeGeometry(outer, 10).rotateX(-Math.PI / 2);
}

/** The rugs ("fabric") and edges ("glow") of one floor's pods, in the floor's local space. Pure. */
export function podFloorGeometry(pods: readonly Pod[]) {
  const b = new Batch();
  for (const pod of pods) {
    const { x, z, w, d } = pod.rect;
    const p = pieceAt(b, x, z);
    const rug = floorShape(w, d, CORNER_M);
    const edge = floorShape(w - 0.1, d - 0.1, CORNER_M, EDGE_M);
    p.part("felt", mix(RUG_BASE, pod.color, 0.13), rug, [0, RUG_Y, 0]);
    p.part("glow", pod.color, edge, [0, EDGE_Y, 0], [0, 0, 0], [1, 1, 1], 1.35);
    rug.dispose();
    edge.dispose();
  }
  return b.build();
}

/** Both head rings in one geometry, flat on the floor: the bright outer ring, the dimmer inner one. */
const HEAD_RING = (() => {
  const b = new Batch();
  const p = pieceAt(b, 0, 0);
  p.part("glow", "#ffffff", new THREE.RingGeometry(0.9, 0.96, 56), [0, 0, 0], [-Math.PI / 2, 0, 0], [1, 1, 1], 1.9);
  p.part("glow", "#ffffff", new THREE.RingGeometry(0.8, 0.82, 56), [0, 0, 0], [-Math.PI / 2, 0, 0], [1, 1, 1], 0.77);
  return b.build().glow!;
})();
const RING_MAT = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false });

function FloorPods({ floor, pods }: { floor: FloorIndex; pods: readonly Pod[] }) {
  const geometries = useMemo(() => podFloorGeometry(pods), [pods]);
  // The rugs are drawn as before; the rim is drawn here, with the heartbeat material.
  const { glow, rugs } = useMemo(() => { const { glow: rim, ...rest } = geometries; return { glow: rim, rugs: rest as Geometries }; }, [geometries]);
  useEffect(() => () => { if (glow) disposeAll({ glow }); }, [glow]);
  const rings = useRef<THREE.InstancedMesh>(null);
  useEffect(() => {
    const m = rings.current;
    if (!m) return;
    const c = new THREE.Color();
    pods.forEach((p, i) => m.setColorAt(i, c.set(p.color)));
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
  }, [pods]);
  const mx = useMemo(() => new THREE.Matrix4(), []);
  useFrame(() => {
    const m = rings.current;
    if (!m) return;
    const s = useStore.getState();
    let any = false;
    pods.forEach((p, i) => {
      const [fx, fz] = liveAnchor(s, p.lead).feet;
      const on = inFocus(s, p.lead.id, followFocus.id);
      if (on) any = true;
      m.setMatrixAt(i, mx.makeScale(on ? 1 : 0, on ? 1 : 0, on ? 1 : 0).setPosition(fx, EDGE_Y, fz));
    });
    m.count = pods.length;
    m.visible = any;
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
    m.computeBoundingBox();
  });
  return (
    <group name={`pod-markers-${floor}`} position={[0, floorY(floor), 0]} userData={{ floor, level: "full" }}>
      <BatchMeshes name={`pod-markers-${floor}`} geometries={rugs} shadows={false} />
      {glow && <mesh name={`pod-markers-${floor}-glow`} geometry={glow} material={podGlowMaterial(floor)} />}
      <instancedMesh key={pods.length} ref={rings} name={`pod-head-rings-${floor}`} args={[HEAD_RING, RING_MAT, Math.max(1, pods.length)]} frustumCulled={false} renderOrder={2} />
    </group>
  );
}

/** One empty group per pod on its floor: where its rug and its lead's ring are, for the lanes and checks. */
function PodAnchor({ pod, shown }: { pod: Pod; shown: boolean }) {
  const ring = useRef<THREE.Object3D>(null);
  useFrame(() => {
    const g = ring.current;
    if (!g || !shown) return;
    const [fx, fz] = liveAnchor(useStore.getState(), pod.lead).feet;
    g.position.set(fx, EDGE_Y, fz);
  });
  return (
    <group name={`pod-${pod.id}`} position={[0, pod.floorY, 0]} visible={shown} userData={{ floor: floorOf(pod.floorY), level: "full" }}>
      <object3D name="pod-rug" position={[pod.rect.x, RUG_Y, pod.rect.z]} userData={{ w: pod.rect.w, d: pod.rect.d }} />
      <object3D ref={ring} name="pod-head-ring" position={[pod.head[0], EDGE_Y, pod.head[1]]} />
    </group>
  );
}

export function PodMarkers({ view }: { view: FloorView }) {
  const pods = usePods();
  // The heartbeat (R-23): where each pod is, once; its tint every frame.
  useEffect(() => { setPodRects(pods.map((p) => ({ ...p.rect, floor: floorOf(p.floorY) }))); }, [pods]);
  useFrame(({ clock }) => {
    const reduced = useStore.getState().reducedMotion;
    const frame = LIFE.pulses;
    pods.forEach((p, i) => {
      const pulse = frame?.groups[p.id];
      if (!pulse || pulse.status === "unknown") { setPodTint(i, "unknown", 0); return; }
      setPodTint(i, pulse.status, reduced ? STILL_STRENGTH : BEAT_STRENGTH * beatAt(pulse, clock.elapsedTime));
    });
  });
  const shownOf = (p: Pod) => view.show[floorOf(p.floorY)] === "full" && keepsZ(view, floorOf(p.floorY), p.rect.z);
  const byFloor = useMemo(() => FLOORS.map((f) => ({ f, list: pods.filter((p) => floorOf(p.floorY) === f && view.show[f] === "full" && keepsZ(view, f, p.rect.z)) })), [pods, view]);
  return (
    <group>
      <group name="pods">{pods.map((p) => <PodAnchor key={p.id} pod={p} shown={shownOf(p)} />)}</group>
      {byFloor.filter(({ list }) => list.length > 0).map(({ f, list }) => <FloorPods key={f} floor={f} pods={list} />)}
    </group>
  );
}
