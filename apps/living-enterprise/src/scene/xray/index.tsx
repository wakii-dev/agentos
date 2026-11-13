/**
 * X-Ray in the 3D office (spec R-24, R-21; T-14). `SHARED_UNIFORMS.uXray` eases 0 ↔ 1 with `store.xray.on`:
 * the building's materials go to a dim cool grey (sceneMaterials.withXray), its glass thins out
 * (building/finishes.setGlassXray) and the ceiling lifts off (building/Storey.tsx); the people keep their own
 * colours. Each department's zone on a floor in full view lights up in the lens's colour (zoneTint.ts, one
 * mesh per floor: +1 draw call in the default view), and its value card (ui/xray/XrayLabels.tsx, DOM) is
 * placed over it every frame (labels.ts). Clicking a zone flies to the department (`focusDepartment`).
 * Values from engine/xray.ts on the one feed, read 4 times a second (the feed moves every frame, a colour
 * step does not need to). Writes `sceneDebug.xray` (dev) for e2e.
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame, type ThreeEvent } from "@react-three/fiber";
import type { DepartmentId } from "@/domain/types";
import { floorY, FLOORS, type FloorIndex } from "@/engine/levels";
import { selectFeed } from "@/engine/feed";
import { useStore } from "@/engine/store";
import { readXray, type XrayView } from "@/engine/xray";
import { floorOfDepartment } from "../floorplan";
import { setGlassXray } from "../building/finishes";
import { currentFloorView, isCut, useFloorView, type FloorView } from "../building/floorView";
import { SECTION_Z } from "../building/plan";
import { chromeDue, layoutPlates, type PlateInput, type Rect } from "../nameplateLayout";
import { sceneDebug } from "../sceneDebug";
import { SHARED_UNIFORMS, XRAY_NA_HEX, xrayScaleOf } from "../sharedUniforms";
import { obstacleRects, xrayLabels } from "./labels";
import { buildZoneTint, clipZone, paintZoneTint, zoneAt, type ZoneRect, type ZoneTint } from "./zoneTint";

const POLL_MS = 250;
/** Seconds to ease in or out (none with reduced motion). */
const EASE_PER_S = 6;
/** Over the zone's middle: the card's anchor, a little above the desks' tops. */
const LABEL_LIFT_M = 1.2;
/** Keep off the very edge of the screen. */
const EDGE_PX = 6;
/** A card pushed further than this from over its zone is hidden: it would name the wrong zone. */
const LABEL_MAX_SHIFT_PX = 160;
/** The floating UI, banners and tags the cards keep off, re-measured every CHROME_REFRESH_MS. */
let obstacles: { at: number; rects: Rect[] } = { at: Number.NEGATIVE_INFINITY, rects: [] };

/** The latest view the layer painted: the e2e and the labels' priority read it. */
const latest: { view: XrayView | null } = { view: null };

const TINT_MAT = new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false, toneMapped: false, opacity: 0, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });

function zonesOn(floor: FloorIndex, cut: boolean, departments: readonly { id: DepartmentId; zone: { x: number; z: number; w: number; d: number } }[]): ZoneRect[] {
  return departments
    .filter((d) => floorOfDepartment(d) === floor)
    .map((d) => clipZone({ id: d.id, ...d.zone }, cut ? SECTION_Z - 0.05 : null))
    .filter((z): z is ZoneRect => z !== null);
}

function paintOf(view: XrayView | null) {
  const scale = view ? xrayScaleOf(view.lens) : [];
  return (id: DepartmentId) => {
    const c = view?.cells[id];
    if (!c) return null;
    return c.step === null ? { hex: XRAY_NA_HEX, na: true } : { hex: scale[c.step], na: false };
  };
}

function FloorTint({ floor, view, tints }: { floor: FloorIndex; view: FloorView; tints: Map<FloorIndex, ZoneTint> }) {
  const departments = useStore((s) => s.departments);
  const cut = isCut(view, floor);
  const tint = useMemo(() => buildZoneTint(zonesOn(floor, cut, departments)), [floor, cut, departments]);
  useEffect(() => {
    tints.set(floor, tint);
    paintZoneTint(tint, paintOf(latest.view));
    return () => { tints.delete(floor); tint.geometry.dispose(); };
  }, [floor, tint, tints]);
  const ref = useRef<THREE.Group>(null);
  const shown = view.show[floor] === "full";
  useFrame(() => { if (ref.current) ref.current.visible = shown && SHARED_UNIFORMS.uXray.value > 0.01; });
  const pick = (e: ThreeEvent<MouseEvent>) => {
    if (!useStore.getState().xray.on) return;
    const id = zoneAt(tint.zones, e.point.x, e.point.z);
    if (!id) return;
    e.stopPropagation();
    useStore.getState().focusDepartment(id);
  };
  return (
    <group ref={ref} name={`xray-floor-${floor}`} position={[0, floorY(floor), 0]} visible={false} userData={{ floor, level: "full" }}>
      <mesh name={`xray-zones-${floor}`} geometry={tint.geometry} material={TINT_MAT} renderOrder={2} onClick={pick} />
    </group>
  );
}

