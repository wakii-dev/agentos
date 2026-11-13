/**
 * Office life on stage (demo/officeLife.ts is the policy, plan.ts the plan, outing.ts the pose): who among the free staff
 * is away from their desk at the moment the mission is at, and where. The schedule's `poseNow` (encounters.ts) asks here
 * first, so every reader of a person's pose (the figure, the name tag, the markers, the camera, walk-mode collisions)
 * follows them without knowing about office life.
 *
 *   officeLifeOf(s, schedule)     the plan of the mission on stage; null in Live Mode (memoised per mission and roster)
 *   lifePose(life, id, tMs)       PURE: an away person's pose, or a visited colleague's turned to their visitor; else null
 *   lifePoseNow(s, schedule, id)  the same for the store's moment; null in Live Mode, with reduced motion and while the
 *                                 office is quiet (engine/ambient.ts isQuiet, read by the life layer): then everyone is seated
 *   awayOnOfficeLife(scheduleOf)  the away source of engine/ambientAway.ts, registered by OfficeLifeLayer
 *
 * Office life changes no state of the store and feeds no number: the projection, the feed and every KPI never read it.
 */
import type { AwayAt, AwaySource } from "@/engine/ambientAway";
import { selectMission, useStore, type AppState } from "@/engine/store";
import type { Schedule, WorkerPose } from "../encounterPose";
import { LIFE } from "../life/lifeState";
import { peopleOf } from "../people";
import { awayAt, hostPose, longestTurnMs, outingPose, type Company } from "./outing";
import { planOfficeLife, type FloorLife, type OfficeLife } from "./plan";

export type { FloorLife, OfficeLife } from "./plan";

const memo = new WeakMap<object, { people: unknown; departments: unknown; schedule: Schedule; life: OfficeLife }>();

export function officeLifeOf(s: AppState, schedule: Schedule): OfficeLife | null {
  if (s.mode !== "demo") return null;
  const mission = selectMission(s);
  const people = peopleOf(s);
  const hit = memo.get(mission);
  if (hit && hit.people === people && hit.departments === s.departments && hit.schedule === schedule) return hit.life;
  const life = planOfficeLife({ mission, people, departments: s.departments, schedule });
  memo.set(mission, { people, departments: s.departments, schedule, life });
  return life;
}

function companyAt(life: OfficeLife, floor: FloorLife, id: string, tMs: number): Company | null {
  const turn = longestTurnMs(life.rate);
  let found: Company | null = null;
  for (const c of floor.company.get(id) ?? []) if (tMs >= c.since && tMs < c.until + turn && (!found || c.since < found.since)) found = c;
  return found;
}

export function lifePose(life: OfficeLife, id: string, tMs: number): WorkerPose | null {
  const f = life.floorOf.get(id);
  if (f === undefined) return null;
  const floor = life.floor(f);
  for (const o of floor.byWorker.get(id) ?? []) if (awayAt(o, tMs)) return outingPose(o, tMs, life.rate, companyAt(life, floor, o.id, tMs));
  for (const o of floor.byHost.get(id) ?? []) {
    const p = hostPose(o, tMs, life.rate);
    if (p) return p;
  }
  return null;
}

export function lifePoseNow(s: AppState, schedule: Schedule, id: string): WorkerPose | null {
  if (s.mode !== "demo" || s.reducedMotion || LIFE.quiet) return null;
  const life = officeLifeOf(s, schedule);
  return life ? lifePose(life, id, s.tMs) : null;
}

/**
 * Office life's answer to engine/ambientAway.ts (surface handoff, Request 1): who is away from their desk at a mission
 * time, so the background-work overlay gives them no desk work and no background handoff (a digital worker walking
 * about shows resting LEDs). It reads only the floors already planned, so the projection never plans one; null (nobody
 * away) whenever office life itself poses nobody: Live Mode, reduced motion, a quiet office, another mission. The
 * schedule lookup is passed in (encounters.scheduleOf), so this module does not import the schedule's own module back.
 */
export function awayOnOfficeLife(scheduleOfState: (s: AppState) => Schedule | null): AwaySource {
  return (mission, tMs): AwayAt | null => {
    const s = useStore.getState();
    if (s.mode !== "demo" || s.reducedMotion || LIFE.quiet || selectMission(s) !== mission) return null;
    const schedule = scheduleOfState(s);
    const life = schedule ? officeLifeOf(s, schedule) : null;
    const planned = life?.planned() ?? [];
    if (!life || planned.length === 0) return null;
    return (id) => {
      const f = life.floorOf.get(id);
      return f !== undefined && planned.includes(f) && (life.floor(f).byWorker.get(id) ?? []).some((o) => awayAt(o, tMs));
    };
  };
}
