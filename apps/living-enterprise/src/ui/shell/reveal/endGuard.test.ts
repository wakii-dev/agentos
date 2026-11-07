/**
 * The guard that decides when the Value Reveal fires, as a pure step function: a transition into an
 * ended state fires once per run; a scrub back and forth does not fire again; a new run re-arms; the
 * intro and Live Mode keep it quiet; leaving the ended state clears.
 */
import { describe, expect, it } from "vitest";
import { guardStep, type EndGuard, type EndSnap } from "./endGuard";

const base: EndSnap = { missionId: "m1", playback: "running", tMs: 50_000, phase: "running", mode: "demo", intro: "done" };
const at = (over: Partial<EndSnap>): EndSnap => ({ ...base, ...over });
const ended = at({ playback: "finished", tMs: 100_000, phase: "completed" });

/** Run a sequence of snapshots through the guard and collect the events. */
function run(snaps: EndSnap[], guard: EndGuard = { armed: true }): (string | null)[] {
  const events: (string | null)[] = [];
  let g = guard;
  for (let i = 1; i < snaps.length; i++) {
    const step = guardStep(g, snaps[i - 1], snaps[i]);
    g = step.guard;
    events.push(step.event);
  }
  return events;
}

describe("guardStep", () => {
  it("fires on the transition into completed, and into stopped", () => {
    expect(run([base, ended])).toEqual(["fire"]);
    expect(run([base, at({ playback: "finished", phase: "stopped" })])).toEqual(["fire"]);
  });

  it("does not fire because the state merely is ended", () => {
    expect(run([ended, ended])).toEqual([null]);
  });

  it("fires once per run: a scrub back past the end and forward again stays quiet", () => {
    const back = at({ playback: "paused", tMs: 60_000, phase: "paused" });
    expect(run([base, ended, back, ended, back, ended])).toEqual(["fire", "clear", null, "clear", null]);
  });

  it("re-arms for a new run: reset, start, clock back to 0, another mission", () => {
    const idle = at({ playback: "idle", tMs: 0, phase: "idle" });
    expect(run([base, ended, idle, base, ended])).toEqual(["fire", "clear", null, "fire"]);
    const start = at({ playback: "running", tMs: 0, phase: "running" });
    expect(run([base, ended, start, base, ended])).toEqual(["fire", "clear", null, "fire"]);
    const other = at({ missionId: "m2", playback: "idle", tMs: 0, phase: "idle" });
    const otherEnd = at({ missionId: "m2", playback: "finished", tMs: 90_000, phase: "completed" });
    expect(run([base, ended, other, otherEnd])).toEqual(["fire", "clear", "fire"]);
  });

  it("the attract loop: the next mission starting clears the last reveal, and its own end fires", () => {
    const next = at({ missionId: "m2", playback: "running", tMs: 0, phase: "running" });
    const nextEnd = at({ missionId: "m2", playback: "finished", tMs: 90_000, phase: "completed" });
    expect(run([base, ended, next, nextEnd])).toEqual(["fire", "clear", "fire"]);
  });

  it("stays quiet under the intro and in Live Mode, and keeps its arm for later", () => {
    const pending = run([at({ intro: "pending" }), at({ ...ended, intro: "pending" })]);
    expect(pending).toEqual([null]);
    expect(run([at({ mode: "live" }), at({ ...ended, mode: "live" })])).toEqual([null]);
    // Still armed: the same run may fire once the intro is done and the state transitions again.
    const g = guardStep({ armed: true }, at({ intro: "pending" }), at({ ...ended, intro: "pending" })).guard;
    expect(g.armed).toBe(true);
  });

  it("does not re-fire while disarmed, even for another ended phase of the same run", () => {
    const stopped = at({ playback: "finished", phase: "stopped" });
    expect(run([base, ended, stopped], { armed: true })).toEqual(["fire", null]);
  });
});