const _v = new THREE.Vector3();

export function XrayLayer() {
  const view = useFloorView();
  const tints = useMemo(() => new Map<FloorIndex, ZoneTint>(), []);
  const polledAt = useRef(Number.NEGATIVE_INFINITY);
  useEffect(() => () => { SHARED_UNIFORMS.uXray.value = 0; setGlassXray(0); latest.view = null; }, []);
  useFrame(({ camera, size }, dt) => {
    const s = useStore.getState();
    const target = s.xray.on ? 1 : 0;
    const u = SHARED_UNIFORMS.uXray;
    if (u.value !== target) {
      const k = s.reducedMotion ? 1 : 1 - Math.exp(-dt * EASE_PER_S);
      u.value = Math.abs(target - u.value) < 0.01 ? target : u.value + (target - u.value) * k;
      setGlassXray(u.value);
      TINT_MAT.opacity = u.value;
    }
    const now = performance.now();
    if (s.xray.on && now - polledAt.current >= POLL_MS) {
      polledAt.current = now;
      const v = readXray(s, selectFeed(s), s.xray.lens, Date.now());
      latest.view = v;
      const paint = paintOf(v);
      for (const t of tints.values()) paintZoneTint(t, paint);
      if (import.meta.env.DEV) sceneDebug.xray = { on: true, lens: v.lens, values: Object.fromEntries(v.order.map((g) => [g, v.cells[g]?.value ?? null])) };
    } else if (!s.xray.on && sceneDebug.xray.on) {
      sceneDebug.xray = { on: false, lens: s.xray.lens, values: {} };
    }
    if (!s.xray.on || xrayLabels.size === 0) return;
    projectLabels(camera, size, s.departments, s.focusedDepartment);
  });
  return (
    <group name="xray">
      {FLOORS.map((f) => <FloorTint key={f} floor={f} view={view} tints={tints} />)}
    </group>
  );
}

/** Places every value card over its zone (DOM), with the name tags' solver: none on another, the floating UI, a banner or a tag. */
function projectLabels(camera: THREE.Camera, size: { width: number; height: number }, departments: readonly { id: DepartmentId; zone: { x: number; z: number } }[], focused: DepartmentId | null): void {
  const fv = currentFloorView();
  const now = performance.now();
  if (chromeDue(obstacles.at, now)) obstacles = { at: now, rects: obstacleRects(document) };
  const plates: (PlateInput & { priority: number })[] = [];
  for (const d of departments) {
    const el = xrayLabels.get(d.id);
    if (!el) continue;
    const f = floorOfDepartment(d);
    const zoneZ = isCut(fv, f) ? Math.min(d.zone.z, SECTION_Z - 2) : d.zone.z;
    if (fv.show[f] !== "full") continue;
    _v.set(d.zone.x, floorY(f) + LABEL_LIFT_M, zoneZ).project(camera);
    if (_v.z > 1 || _v.z < -1) continue;
    const x = (_v.x * 0.5 + 0.5) * size.width;
    const y = (0.5 - _v.y * 0.5) * size.height;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    const step = latest.view?.cells[d.id]?.step;
    plates.push({ id: d.id, rect: { l: x - w / 2, r: x + w / 2, t: y - h / 2, b: y + h / 2 }, active: true, priority: d.id === focused ? 10 : step ?? -1 });
  }
  // Strongest value first: it keeps its spot over its zone; the rest give way, or hide if they would stray.
  plates.sort((a, b) => b.priority - a.priority || (a.id < b.id ? -1 : 1));
  const placed = layoutPlates(plates, obstacles.rects, { l: EDGE_PX, t: EDGE_PX, r: size.width - EDGE_PX, b: size.height - EDGE_PX }, LABEL_MAX_SHIFT_PX, true);
  for (const [id, el] of xrayLabels) {
    const p = placed.get(id);
    if (!p) { if (el.style.visibility !== "hidden") el.style.visibility = "hidden"; el.dataset.placed = "false"; continue; }
    el.style.transform = `translate(${Math.round(p.l)}px, ${Math.round(p.t)}px)`;
    el.style.visibility = "visible";
    el.dataset.placed = "true";
  }
}
