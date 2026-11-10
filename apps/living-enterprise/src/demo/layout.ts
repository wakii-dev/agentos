/**
 * The floor plan of the office as data: fourteen team pods over three floors (Stage 6B, owner: "ít nhất cty có
 * 3 tầng"; R3 DENSITY grew FPT Shop and the pharmacies to three teams each), every desk computed from one
 * formation, so a pod of 4 and a pod of 8 read the same way and nobody places a desk by hand. Each floor uses
 * the same grid of pod slots (columns × rows); the slots a floor's pods leave are its workplace zones
 * (src/scene/building/zones.ts, on the same grid).
 *
 * A pod: the person at the front (the apex), their digital workers in two rows behind, everyone facing the
 * same way (+z, toward the entrance and the default camera). Seats 2.3 m apart across and 2.25 m between
 * rows, which leaves an aisle a person can walk between any two desks (src/demo/roster.test.ts).
 *
 *   floor 2 (back office):  back row   AMS · Đơn hàng & thanh toán · CNTT · Nhân sự
 *                           middle     [project tables] · Vận hành chuỗi · Tài chính · [executive boardroom]
 *   floor 1 (Long Châu):    back row   Chăm sóc khách hàng · [project tables · meeting hub · storage]
 *                           middle     Nhà thuốc · Kho & tồn kho · [café] · Tiêm chủng
 *   floor 0 (lobby):        back row   [project tables · meeting hub · storage · meeting hub]
 *                           middle     [café · showroom] · FPT Shop · FPT Shop chăm sóc khách hàng
 *                           front      Pháp chế & Lao động · [lobby, atrium] · FPT Shop bảo hành   reception, brand wall
 *
 * Upper floors keep their pods behind the section line (z < SECTION_Z, src/scene/building/plan.ts), so the
 * sectional overview reads every floor at once, terrace-like; the ground floor holds the front row. Legal &
 * Labour Relations sits on the ground floor beside the entrance, where staff come in with their papers.
 *
 * Pure data, no three.js. Demo Mode only.
 */
import type { DepartmentId, Vec3 } from "@/domain/types";
import { floorY, type FloorIndex } from "@/engine/levels";
import { RECEPTION } from "@/scene/building/plan";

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
  fpt_shop: 0, legal: 0,
  pharmacy: 1, vaccination: 1,
  // Store-chain operations hands most of its work to AMS & IT (every mission): same floor, in person.
  it_ops: 2, hr: 2, finance: 2, business_ops: 2, executive: 2,
};

const slot = (headId: string, department: DepartmentId, col: number, row: keyof typeof POD_ROWS_Z): PodSlot =>
  ({ headId, department, head: [POD_COLUMNS_X[col], POD_ROWS_Z[row]], floor: DEPARTMENT_FLOOR[department] });

/** Where each person's pod stands. The order is the order of `DEMO_HUMANS`. */
export const POD_SLOTS: readonly PodSlot[] = [
  slot("h_ams_lead", "it_ops", 0, "back"),
  slot("h_ams_orders", "it_ops", 1, "back"),
  slot("h_it_access", "it_ops", 2, "back"),
  slot("h_hr_director", "hr", 3, "back"),
  slot("h_labour", "legal", 0, "front"),
  slot("h_cfo", "finance", 2, "middle"),
  slot("h_ops_director", "business_ops", 1, "middle"),
  // FPT Shop: three teams on the ground floor, an L round the lobby's right side (pods.test.ts: a department's pods share a row or a column).
  slot("h_fptshop_lead", "fpt_shop", 2, "middle"),
  slot("h_fptshop_care", "fpt_shop", 3, "middle"),
  slot("h_fptshop_repair", "fpt_shop", 3, "front"),
  // Long Châu pharmacies: three teams on floor 1, two in the middle row and one behind them; vaccination at the right end.
  slot("h_pharmacy_lead", "pharmacy", 0, "middle"),
  slot("h_pharmacy_wh", "pharmacy", 1, "middle"),
  slot("h_pharmacy_care", "pharmacy", 0, "back"),
  slot("h_vaccine_lead", "vaccination", 3, "middle"),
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

/**
 * The front desk's seat: ground floor, on the chair behind the reception counter (scene/building/pieces/rooms.ts `reception`
 * puts it at local [+0.9, −0.95] of RECEPTION), facing the entrance (+z) like every desk. She is in the store's `humans` in
 * Demo Mode (demo/lobby.ts `FRONT_DESK`, wired in engine/store.ts), and her desk is the counter: Workstation.tsx draws none.
 */
export const RECEPTION_SEAT: Seat = { position: [RECEPTION.x + 0.9, floorY(0), RECEPTION.z - 0.95], rotationY: FACING };

export function memberSeat(headId: string, index: number, count: number): Seat {
  const { position } = headSeat(headId);
  const [dx, dz] = memberOffset(index, count);
  return { position: [position[0] + dx, position[1], position[2] + dz], rotationY: FACING };
}
