/**
 * DEV-only window of what the living office is doing, for the browser lane (e2e/life.spec.ts). Written by the scene
 * (LifeLayer, LobbyVisitors), read by Playwright as `window.__le_life`. The desk screens are in `window.__le_scene.screens`
 * (scene/sceneDebug.ts); everything else of this feature is here. Nothing here exists in a production build.
 */
import type { DayPhase } from "@/engine/daylight";
import type { PulseStatus } from "@/domain/types";

export interface LifeDebug {
  /** The hour the sky stands at (Vietnam time) after easing, and the hour it is heading for. */
  hour: number;
  targetHour: number;
  phase: DayPhase;
  /** Bumped each time the look changes. */
  lookVersion: number;
  /** The sun's strength and the share of lit windows at the look being drawn. */
  sunIntensity: number;
  litWindows: number;
  /** 1 lively … 0.45 quiet. */
  calm: number;
  quiet: boolean;
  /** The company's heartbeat as read, and each group's status by id. */
  company: { status: PulseStatus; bpm: number; perMinute: number | null } | null;
  groups: Record<string, PulseStatus>;
  /** The light on the pods and on the crown: `SHARED_UNIFORMS.uPulse` (0..1). */
  uPulse: number;
  /** Visitors drawn in the lobby now. */
  lobby: { visitors: number };
  /** Frames the layer has run: a lane can tell "nothing changed" from "nothing ran". */
  frame: number;
}

export const lifeDebug: LifeDebug = {
  hour: 17.5, targetHour: 17.5, phase: "dusk", lookVersion: 0, sunIntensity: 0, litWindows: 0, calm: 1, quiet: false,
  company: null, groups: {}, uPulse: 0, lobby: { visitors: 0 }, frame: 0,
};

declare global {
  interface Window {
    /** Dev-only handle: the living office's state for the browser lane. */
    __le_life?: LifeDebug;
  }
}

if (import.meta.env.DEV && typeof window !== "undefined") window.__le_life = lifeDebug;
