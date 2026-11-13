/**
 * Who is away from their desk on office life (owner 2026-11-08: free staff get up and walk to the pantry, a colleague's
 * desk, a collaboration table), for the background-work overlay (engine/ambient.ts via engine/projection.ts): someone
 * away gets no desk work (WORKING) and no background handoff, so a digital worker walking about shows resting LEDs,
 * not processing ones.
 *
 * The plan of office life is the scene's (scene/officeLife: routes and walking times come from the floor plan), and the
 * engine never imports the scene. So office life registers its answer here (its layer, on mount), as a source asked
 * once per projected frame for that frame's predicate; it answers only for floors it has already planned, so the
 * projection never plans a floor. Without a source (unit tests, before the scene mounts) nobody is away, which is also
 * the answer in Live Mode, under reduced motion and in a quiet office, where nobody leaves a desk. It feeds no number:
 * background work is never counted (snapshot.ambientWorkerIds).
 */
import type { Mission } from "@/domain/types";

/** Away right now, per person id; null when nobody can be (no plan for this mission, Live Mode, …). */
export type AwayAt = (id: string) => boolean;
export type AwaySource = (mission: Mission, tMs: number) => AwayAt | null;

let source: AwaySource | null = null;

/** Registers (or, with null, removes) the one source. */
export function setAwaySource(next: AwaySource | null): void {
  source = next;
}

/** This frame's predicate, or null when nobody is away. */
export function awayAt(mission: Mission, tMs: number): AwayAt | null {
  return source ? source(mission, tMs) : null;
}
