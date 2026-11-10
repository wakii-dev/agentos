/**
 * Who a digital worker is, as its uniform says it (owner design sheet 2026-11-08): a shoulder icon and a staff
 * badge tell an AI worker, an automation worker and a coordinator apart, never the colour of its LEDs (those are
 * its status, figureShaderLed.ts). Pure, from the data only:
 *
 *   roleOf(p, s)      the role on the shoulder and the badge; null for a person, and in Live Mode, where the kind
 *                     is only a guess from names (adapters/liveMapping.ts `mapKind`) and nothing is invented
 *   staffNoOf(p, s)   the badge's number, "DW-001", from the order of the Demo roster; null in Live Mode
 *
 * A coordinator is not a name: it is the worker that takes a mission in and gives its result back, the owner
 * of both the mission's opening step (one with no inputs) and its closing step, in at least one mission. A
 * parallel run of a coordinator (`instanceOf`) is one too.
 */
import type { Mission, WorkerKind } from "@/domain/types";
import { isHuman, type Person } from "./people";

export type DwRole = WorkerKind | "coordinator";

const memo = new WeakMap<readonly Mission[], ReadonlySet<string>>();

/** Every worker that opens and closes a mission (by its own id, not a run's). Memoised per mission list. */
export function coordinatorsOf(missions: readonly Mission[]): ReadonlySet<string> {
  const hit = memo.get(missions);
  if (hit) return hit;
  const out = new Set<string>();
  for (const m of missions) {
    const first = m.steps[0];
    const last = m.steps[m.steps.length - 1];
    if (first && last && first !== last && first.inputs.length === 0 && first.workerId === last.workerId) out.add(first.workerId);
  }
  memo.set(missions, out);
  return out;
}

export interface RoleSource {
  mode: "demo" | "live";
  missions: readonly Mission[];
  workers: readonly Person[];
}

export function roleOf(p: Person, s: RoleSource): DwRole | null {
  if (isHuman(p) || s.mode !== "demo") return null;
  return coordinatorsOf(s.missions).has(p.instanceOf ?? p.id) ? "coordinator" : p.kind;
}

/** "DW-" and the worker's place among the digital workers of the Demo roster, from 1, three digits at least. */
export function staffNoOf(p: Person, s: RoleSource): string | null {
  if (isHuman(p) || s.mode !== "demo") return null;
  const i = s.workers.filter((w) => !isHuman(w)).findIndex((w) => w.id === p.id);
  return i < 0 ? null : `DW-${String(i + 1).padStart(3, "0")}`;
}
