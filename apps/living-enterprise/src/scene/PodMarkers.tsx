/**
 * The floor language of the office: each team pod sits on its own low rug, a warm grey with a cast of the lead's
 * department colour, edged with a calm rim of light in that colour, desaturated (look-2). Always on. No beams, nothing animated. No ring under the lead
 * (owner 2026-11-08: thin rings on the floor flashed and broke up; the person in focus stands in a soft
 * pool instead, FollowMarker.tsx). No rod from the ceiling to the banner any more (Gate 6B: thin
 * coloured lines hanging into the room read as artefacts; the banner's leader line names the pod).
 *
 * Round 3 (R-23): the rims breathe in their team's heartbeat, in the colour of its status (scene/life/podGlow.ts; a slow
 * raised cosine since the crisp slice, never a blink). The rim keeps
 * the one merged mesh per floor it always had, now with its own material that reads the pod's tint from a uniform: no
 * new mesh, no new draw call.
 *
 * Round 2 (draw calls): per floor in full view the rugs are one merged mesh, the edges another: two
 * draws however many pods. Each pod keeps an empty group `pod-<id>` on its floor (child 0 at the rug's
 * centre) that the browser lanes and the floor-integrity check read; nothing is drawn from it.
 */
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { floorOf, floorY, FLOORS, type FloorIndex } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { keepsZ, type FloorView } from "./building/floorView";
import { mix } from "./sceneMaterials";
import { usePods, type Pod } from "./pods";
import { Batch, disposeAll, pieceAt, type Geometries } from "./building/batch";
import { BatchMeshes } from "./building/BatchMeshes";
import { LIFE } from "./life/lifeState";
import { newPodLight, podGlowMaterial, setPodRects, setPodTint, stepPodLight, type PodLight } from "./life/podGlow";

export const RUG_Y = 0.016;
const EDGE_Y = 0.03;
const CORNER_M = 0.6;
const EDGE_M = 0.045;
/**
 * A light lavender grey, a step darker than the stone once lit: a rug that still reads on pale stone, without the
 * near-black that made a team's colour look saturated against it (look-2 review: "over-saturated mats"; it was charcoal
 * #34302c). Cool, not warm: the dusk sun and the sunset strip warm whatever lies on the floor, and a warm base read rust
 * and olive in the overview (polish review), where the owner's bar has light lavender-grey mats (about 140,133,149 lit, some 19 levels under the floor).
 * final-look: #7c7890 → #817d8c, the same lightness a little greyer: with its team's tint it lay 20–27° from the processing
 * blue at saturation 0.1 (building/zones.test.ts "wears no status hue").
 */
export const RUG_BASE = "#817d8c";
/** How much of its team's colour a rug takes: a hint only; the rim and the banner say whose pod it is. */
export const RUG_TEAM_TINT = 0.03;
/** The rim's light: its team's colour, calmed (look-2: a neon rim at gain 1.35 in the full pod colour read as the saturated mats). */
export const RIM_GAIN = 0.85;
export const RIM_SATURATION = 0.55;

/** The rim's colour for a team colour: the same hue and lightness, its saturation cut to RIM_SATURATION (sRGB HSL). Pure. */
export function rimColor(hex: string): string {
  const c = new THREE.Color(hex);
  const hsl = { h: 0, s: 0, l: 0 };
  c.getHSL(hsl, THREE.SRGBColorSpace);
  return `#${c.setHSL(hsl.h, hsl.s * RIM_SATURATION, hsl.l, THREE.SRGBColorSpace).getHexString()}`;
}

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
    p.part("felt", mix(RUG_BASE, pod.color, RUG_TEAM_TINT), rug, [0, RUG_Y, 0]);
    p.part("glow", rimColor(pod.color), edge, [0, EDGE_Y, 0], [0, 0, 0], [1, 1, 1], RIM_GAIN);
    rug.dispose();
    edge.dispose();
  }
  return b.build();
}

function FloorPods({ floor, pods }: { floor: FloorIndex; pods: readonly Pod[] }) {
  const geometries = useMemo(() => podFloorGeometry(pods), [pods]);
  // The rugs are drawn as before; the rim is drawn here, with the heartbeat material.
  const { glow, rugs } = useMemo(() => { const { glow: rim, ...rest } = geometries; return { glow: rim, rugs: rest as Geometries }; }, [geometries]);
  useEffect(() => () => { if (glow) disposeAll({ glow }); }, [glow]);
  return (
    <group name={`pod-markers-${floor}`} position={[0, floorY(floor), 0]} userData={{ floor, level: "full" }}>
      <BatchMeshes name={`pod-markers-${floor}`} geometries={rugs} shadows={false} />
      {glow && <mesh name={`pod-markers-${floor}-glow`} geometry={glow} material={podGlowMaterial(floor)} />}
    </group>
  );
}

/** One empty group per pod on its floor: where its rug is, for the lanes and checks. */
function PodAnchor({ pod, shown }: { pod: Pod; shown: boolean }) {
  return (
    <group name={`pod-${pod.id}`} position={[0, pod.floorY, 0]} visible={shown} userData={{ floor: floorOf(pod.floorY), level: "full" }}>
      <object3D name="pod-rug" position={[pod.rect.x, RUG_Y, pod.rect.z]} userData={{ w: pod.rect.w, d: pod.rect.d }} />
    </group>
  );
}

export function PodMarkers({ view }: { view: FloorView }) {
  const pods = usePods();
  // The heartbeat (R-23): where each pod is, once; its tint every frame.
  useEffect(() => { setPodRects(pods.map((p) => ({ ...p.rect, floor: floorOf(p.floorY) }))); }, [pods]);
  const lights = useMemo<PodLight[]>(() => pods.map(() => newPodLight()), [pods]);
  useFrame((_, dt) => {
    const reduced = useStore.getState().reducedMotion;
    const frame = LIFE.pulses;
    pods.forEach((p, i) => {
      const l = lights[i];
      setPodTint(i, l.color, stepPodLight(l, frame?.groups[p.id] ?? null, dt, reduced));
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
