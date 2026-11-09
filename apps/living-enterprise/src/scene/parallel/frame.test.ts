/** The split camera (spec R-26): the whole simulated team fits one half of the frame, under the split HUD. */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { useStore } from "@/engine/store";
import { walkable } from "@/engine/levels";
import { fitPose, SPLIT_BAND, splitBox, splitPose } from "./frame";
import { splitTeamOf } from "./team";

/** Extent of the box's corners on screen, in normalised device coordinates. */
function onScreen(box: THREE.Box3, aspect: number, fov: number) {
  const pose = fitPose(box, aspect, fov);
  const cam = new THREE.PerspectiveCamera(fov, aspect, 0.25, 1000);
  cam.position.set(...pose.position);
  cam.lookAt(new THREE.Vector3(...pose.target));
  cam.updateMatrixWorld();
  const r = { x: 0, yLo: Infinity, yHi: -Infinity };
  for (let i = 0; i < 8; i++) {
    const v = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).project(cam);
    r.x = Math.max(r.x, Math.abs(v.x));
    r.yLo = Math.min(r.yLo, v.y);
    r.yHi = Math.max(r.yHi, v.y);
  }
  return r;
}

describe("split camera", () => {
  it("fits every corner of the team inside a half-width frame, in the band under the HUD", () => {
    const s = useStore.getState();
    for (const workers of [6, 8, 18]) {
      const team = splitTeamOf({ ...s, whatIf: { groupId: "finance", workers, capacity: 1, budgetUsd: 0 } })!;
      const r = onScreen(splitBox(team)!, 720 / 900, 48);
      expect(r.x, `finance ${workers}`).toBeLessThanOrEqual(1);
      expect(r.yLo, `finance ${workers}: above the pill`).toBeGreaterThanOrEqual(SPLIT_BAND.lo - 0.02);
      expect(r.yHi, `finance ${workers}: under the HUD`).toBeLessThanOrEqual(SPLIT_BAND.hi + 0.02);
      // Tight: the group fills the frame's width or the band's height.
      expect(Math.max(r.x, (r.yHi - r.yLo) / (SPLIT_BAND.hi - SPLIT_BAND.lo)), `finance ${workers}: tight`).toBeGreaterThan(0.6);
    }
  });
  it("looks down on the group from the back of the floor", () => {
    const s = useStore.getState();
    const pose = splitPose(splitTeamOf({ ...s, whatIf: { groupId: "finance", workers: 8, capacity: 1, budgetUsd: 0 } })!, 0.8, 48)!;
    expect(pose.position[1]).toBeGreaterThan(pose.target[1]);
    // From the back of the floor, towards its front: the other pods stay behind the camera.
    expect(pose.position[2]).toBeLessThan(pose.target[2]);
  });
  it("frames nothing when there is nobody", () => {
    expect(splitPose({ members: [], seats: [], y: 0 }, 0.8, 48)).toBeNull();
  });
  it("a team the size a proposal asks for is seen from over its own floor, never from outside the walls", () => {
    const s = useStore.getState();
    for (const g of new Set(s.workers.flatMap((w) => (w.department ? [w.department] : [])))) {
      const n0 = s.workers.filter((w) => w.department === g && w.baseState !== "OFFLINE").length;
      const team = splitTeamOf({ ...s, whatIf: { groupId: g, workers: n0 + 2, capacity: 1, budgetUsd: 0 } })!;
      const b = walkable().bounds(team.floor);
      const [x, , z] = splitPose(team, 0.8, 48, b)!.position;
      expect(x >= b.minX && x <= b.maxX && z >= b.minZ && z <= b.maxZ, `${g} camera at ${x.toFixed(1)}, ${z.toFixed(1)}`).toBe(true);
    }
  });
});
