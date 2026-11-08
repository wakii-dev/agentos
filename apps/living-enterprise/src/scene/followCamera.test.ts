/**
 * Gate 6B e2e (scene.spec.ts "work packets…"): the follow camera's two-shot put the hero handoff's
 * sender at x ≈ 26 px of 1440, under the nav rail, and its name tag was hidden. Every same-floor
 * handoff of every demo mission must now hold both heads inside the stage's safe area (clear of the
 * nav rail, the header + KPI + pods band, the timeline and the walk dock, with room for a tag), at
 * the shot and at every lean the rig takes towards the travelling packet. Checked with a real
 * THREE camera, independently of the shot code's own projection.
 */
import { afterEach, describe, expect, it } from "vitest";
import * as THREE from "three";
import { useStore } from "@/engine/store";
import { BOTTOM_INSET, MARGIN, PANEL_W, PODS_BAND_H, RAIL_W, TOP_BAND_BOTTOM, WALK_DOCK_H } from "@/ui/shell/layout";
import { workerAnchor, type Pose } from "./anchors";
import { obstaclesOn, PANEL_SHIFT, stageLens } from "./cameraShots";
import { packetAim, type PacketWas } from "./CameraRigPacket";
import { floorIndexOf, followShot, handoffShot } from "./followCamera";
import { liveAnchor } from "./liveAnchor";
import { findPerson } from "./people";
import { travellingPacket } from "./packets/timeline";
import { packetWorld } from "./packets/where";

const W = 1440;
const H = 900;
const store = () => useStore.getState();

/** Screen px of a world point for a camera at `pose`, as the stage draws it (fov 48, the panel's view offset). */
function screen(pose: Pose, p: readonly number[], panelOpen = false): [number, number] {
  const cam = new THREE.PerspectiveCamera(48, W / H, 0.25, 1000);
  if (panelOpen) cam.setViewOffset(W, H, PANEL_SHIFT, 0, W, H);
  cam.position.set(...(pose.position as [number, number, number]));
  cam.lookAt(...(pose.target as [number, number, number]));
  cam.updateMatrixWorld();
  const v = new THREE.Vector3(p[0], p[1], p[2]).project(cam);
  return [(v.x * 0.5 + 0.5) * W, (0.5 - v.y * 0.5) * H];
}

/** Inside the safe area, straight from the shell's layout constants. */
function safe([x, y]: [number, number], panelOpen = false): boolean {
  const right = W - MARGIN - (panelOpen ? PANEL_W : 0);
  return x > MARGIN + RAIL_W && x < right && y > TOP_BAND_BOTTOM + PODS_BAND_H && y < H - BOTTOM_INSET - WALK_DOCK_H;
}

/** Every handoff from a digital worker, both ends on one floor, of every mission the store plays (the hero mission included). */
function handoffs() {
  const humans = new Set(store().humans.map((h) => h.id));
  const out: { mission: string; t: number; from: string; to: string }[] = [];
  for (const m of store().missions) for (const e of m.events) {
    if (e.type !== "handoff" || humans.has(e.from)) continue;
    const a = findPerson(store(), e.from);
    const b = findPerson(store(), e.to);
    if (a && b && floorIndexOf(a) === floorIndexOf(b)) out.push({ mission: m.id, t: e.t, from: e.from, to: e.to });
  }
  return out;
}

afterEach(() => { store().setPanelOpen(false); store().reset(); });

