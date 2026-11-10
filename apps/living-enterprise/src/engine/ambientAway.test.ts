// @vitest-environment node
/**
 * Someone away from their desk on office life gets no background work (office-life handoff, Request 1): no WORKING state
 * and no background handoff for the frames they are away, through `ambientAt`'s `away` and through the projection's
 * registered source (engine/ambientAway.ts). Everyone else's background work is exactly what it was.
 */
import { afterEach, describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import type { Actor } from "@/domain/types";
import { AMBIENT_SEED, ambientAt } from "./ambient";
import { setAwaySource } from "./ambientAway";
import { missionActorIds, projectMission } from "./projection";

const actors: Actor[] = [...DEMO_WORKERS];
const mission = DEMO_MISSIONS[0];
const busy = missionActorIds(mission);
const times = Array.from({ length: 600 }, (_, i) => i * 1_000 + (i % 5) * 17);

/** Whoever has background work at some frame of the sweep, by how often. */
function busiest(): string[] {
  const n = new Map<string, number>();
  for (const t of times) {
    const f = ambientAt(t, actors, busy);
    for (const id of Object.keys(f.states)) n.set(id, (n.get(id) ?? 0) + 1);
  }
  return [...n.entries()].sort((a, b) => b[1] - a[1]).map(([id]) => id);
}

afterEach(() => setAwaySource(null));

describe("background work and office life", () => {
  const ids = busiest();
  // Two of the busiest and the sender of the first background handoff, away for the first and the third minute.
  const firstLink = times.map((t) => ambientAt(t, actors, busy).links[0]).find((l) => l !== undefined);
  const away = new Set([...ids.slice(0, 2), firstLink?.from ?? ""]);
  const isAway = (t: number) => (id: string) => away.has(id) && ((t >= 0 && t < 60_000) || (t >= 120_000 && t < 180_000));

  it("someone away has no desk work and no handoff; everyone else's background work is unchanged", () => {
    expect(firstLink, "the sweep has a background handoff").toBeDefined();
    expect(away.size).toBe(3);
    const bad: string[] = [];
    let skipped = 0;
    let dropped = 0;
    for (const t of times) {
      const was = ambientAt(t, actors, busy);
      const now = ambientAt(t, actors, busy, AMBIENT_SEED, false, isAway(t));
      const gone = new Set(Object.keys(was.states).filter((id) => isAway(t)(id)));
      for (const l of was.links) if (isAway(t)(l.from) || isAway(t)(l.to)) { gone.add(l.from); gone.add(l.to); }
      skipped += Object.keys(was.states).filter((id) => isAway(t)(id)).length;
      dropped += was.links.filter((l) => isAway(t)(l.from) || isAway(t)(l.to)).length;
      for (const id of Object.keys(now.states)) if (isAway(t)(id)) bad.push(`t=${t}: ${id} away but ${now.states[id]}`);
      for (const l of now.links) if (isAway(t)(l.from) || isAway(t)(l.to)) bad.push(`t=${t}: ${l.stepId} with someone away`);
      // Nobody else loses or gains anything, except the other end of a dropped handoff, back to its desk cycle.
      const expected = was.links.filter((l) => !isAway(t)(l.from) && !isAway(t)(l.to));
      if (JSON.stringify(now.links) !== JSON.stringify(expected)) bad.push(`t=${t}: links changed beyond the away ones`);
      for (const id of Object.keys(was.states)) {
        if (gone.has(id)) continue;
        if (now.states[id] !== was.states[id]) bad.push(`t=${t}: ${id} ${was.states[id]} → ${now.states[id]}`);
      }
      // Away outside the spans: the same frame as without the predicate.
      if (!(t < 60_000) && !(t >= 120_000 && t < 180_000) && JSON.stringify(now) !== JSON.stringify(was)) bad.push(`t=${t}: frame changed while nobody was away`);
    }
    expect(bad).toEqual([]);
    expect(skipped, "the sweep had background work to take away").toBeGreaterThan(10);
    expect(dropped, "the sweep had a background handoff to take away").toBeGreaterThan(0);
  });

  it("the projection asks the registered source once per frame, and the walker rests: IDLE, not WORKING, and not in ambientWorkerIds", () => {
    const frames = times.filter((t) => t < 60_000);
    const before = frames.map((t) => projectMission(mission, actors, t, { ambient: true }));
    const asked: number[] = [];
    setAwaySource((m, t) => { asked.push(t); return m === mission ? isAway(t) : null; });
    const after = frames.map((t) => projectMission(mission, actors, t, { ambient: true }));
    expect(asked).toEqual(frames);
    let rested = 0;
    after.forEach((snap, i) => {
      for (const id of away) {
        expect(snap.ambientWorkerIds).not.toContain(id);
        expect(snap.links.some((l) => l.ambient && (l.from === id || l.to === id))).toBe(false);
        if (before[i].ambientWorkerIds?.includes(id)) { expect(snap.workerStates[id]).toBe("IDLE"); rested++; }
      }
      // The mission itself is untouched.
      expect(snap.steps).toEqual(before[i].steps);
      expect(snap.links.filter((l) => !l.ambient)).toEqual(before[i].links.filter((l) => !l.ambient));
    });
    expect(rested, "a walker who would have worked").toBeGreaterThan(0);
  });

  it("without a source, or when it answers null, nobody is away", () => {
    const t = times[10];
    const plain = projectMission(mission, actors, t, { ambient: true });
    setAwaySource(() => null);
    expect(projectMission(mission, actors, t, { ambient: true })).toEqual(plain);
    setAwaySource(null);
    expect(projectMission(mission, actors, t, { ambient: true })).toEqual(plain);
  });
});
