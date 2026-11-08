/**
 * "Thử nếu như" (spec R-25, replaces the old linear estimate): pick a department, move three sliders (digital
 * workers, capacity each, budget a month) and read the two futures side by side, today's team | the assumed
 * team, with every assumption on screen; "Xem hai tương lai" opens the split office (R-26). A forecast, never
 * a result: the label says so always, whatever the DEMO switch says. State is `store.whatIf` (openWhatIf /
 * setWhatIf), so the coordinator's "Thử nếu như" (T-17) arrives here filled in. Demo and Live; Live shows N/A
 * where the platform has no number and "theo giả định" where the table gave one (R-32).
 */
import { useEffect, useRef, useState } from "react";
import { FlaskConical, Split } from "lucide-react";
import { fmt, t } from "@/i18n";
import type { DepartmentId, WhatIfChange } from "@/domain/types";
import { useStore } from "@/engine/store";
import { Button, DemoBadge } from "@/ui/common";
import { Disclosure, Select } from "@/ui/charts";
import { PROVENANCE_COPY } from "@/ui/common/provenanceLabels";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { forecastGroups } from "@/ui/forecast/base";
import { FORECAST } from "@/ui/forecast/messages";
import { BUDGET_STEP_USD, limitsOf, startChange } from "@/ui/forecast/model";
import { usdText } from "@/ui/forecast/format";
import { readForecastContext, useForecast } from "@/ui/forecast/useForecast";
import { WhatIfAssumptions } from "./WhatIfAssumptions";
import { WhatIfColumns } from "./WhatIfColumns";

function Range({ label, value, min, max, step, text, onChange, testId }: {
  label: string; value: number; min: number; max: number; step: number; text: string; onChange: (v: number) => void; testId: string;
}) {
  return (
    <label className="block">
      <span className="flex items-baseline justify-between text-[11px] text-muted">
        <span>{label}</span>
        <span className="font-semibold tabular-nums text-ink" data-testid={`${testId}-value`}>{text}</span>
      </span>
      <input type="range" min={min} max={max} step={step} value={value} aria-label={label} aria-valuetext={text} data-testid={testId}
        onChange={(e) => onChange(Number(e.target.value))} className="mt-1 w-full accent-[var(--color-accent)]" />
    </label>
  );
}

export function WhatIfSection() {
  const mode = useStore((s) => s.mode);
  const workers = useStore((s) => s.workers);
  const whatIf = useStore((s) => s.whatIf);
  const groups = forecastGroups(mode, workers);
  const [picked, setPicked] = useState<DepartmentId | null>(null);
  const groupId = whatIf?.groupId ?? (picked && groups.includes(picked) ? picked : groups[0] ?? null);
  const f = useForecast(groupId);
  const root = useRef<HTMLDivElement>(null);
  // Arriving filled in (the proposal's "Thử nếu như"): open and in view at once.
  useEffect(() => { if (useStore.getState().whatIf) root.current?.scrollIntoView?.({ block: "start" }); }, []);

  const change = (patch: Partial<Omit<WhatIfChange, "groupId">>) => {
    if (!f) return;
    const s = useStore.getState();
    if (s.whatIf?.groupId === f.ctx.groupId) s.setWhatIf(patch);
    else s.openWhatIf({ ...f.change, ...patch });
  };
  const pick = (g: DepartmentId) => {
    setPicked(g);
    useStore.getState().openWhatIf(startChange(readForecastContext(useStore.getState(), g)));
  };
  const openSplit = () => {
    if (!f) return;
    const s = useStore.getState();
    if (s.whatIf?.groupId !== f.ctx.groupId) s.openWhatIf(f.change);
    useStore.getState().setSplit(true);
  };

  const lim = f ? limitsOf(f.ctx) : null;
  const c = f?.change;
  return (
    <div ref={root}>
      <Disclosure title={<span className="inline-flex items-center gap-1.5"><FlaskConical size={13} aria-hidden />{t(FORECAST.title)}</span>} defaultOpen={!!whatIf} testId="economy-what-if">
        <div className="flex flex-wrap items-center gap-1.5">
          <p data-testid="what-if-forecast-label" className="m-0 rounded-md border border-accent/40 bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-ink">{t(PROVENANCE_COPY.forecast)}</p>
          {mode === "demo" && <DemoBadge />}
        </div>
        <p className="text-[11px] leading-snug text-muted">{t(FORECAST.lead)}</p>
        {mode === "live" && <p data-testid="what-if-live-note" className="text-[11px] leading-snug text-muted">{t(FORECAST.liveNote)}</p>}
        {groups.length > 0 && groupId && (
          <Select label={t(FORECAST.group)} value={groupId} onChange={(v) => pick(v as DepartmentId)} testId="what-if-scope" className="w-full">
            {groups.map((g) => <option key={g} value={g}>{t(DEPARTMENT_SHORT[g])}</option>)}
          </Select>
        )}
        {f && lim && c && (
          <>
            <WhatIfColumns f={f} />
            <div className="space-y-2" data-testid="what-if-controls">
              <Range label={t(FORECAST.workers)} value={c.workers} min={0} max={lim.workersMax} step={1} text={fmt.int(f.forecast.change.workers)} onChange={(v) => change({ workers: v })} testId="what-if-workers" />
              <Range label={t(FORECAST.capacity)} value={c.capacity} min={lim.capacityMin} max={lim.capacityMax} step={0.1} text={t(FORECAST.times, { m: fmt.num(f.forecast.change.capacity, 1) })} onChange={(v) => change({ capacity: v })} testId="what-if-capacity" />
              <Range label={t(FORECAST.budget)} value={Math.min(c.budgetUsd, lim.budgetMax)} min={0} max={lim.budgetMax} step={BUDGET_STEP_USD} text={usdText(c.budgetUsd) ?? ""} onChange={(v) => change({ budgetUsd: v })} testId="what-if-budget" />
            </div>
            {f.forecast.clamped && <p className="text-[11px] text-muted" data-testid="what-if-clamped">{t(FORECAST.clamped, { max: fmt.int(lim.workersMax) })}</p>}
            {f.forecast.overBudget && (
              <p role="status" data-testid="what-if-over-budget" className="rounded-md border border-status-warn/50 bg-status-warn-bg px-2 py-1 text-[11px] font-medium text-status-warn">
                {t(FORECAST.overBudget, { cost: usdText(f.forecast.next.costUsdPerMonth) ?? "", budget: usdText(f.forecast.change.budgetUsd) ?? "" })}
              </p>
            )}
            <WhatIfAssumptions f={f} />
            <Button variant="primary" size="sm" className="w-full" onClick={openSplit} aria-label={t(FORECAST.splitLabel)} data-testid="what-if-split">
              <Split size={14} aria-hidden />{t(FORECAST.split)}
            </Button>
          </>
        )}
      </Disclosure>
    </div>
  );
}