describe("the follow two-shot frames both ends inside the safe area", () => {
  const all = handoffs();

  it("has same-floor handoffs to check, the hero mission's among them", () => {
    expect(all.length).toBeGreaterThan(0);
    expect(all.some((h) => h.mission === store().missions[0].id && h.from === "w_coordinator")).toBe(true);
  });

  for (const panelOpen of [false, true]) {
    // With the panel open the frame is 412 px narrower: a long line may not fit, but the receiver (the beat's subject) always reads.
    it(`holds ${panelOpen ? "the receiver" : "both heads"} clear of the rail, the bands and the docks (panel ${panelOpen ? "open" : "closed"})`, () => {
      const lens = stageLens(W, H, panelOpen);
      const bad: string[] = [];
      for (const h of all) {
        const a = findPerson(store(), h.from)!;
        const b = findPerson(store(), h.to)!;
        const shot = handoffShot(a, b, obstaclesOn(store(), floorIndexOf(a)), lens);
        for (const p of panelOpen ? [b] : [a, b]) {
          const at = screen(shot, workerAnchor(p).head, panelOpen);
          if (!safe(at, panelOpen)) bad.push(`${h.mission} ${h.from}>${h.to}: ${p.id} at ${at.map((v) => v.toFixed(0)).join(",")}`);
        }
      }
      expect(bad).toEqual([]);
    });
  }

  it("keeps both live heads inside, at the shot and while the aim leans towards the travelling packet", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let checked = 0;
    for (const h of all) {
      store().selectMission(h.mission);
      store().startMission(h.mission);
      store().pause();
      useStore.setState({ intro: "done" });
      // The first moment this handoff's packet is the one travelling (another may still be on its way).
      let t0 = -1;
      for (let t = h.t; t < h.t + 6000 && t0 < 0; t += 200) {
        store().seek(t);
        const p = travellingPacket(store());
        if (p && p.link.from === h.from && p.link.to === h.to) t0 = t;
      }
      if (t0 < 0) continue;
      checked++;
      const key = `handoff|${h.from}|${h.to}`;
      // The shot as placed when the beat starts, and as placed after a seek into it (the e2e seeks to +3 s).
      for (const from of [t0, Math.max(t0, h.t + 3000)]) {
        store().seek(from);
        if (travellingPacket(store())?.link.from !== h.from) continue;
        const shot = followShot(store(), key, 0, lens)!;
        const was: { current: PacketWas | null } = { current: null };
        const aim: Pose = { position: [0, 0, 0], target: [0, 0, 0] };
        // Over the next 2 s of the beat: where the shot promises to keep both ends.
        for (let t = from; t <= from + 2000; t += 400) {
          store().seek(t);
          const live = travellingPacket(store())?.link.from === h.from;
          const view = live && packetAim(store(), shot, 0.4, was, aim, lens) ? aim : shot;
          for (const id of [h.from, h.to]) {
            const at = screen(view, liveAnchor(store(), findPerson(store(), id)!).head);
            if (!safe(at)) bad.push(`${h.mission} ${key} shot@+${from - h.t} t+${t - h.t}: ${id} at ${at.map((v) => v.toFixed(0)).join(",")}`);
          }
        }
      }
    }
    console.log(`live heads checked on ${checked} of ${all.length} same-floor handoffs`);
    expect(checked).toBeGreaterThan(all.length / 2);
    expect(bad).toEqual([]);
  });
});

// KINDS (2026-11-08): an automation worker is a station and never gets up, so a handoff from or to one is
// a packet between two seated ends. The two-shot then holds only the two heads, and the packet's aisle route
// swung out of the frame (e2e scene.spec "work packets…": the card at x = 1.004 of the frame). The shot
// keeps the route too: the travelling packet is drawn inside the frame at every moment of its flight.
describe("a station's packet stays in the frame", () => {
  const stationEnds = handoffs().filter((h) => [h.from, h.to].some((id) => { const p = findPerson(store(), id); return !!p && "kind" in p && p.kind === "automation"; }));

  it("from the moment it leaves until it docks, through the rig's lean towards it", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let checked = 0;
    const where = { x: 0, y: 0, z: 0 };
    for (const h of stationEnds) {
      store().selectMission(h.mission);
      store().startMission(h.mission);
      store().pause();
      useStore.setState({ intro: "done" });
      let t0 = -1;
      for (let t = h.t; t < h.t + 6000 && t0 < 0; t += 200) {
        store().seek(t);
        const p = travellingPacket(store());
        if (p && p.link.from === h.from && p.link.to === h.to) t0 = t;
      }
      if (t0 < 0) continue;
      const key = `handoff|${h.from}|${h.to}`;
      for (const from of [t0, Math.max(t0, h.t + 3000)]) {
        store().seek(from);
        if (travellingPacket(store())?.link.from !== h.from) continue;
        checked++;
        const shot = followShot(store(), key, 0, lens)!;
        const was: { current: PacketWas | null } = { current: null };
        const aim: Pose = { position: [0, 0, 0], target: [0, 0, 0] };
        for (let t = from; t <= from + 2000; t += 400) {
          store().seek(t);
          const p = travellingPacket(store());
          if (!p || p.link.from !== h.from) continue;
          const view = packetAim(store(), shot, 0.4, was, aim, lens) ? aim : shot;
          if (!packetWorld(store(), p, where)) continue;
          const [x, y] = screen(view, [where.x, where.y, where.z]);
          if (x <= 0 || x >= W || y <= 0 || y >= H) bad.push(`${h.mission} ${key} shot@+${from - h.t} t+${t - h.t}: packet at ${x.toFixed(0)},${y.toFixed(0)}`);
        }
      }
    }
    console.log(`station packets checked: ${checked} shots over ${stationEnds.length} handoffs`);
    expect(checked).toBeGreaterThan(0);
    expect(bad).toEqual([]);
  });
});
