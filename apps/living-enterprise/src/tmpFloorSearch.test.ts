import { it } from "vitest";
import * as THREE from "three";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { floorOf, floorY, type FloorIndex } from "@/engine/levels";
import { HEAD_Y } from "@/scene/anchors";
import { buildPods, type Pod } from "@/scene/pods";

const FOV = 48;
const SAFE = { l: 88, t: 120, r: 88, b: 150 };
const pods = buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS);
const floorOfPod = (p: Pod): FloorIndex => floorOf(p.lead.workstation.position[1]);

function camFor(pos: number[], tgt: number[], w: number, h: number) {
  const cam = new THREE.PerspectiveCamera(FOV, w / h, 0.25, 12000);
  cam.position.set(pos[0], pos[1], pos[2]);
  cam.lookAt(new THREE.Vector3(tgt[0], tgt[1], tgt[2]));
  cam.updateMatrixWorld();
  return cam;
}
const px = (cam: THREE.Camera, w: number, h: number, x: number, y: number, z: number): [number, number] => {
  const v = new THREE.Vector3(x, y, z).project(cam);
  return [(v.x * 0.5 + 0.5) * w, (0.5 - v.y * 0.5) * h];
};
function check(floor: FloorIndex, pos: number[], tgt: number[], w: number, h: number): number {
  const cam = camFor(pos, tgt, w, h);
  const s = h / 900;
  const inside = ([x, y]: [number, number]) => x >= SAFE.l && x <= w - SAFE.r && y >= SAFE.t && y <= h - SAFE.b;
  let min = Infinity;
  for (const p of pods.filter((q) => floorOfPod(q) === floor)) {
    if (!inside(px(cam, w, h, p.rect.x, floorY(floor), p.rect.z))) return -1;
    for (const m of [p.lead, ...p.members]) {
      const [x, y, z] = m.workstation.position;
      const hd = px(cam, w, h, x, y + HEAD_Y[m.look.build], z);
      const ft = px(cam, w, h, x, y, z);
      if (!inside(hd) || !inside(ft)) return -1;
      const tall = (ft[1] - px(cam, w, h, x, y + HEAD_Y[m.look.build] + 0.12, z)[1]) / s;
      min = Math.min(min, tall);
    }
  }
  return min;
}

it("floor presets (constrained)", () => {
  let seed = 777;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const out: string[] = [];
  const cfg = {
    0: { x: [-8, 8], y: [6, 16], z: [24, 40], tx: [-4, 4], tz: [2, 14] },
    1: { x: [-6, 24], y: [2.4, 4.1], z: [4, 17], tx: [-12, 4], tz: [-14, 2] },
  } as const;
  for (const floor of [1] as const) {
    const y0 = floorY(floor);
    const c = cfg[floor];
    const all: { pos: number[]; tgt: number[]; min: number }[] = [];
    for (let i = 0; i < 600000; i++) {
      const pos = [c.x[0] + rnd() * (c.x[1] - c.x[0]), y0 + c.y[0] + rnd() * (c.y[1] - c.y[0]), c.z[0] + rnd() * (c.z[1] - c.z[0])];
      const tgt = [c.tx[0] + rnd() * (c.tx[1] - c.tx[0]), y0, c.tz[0] + rnd() * (c.tz[1] - c.tz[0])];
      const a = check(floor, pos, tgt, 1440, 900);
      if (a < 36) continue;
      const b = check(floor, pos, tgt, 1280, 720);
      if (b < 36) continue;
      all.push({ pos: pos.map((v) => +v.toFixed(1)), tgt: tgt.map((v) => +v.toFixed(1)), min: Math.min(a, b) });
    }
    all.sort((a, b) => b.min - a.min);
    out.push(`floor ${floor}: ${all.length} poses ≥36; top: ${all.slice(0, 4).map((r) => JSON.stringify(r)).join("\n   ")}`);
  }
  console.log(out.join("\n"));
}, 120000);