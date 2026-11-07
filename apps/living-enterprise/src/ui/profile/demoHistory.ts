/**
 * DEMO "recent executions": a deterministic pseudo-random list seeded by the worker id, so the
 * same worker always shows the same rows (reproducible, no network). Labelled DEMO in the UI.
 */
import type { Worker } from "@/domain/types";
import type { Message } from "@/i18n";

export interface DemoExecution {
  id: string;
  /** ISO date (YYYY-MM-DD) inside the worker's reporting period. */
  date: string;
  workflow: Message;
  durationMs: number;
  ok: boolean;
}

function fnv1a(str: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

/** mulberry32 — small, fast, deterministic. */
function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function demoExecutions(w: Worker, workflows: readonly Message[], count = 8): DemoExecution[] {
  if (workflows.length === 0) return [];
  const next = rng(fnv1a(w.id));
  const from = new Date(w.stats.period.from).getTime();
  const to = new Date(w.stats.period.to).getTime();
  const span = Math.max(0, to - from);
  const tasks = w.stats.tasksCompleted + w.stats.tasksFailed;
  const failRate = tasks > 0 ? w.stats.tasksFailed / tasks : 0;
  const rows: DemoExecution[] = [];
  for (let i = 0; i < count; i++) {
    const at = from + Math.floor(next() * span);
    const workflow = workflows[Math.floor(next() * workflows.length)];
    const durationMs = Math.round(w.stats.avgExecutionMs * (0.6 + next() * 0.8));
    const ok = next() >= failRate;
    rows.push({ id: `${w.id}-${i}`, date: new Date(at).toISOString().slice(0, 10), workflow, durationMs, ok });
  }
  return rows.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));
}
