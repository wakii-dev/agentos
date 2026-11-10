import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { signFitsFrame } from "./signGuard";

function camera(z: number, y = 2): THREE.PerspectiveCamera {
  const c = new THREE.PerspectiveCamera(48, 1440 / 900, 0.25, 500);
  c.position.set(0, y, z);
  c.lookAt(0, y, 0);
  c.updateMatrixWorld();
  c.updateProjectionMatrix();
  return c;
}

describe("a sign is readable or absent", () => {
  it("shows a sign well inside the frame", () => {
    expect(signFitsFrame(camera(14), 0, 2.4, 0, 2.7, 0.5)).toBe(true);
  });
  it("hides one the header would cut off", () => {
    expect(signFitsFrame(camera(5), 0, 4, 0, 2.7, 0.5)).toBe(false);
  });
  it("hides one so close it fills the view", () => {
    expect(signFitsFrame(camera(2.4), 0, 2, 0, 2.7, 0.5)).toBe(false);
  });
  it("hides one behind the camera", () => {
    expect(signFitsFrame(camera(-3), 0, 2, 0, 2.7, 0.5)).toBe(false);
  });
});
