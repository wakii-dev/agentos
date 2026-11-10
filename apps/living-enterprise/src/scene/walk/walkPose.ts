/**
 * Where the walker is this frame, for the mini-map (src/ui/walk/MiniMap.tsx) and, in DEV, the browser
 * lane (`window.__le_walk`, e2e/walk.spec.ts). Written by the walk rig every frame; module state, not a
 * store field, because it changes per frame and the map reads it in its own animation frame.
 */
import { useWalk } from "@/engine/walkStore";
import type { Offset } from "./interact";
export interface WalkPoseDebug {
  phase: string;
  activity: string;
  floor: number;
  /** Camera position (eye), world metres. */
  position: [number, number, number];
  /** Walker's plan position and heading (+yaw = left; forward = (sin yaw, cos yaw)). */
  x: number;
  z: number;
  yaw: number;
  pitch: number;
  speed: number;
  /** The walker stands inside an obstacle (should never be true). */
  inObstacle: boolean;
  /** Obstacles on the walker's floor (0 = the building has not registered its walkable). */
  obstacles: number;
  prompt: string | null;
  /** DEV: the colleague the last auto-walk went to, and the nearest heads against the reticle. */
  arrivedAt: string | null;
  near: Offset[];
  frames: number;
}

export const walkPose: WalkPoseDebug = {
  phase: "idle", activity: "free", floor: 0, position: [0, 0, 0], x: 0, z: 0, yaw: 0, pitch: 0, speed: 0,
  inObstacle: false, obstacles: 0, prompt: null, arrivedAt: null, near: [], frames: 0,
};

declare global {
  interface Window {
    /** Dev-only handle: walk mode state for the browser lane. */
    __le_walk?: WalkPoseDebug;
    /** Dev-only handle: the walk store, for probes and captures. */
    __le_walkStore?: typeof useWalk;
  }
}

if (import.meta.env.DEV && typeof window !== "undefined") { window.__le_walk = walkPose; window.__le_walkStore = useWalk; }
