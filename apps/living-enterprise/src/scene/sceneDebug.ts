/**
 * DEV-only window of what the scene is doing, for the browser lanes (e2e/scene.spec.ts) to assert
 * on: how many streams are drawn, what the camera is on, where it looks. Written each frame by the
 * scene, read by Playwright. Nothing here exists in a production build.
 */
import type { XrayLens } from "@/domain/types";

export interface SceneDebug {
  /** Handoff streams drawn this frame. */
  streams: number;
  /** Live links in the snapshot, drawn or not. */
  activeLinks: number;
  /** Where along its arc (0 sender … 1 receiver) the newest travelling stream's head is; null when none is in flight. */
  streamHead: number | null;
  /** The camera preset the rig is honouring. */
  preset: string;
  /** Whether the rig is following the work (follow-workflow). */
  following: boolean;
  /** The shot the follow rig is on, e.g. "worker|w_x", "handoff|a|b", "approval|w|h", "done". */
  shot: string | null;
  /** The person the follow beat is about (ground marker + bright tag), null when not following. */
  subject: string | null;
  target: [number, number, number];
  position: [number, number, number];
  /** People whose head a column or a plant hides from the camera this frame: their markers are not drawn. */
  hidden: string[];
  /** Screen position (stage px) of each person's head anchor, as the name tags project it. */
  heads: Record<string, [number, number]>;
  /** Frames rendered since the rig mounted: a lane can tell "the camera has not moved" from "no frame has been drawn". */
  frame: number;
  /** Mission-time encounters seen (by key) during the current mission, with their kind. */
  seen: Record<string, string>;
  /** True once the scene's telemetry is mounted and tallying; the lane waits for this. */
  ready: boolean;
  // ── Round 3 slots (spec T-8). Null / empty until the owning agent writes them. ──
  /** Renderer counts of the last frame (R-30, perf agent T-10 writes from gl.info.render). */
  render: SceneRenderStats | null;
  /** Desk screen level per worker id, 0 dark … 1 bright (R-22, life agent T-15). */
  screens: Record<string, number>;
  /** X-Ray as drawn (R-24, xray agent T-14): on, the lens, and the value per department (null = N/A). */
  xray: { on: boolean; lens: XrayLens; values: Record<string, number | null> };
  /** Parallel Universe split as drawn (R-26, forecast agent T-16): extra desks and people drawn by instancing. */
  split: { on: boolean; extraDesks: number; extraPeople: number };
}

export interface SceneRenderStats {
  calls: number;
  triangles: number;
  /** Frame number the counts were read at. */
  frame: number;
}

export const sceneDebug: SceneDebug = {
  streams: 0, activeLinks: 0, streamHead: null, preset: "executive-overview", following: false, shot: null, subject: null,
  target: [0, 0, 0], position: [0, 0, 0], hidden: [], heads: {}, frame: 0, seen: {}, ready: false,
  render: null, screens: {}, xray: { on: false, lens: "wip", values: {} }, split: { on: false, extraDesks: 0, extraPeople: 0 },
};

declare global {
  interface Window {
    /** Dev-only handle: scene state for the browser lane. */
    __le_scene?: SceneDebug;
  }
}

if (import.meta.env.DEV && typeof window !== "undefined") window.__le_scene = sceneDebug;
