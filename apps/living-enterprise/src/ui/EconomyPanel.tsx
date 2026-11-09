/**
 * Workforce Economy (meta-prompt §11): cost vs value first, then the forecast "Thử nếu như" (spec R-25), value
 * by department as the key chart, then the five dimensions, each one click away with its headline number on
 * the row. Live: the tenant's totals and the forecast, N/A where the platform has no number.
 */
import { COMMON, fmt, t, useLocale } from "@/i18n";
import type { DepartmentId } from "@/domain/types";
import { useStore } from "@/engine/store";
import { DemoBadge, Metric, Panel } from "@/ui/common";
import { BarChart, usd } from "@/ui/charts";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { groupByDepartment, useWorkforceEconomy } from "@/ui/economy/useWorkforceEconomy";
import { ContributionSection, ProductivitySection, SalarySection } from "@/ui/economy/SalarySections";
import { CollaborationSection, TrustSection } from "@/ui/economy/TrustSections";
import { LiveTenantTotals } from "@/ui/economy/LiveNotice";
import { WhatIfSection } from "@/ui/economy/WhatIfSection";
import { TeamRollupSection } from "@/ui/economy/TeamRollupSection";
import { valueBasis } from "@/ui/economy/valueBasis";
import { basisText, BasisNote } from "@/ui/economy/ValueBasisLine";
import { ECON } from "@/ui/economy/messages";

const whole = (v: number) => usd(v, 0);

export function EconomyPanel() {
  useLocale();
  const wf = useWorkforceEconomy();
  const demo = useStore((s) => s.mode === "demo");
  const focusDepartment = useStore((s) => s.focusDepartment);
  const k = wf.kpis;

  if (!demo) {
    return <Panel title={t(ECON.title)} testId="economy-panel"><div className="space-y-3"><LiveTenantTotals /><WhatIfSection /></div></Panel>;
  }

  const valueOf = (rows: typeof wf.rows) => rows.reduce((a, r) => a + r.econ.businessValueUsd, 0);
  const basis = basisText(valueBasis(k.humanHoursSaved, k.businessValueUsd), "period");
  const groups = [...groupByDepartment(wf.rows).entries()].sort((a, b) => valueOf(b[1]) - valueOf(a[1]));
  const deptIds = groups.map(([id]) => id as DepartmentId);
  return (
    <Panel title={t(ECON.title)} actions={<DemoBadge />} testId="economy-panel">
      <div className="space-y-3">
        <p data-testid="economy-provenance" className="text-[11px] leading-snug text-muted">{t(ECON.statement)}</p>
        <div className="grid grid-cols-2 gap-1.5">
          <div className="col-span-2"><Metric label={t(ECON.businessValue)} value={whole(k.businessValueUsd)} hint={<>{basis ? `${basis} · ` : ""}{t(COMMON.estimated)}</>} testId="econ-value" /></div>
          <Metric label={t(ECON.totalCost)} value={whole(k.totalCostUsd)} testId="econ-total-cost" />
          <Metric label={t(ECON.net)} value={whole(k.businessValueUsd - k.totalCostUsd)} hint={t(COMMON.estimated)} />
          <div className="col-span-2"><Metric label={t(ECON.roi)} value={k.roiPercent === null ? null : fmt.pct(k.roiPercent / 100, 0)} hint={t(COMMON.estimated)} /></div>
        </div>
        <BasisNote />
        {/* Forecast first after the headline (R-25): the proposal card's "Thử nếu như" lands here filled in. */}
        <WhatIfSection />
        <BarChart title={t(ECON.valueByDept)} subtitle={t(COMMON.estimated)} categories={deptIds.map((id) => t(DEPARTMENT_SHORT[id]))} series={[{ id: "value", label: t(ECON.businessValue), values: groups.map(([, rows]) => valueOf(rows)) }]} format={whole} labels="all" onSelect={(i) => focusDepartment(deptIds[i])} testId="chart-value-by-dept" />
        <TeamRollupSection wf={wf} />
        <SalarySection wf={wf} />
        <ProductivitySection wf={wf} />
        <ContributionSection wf={wf} />
        <CollaborationSection wf={wf} />
        <TrustSection wf={wf} />
      </div>
    </Panel>
  );
}
