// @vitest-environment node
import { describe, expect, it } from "vitest";
import { stageLens } from "./cameraShots";
import { stripAcrossFace, workHidden } from "./deskShot";
import type { Seated } from "./floorplan";

const at = (id: string, x: number, z: number, yaw = 0): Seated =>
  ({ id, department: "finance", baseState: "IDLE", workstation: { position: [x, 0, z], rotationY: yaw } }) as Seated;
const lens = stageLens(1440, 900, false);
const subject = at("me", 0, 0);
const head = [0, 1.26, 0.29] as const;
/** A camera `deg` off the person's forward axis, `d` metres out, at standing eye height, looking at the face. */
const camera = (deg: number, d = 3.3) => {
  const a = (deg * Math.PI) / 180;
  return { position: [Math.sin(a) * d, 1.75, 0.29 + Math.cos(a) * d] as [number, number, number], target: [0, 1.1, 0.45] as [number, number, number] };
};

describe("workHidden: the hands' work behind the person's own monitor", () => {
  it("from straight in front of the desk the monitor hides the page and the keys", () => {
    expect(workHidden(camera(0), subject)).toBe(true);
    expect(workHidden(camera(15), subject)).toBe(true);
  });
  it("from well to the side, or from high enough over the screen, it does not", () => {
    expect(workHidden(camera(70), subject)).toBe(false);
    expect(workHidden({ position: [0, 4.5, 2.2], target: [0, 1, 0.5] }, subject)).toBe(false);
  });
  it("follows the desk's yaw and floor", () => {
    const turned = at("me", 5, 2, Math.PI / 2);
    const front = { position: [5 + 3.3, 1.75, 2] as [number, number, number], target: [5.45, 1.1, 2] as [number, number, number] };
    expect(workHidden(front, turned)).toBe(true);
    const upstairs = { ...subject, workstation: { position: [0, 4.2, 0], rotationY: 0 } } as Seated;
    expect(workHidden({ position: [0, 4.2 + 1.75, 3.59], target: [0, 5.3, 0.45] }, upstairs)).toBe(true);
  });
});

describe("stripAcrossFace: a monitor's status strip behind the face", () => {
  const pose = camera(0);
  it("a strip on a back turned to the lens, behind the head and level with it on screen, crosses the face", () => {
    expect(stripAcrossFace(lens, pose, head, [at("behind", 0, -2.5)])).toBe(true);
  });
  it("a monitor facing away, one lower on screen, or one in front of the head does not count", () => {
    expect(stripAcrossFace(lens, pose, head, [at("away", 0, -2.5, Math.PI)])).toBe(false);
    expect(stripAcrossFace(lens, pose, head, [at("near-behind", 0, -0.6)])).toBe(false);
    expect(stripAcrossFace(lens, pose, head, [at("front", 0, 1.2)])).toBe(false);
    expect(stripAcrossFace(lens, pose, head, [at("aside", 3, -2.5)])).toBe(false);
  });
  it("nobody else on the floor: nothing crosses", () => {
    expect(stripAcrossFace(lens, pose, head, [])).toBe(false);
  });
});
