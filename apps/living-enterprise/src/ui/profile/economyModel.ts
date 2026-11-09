/** Pure helpers for the profile Economy/Productivity tabs (no React, no store). */
import { workerEconomy, type WorkerEconomy } from "@/domain/economics";
import { tokenCostUsd } from "@/domain/pricing";
import { reportedStat, type StatGroup, type Worker } from "@/domain/types";
import { fmt, type Message } from "@/i18n";
import { money } from "@/ui/shell/money";
import { PROFILE_MSG as MSG } from "./messages";

export function economyOf(w: Worker): WorkerEconomy {
  return workerEconomy(w, w.model ? tokenCostUsd(w.model, w.stats.tokens) : 0);
}

export type DimensionId = "salary" | "productivity" | "contribution" | "collaboration" | "trust";

export interface Dimension {
  id: DimensionId;
  label: Message;
  rawLabel: Message;
  /** Raw metric for this worker (null ⇒ N/A). */
  raw: number | null;
  /** raw ÷ roster max (0..1), null when the max is 0 or raw is N/A. */
  ratio: number | null;
  format: (n: number) => string;
}

/** Each dimension's source numbers: one the source did not report (Live, `reportedStat`) is N/A, never 0 (R-28). */
const DIM_GROUP: Record<DimensionId, StatGroup> = {
  salary: "cost", productivity: "tasks", contribution: "value", collaboration: "handoffs", trust: "interventions",
};

function rawOf(id: DimensionId, w: Worker, e: WorkerEconomy): number | null {
  if (!reportedStat(w.stats, DIM_GROUP[id])) return null;
  switch (id) {
    case "salary": return e.totalCostUsd;
    case "productivity": return e.tasksCompleted;
    case "contribution": return e.businessValueUsd;
    case "collaboration": return w.stats.handoffs;
    case "trust": return e.interventionRate === null ? null : 1 - e.interventionRate;
    default: {
      const never: never = id;
      throw new Error(`rawOf: unknown dimension ${String(never)}`);
    }
  }
}

const DIMS: { id: DimensionId; label: Message; rawLabel: Message; format: (n: number) => string }[] = [
  { id: "salary", label: MSG.dimSalary, rawLabel: MSG.dimSalaryRaw, format: money },
  { id: "productivity", label: MSG.dimProductivity, rawLabel: MSG.dimProductivityRaw, format: (n) => fmt.int(n) },
  { id: "contribution", label: MSG.dimContribution, rawLabel: MSG.dimContributionRaw, format: money },
  { id: "collaboration", label: MSG.dimCollaboration, rawLabel: MSG.dimCollaborationRaw, format: (n) => fmt.int(n) },
  { id: "trust", label: MSG.dimTrust, rawLabel: MSG.dimTrustRaw, format: (n) => fmt.pct(n) },
];

/** Five transparent ratios relative to the roster maximum — no weights, no opaque score. */
export function dimensionsOf(w: Worker, roster: readonly Worker[]): Dimension[] {
  const mine = economyOf(w);
  const all = roster.map((r) => [r, economyOf(r)] as const);
  return DIMS.map((d) => {
    const raw = rawOf(d.id, w, mine);
    const max = all.reduce((m, [r, e]) => Math.max(m, rawOf(d.id, r, e) ?? 0), 0);
    return { ...d, raw, ratio: raw === null || max <= 0 ? null : raw / max };
  });
}
