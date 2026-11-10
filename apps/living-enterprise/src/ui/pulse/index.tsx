/**
 * The company heartbeat HUD (spec R-23), bottom-left over the stage: an ECG line, the status written out ("Khoẻ / Chậm /
 * Bất thường"), and jobs per minute; a person or department under the pointer shows its own team's pulse. Numbers from
 * engine/pulse.ts on engine/signals.ts, the one signal layer. Live without 30 minutes of history, or without its stream,
 * says "Chưa đủ dữ liệu" and draws a flat dashed line: no interpolation.
 *
 * It sits in the free corner beside the rail, above the timeline when that shows. When the mission card (an approval, the
 * cost) takes the same corner, this card steps up above it instead of covering it. A secondary feature: off until the
 * "Thêm" menu turns it on (`store.cards.pulse`).
 */
import { useEffect, useRef, useState } from "react";
import { useStore } from "@/engine/store";
import { BOTTOM_INSET, MARGIN, RAIL_W } from "@/ui/shell/layout";
import { useLayer } from "@/ui/shell/useLayer";
import { PulseCard } from "./PulseCard";
import { usePulseView } from "./usePulseView";

const GAP = 8;
const POLL_MS = 250;
/** Cards that share this corner. */
const NEIGHBOURS = ['[data-testid="mission-hud"]'];

/** How far to lift a card of `own` so it clears every rect in `others` that it overlaps. Pure. */
export function liftAbove(own: { left: number; top: number; right: number; bottom: number }, others: readonly { left: number; top: number; right: number; bottom: number }[]): number {
  let lift = 0;
  for (const o of others) {
    const across = Math.min(own.right, o.right) - Math.max(own.left, o.left) > 0;
    const down = Math.min(own.bottom - lift, o.bottom) - Math.max(own.top - lift, o.top) > 0;
    if (across && down) lift = Math.max(lift, own.bottom - o.top + GAP);
  }
  return lift;
}

export function PulseHud() {
  // A secondary feature (owner 2026-11-08): only once the "Thêm" menu has turned the HUD on.
  const ready = useStore((s) => s.cards.pulse && s.intro === "done" && !s.presentation.active);
  const demo = useStore((s) => s.mode === "demo");
  const still = useStore((s) => s.reducedMotion);
  const timeline = useLayer("timeline");
  const { pulse, scope, scopeId } = usePulseView();
  const ref = useRef<HTMLDivElement>(null);
  const [lift, setLift] = useState(0);

  useEffect(() => {
    if (!ready) return;
    const place = () => {
      const el = ref.current;
      if (!el) return;
      // Where it stands without a lift: the layout box, which a transform (and its transition) does not move.
      const own = { left: el.offsetLeft, right: el.offsetLeft + el.offsetWidth, top: el.offsetTop, bottom: el.offsetTop + el.offsetHeight };
      const others = NEIGHBOURS.flatMap((q) => Array.from(document.querySelectorAll(q))).map((n) => n.getBoundingClientRect()).filter((b) => b.width > 0 && b.height > 0);
      const next = liftAbove(own, others);
      setLift((prev) => (prev === next ? prev : next));
    };
    place();
    const id = window.setInterval(place, POLL_MS);
    return () => window.clearInterval(id);
  }, [ready]);

  if (!ready) return null;
  return (
    <div
      ref={ref}
      data-testid="pulse-hud-slot"
      className="pointer-events-none fixed z-20 transition-transform duration-300 ease-out"
      style={{ left: MARGIN + RAIL_W + MARGIN, bottom: timeline ? BOTTOM_INSET : MARGIN + 6, transform: `translateY(${-lift}px)` }}
    >
      <PulseCard key={scopeId} pulse={pulse} scope={scope} demo={demo} still={still} />
    </div>
  );
}
