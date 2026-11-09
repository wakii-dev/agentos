/**
 * One playing of the tour against the live store: the mission is handed to the attract loop at the
 * start (a replay first puts the office back to the start of the selected mission), the plan's cues are
 * applied on the store's own clock as the tour reaches them (forward only), and the playback speed the
 * viewer had is given back when the tour ends, however it ends. Store writes go only through existing
 * actions: reset, setAutoPilot, setSpeed, autoAdvance (the attract loop's own start) and seek.
 */
import * as THREE from "three";
import { DEFAULT_SPEED, selectMission, useStore } from "@/engine/store";
import { EXTERIOR_KEYS, OVERVIEW_KEY } from "../introPath";
import { introClock } from "./clock";
import { planTour, type MissionCue, type TourPlan } from "./tour";

/** The tour's clock never jumps more than the mission clock does after a stall (engine/clock.ts clamps at 250 ms). */
export const MAX_STEP_S = 0.25;
/** A frame gap longer than this counts as a slow frame in the tour's report. */
export const SLOW_FRAME_MS = 50;
const SLOW_KEPT = 8;

export interface TourRun {
  plan: TourPlan | null;
  t: number;
  next: number;
  speedBefore: number;
  lastFrameAt: number | null;
  ended: boolean;
}

/** The office at the start of the selected mission, the attract loop in charge, at walking speed. */
export function beginRun(): TourRun {
  const s = useStore.getState();
  const run: TourRun = { plan: null, t: 0, next: 0, speedBefore: s.speed, lastFrameAt: null, ended: false };
  if (s.mode === "demo" && (s.playback !== "idle" || s.tMs !== 0 || !s.autoPilot)) {
    s.reset();
    useStore.getState().setAutoPilot(true);
  }
  if (s.speed !== DEFAULT_SPEED) useStore.getState().setSpeed(DEFAULT_SPEED);
  return run;
}

/** The plan for what the store holds now, for a view of this size. */
export function planRun(run: TourRun, width: number, height: number): TourPlan {
  const s = useStore.getState();
  const mission = s.mode === "demo" ? selectMission(s) : null;
  run.plan = planTour({ state: s, mission, speed: DEFAULT_SPEED, view: { width, height } });
  return run.plan;
}

/** A cue on the store's clock: the attract loop's start, or a move forward (never back, never another mission). */
export function applyCue(plan: TourPlan, cue: MissionCue): void {
  const s = useStore.getState();
  if (s.mode !== "demo" || plan.missionId === null || s.missionId !== plan.missionId) return;
  if (cue.kind === "start") {
    if (s.playback === "idle" && s.autoPilot) s.autoAdvance();
    return;
  }
  if (s.playback !== "running" || s.tMs >= cue.tMs) return;
  const auto = s.autoPilot;
  s.seek(cue.tMs);
  // Moving the clock is the tour's, not the viewer's: the attract loop stays in charge.
  if (auto) useStore.getState().setAutoPilot(true);
}

const _p: number[] = [0, 0, 0];
const _q: number[] = [0, 0, 0];
const _f: number[] = [0];

/** Put the camera where the plan has it at tour second `t` (or on the opening frame before there is a plan). */
export function poseCamera(camera: THREE.PerspectiveCamera, plan: TourPlan | null, t: number): void {
  if (plan) {
    plan.pos.sample(t, _p);
    plan.tgt.sample(t, _q);
    plan.fov.sample(t, _f);
  } else {
    const k = EXTERIOR_KEYS[0];
    _p.splice(0, 3, ...k.pos);
    _q.splice(0, 3, ...k.tgt);
    _f[0] = k.fov;
  }
  camera.position.set(_p[0], _p[1], _p[2]);
  camera.lookAt(_q[0], _q[1], _q[2]);
  if (Math.abs(camera.fov - _f[0]) > 1e-4) { camera.fov = _f[0]; camera.updateProjectionMatrix(); }
}

/** The overview the orbit rig takes over from, in its own lens. */
export function landCamera(camera: THREE.PerspectiveCamera): void {
  camera.position.set(...OVERVIEW_KEY.pos);
  camera.lookAt(...OVERVIEW_KEY.tgt);
  if (camera.fov !== OVERVIEW_KEY.fov) { camera.fov = OVERVIEW_KEY.fov; camera.updateProjectionMatrix(); }
}

/**
 * One frame: the tour moves by the frame's time (held at its opening frame until it is planned and warm),
 * every cue it has reached is applied, the clock and the frame-gap report are written. True once it ends.
 */
export function stepRun(run: TourRun, dtS: number, now: number, held: number | null): boolean {
  const plan = run.plan;
  introClock.frames++;
  if (!plan || (!introClock.warm && held === null)) { run.lastFrameAt = null; return false; }
  if (held !== null) run.t = held;
  else {
    if (run.lastFrameAt !== null) {
      const gap = now - run.lastFrameAt;
      introClock.maxGapMs = Math.max(introClock.maxGapMs, gap);
      if (gap > SLOW_FRAME_MS) {
        introClock.slowFrames++;
        if (introClock.slow.length < SLOW_KEPT) introClock.slow.push({ t: run.t, ms: gap });
      }
    }
    run.lastFrameAt = now;
    run.t += Math.min(MAX_STEP_S, Math.max(0, dtS));
  }
  while (run.next < plan.cues.length && plan.cues[run.next].at <= run.t) applyCue(plan, plan.cues[run.next++]);
  introClock.elapsed = run.t;
  introClock.duration = plan.duration;
  introClock.progress = Math.min(1, run.t / plan.duration);
  introClock.beat = plan.beatAt(run.t);
  return held === null && run.t >= plan.duration;
}

/** However the tour ends (its last frame, Skip, a presentation moving on): the viewer's speed back. */
export function endRun(run: TourRun): void {
  if (run.ended) return;
  run.ended = true;
  const s = useStore.getState();
  if (s.speed === DEFAULT_SPEED && run.speedBefore !== DEFAULT_SPEED) s.setSpeed(run.speedBefore);
}
