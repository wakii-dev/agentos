/**
 * Which floors the building draws, and how (Stage 6B). ONE rule read by every floor-aware part of
 * the scene (storeys, furniture, workstations, pods, contact shadows):
 *
 *   full   everything: furniture, people, screens, lights, team markers, the ceiling
 *   shell  slab, glazing, columns, stair and lift only (cheap): a floor below the one in view
 *   hidden nothing: every floor above the one in view
 *
 * The floor in focus is the walk store's `viewFloor` (walk mode, a floor picker), else the floor the
 * camera request names (a focused department's, floorplan.floorOfDepartment), else the floor the
 * camera preset looks at (`PRESET_FLOOR`). With no floor in focus (the tower in section, isometric)
 * every floor is drawn in full, and the upper ones are cut back along `SECTION_Z`. Pure.
 */
import { useStore } from "@/engine/store";
import { useWalk, type ViewMode } from "@/engine/walkStore";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { PRESET_FLOOR, type CameraPreset } from "@/engine/presets";
import { floorOfDepartment } from "../floorplan";
import type { DepartmentId } from "@/domain/types";
import { SECTION_Z } from "./plan";

export type FloorShow = "full" | "shell" | "hidden";

export interface FloorView {
  /** Floor in focus; null = the whole tower. */
  focus: FloorIndex | null;
  /** Upper floors cut back along the section line (the tower in section). */
  cut: boolean;
  show: Readonly<Record<FloorIndex, FloorShow>>;
}

export interface FloorViewInput {
  viewFloor: FloorIndex | null;
  mode: ViewMode;
  preset: CameraPreset;
  /** The cinematic intro is still running: the tower is seen whole from outside, uncut. */
  intro: boolean;
  /** The department the camera is framing (store camera.department): its floor is the one in view. */
  department?: DepartmentId | null;
}

const ALL_FULL: Readonly<Record<FloorIndex, FloorShow>> = { 0: "full", 1: "full", 2: "full" };

export function floorView({ viewFloor, mode, preset, intro, department = null }: FloorViewInput): FloorView {
  if (intro) return { focus: null, cut: false, show: ALL_FULL };
  // A focused department upstairs must not be framed under the floors above it (ASK handoff R3-2).
  const requested = department ? floorOfDepartment({ id: department }) : null;
  const focus = viewFloor ?? (mode === "orbit" ? requested ?? PRESET_FLOOR[preset] ?? null : null);
  if (focus === null) return { focus: null, cut: true, show: ALL_FULL };
  const show = {} as Record<FloorIndex, FloorShow>;
  for (const f of FLOORS) {
    // Above the floor in focus: nothing, in either mode. From the orbit camera the floors above are
    // lifted off; walking, the floor's own ceiling closes the view (its atrium opening is capped by a
    // skylight), so no slab undersides hang over the sky (Stage 6B walk captures). Below: the shell,
    // seen down the atrium.
    show[f] = f === focus ? "full" : f > focus ? "hidden" : "shell";
  }
  return { focus, cut: false, show };
}

/** Is `floor` cut back along the section line in this view (the tower in section; never the ground floor)? */
export function isCut(view: FloorView, floor: FloorIndex): boolean {
  return view.cut && floor > 0;
}

/** Is a plan point at depth `z` drawn on `floor`? A cut floor keeps only what stands behind the section line. */
export function keepsZ(view: FloorView, floor: FloorIndex, z: number): boolean {
  return !isCut(view, floor) || z < SECTION_Z;
}

let last: { key: string; view: FloorView } | null = null;

/** Memoised per input so React selectors get a stable object. */
export function floorViewOf(input: FloorViewInput): FloorView {
  const key = `${input.viewFloor}|${input.mode}|${input.preset}|${input.intro}|${input.department ?? ""}`;
  if (last?.key !== key) last = { key, view: floorView(input) };
  return last.view;
}

/** The current floor view, re-rendering only when it changes. */
export function useFloorView(): FloorView {
  const viewFloor = useWalk((w) => w.viewFloor);
  const mode = useWalk((w) => w.mode);
  const preset = useStore((s) => s.camera.preset);
  const intro = useStore((s) => s.intro !== "done");
  const department = useStore((s) => s.camera.department ?? null);
  return floorViewOf({ viewFloor, mode, preset, intro, department });
}

/** Same, outside React (per-frame code). */
export function currentFloorView(): FloorView {
  const w = useWalk.getState();
  const s = useStore.getState();
  return floorViewOf({ viewFloor: w.viewFloor, mode: w.mode, preset: s.camera.preset, intro: s.intro !== "done", department: s.camera.department ?? null });
}
