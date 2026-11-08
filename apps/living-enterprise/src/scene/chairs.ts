/**
 * Which desks get a chair. An automation worker is not a person sitting down: it stands at its desk as a station (KINDS),
 * so the chair, its back, arms and base are not drawn for it. Digital AI workers and people sit. Pure.
 */
import type { HumanColleague, Worker } from "@/domain/types";

/** The parts of the desk set (scene/Workstation.tsx PARTS keys) that make the chair. */
export const CHAIR_PARTS: ReadonlySet<string> = new Set(["seat", "back", "arms", "armPosts", "column", "base"]);

/** Does this seat have a chair? People and AI workers do; automation workers do not. */
export function hasChair(p: Worker | HumanColleague): boolean {
  return !("kind" in p) || p.kind !== "automation";
}
