/**
 * Everyone who has a desk on the floor: digital workers and human colleagues share one office and
 * one set of code paths. Nothing here names a person: all of it is read from the store at runtime.
 */
import type { HumanColleague, Worker } from "@/domain/types";
import { useStore, type AppState } from "@/engine/store";
import { t } from "@/i18n";

export type Person = Worker | HumanColleague;

export const isHuman = (p: Person): p is HumanColleague => !("kind" in p);

/** Digital workers have names; human colleagues are shown by their role, by decision, except someone named by the owner (demo/namedPeople.ts). */
export const displayName = (p: Person): string => (isHuman(p) ? t(p.name ?? p.role) : p.name);

let lastWorkers: Worker[] | null = null;
let lastHumans: HumanColleague[] | null = null;
let lastPeople: Person[] = [];

/** Stable array while the roster is unchanged, so it is safe in selectors and dependency lists. */
export function peopleOf(s: Pick<AppState, "workers" | "humans">): Person[] {
  if (s.workers !== lastWorkers || s.humans !== lastHumans) {
    lastWorkers = s.workers;
    lastHumans = s.humans;
    lastPeople = [...s.workers, ...s.humans];
  }
  return lastPeople;
}

export function usePeople(): Person[] {
  return useStore(peopleOf);
}

/** Anyone with a place on the floor, by id, named people too (they are not in `peopleOf`, so no roster, seat plan or count sees them). */
export function findPerson(s: Pick<AppState, "workers" | "humans"> & Partial<Pick<AppState, "namedPeople">>, id: string | null | undefined): Person | undefined {
  return id ? peopleOf(s).find((p) => p.id === id) ?? s.namedPeople?.find((p) => p.id === id) : undefined;
}
