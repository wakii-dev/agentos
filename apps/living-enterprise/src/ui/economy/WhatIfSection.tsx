/**
 * "What if we invest more?": pick a worker or department and added capacity, read a clearly labelled
 * linear estimate with its formula and assumptions on screen. Arithmetic over simulated rates, not a
 * forecast.
 */
import { useMemo, useState } from "react";
import { fmt, t, useLocale } from "@/i18n";
import type { DepartmentId } from "@/domain/types";
import { Metric, Provenance, Tabs } from "@/ui/common";
import { Disclosure, Select, usd } from "@/ui/charts";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { groupByDepartment, type WorkerRow } from "./useWorkforceEconomy";
import { capacityBase, WHAT_IF_MAX_PCT, whatIf } from "./whatIf";
import { WHAT_IF } from "./messages";

type Pct = "10" | "25" | "50";
const PCT_ITEMS: { id: Pct; label: { vi: string; en: string } }[] = [
  { id: "10", label: { vi: "+10%", en: "+10%" } }, { id: "25", label: { vi: "+25%", en: "+25%" } }, { id: "50", label: { vi: "+50%", en: "+50%" } },
];
const PREFIX = { dept: "dept:", worker: "worker:" };

export function WhatIfSection({ rows }: { rows: WorkerRow[] }) {
  useLocale();
  const groups = useMemo(() => [...groupByDepartment(rows).entries()], [rows]);
  const [scope, setScope] = useState(`${PREFIX.dept}${groups[0]?.[0] ?? ""}`);
  const [pct, setPct] = useState<Pct>("25");
  const chosen = useMemo(() => {
    if (scope.startsWith(PREFIX.worker)) return rows.filter((r) => r.worker.id === scope.slice(PREFIX.worker.length));
    return rows.filter((r) => r.worker.department === scope.slice(PREFIX.dept.length));
  }, [scope, rows]);
  const result = whatIf(capacityBase(chosen), Number(pct));
  const whole = (v: number) => usd(v, 0);
  return (
    <Disclosure title={t(WHAT_IF.title)} testId="economy-what-if">
      <div className="flex flex-col gap-2">
        <Select label={t(WHAT_IF.scope)} value={scope} onChange={setScope} testId="what-if-scope" className="w-full">
          <optgroup label={t(WHAT_IF.departments)}>
            {groups.map(([id]) => <option key={id} value={`${PREFIX.dept}${id}`}>{t(DEPARTMENT_SHORT[id as DepartmentId])}</option>)}
          </optgroup>
          <optgroup label={t(WHAT_IF.workers)}>
            {rows.map((r) => <option key={r.worker.id} value={`${PREFIX.worker}${r.worker.id}`}>{r.worker.name}</option>)}
          </optgroup>
        </Select>
        <Tabs<Pct> value={pct} onChange={setPct} label={t(WHAT_IF.capacity)} items={PCT_ITEMS} />
      </div>
      <Provenance kind="estimated" />
      <div className="grid grid-cols-2 gap-1.5" data-testid="what-if-result">
        <Metric size="sm" label={t(WHAT_IF.addedHours)} value={result ? `+${fmt.hours(result.addedHours)}` : null} />
        <Metric size="sm" label={t(WHAT_IF.addedValue)} value={result ? `+${whole(result.addedValueUsd)}` : null} />
        <Metric size="sm" label={t(WHAT_IF.addedCost)} value={result ? `+${usd(result.addedCostUsd, result.addedCostUsd < 100 ? 2 : 0)}` : null} />
        <Metric size="sm" label={t(WHAT_IF.valuePerUsd)} value={result?.valuePerAddedUsd != null ? usd(result.valuePerAddedUsd) : null} />
      </div>
      <p data-testid="what-if-assumptions" className="text-[11px] leading-snug text-muted">{t(WHAT_IF.assumptions, { max: WHAT_IF_MAX_PCT })}</p>
    </Disclosure>
  );
}
