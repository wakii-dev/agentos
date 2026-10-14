import { useEffect, useState } from 'react';

/**
 * useElapsed — a live "stopwatch" string for a running step.
 *
 * Given the step's ISO `startedAt` and whether it has reached a terminal state,
 * returns the elapsed wall-clock time as a string that ticks once per second
 * while running and FREEZES (interval cleared) the moment the step is terminal
 * or has no start time.
 *
 * Format: `mm:ss` (e.g. `00:12`, `07:45`) and `h:mm:ss` once it reaches an hour
 * (e.g. `1:02:09`). Returns `''` when there is no valid start time so the caller
 * can simply not render the clock.
 *
 * Pure / SSR-safe: the initial value is computed synchronously (so the first
 * paint already shows a sensible number) and the `setInterval` only ever runs
 * inside `useEffect` (client-only); the interval is always cleared on unmount or
 * when the step stops running.
 */

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;

const pad2 = (n: number): string => String(n).padStart(2, '0');

/** Format a whole number of seconds → `mm:ss`, or `h:mm:ss` when >= 1 hour. */
export function formatElapsed(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(s / SECONDS_PER_HOUR);
  const minutes = Math.floor((s % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE);
  const seconds = s % SECONDS_PER_MINUTE;
  return hours >= 1
    ? `${hours}:${pad2(minutes)}:${pad2(seconds)}`
    : `${pad2(minutes)}:${pad2(seconds)}`;
}

function secondsSince(startMs: number, nowMs: number): number {
  return Math.max(0, Math.floor((nowMs - startMs) / MS_PER_SECOND));
}

export function useElapsed(
  startedAt: string | null | undefined,
  isTerminal: boolean,
): string {
  const startMs = startedAt ? Date.parse(startedAt) : Number.NaN;
  const hasStart = !Number.isNaN(startMs);
  // Live = we have a real start time AND the step has not finished yet.
  const live = hasStart && !isTerminal;

  const [seconds, setSeconds] = useState<number>(() =>
    hasStart ? secondsSince(startMs, Date.now()) : 0,
  );

  useEffect(() => {
    if (!hasStart) return;
    // Re-sync immediately (covers prop changes + the initial mount tick).
    setSeconds(secondsSince(startMs, Date.now()));
    if (!live) return; // terminal → settle to the final value, do NOT tick.
    const id = setInterval(() => {
      setSeconds(secondsSince(startMs, Date.now()));
    }, MS_PER_SECOND);
    return () => clearInterval(id);
  }, [live, hasStart, startMs]);

  if (!hasStart) return '';
  return formatElapsed(seconds);
}
