/** Compact event list with icons + clocks; optional "jump" (Time Travel) and active-row marker. */
import clsx from "clsx";
import { fmt, t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import type { Mission, MissionEvent, Worker } from "@/domain/types";
import { TRANSPORT } from "./messages";
import { describeEvent, EVENT_ICON, EVENT_TONE, type EventTone } from "./eventIcons";

const TONE_TEXT: Record<EventTone, string> = {
  ok: "text-status-ok", warn: "text-status-warn", err: "text-status-err", info: "text-status-info", idle: "text-status-idle", ai: "text-ai",
};

export function EventList({ events, mission, workers, onJump, activeIndex, newestFirst = false, max, testId, className }: {
  events: readonly MissionEvent[];
  mission: Mission;
  workers: readonly Worker[];
  onJump?: (tMs: number) => void;
  /** Index (in `events`) of the last passed event — rows after it render dimmed. */
  activeIndex?: number;
  newestFirst?: boolean;
  max?: number;
  testId?: string;
  className?: string;
}) {
  useLocale();
  const humans = useStore((s) => s.humans);
  const indexed = events.map((ev, i) => ({ ev, i }));
  const ordered = newestFirst ? [...indexed].reverse() : indexed;
  const shown = max ? ordered.slice(0, max) : ordered;
  return (
    <ol data-testid={testId} className={clsx("space-y-1", className)}>
      {shown.map(({ ev, i }) => {
        const Icon = EVENT_ICON[ev.type];
        const clock = fmt.clock(mission.startedAt, ev.t);
        const future = activeIndex !== undefined && i > activeIndex;
        const current = activeIndex !== undefined && i === activeIndex;
        const sentence = describeEvent(ev, mission, workers, humans);
        const body = (
          <>
            <Icon size={14} aria-hidden className={clsx("mt-0.5 shrink-0", TONE_TEXT[EVENT_TONE[ev.type]])} />
            <span className="shrink-0 font-mono text-[10px] tabular-nums text-muted">{clock}</span>
            <span className="min-w-0 flex-1 text-xs leading-snug text-ink-2">{sentence}</span>
          </>
        );
        const cls = clsx("flex w-full items-start gap-2 rounded-lg px-2 py-1 text-left", future && "opacity-45", current && "bg-accent-soft");
        return (
          <li key={`${ev.t}-${i}`} aria-current={current ? "step" : undefined}>
            {onJump
              ? <button type="button" className={clsx(cls, "hover:bg-card-2")} aria-label={t(TRANSPORT.jumpTo, { clock })} onClick={() => onJump(ev.t)}>{body}</button>
              : <div className={cls}>{body}</div>}
          </li>
        );
      })}
    </ol>
  );
}
