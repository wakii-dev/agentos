/** How an X-Ray number reads (USD through fmt.usd only, R-29). Every number comes from engine/xray.ts. */
import { fmt, t } from "@/i18n";
import type { GroupDelay } from "@/domain/delay";
import type { XrayCell, XrayUnit } from "@/engine/xray";
import { XRAY_MSG as MSG } from "./messages";

/** USD: cents under $1,000, whole dollars above. */
export const usdText = (v: number) => fmt.usd(v, v >= 1000 ? 0 : 2);
const usd = usdText;

/** The value in the lens's unit; "N/A" when null. */
export function valueText(unit: XrayUnit, value: number | null, cell?: Pick<XrayCell, "unit" | "over">): string {
  if (value === null) return t(MSG.na);
  switch (unit) {
    case "items": return `${fmt.int(value)} ${cell?.unit ? t(cell.unit) : t(MSG.items)}`;
    case "percent": {
      // Far past the scale a percentage stops reading: say how many times the capacity it is (as the answers do).
      const n = value >= TIMES_FROM_PCT ? t(MSG.times, { x: fmt.num(value / 100, value >= 1000 ? 0 : 1) }) : t(MSG.pct, { n: fmt.int(value) });
      return cell?.over ? `${n} · ${t(MSG.over)}` : n;
    }
    case "usdPerMonth": return t(MSG.usdMonth, { v: usd(value) });
    case "hours": return value === 0 ? t(MSG.noWait) : value < 1 ? t(MSG.minutesN, { n: fmt.int(value * 60) }) : t(MSG.hoursN, { n: fmt.num(value, 1) });
  }
}

/** From this overload on, "gấp x lần sức chứa" instead of a percentage. */
export const TIMES_FROM_PCT = 200;

/** A scale end, short: "2.000", "150%", "$1,234", "3,2 giờ". */
export function scaleText(unit: XrayUnit, value: number): string {
  switch (unit) {
    case "items": return fmt.int(value);
    case "percent": return t(MSG.pct, { n: fmt.int(value) });
    case "usdPerMonth": return usd(value);
    case "hours": return value < 1 && value > 0 ? t(MSG.minutesN, { n: fmt.int(value * 60) }) : t(MSG.hoursN, { n: fmt.num(value, 1) });
  }
}

export function unitText(unit: XrayUnit): string {
  return { items: t(MSG.items), percent: "%", usdPerMonth: t(MSG.usdMonthUnit), hours: t(MSG.hoursUnit) }[unit];
}

/** Cost of waiting: "$12.50", "≥ $12.50" when some items are N/A, "N/A". */
export function delayText(d: GroupDelay | null): string {
  if (!d || d.usd === null) return t(MSG.na);
  return d.atLeast ? t(MSG.atLeast, { v: usd(d.usd) }) : usd(d.usd);
}

export function durationText(ms: number): string {
  const min = Math.round(ms / 60_000);
  if (min < 60) return t({ vi: "{n} phút", en: "{n} min" }, { n: fmt.int(min) });
  return t({ vi: "{h} giờ {m} phút", en: "{h} h {m} min" }, { h: fmt.int(Math.floor(min / 60)), m: fmt.int(min % 60) });
}

export function clockText(ms: number): string {
  return new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Ho_Chi_Minh", hour12: false }).format(ms);
}
