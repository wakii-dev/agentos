/**
 * The two futures as two columns (spec R-25): today's team | the assumed team, row by row (workers, throughput,
 * cost a month, time to clear the backlog, today's SLA), then what the change adds (value, cost, payback).
 * Every cell is null ⇒ N/A; every number comes from domain/forecast.ts through ui/forecast.
 */
import clsx from "clsx";
import { COMMON, fmt, t } from "@/i18n";
import type { Forecast } from "@/ui/forecast/useForecast";
import { FORECAST } from "@/ui/forecast/messages";
import { clearText, paybackText, perHourText, signed, slaText, usdText } from "@/ui/forecast/format";
import { slaOutlook } from "@/ui/forecast/model";
import { SourceTag } from "@/ui/forecast/SourceTag";

const na = (v: string | null) => v ?? t(COMMON.na);

export function WhatIfColumns({ f }: { f: Forecast }) {
  const { ctx, forecast } = f;
  const { now, next } = forecast;
  const delta = next.workers - now.workers;
  // Today's team already covers a month's demand: more workers add no value a month, only speed (today's SLA).
  const enough = forecast.addedValueUsdPerMonth === 0 && now.throughputPerHour !== null && forecast.demandPerHour !== null && now.throughputPerHour >= forecast.demandPerHour;
  const rows: { id: string; label: string; now: string | null; next: string | null; tag?: keyof typeof forecast.provenance }[] = [
    { id: "workers", label: t(FORECAST.workers), now: t(FORECAST.team, { n: fmt.int(now.workers) }), next: t(FORECAST.teamDelta, { n: fmt.int(next.workers), d: signed(delta) }) },
    { id: "capacity", label: t(FORECAST.capacity), now: t(FORECAST.times, { m: fmt.num(now.capacity, 1) }), next: t(FORECAST.times, { m: fmt.num(next.capacity, 1) }) },
    { id: "throughput", label: t(FORECAST.throughput), now: perHourText(now.throughputPerHour, ctx.unit), next: perHourText(next.throughputPerHour, ctx.unit), tag: "throughput" },
    { id: "cost", label: t(FORECAST.cost), now: usdText(now.costUsdPerMonth), next: usdText(next.costUsdPerMonth), tag: "cost" },
    { id: "clear", label: t(FORECAST.clear), now: clearText(now), next: clearText(next), tag: "clear" },
    { id: "sla", label: t(FORECAST.sla), now: slaText(slaOutlook(ctx, now)), next: slaText(slaOutlook(ctx, next)) },
  ];
  const added: { id: string; label: string; value: string | null; tag: keyof typeof forecast.provenance }[] = [
    { id: "value", label: t(FORECAST.addedValue), value: usdText(forecast.addedValueUsdPerMonth), tag: "value" },
    { id: "added-cost", label: t(FORECAST.addedCost), value: usdText(forecast.addedCostUsdPerMonth), tag: "cost" },
    { id: "payback", label: t(FORECAST.payback), value: paybackText(forecast), tag: "payback" },
  ];
  const tag = (k: keyof typeof forecast.provenance) => <SourceTag provenance={forecast.provenance[k]} assumptions={ctx.assumptions} />;
  return (
    <div className="space-y-2">
      <table className="w-full table-fixed border-separate border-spacing-y-0.5 text-xs" data-testid="what-if-columns">
        <thead>
          <tr className="text-[11px] uppercase tracking-wide text-muted">
            <th scope="col" className="w-[34%] text-left font-normal" />
            <th scope="col" className="text-left font-medium" data-testid="what-if-now-head">{t(FORECAST.now)}</th>
            <th scope="col" className="text-left font-medium text-accent" data-testid="what-if-next-head">{t(FORECAST.next)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} data-testid={`what-if-row-${r.id}`}>
              <th scope="row" className="pr-1 text-left align-top font-normal text-muted">{r.label}{r.tag && <span className="ml-1 inline-block align-middle">{tag(r.tag)}</span>}</th>
              <td className="align-top tabular-nums text-ink-2" data-testid={`what-if-now-${r.id}`}>{na(r.now)}</td>
              <td className={clsx("align-top font-semibold tabular-nums", r.next === null ? "text-muted" : "text-ink")} data-testid={`what-if-next-${r.id}`}>{na(r.next)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {enough && <p className="text-[11px] leading-snug text-muted" data-testid="what-if-demand-met">{t(FORECAST.demandMet)}</p>}
      {next.approvalBound && <p className="text-[11px] text-status-warn" data-testid="what-if-approval-bound">{t(FORECAST.approvalBound)}</p>}
      <div className="grid grid-cols-3 gap-1.5" data-testid="what-if-added">
        {added.map((a) => (
          <div key={a.id} className="min-w-0 rounded-lg border border-line-soft bg-card-2/60 px-2 py-1.5" data-testid={`what-if-${a.id}`}>
            <div className="text-[10px] uppercase leading-tight tracking-wide text-muted">{a.label}</div>
            <div className="text-sm font-semibold tabular-nums text-ink">{na(a.value)}</div>
            {tag(a.tag)}
          </div>
        ))}
      </div>
    </div>
  );
}
