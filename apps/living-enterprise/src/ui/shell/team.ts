/**
 * One person leads many digital workers (`Worker.supervisorId`, illustrative, Demo Mode). Pure, read at
 * runtime. In Live Mode there are no people and no relation, and every helper degrades to "nothing"
 * rather than an empty line.
 */
import type { DepartmentId, HumanColleague, Worker } from "@/domain/types";

export function teamOf(humanId: string, workers: readonly Worker[]): Worker[] {
  return workers.filter((w) => w.supervisorId === humanId);
}

/** Null when the worker has no supervisor, or names someone who is not here. Never a raw id. */
export function supervisorOf(worker: Worker, humans: readonly HumanColleague[]): HumanColleague | null {
  if (!worker.supervisorId) return null;
  return humans.find((h) => h.id === worker.supervisorId) ?? null;
}

export function hasAnyRelation(workers: readonly Worker[], humans: readonly HumanColleague[]): boolean {
  return workers.some((w) => supervisorOf(w, humans) !== null);
}

export interface DepartmentTeam { lead: HumanColleague; members: Worker[] }
export interface DepartmentRoster { teams: DepartmentTeam[]; unassigned: Worker[] }

/**
 * One department, by person: its own people first, each with the team members who sit here, then
 * anyone from elsewhere who leads workers here. A worker with no visible lead (none assigned, or the
 * lead filtered out) stays in the flat list, so a filter can narrow the list without losing anyone.
 */
export function groupDepartment(deptId: DepartmentId, workers: readonly Worker[], people: readonly HumanColleague[]): DepartmentRoster {
  const here = workers.filter((w) => w.department === deptId);
  const led = (h: HumanColleague) => here.filter((w) => w.supervisorId === h.id);
  const home = people.filter((h) => h.department === deptId);
  const visiting = people.filter((h) => h.department !== deptId && led(h).length > 0);
  const teams = [...home, ...visiting].map((lead) => ({ lead, members: led(lead) }));
  const placed = new Set(teams.flatMap((team) => team.members.map((w) => w.id)));
  return { teams, unassigned: here.filter((w) => !placed.has(w.id)) };
}
