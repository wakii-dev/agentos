/**
 * The 5-lens strip and the one legend of the lens (spec R-24): the scale (5 steps of one hue, warm for the
 * bottleneck), its min–max and unit, the neutral N/A swatch, the whole company's figure, where the numbers
 * come from and when. Never colour alone: every step has its numbers written beside it.
 */
import clsx from "clsx";
import { t, useLocale } from "@/i18n";
import { XRAY_LENSES, type XrayLens } from "@/domain/types";
import type { XrayView } from "@/engine/xray";
import { useStore } from "@/engine/store";
import { Chip, DemoBadge } from "@/ui/common";
import { assumedLabel } from "@/ui/common/provenanceLabels";
import { XRAY_NA_HEX, xrayScaleOf } from "@/scene/sharedUniforms";
import { clockText, delayText, scaleText, unitText, valueText } from "./format";
import { XRAY_MSG as MSG } from "./messages";

const HINT: Record<XrayLens, typeof MSG.wipHint> = { wip: MSG.wipHint, backlog: MSG.backlogHint, overload: MSG.overloadHint, cost: MSG.costHint, bottleneck: MSG.bottleneckHint };

export function LensStrip({ lens }: { lens: XrayLens }) {
  useLocale();
  return (
    <div role="radiogroup" aria-label={t(MSG.lenses)} data-testid="xray-lenses" className="flex flex-wrap justify-center gap-1">
      {XRAY_LENSES.map((l) => (
        <button
          key={l}
          type="button"
          role="radio"
          aria-checked={l === lens}
          data-testid={`xray-lens-${l}`}
          onClick={() => useStore.getState().setXray(true, l)}
          className={clsx(
            "rounded-full border px-3 py-1 text-[12px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-accent",
            l === lens ? "border-accent bg-accent text-accent-ink" : "border-line bg-bg/40 text-ink-2 hover:bg-accent-soft hover:text-ink",
          )}
        >
          {t(MSG[l])}
        </button>
      ))}
    </div>
  );
}

function Source({ view }: { view: XrayView }) {
  if (view.provenance === "assumed" && view.assumptions) return <Chip tone="warn" testId="xray-assumed">{assumedLabel(view.assumptions)}</Chip>;
  return view.mode === "demo" ? <DemoBadge /> : <span className="text-[11px] text-muted">{t(MSG.sourceLive)}</span>;
}

export function XrayLegend({ view }: { view: XrayView }) {
  useLocale();
  const scale = xrayScaleOf(view.lens);
  const max = view.scale.max;
  const known = view.order.some((g) => view.cells[g]?.value !== null);
  const total = view.lens === "cost" && view.total.window
    ? t(MSG.companyCost, { from: view.total.window.from, to: view.total.window.to })
    : t(MSG.company);
  return (
    <section data-testid="xray-legend" data-lens={view.lens} data-unit={view.unit} data-min={view.scale.min} data-max={max ?? "na"} className="w-full">
      <p className="m-0 text-center text-[12px] text-ink-2">{t(HINT[view.lens])}</p>
      <div className="mt-1.5 flex items-center gap-2">
        <span data-testid="xray-legend-min" className="w-[72px] shrink-0 text-right text-[11px] tabular-nums text-muted">{scaleText(view.unit, view.scale.min)}</span>
        <div aria-hidden className="flex h-2.5 flex-1 overflow-hidden rounded-full">
          {scale.map((hex) => <span key={hex} className="flex-1" style={{ background: hex }} />)}
        </div>
        <span data-testid="xray-legend-max" className="w-[96px] shrink-0 text-[11px] tabular-nums text-muted">{max === null ? t(MSG.na) : scaleText(view.unit, max)}</span>
        <span className="flex shrink-0 items-center gap-1 text-[11px] text-muted"><span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: XRAY_NA_HEX }} />{t(MSG.naSwatch)}</span>
      </div>
      <p className="m-0 mt-1 text-center text-[11px] text-muted">
        <span data-testid="xray-legend-unit">{unitText(view.unit)}</span> · {view.scale.fixed ? t(MSG.fixed) : t(MSG.relative)}
      </p>
      <div className="mt-1.5 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[12px]">
        <span data-testid="xray-total" className="text-ink">
          {total}: <strong className="tabular-nums">{valueText(view.unit, view.total.value)}</strong>
          {view.lens === "bottleneck" && <> · {t(MSG.waitCost)} <strong data-testid="xray-total-cost" className="tabular-nums">{delayText(view.total.delay)}</strong></>}
        </span>
        <Source view={view} />
        {view.asOf > 0 && <span className="text-[11px] text-muted">{t(MSG.asOf, { t: clockText(view.asOf) })}</span>}
      </div>
      {view.mode === "live" && !known && (
        <p data-testid="xray-live-na" className="m-0 mt-1 text-center text-[11px] text-status-warn">{view.lens === "cost" ? t(MSG.costLiveNa) : t(MSG.liveNa)}</p>
      )}
    </section>
  );
}
