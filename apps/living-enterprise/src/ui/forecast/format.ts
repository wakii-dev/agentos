/**
 * How a forecast's numbers read on screen (spec R-25, R-26): null is N/A, "never" is said in words, money is
 * USD through `fmt.usd` only (R-29). Formatting, no arithmetic on money.
 */
import { fmt, t, type Message } from "@/i18n";
import { clockVn, duration } from "@/engine/ask/format";
import type { ForecastSide, TeamForecast } from "@/domain/forecast";
import type { Provenance } from "@/domain/types";
import { FORECAST } from "./messages";
import type { SlaOutlook } from "./model";

const MS_PER_HOUR = 3_600_000;

export const unitOf = (unit: Message | null): string => t(unit ?? FORECAST.items);

/** USD, cents below $100, whole dollars above. */
export const usdText = (n: number | null): string | null => (n === null ? null : fmt.usd(n, Math.abs(n) >= 100 || n === 0 ? 0 : 2));

export const perHourText = (x: number | null, unit: Message | null): string | null =>
  x === null ? null : t(FORECAST.perHour, { n: fmt.num(x, x >= 100 ? 0 : 1), unit: unitOf(unit) });

/** Time to clear the backlog: a length of time, "Không xử lý hết", or null (N/A). */
export function clearText(side: Pick<ForecastSide, "clears" | "clearHours">): string | null {
  if (side.clears === null) return null;
  if (side.clears === false || side.clearHours === null) return t(FORECAST.never);
  return t(duration(side.clearHours * MS_PER_HOUR));
}

export function slaText(o: SlaOutlook): string | null {
  switch (o.status) {
    case "no-target": return t(FORECAST.slaNone);
    case "na": return null;
    case "never": return t(FORECAST.slaNever, { target: o.target });
    case "on-time": return t(FORECAST.slaOnTime, { target: o.target, done: clockVn(o.doneAt) });
    case "late": return t(FORECAST.slaLate, { target: o.target, done: clockVn(o.doneAt) });
  }
}

export function paybackText(f: Pick<TeamForecast, "paysBack" | "paybackMonths">): string | null {
  if (f.paysBack === null) return null;
  if (!f.paysBack || f.paybackMonths === null) return t(FORECAST.noPayback);
  return t(FORECAST.months, { n: fmt.num(f.paybackMonths, f.paybackMonths < 10 ? 1 : 0) });
}

/** A signed change: "+2" / "−1" / "±0". */
export const signed = (d: number): string => (d > 0 ? `+${fmt.int(d)}` : d < 0 ? `−${fmt.int(-d)}` : "±0");

/** The short source tag of a number in Live (Demo numbers carry the DEMO badge of their section instead). */
export function sourceTag(p: Provenance | null): Message | null {
  if (p === null) return FORECAST.fixed;
  if (p === "estimated") return FORECAST.estimated;
  if (p === "simulated") return FORECAST.scripted;
  if (p === "measured") return FORECAST.measured;
  return null; // "assumed": the shared "theo giả định · bản n · ngày" tag (provenanceLabels.ts)
}
