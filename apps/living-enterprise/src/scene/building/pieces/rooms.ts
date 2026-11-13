/**
 * The rooms and dressings that are not a plan fixture, as merged pieces (building/batch.ts): the glass
 * meeting room at the back centre of floors 1 and 2, the ground-floor reception and lobby lounges, the lift
 * lobby on every floor (a steel portal with glass doors, a call panel, the floor's number lit over the
 * doors), and each department zone's credenza and corner lounge (placed from the data by floorplan.ts).
 * Positions in the floor's local plan; the caller lifts the batch onto the floor. Pure.
 */
import { MEETING_ROOM } from "@/engine/presets";
import type { FloorIndex } from "@/engine/levels";
import { pieceAt, type Batch, type Piece } from "../batch";
import { ROOM_GLASS } from "./glass";
import { LIFT, LOBBY_SOFAS, RECEPTION } from "../plan";
import { armchair, chair, coffeeTable, FABRIC, sofa } from "./furniture";
import { leafClump } from "./greenery";

const ROOM_H = 3.1;
const FRAME = "#3b4260";
const BLACK = "#25272c";
const STEEL = "#b9bec8";
const OAK = "#e6d3b5";

/**
 * The glass meeting room: long walnut table on two slab legs, eight chairs, wall display, rug. No pendant (look-2: its lit bar
 * crossed the wall display in the default view, and from any view above it, the floor presets'): the floor's strips light it.
 */
export function meetingRoom(b: Batch): void {
  const { x, z, w, d } = MEETING_ROOM;
  const p = pieceAt(b, x, z);
  const door = 1.0;
  const side = w / 2 - door;
  p.box("glass", ROOM_GLASS, [0, ROOM_H / 2, -d / 2], [w, ROOM_H, 0.02]);
  for (const sx of [-1, 1]) p.box("glass", ROOM_GLASS, [sx * w / 2, ROOM_H / 2, 0], [0.02, ROOM_H, d]);
  for (const sx of [-1, 1]) p.box("glass", ROOM_GLASS, [sx * (door + side / 2), ROOM_H / 2, d / 2], [side, ROOM_H, 0.02]);
  p.box("glass", ROOM_GLASS, [0, ROOM_H / 2, d / 2], [door * 2, ROOM_H, 0.02]);
  p.box("metal", STEEL, [door - 0.14, 1.1, d / 2 + 0.04], [0.022, 0.9, 0.022]);
  for (const zz of [-d / 2, d / 2]) p.box("frame", FRAME, [0, ROOM_H, zz], [w + 0.1, 0.1, 0.1]);
  for (const sx of [-1, 1]) p.box("frame", FRAME, [sx * w / 2, ROOM_H, 0], [0.1, 0.1, d + 0.1]);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) p.box("frame", FRAME, [sx * w / 2, ROOM_H / 2, sz * d / 2], [0.12, ROOM_H, 0.12]);
  p.box("wood", "#ffffff", [0, 0.74, 0], [5.6, 0.07, 1.3], 0.025);
  for (const sx of [-1, 1]) p.box("metal", "#1b2036", [sx * 2.2, 0.36, 0], [0.12, 0.72, 1.0], 0.01);
  for (let i = 0; i < 4; i++) for (const sz of [-1, 1]) chair(p.child([-2.1 + i * 1.4, 0, sz * 1.05], sz > 0 ? Math.PI : 0), FABRIC.warm);
  p.box("metal", "#0d1020", [0, 1.85, -d / 2 + 0.12], [3.3, 1.9, 0.08]);
  p.box("screen", "#ffffff", [0, 1.85, -d / 2 + 0.165], [3.1, 1.72, 0.005], 0, [0, 0, 0], 1.25);
  p.box("wood", OAK, [0, 0.36, -d / 2 + 0.38], [4.2, 0.72, 0.46], 0.02);
  p.box("fabric", "#1a2038", [0, 0.012, 0], [w - 0.3, 0.015, d - 0.3]);
}

/** Reception: a walnut desk with a stone top and a lit plinth, a back counter, two chairs, a screen, the totem. */
export function reception(b: Batch): void {
  const p = pieceAt(b, RECEPTION.x, RECEPTION.z);
  p.box("wood", "#ffffff", [0, 0.52, 0], [RECEPTION.w, 1.04, RECEPTION.d], 0.04);
  p.box("stone", "#e4dfd6", [0, 1.07, 0.06], [RECEPTION.w + 0.2, 0.05, RECEPTION.d + 0.2], 0.02);
  p.box("stone", "#d2ccc1", [0, 0.78, -0.25], [RECEPTION.w - 0.3, 0.04, 0.5], 0.01);
  p.box("glow", "#22d3ee", [0, 0.06, 0.42], [RECEPTION.w - 0.2, 0.03, 0.02], 0, [0, 0, 0], 1.4);
  p.box("metal", "#1b1e26", [0.9, 1.3, -0.15], [0.56, 0.36, 0.03], 0.01);
  p.box("metal", "#1b1e26", [0.9, 1.12, -0.15], [0.05, 0.12, 0.05]);
  for (const x of [-0.9, 0.9]) chair(p.child([x, 0, -0.95]), FABRIC.charcoal);
  // The totem beside the desk (plan.ts obstacle at x −3.6).
  const t = p.child([-3.6, 0, 0.2]);
  t.box("wood", "#ffffff", [0, 1.2, 0], [0.6, 2.4, 0.16], 0.02);
  t.box("glow", "#4f7cff", [0, 1.3, 0.085], [0.5, 1.9, 0.005], 0, [0, 0, 0], 0.45);
  // A low planter at each end of the desk.
  for (const sx of [-1, 1]) {
    p.box("concrete", "#a7a198", [sx * (RECEPTION.w / 2 + 0.45), 0.3, 0], [0.5, 0.6, 0.5], 0.04);
    leafClump(p, [sx * (RECEPTION.w / 2 + 0.45), 0.6, 0], 0.24, 0.24, 0.6, 70, 90 + sx);
  }
}

