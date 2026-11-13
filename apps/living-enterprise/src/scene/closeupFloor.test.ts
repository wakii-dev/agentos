/**
 * Floor integrity of the one-person shots ("tầng nào ra tầng đó"; POLISH request after Gate 6B): the
 * worker close-up (`closeupOf`, worker-closeup / focusWorker) and the follow mode's team shot
 * (`teamShot`, a plain medium shot through anchors.workPose) put the camera on the floor of the person
 * it frames. Before the fix both stood at the ground floor's height for anyone on floor 1 or 2 (for
 * `w_docgen` on floor 2 the lens was at y = 1.46, inside the slab), while their target was on the
 * person's floor. The floor comes from the one source (liveAnchor.personFloor over levels.floorY).
 */
import { describe, expect, it } from "vitest";
import { useStore } from "@/engine/store";
import { CEILING_CLEAR, type FloorIndex } from "@/engine/levels";
import type { Pose } from "./anchors";
import { closeupOf, obstaclesOn } from "./cameraShots";
import { teamShot } from "./followCamera";
import { personFloor } from "./liveAnchor";
import { peopleOf, type Person } from "./people";

const store = () => useStore.getState();

/** Both ends of the shot are inside the person's storey: above its walking surface, under its ceiling. */
function onFloor(p: Person, pose: Pose): string[] {
  const { floor, floorY: y0 } = personFloor(p);
  const bad: string[] = [];
  for (const [what, v] of [["position", pose.position], ["target", pose.target]] as const) {
    const h = v[1] - y0;
    if (!(h > 0.5 && h < CEILING_CLEAR - 0.2)) bad.push(`${p.id} (floor ${floor}) ${what} y=${v[1].toFixed(2)}, ${h.toFixed(2)} m over its floor`);
  }
  return bad;
}

/** A digital worker and a colleague (no pod lead, so the team shot is the plain medium shot) on each upper floor. */
function cast(): { floor: FloorIndex; worker: Person; human: Person }[] {
  const people = peopleOf(store());
  const humans = new Set(store().humans.map((h) => h.id));
  return ([1, 2] as const).map((floor) => {
    const here = people.filter((p) => personFloor(p).floor === floor);
    return { floor, worker: here.find((p) => !humans.has(p.id))!, human: here.find((p) => humans.has(p.id))! };
  });
}

describe("one-person shots stay on the person's floor", () => {
  const rows = cast();

  it("has a digital worker and a colleague on floors 1 and 2 to check", () => {
    for (const r of rows) {
      expect(r.worker, `digital worker on floor ${r.floor}`).toBeDefined();
      expect(r.human, `colleague on floor ${r.floor}`).toBeDefined();
    }
  });

  it("the worker close-up stands on the floor of the person it frames (seated at the desk)", () => {
    const bad = rows.flatMap((r) => [r.worker, r.human]).flatMap((p) => onFloor(p, closeupOf(p, store())));
    expect(bad).toEqual([]);
  });

  it("the follow mode's team shot stands on the person's floor", () => {
    const bad = rows.flatMap((r) => [r.worker, r.human]).flatMap((p) => onFloor(p, teamShot(store(), p, obstaclesOn(store(), personFloor(p).floor))));
    expect(bad).toEqual([]);
  });

  it("every seated person's close-up, on every floor, frames them from their own storey", () => {
    const bad = peopleOf(store()).flatMap((p) => onFloor(p, closeupOf(p, store())));
    expect(bad).toEqual([]);
  });
});
