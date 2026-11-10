/**
 * The slow-machine hint (owner 2026-11-08): on "auto", once it has settled its resolution (Office3D, `armed`),
 * if the office still runs under SLOW_FPS for SLOW_FOR_MS, one calm card offers Smooth mode ("Máy đang chậm — bật chế độ Mượt?"). Once per browser
 * session, dismissed or taken; never on another quality, never during the intro. It only offers: the
 * quality changes when the visitor says so (store.setQuality, which persists it).
 */
import { useEffect, useState } from "react";
import { Gauge, X } from "lucide-react";
import { useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { SMOOTH_MSG } from "./DisplayOptionsForm";
import { MARGIN, PODS_BAND_H, TOP_BAND_BOTTOM } from "./layout";

export const SLOW_FPS = 40;
export const SLOW_FOR_MS = 5000;
/** sessionStorage: the hint has been shown this session. */
export const SMOOTH_HINT_KEY = "living-enterprise.smoothHint";

export interface SlowWatch { since: number | null }

/**
 * One frame-rate sample per second: has the office been slow for long enough? Pure. A sample at or above
 * SLOW_FPS starts the count again, so a short stall (a floor being built) never raises the hint.
 */
export function watchSlow(w: SlowWatch, fps: number, nowMs: number): { watch: SlowWatch; slow: boolean } {
  if (fps >= SLOW_FPS) return { watch: { since: null }, slow: false };
  const since = w.since ?? nowMs - 1000;
  return { watch: { since }, slow: nowMs - since >= SLOW_FOR_MS };
}

function seenThisSession(): boolean {
  try { return typeof sessionStorage !== "undefined" && sessionStorage.getItem(SMOOTH_HINT_KEY) === "1"; } catch { return false; }
}
function markSeen(): void {
  try { sessionStorage.setItem(SMOOTH_HINT_KEY, "1"); } catch { /* storage unavailable: once per page instead */ }
}

/** `armed`: "auto" has measured and settled (adaptiveQuality.settle); the frames it measured on do not count. */
export function SmoothHint({ armed = true }: { armed?: boolean }) {
  useLocale();
  const watching = useStore((s) => s.quality === "auto" && s.intro === "done") && armed;
  const setQuality = useStore((s) => s.setQuality);
  const [state, setState] = useState<"watch" | "shown" | "done">(() => (seenThisSession() ? "done" : "watch"));

  useEffect(() => {
    if (!watching || state !== "watch") return;
    let raf = 0;
    let frames = 0;
    let start = performance.now();
    let w: SlowWatch = { since: null };
    const tick = (now: number) => {
      frames++;
      if (now - start >= 1000) {
        const r = watchSlow(w, (frames * 1000) / (now - start), now);
        w = r.watch;
        frames = 0;
        start = now;
        if (r.slow) { markSeen(); setState("shown"); return; }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [watching, state]);

  if (state !== "shown" || !watching) return null;
  return (
    // Below the top band (header, KPI strip, team chips): the chrome sits above the stage, so a card up there is half covered.
    <div className="pointer-events-none absolute inset-x-0 z-30 flex justify-center" style={{ top: TOP_BAND_BOTTOM + PODS_BAND_H + MARGIN }}>
      <div role="status" aria-live="polite" data-testid="smooth-hint" className="glass-strong pointer-events-auto flex items-center gap-2 rounded-full border border-line-soft py-1 pl-3 pr-1 text-xs text-ink animate-rise">
        <Gauge aria-hidden className="h-3.5 w-3.5 text-muted" />
        <span>{t(SMOOTH_MSG.slow)}</span>
        <button type="button" data-testid="smooth-hint-on" onClick={() => { setQuality("smooth"); setState("done"); }} className="rounded-full bg-accent-soft px-2.5 py-1 font-medium text-ink hover:bg-accent">
          {t(SMOOTH_MSG.turnOn)}
        </button>
        <button type="button" aria-label={t(SMOOTH_MSG.dismiss)} title={t(SMOOTH_MSG.dismiss)} data-testid="smooth-hint-dismiss" onClick={() => setState("done")} className="rounded-full p-1 text-muted hover:bg-card-2 hover:text-ink">
          <X aria-hidden className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
