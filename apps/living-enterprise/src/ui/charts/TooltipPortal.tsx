/** Portal tooltip (interaction.md): values lead, labels follow; series keyed by a short colour stroke. */
import { createPortal } from "react-dom";
import type { TooltipState } from "./useTooltip";

const W = 220;

export function TooltipPortal({ tip }: { tip: TooltipState }) {
  if (typeof document === "undefined") return null;
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const left = Math.max(8, Math.min(vw - W - 8, tip.x + 14));
  const top = Math.max(8, tip.y - 12);
  return createPortal(
    <div role="tooltip" data-testid="chart-tooltip" className="glass-strong pointer-events-none fixed z-50 rounded-xl px-3 py-2 text-xs animate-fade" style={{ left, top, width: W }}>
      {tip.title && <div className="mb-1 text-[11px] font-medium leading-snug text-muted">{tip.title}</div>}
      <ul className="space-y-0.5">
        {tip.rows.map((r) => (
          <li key={r.key} className="flex items-center justify-between gap-2">
            <span className="flex min-w-0 items-center gap-1.5 text-ink-2">
              {r.color && <span aria-hidden className={r.shape === "rect" ? "h-2.5 w-2.5 shrink-0 rounded-[3px]" : "h-0.5 w-3 shrink-0 rounded-full"} style={{ background: r.color }} />}
              <span className="min-w-0 leading-snug">{r.label}</span>
            </span>
            <strong className="shrink-0 font-semibold tabular-nums text-ink">{r.value}</strong>
          </li>
        ))}
      </ul>
    </div>,
    document.body,
  );
}
