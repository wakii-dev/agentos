/**
 * Parallel runs ("bản chạy", owner decision 2026-11-07, choice A): each real worker runs several copies at
 * once, each with its own desk and its own state. How many follows the worker's relative CI volume
 * (`ciRuns30d`), on a log scale because the busiest worker has a thousand times the runs of the quietest:
 *
 *   N = clamp(2 + round(4 · ln(1 + runs) / ln(1 + maxRuns)), 1, 6)      an offline worker runs 1
 *
 * so a worker with no CI runs keeps two warm copies and the busiest gets six. The first run keeps the
 * worker's own id (missions reference it); run k ≥ 2 has id `<id>__<k>`. The period's simulated numbers are
 * shared between the runs (the totals do not change), except the average duration, which every run keeps.
 */
import type { Worker, WorkerStats } from "@/domain/types";
import { defineMessages, t } from "@/i18n";

export const RUN_MSG = defineMessages({
  /** Appended to the name of a worker that runs in parallel: "An Xử Lý BHXH · bản 2/6". */
  suffix: { vi: "bản {k}/{n}", en: "run {k}/{n}" },
  /** Profile line for a worker with several runs. */
  parallel: { vi: "Đang chạy {n} bản song song", en: "Running {n} copies in parallel" },
});

export const MAX_INSTANCES = 6;

export function instanceCount(runs: number, maxRuns: number, offline = false): number {
  if (offline) return 1;
  if (maxRuns <= 0) return 2;
  const n = 2 + Math.round((4 * Math.log1p(Math.max(0, runs))) / Math.log1p(maxRuns));
  return Math.max(1, Math.min(MAX_INSTANCES, n));
}

export const instanceId = (id: string, k: number): string => (k === 1 ? id : `${id}__${k}`);

/** Integer `v` shared by `n` runs: every run gets the floor, the first run the rest. */
const share = (v: number, k: number, n: number): number => {
  const base = Math.floor(v / n);
  return k === 1 ? v - base * (n - 1) : base;
};

export function splitStats(s: WorkerStats, k: number, n: number): WorkerStats {
  if (n === 1) return s;
  const sh = (v: number) => share(v, k, n);
  return {
    ...s,
    tasksCompleted: sh(s.tasksCompleted), tasksFailed: sh(s.tasksFailed), humanHoursSaved: sh(s.humanHoursSaved),
    humanInterventions: sh(s.humanInterventions), approvalsRequested: sh(s.approvalsRequested), approvalsCompliant: sh(s.approvalsCompliant),
    handoffs: sh(s.handoffs), infraCostUsd: sh(s.infraCostUsd), toolCostUsd: sh(s.toolCostUsd), platformCostUsd: sh(s.platformCostUsd),
    businessValueUsd: sh(s.businessValueUsd),
    tokens: { input: sh(s.tokens.input), output: sh(s.tokens.output), cached: sh(s.tokens.cached), ...(s.tokens.reasoning !== undefined ? { reasoning: sh(s.tokens.reasoning) } : {}) },
  };
}

/**
 * Gives each run of a worker that runs more than once its own visible name, in the active language:
 * `name` reads "<name> · bản k/N" (vi) or "<name> · run k/N" (en) wherever it is shown, so six copies of one
 * worker never look like one name listed six times. `baseName` keeps the worker's own name (identity).
 * A getter, not a stored string: the locale can change while the roster stays the same objects. A copy
 * made with object spread keeps the text of the moment it was made, which is all a copy needs.
 */
export function withRunName<W extends Worker>(w: W): W {
  if (!w.instances || w.instances < 2 || w.instance === undefined) return w;
  const base = w.baseName ?? w.name;
  const out = { ...w, baseName: base } as W;
  const k = w.instance;
  const n = w.instances;
  Object.defineProperty(out, "name", { enumerable: true, configurable: true, get: () => `${base} · ${t(RUN_MSG.suffix, { k, n })}` });
  return out;
}

/** Every run of one worker, in order. A worker that runs once still says so (`instances: 1`). */
export function expandInstances<W extends Omit<Worker, "workstation">>(w: W, n: number): W[] {
  return Array.from({ length: n }, (_, i) => {
    const k = i + 1;
    return { ...w, id: instanceId(w.id, k), instanceOf: w.id, instance: k, instances: n, stats: splitStats(w.stats, k, n) };
  });
}
