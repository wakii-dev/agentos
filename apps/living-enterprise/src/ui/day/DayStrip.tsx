/**
 * What shows while the day plays (spec R-20): the time of day, the three counters, the progress of the 60 s,
 * the caption of the moment on screen, and Stop. The 2 s intro is a title over the office. Formatting only.
 */
import { Square } from "lucide-react";
import { COMMON, t, useLocale } from "@/i18n";
import type { DaySchedule } from "@/engine/dayReplay";
import { Button, DemoBadge } from "@/ui/common";
import { COUNTER_KEYS, COUNTER_LABEL, counterText, dayDate, momentCaption, vnTime } from "./format";
import { DAY_MSG as MSG } from "./messages";
import type { DayView } from "./useDayDriver";

export function DayIntro({ schedule }: { schedule: DaySchedule }) {
  useLocale();
  const { day } = schedule;
  return (
    <div data-testid="day-intro" className="pointer-events-none fixed inset-0 z-[19] flex items-center justify-center animate-fade">
      <div className="glass-strong rounded-[var(--radius-card)] px-10 py-6 text-center shadow-[var(--shadow-float)]">
        <p className="m-0 text-[11px] font-semibold uppercase tracking-[0.22em] text-muted">{t(day.mode === "demo" ? MSG.introDemo : MSG.introLive, { date: dayDate(day.date) })}</p>
        <h2 className="m-0 mt-2 text-4xl font-semibold tracking-tight text-ink">{t(MSG.introTitle)}</h2>
      </div>
    </div>
  );
}

export function DayStrip({ view, schedule, onStop }: { view: DayView; schedule: DaySchedule; onStop: () => void }) {
  useLocale();
  const seg = schedule.segments[view.frame.segment];
  const moment = seg.kind === "moment" && seg.moment !== null ? schedule.day.moments[seg.moment] : null;
  const pct = Math.round((view.frame.elapsedMs / schedule.totalMs) * 1000) / 10;
  const caption = moment ? momentCaption(moment) : seg.kind === "fast" ? t(MSG.fast) : "";
  return (
    <div
      data-testid="day-strip"
      className="glass pointer-events-auto w-[min(760px,calc(100vw-180px))] rounded-[var(--radius-card)] border border-line-soft px-4 py-2.5 shadow-[var(--shadow-card)]"
    >
      <div className="flex items-center gap-4">
        <div className="shrink-0">
          <div className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.clock)}</div>
          <div data-testid="day-clock" className="text-2xl font-semibold tabular-nums leading-tight text-ink">{vnTime(view.frame.clock)}</div>
        </div>
        <dl className="m-0 grid min-w-0 flex-1 grid-cols-3 gap-3">
          {COUNTER_KEYS.map((k) => (
            <div key={k} data-testid={`day-counter-${k}`} className="min-w-0 rounded-xl border border-line-soft bg-card-2/60 px-3 py-1.5">
              <dt className="truncate text-[11px] uppercase tracking-wide text-muted">{t(COUNTER_LABEL[k])}</dt>
              <dd data-testid={`day-counter-${k}-value`} className="m-0 truncate text-lg font-semibold tabular-nums text-ink">{counterText(view.counters, k) ?? t(COMMON.na)}</dd>
            </div>
          ))}
        </dl>
        <div className="flex shrink-0 items-center gap-2">
          <DemoBadge />
          <Button size="sm" variant="outline" onClick={onStop} data-testid="day-stop" title={t(MSG.stopHint)} aria-label={t(MSG.stopHint)}>
            <Square aria-hidden className="h-3.5 w-3.5" />
            {t(MSG.stop)}
          </Button>
        </div>
      </div>
      <div
        role="progressbar"
        aria-label={t(MSG.progress)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
        className="mt-2 h-1 overflow-hidden rounded-full bg-line-strong"
      >
        <span aria-hidden className="block h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
      </div>
      <p data-testid="day-caption" aria-live="polite" className="m-0 mt-1.5 min-h-[18px] truncate text-[13px] text-ink-2">{caption}</p>
    </div>
  );
}
