/**
 * DEV-only window of the office's life (e2e/office-life.spec.ts): who is away from their desk right now, where and doing
 * what, and the most ever away per floor over the mission. Written by OfficeLifeLayer, read by Playwright as
 * `window.__le_officeLife`. Nothing here exists in a production build.
 */
export interface OfficeLifeAway {
  id: string;
  floor: number;
  /** What the outing is for: "seat" | "stand" | "coffee" | "chat" | "display". */
  purpose: string;
  /** The zone it keeps occupied, if any (building/zones.ts id). */
  zoneId: string | null;
  /** Where the pose puts them now (plan metres) and what they do. */
  x: number;
  z: number;
  activity: string;
  /** Walking, or getting up or sitting down: not settled anywhere. */
  moving: boolean;
}

export interface OfficeLifeDebug {
  /** "demo" with a plan, or why there is none ("live", "reduced-motion", "quiet"). */
  state: string;
  missionId: string | null;
  tMs: number;
  away: OfficeLifeAway[];
  /** Floors planned so far, and the most away at once over the mission on each. */
  planned: number[];
  maxAway: Record<number, number>;
  frame: number;
}

export const officeLifeDebug: OfficeLifeDebug = { state: "none", missionId: null, tMs: 0, away: [], planned: [], maxAway: {}, frame: 0 };

declare global {
  interface Window {
    /** Dev-only handle: office life for the browser lane. */
    __le_officeLife?: OfficeLifeDebug;
  }
}

if (import.meta.env.DEV && typeof window !== "undefined") window.__le_officeLife = officeLifeDebug;
