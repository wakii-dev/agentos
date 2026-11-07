/**
 * The floor plan of the office as data: ten team pods over three floors (Stage 6B, owner: "ít nhất cty có
 * 3 tầng"), every desk computed from one formation, so a pod of 4 and a pod of 8 read the same way and
 * nobody places a desk by hand. Each floor uses the same grid of pod slots (columns × rows).
 *
 * A pod: the person at the front (the apex), their digital workers in two rows behind, everyone facing the
 * same way (+z, toward the entrance and the default camera). Seats 2.3 m apart across and 2.25 m between
 * rows, which leaves an aisle a person can walk between any two desks (src/demo/roster.test.ts).
 *
 *   floor 2 (back office):  back row   AMS · Đơn hàng & thanh toán · CNTT · Nhân sự
 *                           middle     Pháp chế · Vận hành chuỗi · Tài chính · [executive space]   + meeting room
 *   floor 1 (Long Châu):    middle     Nhà thuốc Long Châu · Tiêm chủng Long Châu
 *   floor 0 (lobby):        front      [café] · [lobby, atrium] · FPT Shop                  reception, brand wall
 *
 * The floors step back from the front like terraces (a pod higher up sits further back), so the
 * sectional overview reads every floor at once (src/scene/building/plan.ts cuts the upper slabs).
 *
 * Pure data, no three.js. Demo Mode only.
 */
import type { DepartmentId, Vec3 } from "@/domain/types";
import { floorY, type FloorIndex } from "@/engine/levels";

/** Across, between the seats of one row. */
export const SEAT_PITCH_X = 2.3;
/** Between the rows of a pod (and from the person to the first row). */
export const SEAT_PITCH_Z = 2.25;
/** Pod centres across the floor, and the head's z per row. */
export const POD_COLUMNS_X = [-15, -5, 5, 15] as const;
export const POD_ROWS_Z = { back: -7, middle: 2.2, front: 11.4 } as const;
/** Every desk faces the entrance (+z). */
export const FACING = 0;

export interface PodSlot {
  headId: string;
  department: DepartmentId;
  /** The head's seat, [x, z]. */
  head: readonly [number, number];
  floor: FloorIndex;
}

/** Which floor each department works on (the executive space is on the back-office floor). */
export const DEPARTMENT_FLOOR: Readonly<Record<DepartmentId, FloorIndex>> = {
  fpt_shop: 0,
  pharmacy: 1, vaccination: 1,
  // Store-chain operations hands most of its work to AMS & IT (every mission): same floor, in person.
  it_ops: 2, hr: 2, legal: 2, finance: 2, business_ops: 2, executive: 2,
};

const slot = (headId: string, department: DepartmentId, col: number, row: keyof typeof POD_ROWS_Z): PodSlot =>
  ({ headId, department, head: [POD_COLUMNS_X[col], POD_ROWS_Z[row]], floor: DEPARTMENT_FLOOR[department] });

/** Where each person's pod stands. The order is the order of `DEMO_HUMANS`. */
export const POD_SLOTS: readonly PodSlot[] = [
  slot("h_ams_lead", "it_ops", 0, "back"),
  slot("h_ams_orders", "it_ops", 1, "back"),
  slot("h_it_access", "it_ops", 2, "back"),
  slot("h_hr_director", "hr", 3, "back"),
  slot("h_labour", "legal", 0, "middle"),
  slot("h_cfo", "finance", 2, "middle"),
  slot("h_ops_director", "business_ops", 1, "middle"),
  slot("h_fptshop_lead", "fpt_shop", 3, "front"),
  slot("h_pharmacy_lead", "pharmacy", 1, "middle"),
  slot("h_vaccine_lead", "vaccination", 2, "middle"),
];

export const POD_SLOT_BY_HEAD: Readonly<Record<string, PodSlot>> = Object.fromEntries(POD_SLOTS.map((s) => [s.headId, s]));

/** Seats in the two rows behind the person: the first row takes the larger half. */
export function rowsFor(count: number): [number, number] {
  if (count < 1 || count > 8) throw new Error(`layout: a pod holds 1–8 digital workers, not ${count}`);
  const first = Math.ceil(count / 2);
  return [first, count - first];
}

/** Seat offset from the person, [dx, dz], of member `index` (0-based) in a pod of `count`. */
export function memberOffset(index: number, count: number): [number, number] {
  const [first, second] = rowsFor(count);
  if (index < 0 || index >= count) throw new Error(`layout: member ${index} of a pod of ${count}`);
  const row = index < first ? 1 : 2;
  const n = row === 1 ? first : second;
  const i = row === 1 ? index : index - first;
  return [(i - (n - 1) / 2) * SEAT_PITCH_X, -row * SEAT_PITCH_Z];
}

type Seat = { position: Vec3; rotationY: number };

export function headSeat(headId: string): Seat {
  const s = POD_SLOT_BY_HEAD[headId];
  if (!s) throw new Error(`layout: "${headId}" has no pod slot`);
  return { position: [s.head[0], floorY(s.floor), s.head[1]], rotationY: FACING };
}

export function memberSeat(headId: string, index: number, count: number): Seat {
  const { position } = headSeat(headId);
  const [dx, dz] = memberOffset(index, count);
  return { position: [position[0] + dx, position[1], position[2] + dz], rotationY: FACING };
}
