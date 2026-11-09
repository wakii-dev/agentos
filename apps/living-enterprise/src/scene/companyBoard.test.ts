// @vitest-environment node
/**
 * The company's sign at the default camera (owner: the company's logo must be visible in the default view; review r3-2 found no brand
 * in it). Computed from the geometry the scene uses (the preset pose, the Canvas fov, the seats), not from a screenshot; the pixels are
 * e2e/ui-review.spec.ts.
 */
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { COMPANY_LOGO } from "@/demo/brands";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { CEILING_CLEAR, floorOf, floorY } from "@/engine/levels";
import { PRESET_FLOOR, PRESET_POSE } from "@/engine/presets";
import { HEAD_Y } from "./anchors";
import { centredLogo } from "./brandTextures";
import { BRAND_SIGNS, BRAND_WALL_POSE, COMPANY_BOARD, COMPANY_BOARD_FLOOR } from "./companyBoard";

const W = 1440;
const H = 900;
const cam = new THREE.PerspectiveCamera(48, W / H, 0.25, 12000);
cam.position.set(...PRESET_POSE["executive-overview"].position);
cam.lookAt(new THREE.Vector3(...PRESET_POSE["executive-overview"].target));
cam.updateMatrixWorld();
const px = (x: number, y: number, z: number): [number, number] => {
  const v = new THREE.Vector3(x, y, z).project(cam);
  return [(v.x * 0.5 + 0.5) * W, (0.5 - v.y * 0.5) * H];
};
const y0 = floorY(COMPANY_BOARD_FLOOR);
const { x, y, z, w, h } = COMPANY_BOARD;
const corners = [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([sx, sy]) => px(x + (sx * w) / 2, y0 + y + (sy * h) / 2, z));
const rect = { l: Math.min(...corners.map((c) => c[0])), r: Math.max(...corners.map((c) => c[0])), t: Math.min(...corners.map((c) => c[1])), b: Math.max(...corners.map((c) => c[1])) };

describe("the company board at the default camera", () => {
  it("stands on the default floor, within its storey", () => {
    expect(COMPANY_BOARD_FLOOR).toBe(PRESET_FLOOR["executive-overview"]);
    expect(y + h / 2 + 0.05).toBeLessThan(CEILING_CLEAR);
  });

  it("is a prominent sign: at least 180 × 32 px at 1440×900", () => {
    expect(rect.r - rect.l).toBeGreaterThanOrEqual(180);
    expect(rect.b - rect.t).toBeGreaterThanOrEqual(32);
  });

  it("stands clear of the chrome: under the header and the top controls, inside the frame's sides", () => {
    expect(rect.t).toBeGreaterThan(112);
    expect(rect.l).toBeGreaterThan(88);
    expect(rect.r).toBeLessThan(W - 88);
  });

  it("covers nobody's head on its floor", () => {
    for (const p of [...DEMO_WORKERS, ...DEMO_HUMANS]) {
      if (floorOf(p.workstation.position[1] ?? 0) !== COMPANY_BOARD_FLOOR) continue;
      const [hx, hy] = px(p.workstation.position[0], (p.workstation.position[1] ?? 0) + HEAD_Y[p.look.build], p.workstation.position[2]);
      const over = hx > rect.l && hx < rect.r && hy > rect.t && hy < rect.b;
      expect(over, p.id).toBe(false);
    }
  });
});

describe("the official logo on a board", () => {
  it("keeps the file's own aspect, sized by height, centred", () => {
    const c = { w: 2048, h: 620 };
    const l = centredLogo(c, COMPANY_LOGO.aspect, 470);
    expect(l.w / l.h).toBeCloseTo(COMPANY_LOGO.aspect, 6);
    expect(l.x).toBeCloseTo(c.w - (l.x + l.w), 6);
    expect(l.y).toBeCloseTo(c.h - (l.y + l.h), 6);
  });

  it("fits inside both boards with clear space all round, at the board's logo share (brandTextures BOARD_LOGO_H)", () => {
    for (const b of [COMPANY_BOARD, BRAND_SIGNS.board]) {
      expect(b.h * 0.84 * COMPANY_LOGO.aspect).toBeLessThan(b.w * 0.9);
    }
  });
});

describe("the lobby's brand wall from BRAND_WALL_POSE", () => {
  const eye = new THREE.PerspectiveCamera(48, W / H, 0.25, 100);
  eye.position.set(...BRAND_WALL_POSE.position);
  eye.lookAt(new THREE.Vector3(...BRAND_WALL_POSE.target));
  eye.updateMatrixWorld();
  const seen = (s: { x: number; y: number; w: number; h: number }) => {
    const c = [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([a, b]) => {
      const v = new THREE.Vector3(s.x + (a * s.w) / 2, s.y + (b * s.h) / 2, BRAND_SIGNS.z + 0.07).project(eye);
      return [(v.x * 0.5 + 0.5) * W, (0.5 - v.y * 0.5) * H];
    });
    return { l: Math.min(...c.map((p) => p[0])), r: Math.max(...c.map((p) => p[0])), t: Math.min(...c.map((p) => p[1])), b: Math.max(...c.map((p) => p[1])) };
  };

  it("holds the board and all three plates whole", () => {
    for (const s of [BRAND_SIGNS.board, ...BRAND_SIGNS.plates]) {
      const r = seen(s);
      expect(r.l).toBeGreaterThan(0);
      expect(r.r).toBeLessThan(W);
      expect(r.t).toBeGreaterThan(0);
      expect(r.b).toBeLessThan(H);
    }
  });

  it("shows every plate at least 130 px high at 1440×900, large enough to read the stacked one's words", () => {
    for (const s of BRAND_SIGNS.plates) {
      const r = seen(s);
      expect(r.b - r.t).toBeGreaterThanOrEqual(130);
    }
  });

  it("the plates do not overlap each other, nor the board", () => {
    const [a, b, c] = BRAND_SIGNS.plates;
    expect(a!.x + a!.w / 2).toBeLessThan(b!.x - b!.w / 2);
    expect(b!.x + b!.w / 2).toBeLessThan(c!.x - c!.w / 2);
    expect(a!.y + a!.h / 2 + 0.03).toBeLessThanOrEqual(BRAND_SIGNS.board.y - BRAND_SIGNS.board.h / 2 - 0.05 + 1e-9);
  });
});
