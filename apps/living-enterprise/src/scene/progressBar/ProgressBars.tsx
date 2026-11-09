/**
 * The progress bars over digital workers at work (progressBar.ts for the rules, progressBarMaterial.ts for the look):
 * one instanced draw call per floor drawn in full, its instances the floor's digital workers in order
 * (`userData.ids`), each group tagged with its floor (building/floorIntegrity.ts). No DOM per figure. A floor with no
 * bar lit this frame costs no draw call.
 *
 * A bar shows over its owner's live head (liveAnchor; in plan, the head the figure draws: drawnHead.ts) and always
 * faces the camera. It hides with the figure: on a floor not drawn in full or cut away with the section, under a slab
 * from a camera inside another storey, behind its own monitor seen across the desk, or behind a column or a plant
 * (sightline.headHidden, unless the visitor or the story is on them). It never overlaps another bar or any name tag
 * (progressBar.pickBars, underTag), and steps aside while its owner speaks: the bubble sits where it would. It fades
 * in and out (life/calmLight, τ LIGHT_TAU_S), never in one frame, reduced motion included (a fade is not motion).
 *
 * Who is hidden behind something is listed for the browser lanes (`sceneDebug.hidden`), and in DEV the bars as drawn,
 * in stage px (`barsOnScreen`, also on the layer's group as `userData.onScreen`, which a lane reads from the scene).
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { Worker } from "@/domain/types";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { selectMission, selectWorkerState, useStore } from "@/engine/store";
import { currentFloorView, useFloorView } from "../building/floorView";
import { cameraPixel } from "../figureShaderLed";
import { followFocus } from "../followFocus";
import { floorHidden, liveAnchor, markerExempt, personFloor } from "../liveAnchor";
import { MARKER_MAX_OFFSET_M } from "../markerRules";
import { speechOf } from "../packets/speech";
import { cards } from "../Nameplate";
import type { Rect } from "../nameplateLayout";
import { isHuman, usePeople } from "../people";
import { sceneDebug } from "../sceneDebug";
import { headHidden } from "../sightline";
import { inStream } from "../streams";
import { easeLight } from "../life/calmLight";
import { stepSpans, type Spans } from "../automation/station";
import { HEAD_TOP_M, barFill, barRect, barSize, barWanted, behindOwnMonitor, behindSlab, pickBars, underTag, type BarCandidate, type BarTier } from "./progressBar";
import { BAR_SHARED, progressBarGeometry, progressBarMaterial } from "./progressBarMaterial";
import { drawnHeadXZ } from "./drawnHead";

const EMPTY: Spans = new Map();
/** Off screen by more than this (NDC), a bar takes no place among the few drawn. */
const ON_SCREEN = 1.05;

/** One digital worker's bar as drawn: its level (eased), the share it shows (null: the sweep), its own sweep phase. */
interface Slot { level: number; fill: number | null; phase: number }

/**
 * DEV: the bars drawn this frame, for e2e/scene.spec.ts: stage px (rect, and `headTop`, the top of the owner's head),
 * device px (height); `wanted`: picked this frame (a bar not wanted is fading out).
 */
export interface BarOnScreen { id: string; floor: FloorIndex; level: number; wanted: boolean; fill: number | null; l: number; t: number; r: number; b: number; hDevicePx: number; headTop: number }
export const barsOnScreen: { bars: BarOnScreen[]; frame: number } = { bars: [], frame: 0 };

const _pos = new THREE.Vector3();
const _h = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _s = new THREE.Vector3();
const _m = new THREE.Matrix4();
const _v = new THREE.Vector3();
const _right = new THREE.Vector3();
const _up = new THREE.Vector3();
const HIDDEN: string[] = [];
const TAGS: Rect[] = [];

/**
 * The name tags on the stage now (CSS px, the canvas's frame), as the projector placed them last frame: a bar steps
 * aside for them (progressBar.underTag). Only the cards shown; nothing is read while no bar could be drawn.
 */
function tagRects(canvas: HTMLElement): Rect[] {
  TAGS.length = 0;
  const o = canvas.getBoundingClientRect();
  for (const el of cards.values()) {
    if (el.style.visibility !== "visible") continue;
    const r = el.getBoundingClientRect();
    TAGS.push({ l: r.left - o.left, t: r.top - o.top, r: r.right - o.left, b: r.bottom - o.top });
  }
  return TAGS;
}

