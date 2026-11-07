/**
 * Which floors the building draws, and how (Stage 6B). ONE rule read by every floor-aware part of
 * the scene (storeys, furniture, workstations, pods, contact shadows):
 *
 *   full   everything: furniture, people, screens, lights, team markers
 *   shell  slab, glazing, columns, stair and lift only (cheap): a floor one is not looking at
 *   hidden nothing
 *
 * The floor in focus is the walk store's `viewFloor` (walk mode, a floor picker), else the floor the
 * camera preset looks at (`PRESET_FLOOR`). With no floor in focus (the tower in section, isometric)
 * every floor is drawn in full, and the upper ones are cut back along `SECTION_Z`. Pure.
 */
import { useStore } from "@/engine/store";
import { useWalk, type ViewMode } from "@/engine/walkStore";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { PRESET_FLOOR, type CameraPreset } from "@/engine/presets";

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
}

const ALL_FULL: Readonly<Record<FloorIndex, FloorShow>> = { 0: "full", 1: "full", 2: "full" };

export function floorView({ viewFloor, mode, preset, intro }: FloorViewInput): FloorView {
  if (intro) return { focus: null, cut: false, show: ALL_FULL };
  const focus = viewFloor ?? (mode === "orbit" ? PRESET_FLOOR[preset] ?? null : null);
  if (focus === null) return { focus: null, cut: true, show: ALL_FULL };
  const show = {} as Record<FloorIndex, FloorShow>;
  for (const f of FLOORS) {
    // Walking, one looks up the atrium and sees the slabs above; from the orbit camera they are lifted off.
    show[f] = f === focus ? "full" : f > focus && mode === "orbit" ? "hidden" : "shell";
  }
  return { focus, cut: false, show };
}

let last: { key: string; view: FloorView } | null = null;

/** Memoised per input so React selectors get a stable object. */
export function floorViewOf(input: FloorViewInput): FloorView {
  const key = `${input.viewFloor}|${input.mode}|${input.preset}|${input.intro}`;
  if (last?.key !== key) last = { key, view: floorView(input) };
  return last.view;
}

/** The current floor view, re-rendering only when it changes. */
export function useFloorView(): FloorView {
  const viewFloor = useWalk((w) => w.viewFloor);
  const mode = useWalk((w) => w.mode);
  const preset = useStore((s) => s.camera.preset);
  const intro = useStore((s) => s.intro !== "done");
  return floorViewOf({ viewFloor, mode, preset, intro });
}

/** Same, outside React (per-frame code). */
export function currentFloorView(): FloorView {
  const w = useWalk.getState();
  const s = useStore.getState();
  return floorViewOf({ viewFloor: w.viewFloor, mode: w.mode, preset: s.camera.preset, intro: s.intro !== "done" });
}
