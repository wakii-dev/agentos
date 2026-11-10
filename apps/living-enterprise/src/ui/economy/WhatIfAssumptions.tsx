/**
 * Every input of the forecast on screen, each with its value, its unit and where it came from (spec R-25: at
 * least four rows; R-32: a table input carries "theo giả định · bản n · ngày"). N/A when not known.
 */
import { COMMON, fmt, t } from "@/i18n";
import type { Forecast } from "@/ui/forecast/useForecast";
import { FORECAST } from "@/ui/forecast/messages";
import { assumptionRows, type AssumptionRow } from "@/ui/forecast/model";
import { sourceTag, unitOf, usdText } from "@/ui/forecast/format";
import { SourceTag } from "@/ui/forecast/SourceTag";

function valueText(r: AssumptionRow, unit: string): string | null {
  if (r.value === null) return null;
  if (typeof r.value === "string") return t(FORECAST.slaVal, { v: r.value });
  const n = r.value;
  switch (r.id) {
    case "c0": return t(FORECAST.c0Val, { n: fmt.num(n, 1), unit });
    case "lambda": return t(FORECAST.lambdaVal, { n: fmt.num(n, 1), unit });
    case "B": return t(FORECAST.BVal, { n: fmt.int(n), unit });
    case "k": return t(FORECAST.kVal, { v: usdText(n) ?? "" });
    case "v": return t(FORECAST.vVal, { v: fmt.usd(n, 2), unit });
    case "q": return t(FORECAST.qVal, { n: fmt.num(n * 100, 1) });
    case "A": return t(FORECAST.AVal, { n: fmt.num(n, 1) });
    case "S": return t(FORECAST.SVal, { v: usdText(n) ?? "" });
    case "H": return t(FORECAST.HVal, { n: fmt.int(n) });
    case "h": return t(FORECAST.hVal, { n: fmt.int(n) });
    default: return null;
  }
}

export function WhatIfAssumptions({ f }: { f: Forecast }) {
  const unit = unitOf(f.ctx.unit);
  const rows = assumptionRows(f.ctx);
  return (
    <div data-testid="what-if-assumptions">
      <h3 className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted">{t(FORECAST.assumptions)}</h3>
      <ul className="space-y-0.5 text-[11px] leading-snug">
        {rows.map((r) => {
          const tag = sourceTag(r.provenance);
          return (
            <li key={r.id} className="flex items-baseline justify-between gap-2" data-testid={`what-if-assumption-${r.id}`}>
              <span className="min-w-0 text-muted">{t(FORECAST[r.id])}</span>
              <span className="shrink-0 text-right tabular-nums text-ink-2">
                <span data-testid="what-if-assumption-value">{valueText(r, unit) ?? t(COMMON.na)}</span>
                {r.provenance && r.provenance !== "simulated" && r.provenance !== "measured" ? (
                  <span className="ml-1"><SourceTag provenance={r.provenance} assumptions={f.ctx.assumptions} /></span>
                ) : tag ? <span className="ml-1 text-[10px] text-muted">· {t(tag)}</span> : null}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
