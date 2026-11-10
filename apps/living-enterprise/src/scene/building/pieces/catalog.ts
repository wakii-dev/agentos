/**
 * Every fixture kind with the piece that builds it: the first fixtures' pieces (furniture.ts) and the workplace
 * zones' (workplace.ts). The one table building/floorInterior.ts draws from, so a kind added to plan.ts FixtureKind
 * cannot be forgotten (the Record is exhaustive).
 */
import type { FixtureKind } from "../plan";
import type { Piece } from "../batch";
import { BUILD as BASE } from "./furniture";
import { bench, collabTable, counter, display, glassRoom, storage, whiteboard } from "./workplace";

export const BUILD: Readonly<Record<FixtureKind, (p: Piece, seed: number) => void>> = {
  ...BASE,
  glassRoom: (p, s) => glassRoom(p, s),
  collabTable: (p, s) => collabTable(p, s),
  whiteboard: (p) => whiteboard(p),
  storage: (p, s) => storage(p, s),
  display: (p) => display(p),
  counter: (p, s) => counter(p, s),
  bench: (p, s) => bench(p, s),
};
