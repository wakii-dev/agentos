/**
 * The summary card at the end of the 60 s (spec R-20): the three numbers (the counters' last values, the
 * same text), the three highlighted moments, Xem lại and Đóng. Live adds why a number is N/A or a minimum.
 * A dialog: focus stays inside it, Esc closes (useFocusTrap).
 */
import { useRef } from "react";
import { Film, X } from "lucide-react";
import { COMMON, t, useLocale } from "@/i18n";
import type { Counters, DaySchedule } from "@/engine/dayReplay";
import { Button, DemoBadge } from "@/ui/common";
import { useFocusTrap } from "@/ui/shell/useFocusTrap";
import { COUNTER_KEYS, COUNTER_LABEL, counterText, dayDate, momentCaption, vnTime } from "./format";
import { DAY_MSG as MSG } from "./messages";

function liveNotes(schedule: DaySchedule, counters: Counters): string[] {
  const tot = schedule.day.totals;
  if (tot.kind !== "count") return [];
  if (!tot.runsKnown) return [t(MSG.liveNoRuns)];
  const notes: string[] = [];
  if (tot.atLeast) notes.push(t(MSG.liveAtLeast));
  if (tot.asOf < schedule.day.endMs) notes.push(t(MSG.liveUntil, { time: vnTime(tot.asOf) }));
  if (counters.hours === null || counters.usd === null) notes.push(t(MSG.liveNoHours));
  return notes;
}

export function DaySummary({ schedule, counters, onReplay, onClose }: { schedule: DaySchedule; counters: Counters; onReplay: () => void; onClose: () => void }) {
  useLocale();
  const ref = useRef<HTMLElement>(null);
  useFocusTrap(ref, true, onClose);
  const { day } = schedule;
  const highlights = day.moments.filter((m) => m.highlight);
  const notes = liveNotes(schedule, counters);
  return (
    <div className="pointer-events-none fixed inset-0 z-[25] flex items-center justify-center p-6">
      <section
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby="day-summary-title"
        data-testid="day-summary"
        tabIndex={-1}
        className="glass-strong pointer-events-auto w-[min(720px,100%)] rounded-[var(--radius-card)] px-6 py-5 shadow-[var(--shadow-float)] animate-rise"
      >
        <header className="flex items-start justify-between gap-3">
          <div>
            <h2 id="day-summary-title" className="m-0 text-xl font-semibold tracking-tight text-ink">{t(MSG.summaryTitle)}</h2>
            <p className="m-0 mt-0.5 text-xs text-muted">{t(MSG.summaryDay, { date: dayDate(day.date) })}</p>
          </div>
          <DemoBadge />
        </header>
        <dl className="m-0 mt-4 grid grid-cols-3 gap-3">
          {COUNTER_KEYS.map((k) => (
            <div key={k} className="rounded-xl border border-line-soft bg-card-2/60 px-4 py-3">
              <dt className="text-[11px] uppercase tracking-wide text-muted">{t(COUNTER_LABEL[k])}</dt>
              <dd data-testid={`day-summary-${k}`} className="m-0 mt-1 text-3xl font-semibold tabular-nums text-ink">{counterText(counters, k) ?? t(COMMON.na)}</dd>
            </div>
          ))}
        </dl>
        <h3 className="m-0 mt-4 text-[11px] font-semibold uppercase tracking-wide text-muted">{t(MSG.highlights)}</h3>
        {highlights.length > 0 ? (
          <ol className="m-0 mt-1.5 list-none space-y-1.5 p-0">
            {highlights.map((m) => (
              <li key={m.id} data-testid="day-summary-moment" className="rounded-lg border border-line-soft px-3 py-1.5 text-[13px] text-ink-2">{momentCaption(m)}</li>
            ))}
          </ol>
        ) : <p className="m-0 mt-1.5 text-[13px] text-muted">{t(MSG.noHighlights)}</p>}
        {notes.map((n) => <p key={n} data-testid="day-note" className="m-0 mt-2 text-[12px] text-muted">{n}</p>)}
        <footer className="mt-4 flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onReplay} data-testid="day-replay"><Film aria-hidden className="h-4 w-4" />{t(MSG.replay)}</Button>
          <Button variant="primary" size="sm" onClick={onClose} data-testid="day-close"><X aria-hidden className="h-4 w-4" />{t(MSG.close)}</Button>
        </footer>
      </section>
    </div>
  );
}