/** The two lobby lounges either side of the entrance: sofa, round table, a rug, a floor lamp. */
export function lobbyLounges(b: Batch): void {
  for (const [x, z] of LOBBY_SOFAS) {
    const p = pieceAt(b, x, z, Math.PI);
    sofa(p, FABRIC.charcoal, FABRIC.rust);
    coffeeTable(p.child([0, 0, 1.6]));
    p.box("fabric", "#8c7a66", [0, 0.008, 1.1], [3.4, 0.012, 2.6], 0.004);
    p.cyl("metal", BLACK, [1.12, 0.8, -0.4], 0.012, 0.012, 1.6, 6);
    p.cyl("metal", BLACK, [1.12, 0.015, -0.4], 0.16, 0.18, 0.03, 14);
    p.cyl("glow", "#ffe6c0", [1.12, 1.62, -0.4], 0.12, 0.2, 0.22, 16, [0, 0, 0], 1.2);
  }
}

/** The lift lobby on a floor: a brushed-steel portal on the shaft's door side, glass doors, call panel, the floor number lit. */
export function liftLobby(b: Batch, floor: FloorIndex): void {
  const cz = (LIFT.minZ + LIFT.maxZ) / 2;
  const p = pieceAt(b, LIFT.maxX + 0.04, cz, Math.PI / 2);
  for (const sx of [-1, 1]) p.box("metal", STEEL, [sx * 0.68, 1.2, 0], [0.12, 2.4, 0.1], 0.01);
  p.box("metal", STEEL, [0, 2.46, 0], [1.48, 0.16, 0.1], 0.01);
  for (const sx of [-1, 1]) p.box("glass", ROOM_GLASS, [sx * 0.31, 1.15, -0.02], [0.6, 2.28, 0.02]);
  p.box("metal", "#1b1e26", [0, 2.46, 0.055], [0.3, 0.1, 0.01]);
  // The floor number as lit segments over the doors (0 = a ring, 1 a bar, 2 two bars and a link).
  const seg = (at: readonly [number, number, number], s: readonly [number, number, number]) => p.box("glow", "#7dd3fc", at, s, 0, [0, 0, 0], 1.3);
  if (floor === 0) { seg([-0.03, 2.46, 0.062], [0.012, 0.06, 0.004]); seg([0.03, 2.46, 0.062], [0.012, 0.06, 0.004]); seg([0, 2.49, 0.062], [0.06, 0.01, 0.004]); seg([0, 2.43, 0.062], [0.06, 0.01, 0.004]); }
  else for (let i = 0; i < floor; i++) seg([-0.02 + i * 0.04, 2.46, 0.062], [0.012, 0.07, 0.004]);
  // Call panel beside the doors (Gate 6B round 2b: a metal plate with two bright buttons read as a glowing
  // white panel from the walk spawn): a slim matt charcoal plate in a thin brushed bezel, two small
  // buttons lit dim amber, under the bloom threshold.
  p.box("metal", "#7d828b", [0.95, 1.15, 0.0], [0.1, 0.22, 0.012], 0.004);
  p.box("felt", "#26282d", [0.95, 1.15, 0.007], [0.084, 0.204, 0.004]);
  for (const y of [1.19, 1.11]) p.cyl("glow", "#f2b46a", [0.95, y, 0.011], 0.011, 0.011, 0.004, 12, [Math.PI / 2, 0, 0], 0.55);
  p.box("stone", "#3b3f48", [0, 0.004, 0.45], [1.6, 0.008, 0.8]);
}

/** A zone's credenza: walnut body, stone top, brass handles, two objects on top. */
export function credenza(p: Piece): void {
  p.box("wood", "#ffffff", [0, 0.38, 0], [3.4, 0.68, 0.5], 0.02);
  p.box("stone", "#d8d3ca", [0, 0.74, 0], [3.5, 0.04, 0.56], 0.01);
  for (const sx of [-1, 1]) for (const k of [0.4, 1.2]) p.box("metal", "#b08d57", [sx * k, 0.5, 0.26], [0.18, 0.015, 0.015]);
  for (const sx of [-1, 1]) p.cyl("metal", "#25272c", [sx * 1.6, 0.02, 0], 0.02, 0.02, 0.04, 6);
  p.cyl("stone", "#3a4a44", [-1.1, 0.88, 0], 0.06, 0.08, 0.24, 12);
  leafClump(p, [-1.1, 0.98, 0], 0.12, 0.12, 0.25, 30, 17);
  p.box("leather", "#a9603c", [0.9, 0.79, 0], [0.32, 0.06, 0.24], 0.005);
}

/** A zone's corner lounge: a round rug, a low table, two armchairs facing each other across it. */
export function zoneLounge(p: Piece, seed: number): void {
  p.cyl("fabric", "#6a6358", [0, 0.011, 0], 1.7, 1.7, 0.02, 40);
  coffeeTable(p.child([0, 0, 0]));
  const c = [FABRIC.oat, FABRIC.sage, FABRIC.rust][seed % 3];
  armchair(p.child([-1.05, 0, 0], Math.PI / 2), c);
  armchair(p.child([1.05, 0, 0], -Math.PI / 2), c);
}
