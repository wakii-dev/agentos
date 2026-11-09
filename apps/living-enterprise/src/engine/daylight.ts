/**
 * Time of day (spec R-22): the look of the sky, the sun and the city as a pure function of the hour.
 *
 *   daylight(hour) → DayLook    four landmarks, morning · noon · dusk · night, eased between them
 *   dayPhase(hour) → "morning" | "noon" | "dusk" | "night"
 *   hourOfFeed(feed, wallMs)    Demo: the script's clock · Live: the wall clock, both in Vietnam time (Asia/Ho_Chi_Minh)
 *
 * Marks (hour of day, Vietnam time):
 *   night   00:00 – 04:30 and 20:00 – 24:00      dark blue sky, moon-cool light, many windows lit
 *   morning 08:00                                 cool bright sky, long low light
 *   noon    12:00                                 blue sky, white high sun, few windows lit
 *   dusk    16:00 – 18:00 (held)                  the office's own look since Stage 6B: peach to violet sky, warm low sun
 *   between two marks the look eases (smoothstep), and wraps through midnight.
 *
 * Only colours and intensities of what is already in the scene change: no light is added (R-22: +0 draw calls).
 * The dusk row is today's fixed look; scene/life/dayLook.test.ts keeps it equal to the constants it replaces
 * (Lighting RIG, the sky shader, the fog), so the hero view at 16:30 is unchanged.
 */
import type { WorkFeed } from "@/domain/types";
import { DAY_MS, VN_OFFSET_MS } from "@/domain/economics";

/** Today's fixed look was dusk at this hour (`SHARED_UNIFORMS.uDayHour` starts here). */
export const DUSK_HOUR = 17.5;
const HOUR_MS = 3_600_000;

export type DayPhase = "morning" | "noon" | "dusk" | "night";

export interface DayLook {
  // Sky dome (WorldBackdrop's sky shader) and the fog the scene melts into.
  skyTop: string; skyMid: string; skyHorizon: string; skyGlow: string;
  /** Strength of the glow around the sun's side of the horizon. */
  glowStrength: number;
  /** Strength of the stars (they only show where the sky is dark). */
  stars: number;
  fog: string;
  // The sun (the one shadow-casting light), the sky fill, the face fill and the reflections.
  sun: string; sunIntensity: number;
  hemiSky: string; hemiGround: string; hemiIntensity: number;
  frontIntensity: number;
  envIntensity: number;
  // What glass and water mirror.
  glassLow: string; glassHigh: string; waterLow: string; waterHigh: string;
  // The city's own lights: the share of lit windows and the street lights, as multiples of dusk.
  litWindows: number; streetLights: number;
}

/** Today's look: Saigon at dusk (the values of Lighting RIG, WorldBackdrop's sky and fog, cityMaterial's glass). */
const DUSK: DayLook = {
  skyTop: "#1a1c4e", skyMid: "#5b4d92", skyHorizon: "#e6957f", skyGlow: "#ffb37e", glowStrength: 1, stars: 1,
  fog: "#8a6a86",
  sun: "#ffb877", sunIntensity: 3.2, hemiSky: "#a8bfff", hemiGround: "#2a2230", hemiIntensity: 0.24, frontIntensity: 0.45, envIntensity: 0.42,
  glassLow: "#e8907a", glassHigh: "#4a4488", waterLow: "#f0a488", waterHigh: "#3e3b7c",
  litWindows: 1, streetLights: 1,
};

/**
 * A clear Saigon morning. final-fix review: the error-state captures (the incident mission runs at 09:00) had a "washed
 * beige sky" next to the others' dusk. The windows show the first few degrees over the horizon (WorldBackdrop's sky), and
 * the morning's horizon was a wide peach (#e9d2b4) over a warm grey fog: through the glass the sky read as a flat beige haze.
 * Now a deeper blue overhead, a pale clear blue at the horizon with the warm glow only on the sun's side, and a cool haze.
 * Round 2 (the error captures again: "washed pale grey-white"): at #c9dcef the horizon, all the windows show of the sky, went
 * near white through the tone map; it is a clear mid blue now, and the haze and the glass's low reflection with it.
 */
const MORNING: DayLook = {
  skyTop: "#2c56a6", skyMid: "#5f8ccc", skyHorizon: "#9fbfe3", skyGlow: "#ffdcae", glowStrength: 0.45, stars: 0,
  fog: "#8ea5c4",
  sun: "#ffdcb4", sunIntensity: 3.0, hemiSky: "#bccdf2", hemiGround: "#3a3440", hemiIntensity: 0.3, frontIntensity: 0.45, envIntensity: 0.46,
  glassLow: "#a9c3df", glassHigh: "#5f7fba", waterLow: "#b4c8e0", waterHigh: "#5772a8",
  litWindows: 0.3, streetLights: 0.25,
};

