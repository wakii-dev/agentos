/**
 * The heartbeat card (spec R-23): the status written out ("Khoẻ / Chậm / Bất thường"), the rate in jobs per minute and an
 * ECG-style line beside it. The status is never colour alone (the word is always there); with reduced motion the line
 * is still. Presentational: it is given a pulse and a scope, and knows nothing of the store.
 */
import { useMemo } from "react";
import clsx from "clsx";
import type { PulseStatus } from "@/domain/types";
import type { Pulse } from "@/engine/pulse";
import { fmt, t, useLocale, type Message } from "@/i18n";
import { DemoBadge } from "@/ui/common";
import { ecgOf } from "./ecg";
import { PULSE } from "./messages";

const W = 196;
const H = 30;

const WORD: Record<PulseStatus, Message> = { healthy: PULSE.healthy, slow: PULSE.slow, abnormal: PULSE.abnormal, resting: PULSE.resting, unknown: PULSE.unknown };
const HINT: Record<PulseStatus, Message> = { healthy: PULSE.healthyHint, slow: PULSE.slowHint, abnormal: PULSE.abnormalHint, resting: PULSE.restingHint, unknown: PULSE.unknownHint };
// Whole class names, so the stylesheet scan finds them (tokens --color-pulse-*, src/styles.css).
const TEXT: Record<PulseStatus, string> = { healthy: "text-pulse-healthy", slow: "text-pulse-slow", abnormal: "text-pulse-abnormal", resting: "text-pulse-resting", unknown: "text-pulse-unknown" };
const DOT: Record<PulseStatus, string> = { healthy: "bg-pulse-healthy", slow: "bg-pulse-slow", abnormal: "bg-pulse-abnormal", resting: "bg-pulse-resting", unknown: "bg-pulse-unknown" };

export function PulseCard({ pulse, scope, demo, still }: { pulse: Pulse; scope: string; demo: boolean; still: boolean }) {
  useLocale();
  const ecg = useMemo(() => ecgOf(pulse, W, H), [pulse]);
  const word = t(WORD[pulse.status]);
  const rate = pulse.perMinute === null ? t(PULSE.na) : t(PULSE.perMinute, { n: fmt.num(pulse.perMinute, 1) });
  return (
    <section
      data-testid="pulse-hud"
      data-status={pulse.status}
      data-scope={scope}
      aria-label={t(PULSE.region)}
      title={t(HINT[pulse.status])}
      className="glass pointer-events-auto w-[236px] rounded-xl px-3 py-2"
    >
      <header className="flex items-center justify-between gap-2">
        <span className="whitespace-nowrap text-[10px] font-medium uppercase tracking-wide text-ink-2">{t(PULSE.title)}</span>
        <span className="flex items-center gap-1.5">
          {demo && <DemoBadge />}
          <span aria-hidden className={clsx("h-2 w-2 shrink-0 rounded-full", DOT[pulse.status])} />
          <span data-testid="pulse-status" className={clsx("whitespace-nowrap text-xs font-semibold", TEXT[pulse.status])}>{word}</span>
        </span>
      </header>
      <svg data-testid="pulse-line" data-moving={!still && !ecg.flat ? "true" : "false"} role="img" aria-label={`${word}. ${rate}`} viewBox={`0 0 ${W} ${H}`} width={W} height={H} className={clsx("mt-1 block overflow-hidden", TEXT[pulse.status])}>
        <g>
          <path d={ecg.d} fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinejoin="round" strokeLinecap="round" strokeDasharray={ecg.flat ? "3 4" : undefined} opacity={ecg.flat ? 0.6 : 1} />
          {!still && !ecg.flat && ecg.cycleS > 0 && (
            <animateTransform attributeName="transform" type="translate" from="0 0" to={`${-ecg.cycleWidth} 0`} dur={`${ecg.cycleS}s`} repeatCount="indefinite" />
          )}
        </g>
      </svg>
      <footer className="mt-0.5 flex items-baseline justify-between gap-2 text-[11px] leading-4">
        <span data-testid="pulse-rate" className="whitespace-nowrap font-semibold tabular-nums text-ink">{rate}</span>
        <span data-testid="pulse-scope" className="truncate text-ink-2">{scope}</span>
      </footer>
    </section>
  );
}
