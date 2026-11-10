// @vitest-environment node
import { describe, expect, it } from "vitest";
import type { WorkFeed } from "@/domain/types";
import { DAY_MARKS, DUSK_HOUR, DUSK_LOOK, dayPhase, daylight, hourOfFeed, mixLook, vnHour, wrapHour, type DayLook } from "./daylight";

const NUMBERS = (Object.keys(DUSK_LOOK) as (keyof DayLook)[]).filter((k) => typeof DUSK_LOOK[k] === "number");
const luma = (hex: string) => { const n = parseInt(hex.slice(1), 16); return (0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) / 255; };

describe("dayPhase: the four landmarks (spec R-22, table of cases)", () => {
  const CASES: [number, ReturnType<typeof dayPhase>][] = [
    [0, "night"], [3, "night"], [5.9, "night"], [6.25, "morning"], [7, "morning"], [8, "morning"], [9.99, "morning"],
    [10, "noon"], [12, "noon"], [13.99, "noon"], [14, "dusk"], [16.5, "dusk"], [17.5, "dusk"], [18.99, "dusk"],
    [19, "night"], [21, "night"], [23.99, "night"],
  ];
  it.each(CASES)("%s h is %s", (hour, phase) => expect(dayPhase(hour)).toBe(phase));
  it("wraps through midnight, and a bad hour is dusk (the usual look)", () => {
    expect(dayPhase(24 + 8)).toBe("morning");
    expect(dayPhase(-4)).toBe("night");
    expect(wrapHour(Number.NaN)).toBe(DUSK_HOUR);
    expect(wrapHour(Infinity)).toBe(DUSK_HOUR);
    expect(daylight(Number.NaN)).toEqual(daylight(DUSK_HOUR));
  });
});

