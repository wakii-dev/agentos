/**
 * Round 3, S7 + S8 (the deterministic part): a person and a digital worker differ in what they are
 * made of on both render paths (warm natural colours vs a solid kind-coloured figure with a rim glow and
 * a lit visor; both opaque since Stage 6B), not only in a chip; and a handoff stream is thick enough to read at the default camera.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { PRESET_POSE } from "@/engine/presets";
import { KIND_HEX } from "@/ui/labels";
import { AVATAR_HOLO_MAT, AVATAR_MAT } from "./avatarGeometry";
import { dressOf } from "./figureLook";
import { bodyMaterial } from "./figureShader";
import { CARD_H } from "./packets/packetSlots";
import { buildPods } from "./pods";

const HEAD = { x: 0, y: 1.5, z: 0, rx: 0.1, ry: 0.12, rz: 0.1 };

describe("human vs digital worker", () => {
  it("dresses people in their own colours and every digital worker in its kind's colour", () => {
    for (const h of DEMO_HUMANS) expect(dressOf(h, false).accent, h.id).toBeNull();
    for (const w of DEMO_WORKERS) expect(dressOf(w, false).accent, w.id).toBe(KIND_HEX[w.kind]);
  });

  // Owner 2026-11-07 (Stage 6B): no see-through "ghost" figures. Everyone is solid; a digital worker is
  // told apart by its kind colour, rim glow and visor, not by letting the room show through it.
  it("draws people and digital workers solid on the rigged path", () => {
    const human = bodyMaterial(dressOf(DEMO_HUMANS[0], false), HEAD);
    const digital = bodyMaterial(dressOf(DEMO_WORKERS[0], false), HEAD);
    for (const m of [human, digital]) {
      expect(m.transparent).toBe(false);
      expect(m.opacity).toBe(1);
    }
  });

  it("does the same on the software-renderer fallback figures", () => {
    expect(AVATAR_MAT.transparent).toBe(false);
    expect(AVATAR_HOLO_MAT.transparent).toBe(false);
    expect(AVATAR_HOLO_MAT.opacity).toBe(1);
  });
});

describe("packet card at the default camera", () => {
  it("is at least 6 px thick between any two pods at 1440×900", () => {
    const pose = PRESET_POSE["executive-overview"];
    const cam = new THREE.PerspectiveCamera(48, 1440 / 900, 0.25, 12000);
    cam.position.set(...pose.position);
    cam.lookAt(new THREE.Vector3(...pose.target));
    cam.updateMatrixWorld();
    const pods = buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS);
    const thin: string[] = [];
    for (const a of pods) for (const b of pods) {
      // The arc's middle, the furthest a stream gets from its two ends: lifted over the heads.
      const mid = new THREE.Vector3((a.rect.x + b.rect.x) / 2, 2.8, (a.rect.z + b.rect.z) / 2);
      const dist = cam.position.distanceTo(mid);
      const px = (CARD_H / (2 * dist * Math.tan(THREE.MathUtils.degToRad(24)))) * 900;
      if (px < 6) thin.push(`${a.id}>${b.id}: ${px.toFixed(1)} px`);
    }
    expect(thin).toEqual([]);
  });
});
