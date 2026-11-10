/**
 * Forecast overlays (spec R-25, R-26): while "Hai tương lai" is on, the office is split down the middle, left
 * "Hiện tại", right "Mô phỏng dự báo", and each half carries its HUD (throughput, cost a month, time to clear
 * the backlog, today's SLA). The scrubber runs both futures 0–20 working days ahead; Esc or "Đóng" closes it.
 * The What-If section itself lives in ui/economy. The forecast label is always on, whatever the DEMO switch
 * says (ui/common/provenanceLabels.ts). The office's name tags step aside while the split is on: they are
 * placed for one camera, and each half now has its own.
 */
import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { fmt, t, useLocale } from "@/i18n";
import { FUTURE_DAYS_MAX } from "@/domain/forecast";
import { useStore } from "@/engine/store";
import { IconButton, Kbd } from "@/ui/common";
import { PROVENANCE_COPY } from "@/ui/common/provenanceLabels";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { TOP_BAND_BOTTOM } from "@/ui/shell/layout";
import { clockText } from "@/ui/xray/format";
import { SPLIT } from "./messages";
import { SplitHalf } from "./SplitHalf";
import { useForecast } from "./useForecast";

/** The name-tag layer (scene/Nameplate.tsx) is placed for one full-frame camera: hidden while split. */
function useHideTags(on: boolean): void {
  useEffect(() => {
    if (!on) return;
    const layer = document.querySelector<HTMLElement>('[data-testid="nameplate-layer"]');
    if (!layer) return;
    const was = layer.style.display;
    layer.style.display = "none";
    return () => { layer.style.display = was; };
  }, [on]);
}

export function ForecastOverlay() {
  const split = useStore((s) => s.split);
  useHideTags(split);
  return split ? <Split /> : null;
}

function Split() {
  useLocale();
  const groupId = useStore((s) => s.whatIf?.groupId ?? null);
  const f = useForecast(groupId);
  const [days, setDays] = useState(0);
  const close = () => useStore.getState().setSplit(false);

  // Esc closes from anywhere; capture phase, before a drawer's own Esc.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      useStore.getState().setSplit(false);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  return (
    <section role="region" aria-label={t(SPLIT.region)} data-testid="forecast-split" data-split="on" className="pointer-events-none fixed inset-0 z-20">
      <div aria-hidden data-testid="split-divider" className="absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 bg-ink/40 shadow-[0_0_12px_rgba(0,0,0,0.6)]" />
      <div className="absolute inset-x-0 flex flex-col items-center gap-2" style={{ top: TOP_BAND_BOTTOM + 8 }}>
        <div className="glass pointer-events-auto flex items-center gap-3 rounded-2xl px-3 py-2">
          <p data-testid="split-forecast-label" className="m-0 text-xs font-semibold text-ink">
            {t(PROVENANCE_COPY.forecast)}{groupId && <span className="font-normal text-ink-2"> · {t(DEPARTMENT_SHORT[groupId])}</span>}
            {f && <span data-testid="split-as-of" className="font-normal tabular-nums text-muted"> · {t(SPLIT.asOf, { t: clockText(f.ctx.now) })}</span>}
          </p>
          <label className="flex items-center gap-2 text-[11px] text-muted">
            <span>{t(SPLIT.scrubber)}</span>
            <input
              type="range" min={0} max={FUTURE_DAYS_MAX} step={1} value={days} onChange={(e) => setDays(Number(e.target.value))}
              aria-label={t(SPLIT.scrubber)} aria-valuetext={t(SPLIT.days, { d: fmt.int(days) })} data-testid="split-scrubber" className="w-40"
            />
            <span className="w-24 tabular-nums text-ink" data-testid="split-days">{t(SPLIT.days, { d: fmt.int(days) })}</span>
          </label>
          <span className="hidden text-[11px] text-muted lg:inline"><Kbd>Esc</Kbd></span>
          <IconButton label={t(SPLIT.close)} onClick={close} data-testid="split-close"><X size={15} aria-hidden /></IconButton>
        </div>
        {f && (
          <div className="grid w-full grid-cols-2 gap-4">
            <div className="flex justify-end"><SplitHalf f={f} side={f.forecast.now} days={days} simulated={false} /></div>
            <div className="flex justify-start"><SplitHalf f={f} side={f.forecast.next} days={days} simulated /></div>
          </div>
        )}
      </div>
    </section>
  );
}
