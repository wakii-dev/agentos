/**
 * The left card of X-Ray (spec R-24, R-21). With no department in focus: every department ranked by the lens,
 * the floor it is on, its number; one click flies there (`focusDepartment`), floors upstairs included. With one
 * in focus: its five numbers, and on the Bottleneck lens what waits, how long, the approver's title (never a
 * name) and the cost of waiting, longest first. Waiting for an approver is a control step, never an error.
 */
import clsx from "clsx";
import { ArrowLeft } from "lucide-react";
import { t, useLocale } from "@/i18n";
import { XRAY_LENSES, type DepartmentId, type WorkFeed, type XrayLens } from "@/domain/types";
import type { XrayCell, XrayView } from "@/engine/xray";
import { useStore } from "@/engine/store";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { floorOfDepartment } from "@/scene/floorplan";
import { XRAY_NA_HEX, xrayScaleOf } from "@/scene/sharedUniforms";
import { delayText, durationText, valueText } from "./format";
import { XRAY_MSG as MSG } from "./messages";
import { WaitList } from "./XrayWaits";

const swatch = (view: XrayView, c: XrayCell | undefined) => (c?.step === null || c?.step === undefined ? XRAY_NA_HEX : xrayScaleOf(view.lens)[c.step]);
const floorName = (g: DepartmentId) => { const f = floorOfDepartment({ id: g }); return f === 0 ? t(MSG.ground) : t(MSG.floor, { n: f }); };

function Ranking({ view }: { view: XrayView }) {
  const rows = [...view.order].sort((a, b) => (view.cells[b]?.value ?? -1) - (view.cells[a]?.value ?? -1) || (a < b ? -1 : 1));
  return (
    <>
      <h2 className="m-0 text-[13px] font-semibold text-ink">{t(MSG.ranking, { lens: t(MSG[view.lens]).toLowerCase() })}</h2>
      <ol data-testid="xray-ranking" className="m-0 mt-2 list-none space-y-0.5 p-0">
        {rows.map((g) => {
          const c = view.cells[g];
          return (
            <li key={g}>
              <button
                type="button"
                data-testid={`xray-rank-${g}`}
                data-value={c?.value ?? "na"}
                aria-label={t(MSG.showDept, { dept: t(DEPARTMENT_SHORT[g]) })}
                onClick={() => useStore.getState().focusDepartment(g)}
                className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-accent"
              >
                <span aria-hidden className="h-3 w-3 shrink-0 rounded-sm" style={{ background: swatch(view, c) }} />
                <span className="min-w-0 flex-1 text-[12px] leading-tight text-ink">{t(DEPARTMENT_SHORT[g])}</span>
                <span className="shrink-0 text-[10px] text-muted">{floorName(g)}</span>
                <span className={clsx("ml-auto max-w-[150px] shrink-0 text-right text-[12px] font-semibold leading-tight tabular-nums", c?.value === null ? "text-muted" : "text-ink")}>{valueText(view.unit, c?.value ?? null, c)}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </>
  );
}

function Detail({ id, all, lens, feed }: { id: DepartmentId; all: Record<XrayLens, XrayView>; lens: XrayLens; feed: WorkFeed }) {
  const view = all[lens];
  const c = view.cells[id];
  const back = () => { useStore.getState().focusDepartment(null); useStore.getState().setCameraPreset("floor-2"); };
  return (
    <div data-testid="xray-detail" data-group={id}>
      <header className="flex items-center gap-2">
        <button type="button" onClick={back} aria-label={t(MSG.back)} data-testid="xray-back" className="rounded-md p-1 text-muted hover:bg-accent-soft hover:text-ink">
          <ArrowLeft aria-hidden className="h-4 w-4" />
        </button>
        <span aria-hidden className="h-3 w-3 shrink-0 rounded-sm" style={{ background: swatch(view, c) }} />
        <h2 className="m-0 min-w-0 flex-1 text-[14px] font-semibold leading-tight text-ink">{t(DEPARTMENT_SHORT[id])}</h2>
        <span className="text-[11px] text-muted">{floorName(id)}</span>
      </header>
      <p data-testid="xray-detail-value" className="m-0 mt-2 text-[22px] font-semibold tabular-nums text-ink">{valueText(view.unit, c?.value ?? null, c)}</p>
      <dl className="m-0 mt-2 space-y-0.5">
        {XRAY_LENSES.filter((l) => l !== lens).map((l) => {
          const o = all[l].cells[id];
          return (
            <div key={l} data-testid={`xray-detail-${l}`} className="flex items-baseline justify-between gap-3 border-b border-line-soft py-0.5">
              <dt className="text-[11px] text-muted">{t(MSG[l])}</dt>
              <dd className="m-0 text-right text-[12px] font-semibold tabular-nums text-ink">{valueText(all[l].unit, o?.value ?? null, o)}</dd>
            </div>
          );
        })}
      </dl>
      {lens === "bottleneck" && c && (
        <>
          <p className="m-0 mt-2 text-[12px] text-ink">{t(MSG.waitCost)}: <strong data-testid="xray-detail-wait-cost" className="tabular-nums">{delayText(c.delay)}</strong>
            {c.waits[0] && <span className="text-muted"> · {t(MSG.waitedFor, { d: durationText(c.waits[0].waitMs) })}</span>}
          </p>
          <WaitList cell={c} feed={feed} />
        </>
      )}
    </div>
  );
}

export function XrayPanel({ all, lens, feed }: { all: Record<XrayLens, XrayView>; lens: XrayLens; feed: WorkFeed }) {
  useLocale();
  const focused = useStore((s) => s.focusedDepartment);
  const view = all[lens];
  return (
    <section data-testid="xray-panel" className="glass pointer-events-auto max-h-full w-[320px] overflow-y-auto rounded-[var(--radius-card)] border border-line-soft px-3 py-2.5 shadow-[var(--shadow-card)]">
      {focused && view.cells[focused] ? <Detail id={focused} all={all} lens={lens} feed={feed} /> : <Ranking view={view} />}
    </section>
  );
}
