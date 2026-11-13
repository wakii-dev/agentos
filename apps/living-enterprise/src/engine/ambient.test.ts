// @vitest-environment node
/**
 * The office's background work (src/engine/ambient.ts): deterministic, bounded, never in the mission's way,
 * never in its numbers, and off in Live Mode.
 */
import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import type { Actor } from "@/domain/types";
import { AMBIENT_LINK_MS, AMBIENT_MAX_LINKS, AMBIENT_SLOT_MS, AMBIENT_STEP_PREFIX, type AmbientFrame, ambientAt } from "./ambient";
import { missionActorIds, projectMission } from "./projection";
import { selectActiveCount, useStore } from "./store";

const actors: Actor[] = [...DEMO_WORKERS, ...DEMO_HUMANS];
const humans = new Set(DEMO_HUMANS.map((h) => h.id));
const offline = new Set(DEMO_WORKERS.filter((w) => w.baseState === "OFFLINE").map((w) => w.id));
const supervisor = new Map(DEMO_WORKERS.map((w) => [w.id, w.supervisorId]));
/** Every second of an hour of mission time, plus odd offsets. */
const times = Array.from({ length: 3_600 }, (_, i) => i * 1_000 + (i % 7) * 13);

describe.each(DEMO_MISSIONS.map((m) => [m.id, m] as const))("ambient work during %s", (_id, mission) => {
  const busy = missionActorIds(mission);

  it("is a pure function of time and ids: the same frame twice, and from a fresh copy of the roster", () => {
    for (const t of [0, 1, 5_999, 6_000, 61_234, 600_000]) {
      expect(ambientAt(t, actors, busy)).toEqual(ambientAt(t, actors, busy));
      expect(ambientAt(t, [...actors], new Set(busy))).toEqual(ambientAt(t, actors, busy));
    }
  });

  /** The hour of frames, computed once per mission: `ambientAt` is pure (asserted above). */
  let hour: AmbientFrame[] | undefined;
  const frames = () => (hour ??= times.map((t) => ambientAt(t, actors, busy)));

  // The sweeps below collect violations and assert once: an `expect` per id per frame cost ~370k calls per
  // mission (~12 µs each, ~5 s per test under load) for a check that is ~20 ms of plain work.
  it(`never shows more than ${AMBIENT_MAX_LINKS} links at once, nor a worker in two, and keeps each link inside one pod`, () => {
    let seen = 0;
    const bad: string[] = [];
    frames().forEach(({ links }, i) => {
      const at = `t=${times[i]}`;
      if (links.length > AMBIENT_MAX_LINKS) bad.push(`${at}: ${links.length} links`);
      const ends = links.flatMap((l) => [l.from, l.to]);
      if (new Set(ends).size !== ends.length) bad.push(`${at}: a worker in two links`);
      for (const l of links) {
        const text = `${l.label?.vi} ${l.label?.en}`;
        if (l.ambient !== true) bad.push(`${at} ${l.stepId}: not ambient`);
        if (!l.stepId.startsWith(AMBIENT_STEP_PREFIX)) bad.push(`${at} ${l.stepId}: step id`);
        if (l.from === l.to) bad.push(`${at} ${l.stepId}: to itself`);
        if (supervisor.get(l.from) !== supervisor.get(l.to)) bad.push(`${at} ${l.stepId}: across pods`);
        if (!(l.progress >= 0 && l.progress <= 1)) bad.push(`${at} ${l.stepId}: progress ${l.progress}`);
        if (!((l.label?.vi.length ?? 0) > 0 && (l.label?.en.length ?? 0) > 0)) bad.push(`${at} ${l.stepId}: empty label`);
        if (/\{n\}|\bagent\b/i.test(text)) bad.push(`${at} ${l.stepId}: label "${text}"`);
      }
      seen += links.length;
    });
    expect(bad).toEqual([]);
    expect(seen, "the office is busy").toBeGreaterThan(0);
  });

  it("shows each handoff from its start or not at all: a slot blocked at its start never pops in mid-route later", () => {
    const STEP = 250;
    // One small pod: consecutive slots fall on the same people, so slots really are blocked.
    const pod: Actor[] = ["a", "b", "c"].map((id) => ({ ...DEMO_WORKERS[0], id: `w_${id}`, supervisorId: "h_x", baseState: "IDLE" as const }));
    for (const roster of [actors, pod]) {
      const firstSeen = new Map<string, number>();
      for (let t = 0; t <= 3_600_000; t += STEP) {
        for (const l of ambientAt(t, roster, busy).links) if (!firstSeen.has(l.stepId)) firstSeen.set(l.stepId, l.progress);
      }
      const late = [...firstSeen].filter(([, p]) => p > STEP / AMBIENT_LINK_MS + 1e-9).map(([k, p]) => `${k} first seen at ${p.toFixed(2)}`);
      expect(late).toEqual([]);
      expect(firstSeen.size).toBeGreaterThan(100);
    }
  });

  it("never involves the mission's people, a person, or an offline colleague", () => {
    const bad: string[] = [];
    frames().forEach(({ states, links }, i) => {
      for (const id of [...Object.keys(states), ...links.flatMap((l) => [l.from, l.to])]) {
        if (busy.has(id)) bad.push(`${id} at t=${times[i]}: on the mission`);
        if (humans.has(id)) bad.push(`${id} at t=${times[i]}: a person`);
        if (offline.has(id)) bad.push(`${id} at t=${times[i]}: offline`);
      }
    });
    expect(bad).toEqual([]);
  });

  it("starts a handoff a few times a minute and keeps a good share of the floor working", () => {
    const starts = new Set<string>();
    let working = 0;
    for (const f of frames()) {
      for (const l of f.links) starts.add(l.stepId);
      working += Object.keys(f.states).length;
    }
    const perMinute = starts.size / (times.length / 60);
    expect(perMinute).toBeGreaterThanOrEqual(3);
    expect(perMinute).toBeLessThanOrEqual(60_000 / AMBIENT_SLOT_MS);
    const eligible = DEMO_WORKERS.filter((w) => !busy.has(w.id) && w.baseState !== "OFFLINE").length;
    expect(working / times.length / eligible).toBeGreaterThan(0.3);
  });

  it("is overlaid by the projection without changing the mission: same steps, tokens and cost, links only added", () => {
    for (const t of [0, mission.durationMs / 3, mission.durationMs / 2, mission.durationMs]) {
      const plain = projectMission(mission, actors, t);
      const busyOffice = projectMission(mission, actors, t, { ambient: true });
      expect(busyOffice.steps).toEqual(plain.steps);
      expect(busyOffice.tokensByWorker).toEqual(plain.tokensByWorker);
      expect(busyOffice.tokensByModel).toEqual(plain.tokensByModel);
      expect(busyOffice.llmCostUsd).toBe(plain.llmCostUsd);
      expect(busyOffice.llmCostByWorker).toEqual(plain.llmCostByWorker);
      expect(busyOffice.links.filter((l) => !l.ambient)).toEqual(plain.links);
      for (const id of busy) expect(busyOffice.workerStates[id], id).toBe(plain.workerStates[id]);
      for (const id of busyOffice.ambientWorkerIds ?? []) expect(plain.workerStates[id], id).toBe("IDLE");
      expect(plain.ambientWorkerIds).toBeUndefined();
    }
  });
});

describe("ambient work in the store", () => {
  it("counts no background worker as on a mission, shows up in Demo Mode and leaves in Live Mode", () => {
    const s0 = useStore.getState();
    s0.seek(AMBIENT_LINK_MS + 7_000);
    const demo = useStore.getState();
    expect(demo.mode).toBe("demo");
    expect((demo.snapshot.ambientWorkerIds ?? []).length).toBeGreaterThan(0);
    const missionOnly = projectMission(DEMO_MISSIONS.find((m) => m.id === demo.missionId)!, actors, demo.tMs);
    const busyByMission = DEMO_WORKERS.filter((w) => !["IDLE", "OFFLINE"].includes(missionOnly.workerStates[w.id])).length;
    expect(selectActiveCount(demo)).toBe(busyByMission);

    demo.setMode("live");
    const live = useStore.getState();
    expect(live.snapshot.links.some((l) => l.ambient)).toBe(false);
    expect(live.snapshot.ambientWorkerIds ?? []).toEqual([]);
    live.setMode("demo");
    expect(useStore.getState().snapshot.links.length).toBeGreaterThanOrEqual(0);
    useStore.getState().reset();
  });
});
