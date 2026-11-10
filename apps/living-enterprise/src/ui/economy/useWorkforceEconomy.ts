/**
 * Per-worker economy rows for the reporting period — ONE computation shared by Performance,
 * Workforce Economy and Token Intelligence so every panel shows identical numbers.
 */
import { useMemo } from "react";
import { selectActiveCount, useStore } from "@/engine/store";
import type { DepartmentId, Worker } from "@/domain/types";
import { workerEconomy, workforceKpis, type WorkerEconomy, type WorkforceKpis } from "@/domain/economics";
import { tokenCostUsd } from "@/domain/pricing";

export interface WorkerRow {
  worker: Worker;
  econ: WorkerEconomy;
}

export function computeWorkforce(workers: readonly Worker[]): WorkerRow[] {
  return workers.map((worker) => {
    const llm = worker.kind === "ai" && worker.model ? tokenCostUsd(worker.model, worker.stats.tokens) : 0;
    return { worker, econ: workerEconomy(worker, llm) };
  });
}

export interface WorkforceEconomy {
  rows: WorkerRow[];
  kpis: WorkforceKpis;
  period: { from: string; to: string };
  byId: Record<string, WorkerRow>;
}

export function useWorkforceEconomy(): WorkforceEconomy {
  const workers = useStore((s) => s.workers);
  const active = useStore(selectActiveCount);
  return useMemo(() => {
    const rows = computeWorkforce(workers);
    const kpis = workforceKpis(rows.map((r) => r.econ), active);
    const period = workers[0]?.stats.period ?? { from: "", to: "" };
    const byId: Record<string, WorkerRow> = {};
    for (const r of rows) byId[r.worker.id] = r;
    return { rows, kpis, period, byId };
  }, [workers, active]);
}

/** Group rows by department id (insertion order = roster order). A worker of no known department (Live) is in none. */
export function groupByDepartment(rows: WorkerRow[]): Map<DepartmentId, WorkerRow[]> {
  const m = new Map<DepartmentId, WorkerRow[]>();
  for (const r of rows) {
    if (r.worker.department === null) continue;
    const list = m.get(r.worker.department) ?? [];
    list.push(r);
    m.set(r.worker.department, list);
  }
  return m;
}
