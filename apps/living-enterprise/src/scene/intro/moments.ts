/**
 * The office at a moment of the mission, for planning the tour ahead of time: the store's state with the
 * mission projected at that mission time (engine/projection.ts, the same projection the store runs, so a
 * shot placed for a moment frames what the store will show then), the intro's lens, and what the camera
 * must stay clear of at that moment (clearance.ts, with each person where liveAnchor puts them).
 */
import type { Mission } from "@/domain/types";
import { projectMission } from "@/engine/projection";
import type { FloorIndex } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import type { Lens } from "../cameraShots";
import { liveAnchor } from "../liveAnchor";
import { peopleOf } from "../people";
import { furnitureOf, type ClearanceWorld, type PersonAt } from "./clearance";

/** The letterbox bars' share of the height, top and bottom (ui/IntroOverlay.tsx draws them). */
export const LETTERBOX = 0.1;

/** The intro's lens: no chrome, only the letterbox bars; heads keep inside the picture between them. */
export function tourLens(width: number, height: number, fovDeg: number): Lens {
  const bar = height * LETTERBOX;
  return { fovDeg, width, height, shiftPx: 0, safe: { l: width * 0.06, t: bar + 6, r: width * 0.94, b: height - bar - 6 } };
}

/** The store's state as it will be at mission time `tMs` of `m`, playing. */
export function stateAt(s: AppState, m: Mission, tMs: number): AppState {
  const t = Math.max(0, Math.min(m.durationMs, tMs));
  return { ...s, missionId: m.id, tMs: t, playback: "running", snapshot: projectMission(m, peopleOf(s), t, { ambient: s.mode === "demo" }) };
}

const furnitureMemo = new WeakMap<object, Pick<ClearanceWorld, "low" | "tall">>();

/** What the camera must keep clear of with the office in state `s`. */
export function worldOf(s: AppState): ClearanceWorld {
  const people = peopleOf(s);
  let furniture = furnitureMemo.get(people);
  if (!furniture) { furniture = furnitureOf(people, s.departments); furnitureMemo.set(people, furniture); }
  const byFloor = new Map<FloorIndex, PersonAt[]>();
  for (const p of people) {
    const a = liveAnchor(s, p);
    const list = byFloor.get(a.floor) ?? [];
    list.push({ head: a.head, feet: a.feet, floor: a.floor });
    byFloor.set(a.floor, list);
  }
  return { ...furniture, people: (f) => byFloor.get(f) ?? [] };
}