const NOON: DayLook = {
  skyTop: "#2f6fc4", skyMid: "#79aee6", skyHorizon: "#d5e7f6", skyGlow: "#fff3d6", glowStrength: 0.35, stars: 0,
  fog: "#b5cadc",
  sun: "#fff1dc", sunIntensity: 3.9, hemiSky: "#d2e3ff", hemiGround: "#6d6a68", hemiIntensity: 0.4, frontIntensity: 0.5, envIntensity: 0.56,
  glassLow: "#d2e4f2", glassHigh: "#6797d0", waterLow: "#cfe2f0", waterHigh: "#4f84be",
  litWindows: 0.1, streetLights: 0.05,
};

const NIGHT: DayLook = {
  skyTop: "#050818", skyMid: "#0b1130", skyHorizon: "#1d2650", skyGlow: "#3c4d8c", glowStrength: 0.25, stars: 1.7,
  fog: "#121a38",
  sun: "#8fa7ff", sunIntensity: 0.9, hemiSky: "#6075bd", hemiGround: "#0e1020", hemiIntensity: 0.3, frontIntensity: 0.32, envIntensity: 0.3,
  glassLow: "#27325f", glassHigh: "#0c1230", waterLow: "#20295a", waterHigh: "#0a1030",
  litWindows: 1.5, streetLights: 1.4,
};

/** The landmarks, in hour order. The last mark repeats the first one a day later, so the wrap through midnight eases too. */
interface Mark { hour: number; look: DayLook }
export const DAY_MARKS: readonly Mark[] = [
  { hour: 4.5, look: NIGHT },
  { hour: 8, look: MORNING },
  { hour: 12, look: NOON },
  { hour: 16, look: DUSK },
  { hour: 18, look: DUSK },
  { hour: 20, look: NIGHT },
  { hour: 28.5, look: NIGHT },
];

/** The look the office has always had (dusk). */
export const DUSK_LOOK: DayLook = DUSK;

const smooth = (u: number) => u * u * (3 - 2 * u);

const hexCache = new Map<string, [number, number, number]>();
function rgb(hex: string): [number, number, number] {
  let v = hexCache.get(hex);
  if (!v) {
    const n = parseInt(hex.slice(1), 16);
    v = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    hexCache.set(hex, v);
  }
  return v;
}
const toHex = (c: readonly number[]) => `#${c.map((x) => Math.round(Math.min(255, Math.max(0, x))).toString(16).padStart(2, "0")).join("")}`;

/** Mix of two looks, `u` 0..1. Colours mix in sRGB, numbers linearly. */
export function mixLook(a: DayLook, b: DayLook, u: number): DayLook {
  if (u <= 0) return a;
  if (u >= 1) return b;
  const out = {} as Record<keyof DayLook, string | number>;
  for (const k of Object.keys(a) as (keyof DayLook)[]) {
    const x = a[k];
    const y = b[k];
    if (typeof x === "number" && typeof y === "number") out[k] = x + (y - x) * u;
    else {
      const p = rgb(x as string);
      const q = rgb(y as string);
      out[k] = toHex([p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u, p[2] + (q[2] - p[2]) * u]);
    }
  }
  return out as unknown as DayLook;
}

/** Hour of day wrapped into [0, 24). A non-finite hour is dusk, the office's usual look. */
export function wrapHour(hour: number): number {
  return Number.isFinite(hour) ? ((hour % 24) + 24) % 24 : DUSK_HOUR;
}

/** The look at an hour of the day (Vietnam time). Pure. */
export function daylight(hour: number): DayLook {
  let h = wrapHour(hour);
  if (h < DAY_MARKS[0].hour) h += 24;
  for (let i = 1; i < DAY_MARKS.length; i++) {
    const a = DAY_MARKS[i - 1];
    const b = DAY_MARKS[i];
    if (h <= b.hour) return a.look === b.look ? a.look : mixLook(a.look, b.look, smooth((h - a.hour) / (b.hour - a.hour)));
  }
  return NIGHT;
}

/** Which landmark the hour is nearest to: the word for the time of day. */
export function dayPhase(hour: number): DayPhase {
  const h = wrapHour(hour);
  if (h < 6.25 || h >= 19) return "night";
  if (h < 10) return "morning";
  if (h < 14) return "noon";
  return "dusk";
}

/** Hour of day in Vietnam time (UTC+7, no daylight saving) of a moment, fractional. */
export function vnHour(ms: number): number {
  return ((((ms + VN_OFFSET_MS) % DAY_MS) + DAY_MS) % DAY_MS) / HOUR_MS;
}

/**
 * The hour the sky follows: Demo the script's clock (`feed.asOf`; the usual dusk before anything is read),
 * Live the wall clock (`wallMs`). Never invented: Live at night is dark.
 */
export function hourOfFeed(feed: Pick<WorkFeed, "mode" | "asOf">, wallMs: number): number {
  if (feed.mode === "live") return vnHour(wallMs);
  return feed.asOf > 0 ? vnHour(feed.asOf) : DUSK_HOUR;
}
