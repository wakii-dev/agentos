/**
 * How the visitor looks at the building: the orbit camera (presets, follow-workflow) or walk mode,
 * first person, as an employee walking round the company (owner, 2026-11-07). Kept apart from the
 * main store so walk mode can grow without touching it. `viewFloor` lets the building hide the
 * floors above the one being looked at (a cut-away), in either mode.
 *
 * Walk mode (Stage 6, walk slice): the UI writes intents (enter, exit, floor, walk to, act); the walk
 * rig (src/scene/walk/WalkRig.tsx) is the only one that moves the camera and reports back what it is
 * doing (`phase`, `floor`, `activity`, `prompt`). Requests carry a `seq` so the rig applies each once.
 */
import { create } from "zustand";
import type { FloorIndex } from "./levels";

export type ViewMode = "orbit" | "walk";

/** idle = orbit camera; entering/exiting = the fly between the orbit pose and the walker's eyes. */
export type WalkPhase = "idle" | "entering" | "walking" | "exiting";

/** What the walker is doing: on their own feet, auto-walking, in the lift, looking at a screen, following a packet. */
export type WalkActivity = "free" | "auto" | "lift" | "screen" | "packet";

export type WalkAction = "talk" | "screen" | "follow";

/** The colleague under the reticle and what one can do with them. */
export interface WalkPrompt {
  id: string;
  /** F: look at their monitor (someone at a desk). */
  screen: boolean;
  /** G: a work packet is leaving them right now. */
  follow: boolean;
}

type RequestBody =
  | { kind: "floor"; floor: FloorIndex }
  | { kind: "walkTo"; id: string }
  | { kind: "action"; action: WalkAction }
  | { kind: "stop" };

export type WalkRequest = RequestBody & { seq: number };

export interface WalkState {
  mode: ViewMode;
  /** Floor in focus; null = the whole building. In walk mode it is the visitor's floor. */
  viewFloor: FloorIndex | null;
  phase: WalkPhase;
  /** The walker's floor (meaningful while phase !== "idle"). */
  floor: FloorIndex;
  activity: WalkActivity;
  /** Where the lift is taking the walker (activity "lift"), else null; `floor` stays the floor left until arrival. */
  rideTo: FloorIndex | null;
  prompt: WalkPrompt | null;
  /** Who the screen view or the followed packet is about (caption in the UI). */
  focusId: string | null;
  /** Pointer lock is on (mouse look): the UI shows "Esc Ä‘á»ƒ tháº£ chuá»™t". */
  pointerLocked: boolean;
  request: WalkRequest | null;
  setMode(mode: ViewMode): void;
  setViewFloor(floor: FloorIndex | null): void;
  /** Start walking: fly down to the floor in `viewFloor` (else the ground floor). No-op unless idle. */
  enter(floor?: FloorIndex): void;
  /** Fly back out to the executive overview. */
  exit(): void;
  /** Rig only: the fly-out landed. */
  finishExit(): void;
  /** Rig only: the fly-in landed. */
  finishEnter(): void;
  goToFloor(floor: FloorIndex): void;
  walkTo(id: string): void;
  act(action: WalkAction): void;
  stop(): void;
  /** Rig only: report. `viewFloor` is the storey the camera is in (else it follows `floor`). */
  report(patch: Partial<Pick<WalkState, "floor" | "viewFloor" | "activity" | "rideTo" | "prompt" | "focusId" | "pointerLocked">>): void;
}

let seq = 0;
const req = (body: RequestBody): WalkRequest => ({ ...body, seq: ++seq });

export const useWalk = create<WalkState>()((set, get) => ({
  mode: "orbit",
  viewFloor: null,
  phase: "idle",
  floor: 0,
  activity: "free",
  rideTo: null,
  prompt: null,
  focusId: null,
  pointerLocked: false,
  request: null,
  setMode: (mode) => set({ mode }),
  setViewFloor: (viewFloor) => set({ viewFloor }),
  enter: (floor) => {
    if (get().phase !== "idle") return;
    const f = floor ?? get().viewFloor ?? 0;
    set({ phase: "entering", mode: "walk", floor: f, viewFloor: f, activity: "free", rideTo: null, prompt: null, focusId: null, request: null });
  },
  exit: () => {
    const p = get().phase;
    if (p === "idle" || p === "exiting") return;
    set({ phase: "exiting", prompt: null, focusId: null, activity: "free" });
  },
  finishExit: () => set({ phase: "idle", mode: "orbit", viewFloor: null, prompt: null, focusId: null, activity: "free", rideTo: null, pointerLocked: false, request: null }),
  finishEnter: () => { if (get().phase === "entering") set({ phase: "walking" }); },
  goToFloor: (floor) => set({ request: req({ kind: "floor", floor }) }),
  walkTo: (id) => {
    if (get().phase === "idle") get().enter();
    set({ request: req({ kind: "walkTo", id }) });
  },
  act: (action) => set({ request: req({ kind: "action", action }) }),
  stop: () => set({ request: req({ kind: "stop" }) }),
  report: (patch) => {
    const s = get();
    const next: Partial<WalkState> = {};
    for (const [k, v] of Object.entries(patch) as [keyof typeof patch, unknown][]) {
      if (k === "prompt" ? !samePrompt(s.prompt, v as WalkPrompt | null) : s[k] !== v) (next as Record<string, unknown>)[k] = v;
    }
    if ("floor" in next && !("viewFloor" in patch) && s.phase !== "idle") next.viewFloor = next.floor;
    if (s.phase === "idle") delete next.viewFloor;
    if (Object.keys(next).length) set(next);
  },
}));

function samePrompt(a: WalkPrompt | null, b: WalkPrompt | null): boolean {
  if (!a || !b) return a === b;
  return a.id === b.id && a.screen === b.screen && a.follow === b.follow;
}
