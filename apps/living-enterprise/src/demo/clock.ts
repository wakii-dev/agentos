/**
 * The script's clock (Stage R3-1, T-12): every scripted mission runs on one working day in Vietnam time,
 * so the backlog (demo/backlog.ts), the day replay (demo/day.ts), the lobby (demo/lobby.ts) and the feed
 * (demo/feed.ts) read time of day from one place. Times are ms epoch; "HH:mm" is Vietnam time (UTC+7).
 * Pure: no wall clock.
 */
import { DAY_MS, VN_OFFSET_MS, vnDayStartMs } from "@/domain/economics";
import { MS_PER_HOUR } from "@/domain/delay";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "./missions";

export { MS_PER_HOUR };
export const MS_PER_MINUTE = 60_000;

const HHMM = /^([01]\d|2[0-3]):([0-5]\d)$/;

/** YYYY-MM-DD of a moment in Vietnam time. */
export function vnDateOf(ms: number): string {
  return new Date(vnDayStartMs(ms) + VN_OFFSET_MS).toISOString().slice(0, 10);
}

/** The scripted working day: the one date every mission starts on (fail-loud if a script moves to another day). */
export const DEMO_DAY_DATE: string = (() => {
  const dates = [...new Set(DEMO_MISSIONS.map((m) => vnDateOf(Date.parse(m.startedAt))))];
  if (dates.length !== 1) throw new Error(`demo clock: missions span ${dates.length} days (${dates.join(", ")}); the script is one day`);
  return dates[0];
})();

/** "HH:mm" on the scripted day → ms epoch. Fail-loud on a malformed time. */
export function clockAt(hhmm: string, date: string = DEMO_DAY_DATE): number {
  const m = HHMM.exec(hhmm);
  if (!m) throw new Error(`demo clock: "${hhmm}" is not HH:mm`);
  return Date.parse(`${date}T${m[1]}:${m[2]}:00+07:00`);
}

/** Hour of day (0 ≤ h < 24, fractional) in Vietnam time. */
export function vnHourOf(ms: number): number {
  return (((ms - vnDayStartMs(ms)) % DAY_MS) + DAY_MS) % DAY_MS / MS_PER_HOUR;
}

/** The script's clock at mission time `tMs`: mission start + tMs; null when the mission is unknown. */
export function scriptClock(missionId: string, tMs: number): number | null {
  const m = DEMO_MISSION_BY_ID[missionId];
  return m ? Date.parse(m.startedAt) + tMs : null;
}
