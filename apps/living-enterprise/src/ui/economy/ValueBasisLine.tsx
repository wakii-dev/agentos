/** "7,7h × $88,3/h": the arithmetic behind a converted value, in the same format as the value. */
import { fmt, t } from "@/i18n";
import { usd } from "@/ui/charts";
import type { ValueBasis } from "./valueBasis";
import { BASIS } from "./messages";

export function basisText(b: ValueBasis, scope: "mission" | "period"): string | null {
  if (b.ratePerHour === null) return null;
  const line = t(scope === "mission" ? BASIS.lineMission : BASIS.linePeriod, { hours: fmt.hours(b.hours), rate: usd(b.ratePerHour, 2) });
  return b.revenueUsd > 0 ? t(BASIS.withRevenue, { line, revenue: usd(b.revenueUsd, 0) }) : line;
}

/** The assumption, stated once under the figures it applies to. */
export function BasisNote() {
  return <p data-testid="value-basis-note" className="text-[11px] leading-snug text-muted">{t(BASIS.note)}</p>;
}