const phaseOf = (id: string) => (id.split("").reduce((a, c) => a + c.charCodeAt(0), 0) % 97) / 97;

export function ProgressBars() {
  const people = usePeople();
  const view = useFloorView();
  const byFloor = useMemo(() => {
    const digital = people.filter((p): p is Worker => !isHuman(p));
    return FLOORS.map((f) => digital.filter((w) => personFloor(w).floor === f));
  }, [people]);
  const slots = useMemo(() => byFloor.map((list) => list.map((w): Slot => ({ level: 0, fill: null, phase: phaseOf(w.id) }))), [byFloor]);
  const geometries = useMemo(() => byFloor.map((list) => progressBarGeometry(list.length)), [byFloor]);
  useEffect(() => () => { for (const g of geometries) g.dispose(); }, [geometries]);
  const meshes = useRef<(THREE.InstancedMesh | null)[]>([]);
  useEffect(() => () => { sceneDebug.hidden = []; barsOnScreen.bars = []; }, []);

  useFrame(({ camera, clock, gl, scene, size, viewport }, dt) => {
    const s = useStore.getState();
    BAR_SHARED.uTime.value = clock.elapsedTime;
    BAR_SHARED.uStill.value = s.reducedMotion ? 1 : 0;
    const fv = currentFloorView();
    const cam: [number, number, number] = [camera.position.x, camera.position.y, camera.position.z];
    const px = cameraPixel(camera, size.height * viewport.dpr);
    const spans = s.mode === "demo" ? stepSpans(selectMission(s)) : EMPTY;
    camera.updateMatrixWorld();
    const now = performance.now();
    HIDDEN.length = 0;
    // Pass 1: who could have a bar, from every floor in full view, and where each one would be.
    const cands: BarCandidate[] = [];
    let tags: Rect[] | null = null;
    const at: ({ x: number; y: number; z: number; w: number; h: number; lift: number; alpha: number; fill: number | null } | null)[][] = FLOORS.map(() => []);
    for (const f of FLOORS) {
      if (!meshes.current[f]) continue;
      byFloor[f].forEach((w, i) => {
        if (floorHidden(w, fv)) { at[f].push(null); return; }
        const a = liveAnchor(s, w);
        const streamed = inStream(s, w.id);
        const concealed = !markerExempt(s, w.id, a.pose, streamed, followFocus.id) && headHidden(cam, a.head);
        if (concealed) HIDDEN.push(w.id);
        _pos.set(a.head[0], a.head[1], a.head[2]);
        // Over the head the figure draws (it leans and turns), at the anchor's height; the anchor stays the authority
        // on where the person is: a drawn head further than a marker may stray from it (a figure not yet re-posed) is not used.
        if (drawnHeadXZ(scene, w.id, _h, now) && Math.hypot(_h.x - a.head[0], _h.z - a.head[2]) <= MARKER_MAX_OFFSET_M) { _pos.x = _h.x; _pos.z = _h.z; }
        const dist = camera.position.distanceTo(_pos);
        const mppCss = (px.pxPerDepth * dist + px.pxFlat) * viewport.dpr;
        const bar = barSize(mppCss, viewport.dpr);
        _pos.y += bar.lift;
        const fill = barFill(s.mode, spans, w.id, s.tMs);
        at[f].push({ x: _pos.x, y: _pos.y, z: _pos.z, ...bar, fill });
        if (concealed || bar.alpha <= 0 || behindSlab(cam, f) || !barWanted(w, selectWorkerState(s, w.id)) || speechOf(s, w.id, a.pose) !== null) return;
        if ((a.pose?.activity ?? "desk") === "desk" && behindOwnMonitor(cam, a.head, w.workstation)) return;
        _v.copy(_pos).project(camera);
        if (_v.z > 1 || Math.abs(_v.x) > ON_SCREEN || Math.abs(_v.y) > ON_SCREEN) return;
        tags ??= tagRects(gl.domElement);
        const rect = barRect((_v.x * 0.5 + 0.5) * size.width, (0.5 - _v.y * 0.5) * size.height, bar, mppCss);
        if (underTag(rect, tags)) return;
        const focus = w.id === s.hoveredWorkerId || w.id === s.selectedWorkerId || w.id === followFocus.id;
        const tier: BarTier = focus ? 0 : fill !== null || streamed ? 1 : 2;
        cands.push({ id: w.id, tier, dist, up: slots[f][i].level > 0.5, rect });
      });
    }
    sceneDebug.hidden = HIDDEN;
    const chosen = pickBars(cands);
    // Pass 2: ease each bar toward shown or not, and write the instances.
    const debug: BarOnScreen[] = [];
    if (import.meta.env.DEV) { _right.setFromMatrixColumn(camera.matrixWorld, 0); _up.setFromMatrixColumn(camera.matrixWorld, 1); }
    for (const f of FLOORS) {
      const mesh = meshes.current[f];
      if (!mesh) continue;
      const iBar = mesh.geometry.getAttribute("iBar") as THREE.InstancedBufferAttribute;
      let any = false;
      byFloor[f].forEach((w, i) => {
        const slot = slots[f][i];
        const p = at[f][i];
        const wanted = p !== null && chosen.has(w.id);
        slot.level = easeLight(slot.level, wanted ? 1 : 0, dt, false);
        // While it fades out, it keeps the share it last showed (or the sweep, if it had none).
        if (wanted) slot.fill = p.fill;
        const level = p ? slot.level * p.alpha : 0;
        const lit = level > 0.002;
        // Parked where its owner sits when dark, so even an unlit instance stays on its floor.
        const head = p ?? { x: w.workstation.position[0], y: personFloor(w).floorY + 1.5, z: w.workstation.position[2], w: 0, h: 0, lift: 0 };
        _m.compose(_pos.set(head.x, head.y, head.z), _q, lit ? _s.set(head.w, head.h, 1) : _s.set(0, 0, 0));
        mesh.setMatrixAt(i, _m);
        iBar.setXYZ(i, slot.fill ?? -1, lit ? level : 0, slot.phase);
        if (!lit) return;
        any = true;
        if (import.meta.env.DEV) debug.push(screenRect({ id: w.id, floor: f, level, wanted, fill: slot.fill }, head, camera, size, viewport.dpr));
      });
      mesh.instanceMatrix.needsUpdate = true;
      iBar.needsUpdate = true;
      mesh.visible = any;
    }
    if (import.meta.env.DEV) { barsOnScreen.bars = debug; barsOnScreen.frame++; }
  });

  return (
    <group name="progress-bars" userData={{ onScreen: barsOnScreen }}>
      {FLOORS.map((f) => (view.show[f] === "full" && byFloor[f].length > 0 ? (
        <group key={f} name={`progress-bars-floor-${f}`} userData={{ floor: f, ids: byFloor[f].map((w) => w.id) }}>
          <instancedMesh
            ref={(m) => { meshes.current[f] = m; }}
            name="progress-bar"
            args={[geometries[f], progressBarMaterial(), Math.max(1, byFloor[f].length)]}
            count={byFloor[f].length}
            visible={false}
            frustumCulled={false}
            renderOrder={6}
          />
        </group>
      ) : null))}
    </group>
  );
}

/** DEV: a drawn bar's rectangle on the stage (CSS px), from its corners as the camera sees them, and its owner's head top. */
function screenRect(bar: Pick<BarOnScreen, "id" | "floor" | "level" | "wanted" | "fill">, p: { x: number; y: number; z: number; w: number; h: number; lift: number }, camera: THREE.Camera, size: { width: number; height: number }, dpr: number): BarOnScreen {
  const xs: number[] = [];
  const ys: number[] = [];
  for (const [sx, sy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
    _v.set(p.x, p.y, p.z).addScaledVector(_right, (sx * p.w) / 2).addScaledVector(_up, (sy * p.h) / 2).project(camera);
    xs.push((_v.x * 0.5 + 0.5) * size.width);
    ys.push((0.5 - _v.y * 0.5) * size.height);
  }
  const t = Math.min(...ys);
  const b = Math.max(...ys);
  _v.set(p.x, p.y - p.lift + HEAD_TOP_M, p.z).project(camera);
  return { ...bar, l: Math.min(...xs), r: Math.max(...xs), t, b, hDevicePx: (b - t) * dpr, headTop: (0.5 - _v.y * 0.5) * size.height };
}
