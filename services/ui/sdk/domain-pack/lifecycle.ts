/**
 * Domain Pack SDK (TypeScript) — lifecycle state machine.
 */
import type { PackState } from "./core";

const TRANSITIONS: Record<PackState, PackState[]> = {
  draft: ["testing"],
  testing: ["review", "draft"],
  review: ["published", "draft"],
  published: ["draft"],
};

export function canTransition(from: PackState, to: PackState): boolean {
  return TRANSITIONS[from]?.includes(to) ?? false;
}

export function getNextStates(current: PackState): PackState[] {
  return TRANSITIONS[current] ?? [];
}
