/**
 * One person leads many digital workers. This adds the workers' own period numbers up to the team they
 * report to. The figures belong to the team: a person has no salary and no metric of their own, and
 * people are never added to a workforce number. Every worker lands in exactly one team, so the teams
 * always sum to the workforce total. Pure, tested.
 */
import type { HumanColleague } from "@/domain/types";
import { supervisorOf } from "@/ui/collab/people";
import type { WorkerRow } from "./useWorkforceEconomy";

export interface TeamRollup {
  /** Null: workers whose lead is missing or names nobody in the cast. Shown, never dropped. */
  person: HumanColleague | null;
  workerCount: number;
  costUsd: number;
  valueUsd: number;
  hours: number;
}

/** Highest value first, unassigned last. Empty when no worker reports to anyone (Live Mode has no people). */
export function teamRollups(rows: readonly WorkerRow[], humans: readonly HumanColleague[]): TeamRollup[] {
  const teams = new Map<string | null, TeamRollup>();
  for (const { worker, econ } of rows) {
    const person = supervisorOf(worker, humans);
    const key = person?.id ?? null;
    const team = teams.get(key) ?? { person, workerCount: 0, costUsd: 0, valueUsd: 0, hours: 0 };
    team.workerCount += 1;
    team.costUsd += econ.totalCostUsd;
    team.valueUsd += econ.businessValueUsd;
    team.hours += econ.humanHoursSaved;
    teams.set(key, team);
  }
  const all = [...teams.values()];
  if (!all.some((x) => x.person)) return [];
  return all.sort((a, b) => Number(!a.person) - Number(!b.person) || b.valueUsd - a.valueUsd);
}
