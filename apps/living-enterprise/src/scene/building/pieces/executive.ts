/**
 * The large desk at the head of the department (demo/namedPeople.ts), in its own local space: the seat at the origin, z towards the room,
 * y over the top of the platform it shares with the chair. Dark walnut, with a closed front panel from the platform to the top so that
 * whoever sits there is seen from the waist up from anywhere in the room, a leather writing surface, a high-backed leather chair, a brass
 * lamp. No plants: a figure framed by them at a desk read as a memorial portrait (film review). Everything is merged per finish (building/batch.ts). Pure.
 */
import { HEAD_OF_TECH_PLINTH } from "../plan";
import type { Piece } from "../batch";

const WALNUT = "#8f7866";
const WALNUT_DEEP = "#6d5a4c";
const LEATHER = "#2a1d16";
const BRASS = "#b08d57";
const BLACK = "#25272c";

/** Seat-local metres, y over the platform: the desk's top surface, its back edge (towards him), its front (towards the room), half its width. */
export const EXEC_DESK = { topY: 0.75, back: 0.34, front: 1.22, hw: 1.1 } as const;

/** The name plate's face on its brass wedge, in the seat's space over the floor (scene/NamedPeople.tsx draws the face), in front of his hands. */
export const NAME_PLATE = { w: 0.34, h: 0.085, tilt: -0.32, at: [0, HEAD_OF_TECH_PLINTH.y + EXEC_DESK.topY + 0.05, 0.69] as const };

function chair(p: Piece): void {
  p.box("leather", LEATHER, [0, 0.47, 0.14], [0.58, 0.13, 0.56], 0.05);
  p.box("leather", LEATHER, [0, 1.0, -0.04], [0.56, 1.02, 0.12], 0.05, [-0.06, 0, 0]);
  for (const sx of [-1, 1]) {
    p.box("leather", LEATHER, [sx * 0.33, 0.68, 0.15], [0.08, 0.05, 0.42], 0.02);
    p.box("metal", BRASS, [sx * 0.33, 0.57, 0.15], [0.025, 0.2, 0.04]);
  }
  p.cyl("metal", BLACK, [0, 0.22, 0.04], 0.03, 0.03, 0.38, 10);
  for (let i = 0; i < 5; i++) p.box("metal", BLACK, [Math.sin((i * 2 * Math.PI) / 5) * 0.17, 0.05, 0.04 + Math.cos((i * 2 * Math.PI) / 5) * 0.17], [0.05, 0.03, 0.36], 0.01, [0, (i * 2 * Math.PI) / 5, 0]);
}

function desk(p: Piece): void {
  const { topY, back, front, hw } = EXEC_DESK;
  const d = front - back;
  const cz = (back + front) / 2;
  // Top: a thick slab with a brass line under its edge; the leather writing surface let into it.
  p.box("wood", WALNUT, [0, topY - 0.03, cz], [hw * 2, 0.06, d], 0.012);
  p.box("metal", BRASS, [0, topY - 0.068, front - 0.045], [hw * 2 - 0.06, 0.012, 0.012]);
  p.box("leather", LEATHER, [0, topY + 0.002, back + 0.3], [1.16, 0.004, 0.5], 0.002);
  // The closed front, set a little back from the top's edge, in fluted panels, between two pedestals.
  p.box("wood", WALNUT_DEEP, [0, (topY - 0.06) / 2, front - 0.11], [hw * 2 - 0.1, topY - 0.06, 0.05]);
  for (let x = -0.52; x <= 0.521; x += 0.08) p.box("wood", WALNUT, [x, (topY - 0.08) / 2 + 0.03, front - 0.08], [0.05, topY - 0.14, 0.02], 0.006);
  for (const sx of [-1, 1]) {
    p.box("wood", WALNUT, [sx * (hw - 0.26), (topY - 0.06) / 2, cz], [0.5, topY - 0.06, d - 0.08], 0.012);
    for (const y of [0.17, 0.42]) p.box("metal", BRASS, [sx * (hw - 0.26), y + 0.08, front - 0.035], [0.18, 0.012, 0.012]);
  }
  // The plate's wedge, under NAME_PLATE's face.
  p.box("metal", BRASS, [0, topY + 0.048, NAME_PLATE.at[2] - 0.012], [NAME_PLATE.w + 0.016, NAME_PLATE.h + 0.014, 0.012], 0, [NAME_PLATE.tilt, 0, 0]);
  p.box("metal", BRASS, [0, topY + 0.004, NAME_PLATE.at[2] - 0.03], [NAME_PLATE.w + 0.03, 0.008, 0.1]);
  // On the desk, away from his hands: a lamp at one end, a closed folio at the other.
  p.cyl("metal", BRASS, [-0.86, topY + 0.01, back + 0.28], 0.06, 0.07, 0.02, 16);
  p.cyl("metal", BRASS, [-0.86, topY + 0.16, back + 0.28], 0.008, 0.01, 0.3, 8);
  p.cyl("glow", "#f2c98f", [-0.86, topY + 0.34, back + 0.28], 0.05, 0.085, 0.1, 18, [0, 0, 0], 1);
  p.box("leather", "#3b2418", [0.84, topY + 0.012, back + 0.34], [0.26, 0.024, 0.36], 0.006, [0, -0.12, 0]);
}

/** `p` stands at the seat, on the floor: the platform, and on it the desk and the chair. */
export function executivePlace(p: Piece): void {
  const { y, hx, back, front } = HEAD_OF_TECH_PLINTH;
  const cz = (front - back) / 2;
  const d = front + back;
  p.box("wood", WALNUT_DEEP, [0, y / 2, cz], [hx * 2, y, d], 0.012);
  p.box("glow", "#ffcf9a", [0, 0.02, front + 0.002], [hx * 2 - 0.1, 0.008, 0.008], 0, [0, 0, 0], 1.1);
  p.box("felt", "#3a2a24", [0, y + 0.004, cz], [hx * 2 - 0.26, 0.008, d - 0.26]);
  const on = p.child([0, y, 0]);
  chair(on);
  desk(on);
}
