/**
 * The simulated team of "Hai tương lai" (spec R-26) from the store: which department is being tried, on which
 * floor, how many digital workers it has now (n0, not OFFLINE: the forecast's n0 and the signals' capacity)
 * and how many the What-If gives it (n1, after the What-If limits of domain/forecast.ts `clampChange`), and
 * where the Δ = max(0, n1 − n0) extra desks stand (seats.ts). A smaller team draws nothing extra: the
 * simulated half never removes a real person from the office. Memoised on its inputs, so the frame loop and
 * the camera read the same seats.
 */
import type { DepartmentId } from "@/domain/types";
import { clampChange } from "@/domain/forecast";
import { floorY, walkable, type FloorIndex } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import { floorObstacles, floorOfDepartment, floorOfSeat } from "../floorplan";
import { peopleOf, type Person } from "../people";
import { boxRect } from "../building/walkable";
import { SECTION_Z } from "../building/plan";
import { extraSeats, type SeatXZ } from "./seats";

export interface SplitTeam {
  groupId: DepartmentId;
  floor: FloorIndex;
  /** World y of the floor the desks stand on. */
  y: number;
  n0: number;
  n1: number;
  /** The extra desks, nearest the team first; its length is the number drawn. */
  seats: SeatXZ[];
  /** The department's people on that floor (digital and human), for framing. */
  members: SeatXZ[];
}

type TeamInputs = Pick<AppState, "whatIf" | "workers" | "humans" | "departments">;

let memo: { key: string; people: readonly Person[]; team: SplitTeam | null } | null = null;

/** Digital workers of a department that are not OFFLINE (n0). */
export function onlineCount(workers: AppState["workers"], groupId: DepartmentId): number {
  return workers.filter((w) => w.department === groupId && w.baseState !== "OFFLINE").length;
}

export function splitTeamOf(s: TeamInputs): SplitTeam | null {
  const w = s.whatIf;
  if (!w) return null;
  const people = peopleOf(s);
  const key = `${w.groupId}|${w.workers}|${w.capacity}`;
  if (memo && memo.key === key && memo.people === people) return memo.team;
  const dept = s.departments.find((d) => d.id === w.groupId);
  let team: SplitTeam | null = null;
  if (dept) {
    const floor = floorOfDepartment(dept);
    const n0 = onlineCount(s.workers, w.groupId);
    const n1 = clampChange(n0, w).change.workers;
    // The person at reception is nobody's pod (anchors.departmentBox leaves her out too): her desk across the lobby must not stretch the
    // frame of the team being tried.
    const own = people.filter((p) => p.department === w.groupId && floorOfSeat(p) === floor && !("seatRole" in p && p.seatRole === "reception"));
    const members = own.map((p) => ({ x: p.workstation.position[0], z: p.workstation.position[2] }));
    const centre = members.length
      ? { x: members.reduce((a, m) => a + m.x, 0) / members.length, z: members.reduce((a, m) => a + m.z, 0) / members.length }
      : { x: dept.zone.x, z: dept.zone.z };
    const obstacles = floorObstacles([...people], s.departments, floor).map(boxRect);
    const seats = extraSeats({
      gridOrigin: members[0] ?? centre, centre, count: Math.max(0, n1 - n0), obstacles,
      bounds: walkable().bounds(floor), maxZ: floor > 0 ? SECTION_Z : Infinity,
    });
    team = { groupId: w.groupId, floor, y: floorY(floor), n0, n1, seats, members };
  }
  memo = { key, people, team };
  return team;
}
