/**
 * One half's HUD in "Hai tương lai" (spec R-26): which future it is, the team, and the four numbers to compare
 * (throughput, cost a month, time to clear the backlog, today's SLA), then the backlog after the scrubber's
 * days with a bar against today's backlog. Compact (a 2 × 2 grid) and against the divider, so the two cards
 * read as one comparison and the department stays clear below them (scene/parallel/frame.ts SPLIT_BAND).
 * N/A where the forecast cannot know; every number from domain/forecast.
 */
import clsx from "clsx";
import { COMMON, fmt, t } from "@/i18n";
import { backlogAfterDays, type ForecastSide } from "@/domain/forecast";
import { PROVENANCE_COPY } from "@/ui/common/provenanceLabels";
import { clearText, perHourText, signed, slaText, unitOf, usdText } from "./format";
import { FORECAST, SPLIT } from "./messages";
import { slaOutlook } from "./model";
import { SourceTag } from "./SourceTag";
import type { Forecast } from "./useForecast";

export function SplitHalf({ f, side, days, simulated }: { f: Forecast; side: ForecastSide; days: number; simulated: boolean }) {
  const { ctx, forecast } = f;
  const backlog = backlogAfterDays(ctx.base, side, days);
  const start = ctx.base.B;
  const share = backlog === null || start === null ? null : start > 0 ? Math.min(1, backlog / start) : backlog > 0 ? 1 : 0;
  const delta = side.workers - forecast.now.workers;
  const sla = slaOutlook(ctx, side);
  const rows: { id: string; label: string; value: string | null; tag?: "throughput" | "cost" | "clear"; tone?: "ok" | "warn" }[] = [
    { id: "throughput", label: t(FORECAST.throughput), value: perHourText(side.throughputPerHour, ctx.unit), tag: "throughput" },
    { id: "cost", label: t(FORECAST.cost), value: usdText(side.costUsdPerMonth), tag: "cost" },
    { id: "clear", label: t(FORECAST.clear), value: clearText(side), tag: "clear" },
    { id: "sla", label: t(FORECAST.sla), value: slaText(sla), tone: sla.status === "on-time" ? "ok" : sla.status === "late" || sla.status === "never" ? "warn" : undefined },
  ];
  const testId = simulated ? "split-next" : "split-now";
  return (
    <div data-testid={testId} className={clsx("glass pointer-events-auto w-[340px] rounded-2xl px-3 py-2.5", simulated && "ring-1 ring-accent/60")}>
      <div className="flex items-center justify-between gap-2">
        <span data-testid={`${testId}-title`} className={clsx("rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide", simulated ? "bg-accent-soft text-accent" : "bg-card-2 text-ink-2")}>
          {simulated ? t(PROVENANCE_COPY.forecastShort) : t(SPLIT.today)}
        </span>
        <span className="text-[11px] tabular-nums text-ink-2" data-testid={`${testId}-team`}>
          {simulated ? t(FORECAST.teamDelta, { n: fmt.int(side.workers), d: signed(delta) }) : t(FORECAST.team, { n: fmt.int(side.workers) })}
          {side.capacity !== 1 && ` · ${t(FORECAST.times, { m: fmt.num(side.capacity, 1) })}`}
        </span>
      </div>
      <dl className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1">
        {rows.map((r) => (
          <div key={r.id} className="min-w-0" data-testid={`${testId}-${r.id}`}>
            <dt className="truncate text-[10px] uppercase tracking-wide text-muted">{r.label}{r.tag && <span className="ml-1 normal-case"><SourceTag provenance={forecast.provenance[r.tag]} assumptions={ctx.assumptions} /></span>}</dt>
            <dd className={clsx("m-0 truncate text-xs font-semibold tabular-nums", r.value === null ? "text-muted" : r.tone === "ok" ? "text-status-ok" : r.tone === "warn" ? "text-status-warn" : "text-ink")}>{r.value ?? t(COMMON.na)}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-1.5 border-t border-line-soft pt-1.5" data-testid={`${testId}-backlog`}>
        <div className="flex items-baseline justify-between text-[11px]">
          <span className="text-muted">{t(SPLIT.backlogAfter, { d: fmt.int(days) })}</span>
          <span className="font-semibold tabular-nums text-ink" data-testid={`${testId}-backlog-value`}>{backlog === null ? t(COMMON.na) : `${fmt.int(Math.round(backlog))} ${unitOf(ctx.unit)}`}</span>
        </div>
        <div aria-hidden className="mt-1 h-1.5 overflow-hidden rounded-full bg-card-2">
          {share !== null && <div className={clsx("h-full rounded-full", simulated ? "bg-accent" : "bg-ink-2")} style={{ width: `${(share * 100).toFixed(1)}%` }} />}
        </div>
      </div>
      {simulated && delta > 0 && (
        <p className="m-0 mt-1.5 text-[11px] text-ink-2" data-testid="split-legend">
          <span aria-hidden className="mr-1.5 inline-block h-2 w-2 rounded-full bg-accent align-middle" />{t(SPLIT.added)}
        </p>
      )}
    </div>
  );
}