describe("daylight: the look at an hour (pure)", () => {
  it("is the office's own look at dusk, held from 16:00 to 18:00, so the hero view at 16:30 is unchanged", () => {
    for (const h of [16, 16.5, 17, DUSK_HOUR, 18]) expect(daylight(h)).toEqual(DUSK_LOOK);
  });
  it("is a pure function: the same hour gives the same look", () => {
    for (const h of [0, 5.3, 8, 9.7, 12, 15, 19.2, 23.9]) expect(daylight(h)).toEqual(daylight(h));
  });
  it("lands exactly on each landmark and is a day long: 24 h later is the same look", () => {
    for (const m of DAY_MARKS.slice(0, -1)) expect(daylight(m.hour)).toEqual(m.look);
    for (const h of [0, 2, 8.4, 11, 15.3, 19.4, 22]) expect(daylight(h + 24)).toEqual(daylight(h));
    expect(daylight(24)).toEqual(daylight(0));
  });
  it("the sun is strongest at noon, weak at night, and the sky is darkest at night", () => {
    const noon = daylight(12);
    const night = daylight(0);
    expect(noon.sunIntensity).toBeGreaterThan(daylight(8).sunIntensity);
    expect(noon.sunIntensity).toBeGreaterThan(daylight(17).sunIntensity);
    expect(night.sunIntensity).toBeLessThan(daylight(8).sunIntensity / 2);
    expect(luma(noon.skyTop)).toBeGreaterThan(luma(night.skyTop) * 3);
    expect(noon.stars).toBe(0);
    expect(night.stars).toBeGreaterThan(daylight(DUSK_HOUR).stars);
  });
  // final-fix review: the 09:00 sky read as a flat beige haze beside the dusk ones (the morning fog was a warm grey).
  it("is a clear morning, not a beige haze: a blue sky over a cool haze", () => {
    const m = daylight(9);
    const rgb = (hex: string) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
    for (const k of ["skyTop", "skyMid", "skyHorizon", "fog", "glassLow", "waterLow"] as const) {
      const [r, , b] = rgb(m[k]);
      expect(b, `${k} ${m[k]}`).toBeGreaterThan(r);
    }
    expect(luma(m.skyTop)).toBeLessThan(luma(m.skyMid));
  });

  // Round 2: through the windows (the horizon band) the 09:00 sky still read "washed pale grey-white" after the tone map.
  it("shows a clear blue through the windows at 09:00, not a near-white haze", () => {
    const m = daylight(9);
    const rgb = (hex: string) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
    for (const k of ["skyHorizon", "fog", "glassLow"] as const) {
      const c = rgb(m[k]);
      expect(luma(m[k]), `${k} ${m[k]}`).toBeLessThan(0.8);
      expect((Math.max(...c) - Math.min(...c)) / Math.max(...c), `${k} ${m[k]} saturation`).toBeGreaterThanOrEqual(0.22);
    }
  });

  it("few windows are lit at noon and many at night; the street lights follow", () => {
    expect(daylight(12).litWindows).toBeLessThan(daylight(8).litWindows);
    expect(daylight(8).litWindows).toBeLessThan(daylight(DUSK_HOUR).litWindows);
    expect(daylight(DUSK_HOUR).litWindows).toBeLessThan(daylight(22).litWindows);
    expect(daylight(12).streetLights).toBeLessThan(daylight(22).streetLights);
  });
  it("eases between landmarks without a jump: every number moves a little for a minute of the clock", () => {
    for (let h = 0; h < 24; h += 0.25) {
      const a = daylight(h);
      const b = daylight(h + 1 / 60);
      for (const k of NUMBERS) expect(Math.abs((b[k] as number) - (a[k] as number)), `${h} ${k}`).toBeLessThan(0.06);
    }
  });
  it("only ever returns six-digit hex colours and finite numbers", () => {
    for (let h = 0; h < 24; h += 0.37) {
      const look = daylight(h);
      for (const [k, v] of Object.entries(look)) {
        if (typeof v === "string") expect(v, `${h} ${k}`).toMatch(/^#[0-9a-f]{6}$/);
        else expect(Number.isFinite(v), `${h} ${k}`).toBe(true);
      }
    }
  });
  it("mixLook at the ends returns the looks themselves", () => {
    expect(mixLook(daylight(8), daylight(12), 0)).toBe(daylight(8));
    expect(mixLook(daylight(8), daylight(12), 1)).toBe(daylight(12));
    expect(mixLook(daylight(0), daylight(12), 0.5).sunIntensity).toBeCloseTo((daylight(0).sunIntensity + daylight(12).sunIntensity) / 2, 6);
  });
});

describe("hourOfFeed: Demo follows the script, Live the Vietnam clock", () => {
  const at = (iso: string) => Date.parse(iso);
  const feed = (mode: WorkFeed["mode"], asOf: number): Pick<WorkFeed, "mode" | "asOf"> => ({ mode, asOf });
  it("vnHour reads Vietnam time (UTC+7) whatever the machine's zone", () => {
    expect(vnHour(at("2026-11-06T09:30:00+07:00"))).toBeCloseTo(9.5, 9);
    expect(vnHour(at("2026-11-06T02:30:00Z"))).toBeCloseTo(9.5, 9);
    expect(vnHour(at("2026-11-05T17:00:00Z"))).toBeCloseTo(0, 9);
  });
  it("Demo: the script's clock, ignoring the wall clock; before anything is read, dusk", () => {
    expect(hourOfFeed(feed("demo", at("2026-11-06T14:00:00+07:00")), at("2026-11-08T03:00:00+07:00"))).toBeCloseTo(14, 9);
    expect(hourOfFeed(feed("demo", 0), at("2026-11-08T03:00:00+07:00"))).toBe(DUSK_HOUR);
  });
  it("Live: the wall clock in Vietnam time, ignoring the feed's own time", () => {
    expect(hourOfFeed(feed("live", at("2026-11-06T14:00:00+07:00")), at("2026-11-08T03:15:00+07:00"))).toBeCloseTo(3.25, 9);
    expect(dayPhase(hourOfFeed(feed("live", 0), at("2026-11-08T03:15:00+07:00")))).toBe("night");
  });
});
