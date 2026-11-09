/**
 * A lobby visitor's speech bubble stands over its speaker but never past the stage's sides or under the nav rail
 * (final-fix review, floor-0: a bubble cut by the left edge, "…i nhận máy và nhắn").
 */
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { MARGIN, RAIL_W } from "@/ui/shell/layout";
import { bubbleAt } from "./LobbyVisitors";

const size = { width: 1440, height: 900 };
const camera = new THREE.PerspectiveCamera(48, size.width / size.height, 0.1, 100);
camera.position.set(0, 2, 10);
camera.lookAt(0, 2, 0);
camera.updateMatrixWorld();
const at = (x: number) => { const o = new THREE.Object3D(); o.position.set(x, 2, 0); o.updateMatrixWorld(); return bubbleAt(o, camera, size); };

describe("a lobby bubble on the stage", () => {
  it("stays where its speaker is in the middle of the stage", () => {
    const [x, y] = at(0);
    expect(x).toBeCloseTo(720, 3);
    expect(y).toBeCloseTo(450, 3);
  });

  it("is held inside the stage, clear of the rail, when its speaker stands at an edge or beyond it", () => {
    for (const wx of [-9, -6, 6, 9]) {
      const [x] = at(wx);
      expect(x - 110, `${wx}`).toBeGreaterThanOrEqual(MARGIN + RAIL_W);
      expect(x + 110, `${wx}`).toBeLessThanOrEqual(size.width);
    }
  });
});
