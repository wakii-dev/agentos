/**
 * Office life's layer in the scene (mounted by scene/life/index.tsx). It draws nothing: the people who leave their desk
 * are the office's own figures (PersonFigure), placed by `poseNow` (encounters.ts → ./index.ts). It does two things:
 *
 *   warm-up   a floor's plan is built the first time one of its people is posed (a floor in view); the floors not in
 *             view are planned here in idle time, one per idle callback, so turning to the tower in section later does
 *             not plan two floors in one frame. Demo only; nothing in Live Mode.
 *   debug     DEV only: `window.__le_officeLife` (./officeLifeDebug.ts), who is away and where, for the browser lane.
 */
import { useEffect } from "react";
import { useFrame } from "@react-three/fiber";
import { setAwaySource } from "@/engine/ambientAway";
import { FLOORS } from "@/engine/levels";
import { useStore, type AppState } from "@/engine/store";
import { scheduleOf } from "../encounters";
import { LIFE } from "../life/lifeState";
import { peopleOf } from "../people";
import { awayOnOfficeLife, lifePose, officeLifeOf } from "./index";
import { officeLifeDebug } from "./officeLifeDebug";

type Idle = (cb: () => void) => number;
// No timeout: a floor is planned only when the page is truly idle, never forced into a busy frame (the intro, a camera move).
const whenIdle: Idle = (cb) => (typeof window.requestIdleCallback === "function" ? window.requestIdleCallback(cb) : window.setTimeout(cb, 500));
const cancelIdle = (id: number) => (typeof window.cancelIdleCallback === "function" ? window.cancelIdleCallback(id) : window.clearTimeout(id));

/** Plan the next floor not planned yet; true when one was planned. */
function warmOne(s: AppState): boolean {
  const schedule = scheduleOf(s);
  const life = schedule ? officeLifeOf(s, schedule) : null;
  if (!life) return false;
  const next = FLOORS.find((f) => !life.planned().includes(f));
  if (next === undefined) return false;
  life.floor(next);
  return true;
}

export function OfficeLifeLayer() {
  const missionId = useStore((s) => s.missionId);
  const mode = useStore((s) => s.mode);
  const people = useStore(peopleOf);
  // Someone away on office life gets no background work (engine/ambientAway.ts): registered while the layer is mounted.
  useEffect(() => {
    setAwaySource(awayOnOfficeLife(scheduleOf));
    return () => setAwaySource(null);
  }, []);
  useEffect(() => {
    if (mode !== "demo") return;
    let id = 0;
    const step = () => { if (warmOne(useStore.getState())) id = whenIdle(step); };
    id = whenIdle(step);
    return () => cancelIdle(id);
  }, [missionId, mode, people]);

  useFrame(() => {
    if (!import.meta.env.DEV) return;
    const s = useStore.getState();
    const d = officeLifeDebug;
    d.frame++;
    d.tMs = s.tMs;
    d.missionId = s.missionId;
    const schedule = scheduleOf(s);
    const life = schedule ? officeLifeOf(s, schedule) : null;
    d.state = s.mode !== "demo" ? "live" : s.reducedMotion ? "reduced-motion" : LIFE.quiet ? "quiet" : life ? "demo" : "none";
    d.away = [];
    d.planned = life ? life.planned() : [];
    d.maxAway = {};
    if (!life || d.state !== "demo") return;
    for (const f of life.planned()) {
      const fl = life.floor(f);
      d.maxAway[f] = fl.away.reduce((m, v) => Math.max(m, v), 0);
      for (const o of fl.outings) {
        if (s.tMs < o.t0 || s.tMs >= o.tSat) continue;
        const pose = lifePose(life, o.worker, s.tMs);
        if (!pose) continue;
        const moving = pose.activity === "walking" || pose.activity === "rising" || s.tMs < o.tSettled || s.tMs >= o.tUp;
        d.away.push({ id: o.worker, floor: f, purpose: o.purpose, zoneId: o.spot?.zoneId ?? null, x: pose.x, z: pose.z, activity: pose.activity, moving });
      }
    }
  });
  return null;
}
