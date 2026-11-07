/**
 * Who an event's id refers to. People and digital workers share the office but not a model: a person
 * has a role title and a "Nhân viên" tag, never a raw id on screen, and never counts in workforce
 * metrics. The one place that resolves ids (pure, tested).
 */
import { t } from "@/i18n";
import type { HumanColleague, Mission, MissionEvent, Worker } from "@/domain/types";
import { PEOPLE } from "./messages";

export interface ActorRef { name: string; human: boolean }

export function resolveActor(id: string, workers: readonly Worker[], humans: readonly HumanColleague[]): ActorRef {
  const person = humans.find((h) => h.id === id);
  if (person) return { name: t(person.role), human: true };
  const worker = workers.find((w) => w.id === id);
  if (worker) return { name: worker.name, human: false };
  return { name: id, human: false };
}

/** Approvers are people by contract: a script's free-text role title reads as a person too. */
export function approverOf(approval: { approverId?: string; by?: string }, workers: readonly Worker[], humans: readonly HumanColleague[]): ActorRef | null {
  const id = approval.approverId ?? approval.by;
  if (!id) return null;
  const actor = resolveActor(id, workers, humans);
  return workers.some((w) => w.id === id) ? actor : { ...actor, human: true };
}

/** For running text, where a chip does not fit. */
export const actorText = (a: ActorRef): string => (a.human ? `${a.name} (${t(PEOPLE.humanTag)})` : a.name);

export interface HandoffPair { from: string; to: string; count: number; lastT: number }

/** Who handed work to whom so far, in first-seen order. */
export function handoffPairs(passed: readonly MissionEvent[]): HandoffPair[] {
  const pairs = new Map<string, HandoffPair>();
  for (const ev of passed) {
    if (ev.type !== "handoff") continue;
    const key = `${ev.from}→${ev.to}`;
    const cur = pairs.get(key);
    if (cur) { cur.count += 1; cur.lastT = ev.t; } else pairs.set(key, { from: ev.from, to: ev.to, count: 1, lastT: ev.t });
  }
  return [...pairs.values()];
}

/** The person who leads this worker, or null when the script names nobody in the cast. */
export function supervisorOf(worker: Pick<Worker, "supervisorId">, humans: readonly HumanColleague[]): HumanColleague | null {
  return humans.find((h) => h.id === worker.supervisorId) ?? null;
}

/** A person and the digital workers they lead. Null person: nobody in the cast leads these workers. */
export interface MissionTeam { person: HumanColleague | null; workers: Worker[] }

/**
 * The digital workers on this mission's steps, under the person each one reports to: in the order they
 * first appear, unassigned last. Empty when no worker reports to anyone (Live Mode has no people).
 */
export function missionTeams(mission: Pick<Mission, "steps">, workers: readonly Worker[], humans: readonly HumanColleague[]): MissionTeam[] {
  const teams = new Map<string | null, MissionTeam>();
  const seen = new Set<string>();
  for (const step of mission.steps) {
    const worker = workers.find((w) => w.id === step.workerId);
    if (!worker || seen.has(worker.id)) continue;
    seen.add(worker.id);
    const person = supervisorOf(worker, humans);
    const key = person?.id ?? null;
    const team = teams.get(key) ?? { person, workers: [] };
    team.workers.push(worker);
    teams.set(key, team);
  }
  const all = [...teams.values()];
  if (!all.some((x) => x.person)) return [];
  return all.sort((a, b) => Number(!a.person) - Number(!b.person));
}

/** The person who decides each approval gate, from the script. */
export function gateApprovers(mission: Mission): Map<string, string> {
  const gates = new Map<string, string>();
  for (const ev of mission.events) {
    if (ev.type === "approval.requested" && ev.approverId) gates.set(ev.stepId, ev.approverId);
  }
  return gates;
}
