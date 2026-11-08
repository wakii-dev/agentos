/**
 * The scripted day of "A day in 60 seconds" (demo/day.ts, T-12, spec R-20): one date, 08:00–18:00, six
 * moments in clock order inside the day, counters that never go down and end at the daily totals.
 */
import { describe, expect, it } from "vitest";
import { dailyTotals, impliedRatePerHourUsd, missionEconomy } from "@/domain/economics";
import { projectMission } from "@/engine/projection";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "./missions";
import { DEMO_WORKERS, DEMO_WORKER_BY_ID } from "./workers";
import { DEMO_HUMANS } from "./humans";
import { DEPARTMENT_IDS } from "@/domain/types";
import { clockAt, DEMO_DAY_DATE, scriptClock, vnDateOf, vnHourOf } from "./clock";
import { DEMO_DAY, demoDayCountersAt, MOMENT_LEAD_MS } from "./day";

const BANNED = /\bagents?\b|\bop-chains?\b|\barchetypes?\b|trợ lý/i;

describe("the script's clock", () => {
  it("puts every mission on one date and reads HH:mm in Vietnam time", () => {
    expect(DEMO_DAY_DATE).toBe("2026-11-06");
    for (const m of DEMO_MISSIONS) expect(vnDateOf(Date.parse(m.startedAt))).toBe(DEMO_DAY_DATE);
    expect(clockAt("16:30")).toBe(Date.parse("2026-11-06T16:30:00+07:00"));
    expect(vnHourOf(clockAt("16:30") + 30 * 60_000)).toBeCloseTo(17, 9);
    expect(() => clockAt("24:00")).toThrow();
    expect(scriptClock("m_today", 5_000)).toBe(clockAt("16:30") + 5_000);
    expect(scriptClock("m_nope", 0)).toBeNull();
  });
});

describe("DEMO_DAY", () => {
  it("is the working day 08:00–18:00 of the script's date", () => {
    expect(DEMO_DAY.date).toBe(DEMO_DAY_DATE);
    expect(DEMO_DAY.startMs).toBe(clockAt("08:00"));
    expect(DEMO_DAY.endMs).toBe(clockAt("18:00"));
  });

  it("has 6 moments in clock order inside the day, 3 of them for the summary card", () => {
    const ms = DEMO_DAY.moments;
    expect(ms).toHaveLength(6);
    expect(ms.filter((m) => m.highlight)).toHaveLength(3);
    for (let i = 0; i < ms.length; i++) {
      expect(ms[i].at).toBeGreaterThanOrEqual(DEMO_DAY.startMs);
      expect(ms[i].at).toBeLessThan(DEMO_DAY.endMs);
      if (i > 0) expect(ms[i].at).toBeGreaterThan(ms[i - 1].at);
    }
    expect(new Set(ms.map((m) => m.id)).size).toBe(6);
  });

  it("seeks each moment to a real mission time just before its beat, with a focus the camera can fly to", () => {
    for (const m of DEMO_DAY.moments) {
      const mission = DEMO_MISSION_BY_ID[m.missionId];
      expect(mission, m.id).toBeDefined();
      expect(m.tMs).toBeGreaterThanOrEqual(0);
      expect(m.tMs).toBeLessThan(mission.durationMs);
      expect(m.at).toBe(Date.parse(mission.startedAt) + m.tMs);
      expect(mission.events.some((e) => e.t >= m.tMs && e.t <= m.tMs + MOMENT_LEAD_MS + 1_000), m.id).toBe(true);
      if (m.focus.kind === "worker") expect(DEMO_WORKER_BY_ID[m.focus.id], m.id).toBeDefined();
      if (m.focus.kind === "department") expect(DEPARTMENT_IDS).toContain(m.focus.id);
    }
  });

  it("captions each moment with its clock in both languages, with no banned word", () => {
    for (const m of DEMO_DAY.moments) {
      const hh = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Ho_Chi_Minh" }).format(m.at);
      expect(m.caption.vi.startsWith(hh), m.id).toBe(true);
      expect(m.caption.en.startsWith(hh), m.id).toBe(true);
      expect(`${m.caption.vi} ${m.caption.en}`).not.toMatch(BANNED);
    }
  });

  it("reads the invoice count of its caption from the backlog script: 2 000 at 16:30", () => {
    const m = DEMO_DAY.moments.find((x) => x.id === "invoice-queue")!;
    expect(m.at).toBe(clockAt("16:30"));
    expect(m.caption.vi).toContain("2.000 hoá đơn");
    expect(m.caption.en).toContain("2,000 invoices");
    expect(m.caption.vi).toContain("17:30");
  });

  it("takes the daily totals from every worker's period and the rate from the missions run to their end", () => {
    expect(DEMO_DAY.daily).toEqual(dailyTotals(DEMO_WORKERS.map((w) => w.stats)));
    const actors = [...DEMO_WORKERS, ...DEMO_HUMANS];
    const rate = impliedRatePerHourUsd(DEMO_MISSIONS.map((m) => missionEconomy(m, projectMission(m, actors, m.durationMs))));
    expect(DEMO_DAY.ratePerHourUsd).toBe(rate);
    expect(rate).toBeGreaterThan(0);
  });
});

describe("demoDayCountersAt", () => {
  it("never goes down through the day, is 0 at 08:00 and equals the daily totals at 18:00", () => {
    expect(demoDayCountersAt(DEMO_DAY.startMs)).toEqual({ tasks: 0, hours: 0, usd: 0 });
    let prev = { tasks: 0, hours: 0, usd: 0 };
    for (let t = DEMO_DAY.startMs; t <= DEMO_DAY.endMs; t += 5 * 60_000) {
      const c = demoDayCountersAt(t);
      expect(c.tasks!).toBeGreaterThanOrEqual(prev.tasks);
      expect(c.hours!).toBeGreaterThanOrEqual(prev.hours);
      expect(c.usd!).toBeGreaterThanOrEqual(prev.usd);
      prev = { tasks: c.tasks!, hours: c.hours!, usd: c.usd! };
    }
    const end = demoDayCountersAt(DEMO_DAY.endMs);
    expect(end.tasks).toBeCloseTo(DEMO_DAY.daily.tasks!, 9);
    expect(end.hours).toBeCloseTo(DEMO_DAY.daily.hours!, 9);
    expect(end.usd).toBeCloseTo(DEMO_DAY.daily.hours! * DEMO_DAY.ratePerHourUsd!, 6);
  });
});
