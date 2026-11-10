/**
 * A number arriving rather than appearing: quick start, soft landing, exactly on target at the end.
 * Restrained on purpose (one pass, about a second and a half, no overshoot). `animate: false`
 * (reduced motion) returns the target straight away. `from` (default 0) is where the count starts: a
 * figure that grows counts from what it showed, not from nothing.
 *
 * The frames come from requestAnimationFrame, which a busy renderer starves (a software-rendered 3D
 * stage may paint a few frames a second); a timer therefore snaps the figure to the exact target when
 * the duration is up, whether or not a last frame arrived. The number on screen after `durationMs`
 * is the target, never a frame short of it.
 */
import { useEffect, useState } from "react";

const DEFAULT_MS = 1400;

/** Ease-out cubic. Pure, and exact at both ends, so the last frame is the real number. */
export function countUpAt(target: number, elapsedMs: number, durationMs: number, from = 0): number {
  if (durationMs <= 0 || elapsedMs >= durationMs) return target;
  if (elapsedMs <= 0) return from;
  const left = 1 - elapsedMs / durationMs;
  return from + (target - from) * (1 - left * left * left);
}

export function useCountUp(target: number, animate: boolean, durationMs = DEFAULT_MS, from = 0): number {
  const [value, setValue] = useState(animate ? from : target);
  useEffect(() => {
    if (!animate) { setValue(target); return; }
    let raf = 0;
    let start: number | null = null;
    const frame = (now: number) => {
      start ??= now;
      const elapsed = now - start;
      setValue(countUpAt(target, elapsed, durationMs, from));
      if (elapsed < durationMs) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    const snap = window.setTimeout(() => { cancelAnimationFrame(raf); setValue(target); }, durationMs);
    return () => { cancelAnimationFrame(raf); window.clearTimeout(snap); };
  }, [target, animate, durationMs, from]);
  return value;
}
