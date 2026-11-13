/**
 * Teams ("pods"): one person at the head, their digital workers around them. Derived from the one
 * relation the data has, `Worker.supervisorId`, and computed on every call: nothing here is counted or
 * named by hand. Live Mode has no people, so it has no pods.
 *
 * This is the single place the shell reads pods from. `src/demo/pods.ts` (`podOf`) was announced but
 * does not exist yet; when it does, only this file needs to follow it.
 */
import type { HumanColleague, Worker } from "@/domain/types";
import { teamOf } from "./team";

export interface Pod { lead: HumanColleague; members: Worker[] }

/** People who lead at least one digital worker, in the order of the cast. Someone who leads nobody is not a pod. */
export function podsOf(workers: readonly Worker[], humans: readonly HumanColleague[]): Pod[] {
  return humans.map((lead) => ({ lead, members: teamOf(lead.id, workers) })).filter((pod) => pod.members.length > 0);
}

/** Whether `id` is the head of this pod or one of its members: what a chip shows as "this team is open". */
export function inPod(pod: Pod, id: string | null): boolean {
  return id !== null && (pod.lead.id === id || pod.members.some((m) => m.id === id));
}
