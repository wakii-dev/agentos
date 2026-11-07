/**
 * The period's headline figures (business value, hours saved) from the digital workers' stats, the one
 * derivation the KPI strip and the reveal's "Tổng hôm nay" share, so the number the reveal announces
 * is the number the strip then counts up to. Digital workers only: people are never in a total.
 */
import { workerEconomy, workforceKpis, type WorkforceKpis } from "@/domain/economics";
import { tokenCostUsd } from "@/domain/pricing";
import type { Worker } from "@/domain/types";

export function periodKpis(workers: readonly Worker[], activeCount = 0): WorkforceKpis {
  return workforceKpis(workers.map((w) => workerEconomy(w, w.model ? tokenCostUsd(w.model, w.stats.tokens) : 0)), activeCount);
}
