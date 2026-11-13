/**
 * The living office in 3D (spec R-22, R-23): time of day through `SHARED_UNIFORMS.uDayHour`, the heartbeat through
 * `SHARED_UNIFORMS.uPulse` (scene/sharedUniforms.ts), quiet when there is no work. No new light, +0 draw calls: only
 * colours, intensities and uniforms of what is already drawn.
 *
 * One writer, many readers (./lifeState.ts):
 *   hour    Demo the script's clock · Live the Vietnam wall clock · a playing "Một ngày" its own clock; eased, the short way
 *           round the dial, so a change of mission is a short time-lapse and not a cut (instant with reduced motion)
 *   look    engine/daylight.ts at that hour → Lighting (sun, fills, environment), WorldBackdrop (sky, fog, street lights),
 *           cityMaterial (glass, windows, water)
 *   quiet   engine/ambient.ts `isQuiet` on the feed → `calm`, which lowers the desk pools and the pod rims
 *   pulse   engine/pulse.ts, twice a second → the pods' rims (PodMarkers), the company's breath in `uPulse` (the building's crown);
 *           a slow raised cosine with its strength eased (./calmLight.ts), never a blink (crisp slice)
 * Also mounts the lobby's visitors (./LobbyVisitors.tsx) and office life (../officeLife/OfficeLifeLayer.tsx: free staff who
 * leave their desk, Demo only, drawn by their own figures). Desk screens follow the worker's state in WorkstationScreens
 * (`window.__le_scene.screens`); the dev handle `window.__le_life` shows the rest to the browser lane.
 */
import { useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { dayPhase, daylight, hourOfFeed } from "@/engine/daylight";
import { isQuiet } from "@/engine/ambient";
import { activeReplayHour } from "@/engine/dayReplay";
import { selectFeed } from "@/engine/feed";
import { pulseNow } from "@/engine/pulse";
import { useStore } from "@/engine/store";
import { applySkyLook } from "../WorldBackdrop";
import { applyCityLook, tunedCount } from "../cityMaterial";
import { SHARED_UNIFORMS } from "../sharedUniforms";
import { LobbyVisitors } from "./LobbyVisitors";
import { OfficeLifeLayer } from "../officeLife/OfficeLifeLayer";
import { lifeDebug } from "./lifeDebug";
import { CALM_MIN, LIFE, easeHour, easeShare } from "./lifeState";
import { advanceBreath, breath, breathPeriodS, easeLight } from "./calmLight";
import { POD_GLOW, REST_SHARE } from "./podGlow";

/** Seconds the sky takes to catch up with a change of hour (a mission switch, a replay): a short time-lapse. */
const HOUR_TAU_S = 0.7;
/** Seconds the zone lights take to dim when the office goes quiet, and to come back. */
const CALM_TAU_S = 1.5;
/** The look is rewritten only when the hour has moved this much (about 18 minutes of script at the default speed per second). */
const LOOK_STEP_H = 0.004;
/** The pulse and the quiet test are read this often (ms). */
const READ_EVERY_MS = 500;

export function LifeLayer() {
  const scene = useThree((s) => s.scene);
  const run = useRef({ lookHour: Number.NaN, tuned: -1, readAt: -Infinity, now: 0, crownPhase: 0, crownLevel: 0 });

  useFrame(({ clock }, dt) => {
    const s = useStore.getState();
    const wall = Date.now();
    const feed = selectFeed(s);
    const r = run.current;

    // ── Time of day ──
    const target = activeReplayHour(wall) ?? hourOfFeed(feed, wall);
    const hour = easeHour(LIFE.hour, target, s.reducedMotion ? 1 : easeShare(dt, HOUR_TAU_S));
    LIFE.hour = hour;
    // Materials made after the look was written (the intro's tower) start at dusk: write again when their number changes.
    const tuned = tunedCount();
    const moved = Math.abs(hour - r.lookHour) >= LOOK_STEP_H || (hour === target && hour !== r.lookHour);
    if (Number.isNaN(r.lookHour) || moved || tuned !== r.tuned) {
      r.lookHour = hour;
      r.tuned = tuned;
      LIFE.look = daylight(hour);
      LIFE.version++;
      applySkyLook(scene, LIFE.look);
      applyCityLook(LIFE.look);
      SHARED_UNIFORMS.uDayHour.value = hour;
    }

    // ── Quiet and the pulse, twice a second (the render clock, not the wall clock: a lane may pin the wall clock) ──
    const ms = clock.elapsedTime * 1000;
    if (ms - r.readAt >= READ_EVERY_MS) {
      r.readAt = ms;
      r.now = feed.mode === "demo" ? feed.asOf : wall;
      LIFE.quiet = isQuiet(feed, r.now);
      LIFE.pulses = pulseNow(s, wall);
    }
    const calmGoal = LIFE.quiet ? CALM_MIN : 1;
    LIFE.calm = s.reducedMotion ? calmGoal : LIFE.calm + (calmGoal - LIFE.calm) * easeShare(dt, CALM_TAU_S);
    POD_GLOW.uCalm.value = LIFE.calm;

    // ── The company's breath (the building's crown); a still light with reduced motion ──
    const company = LIFE.pulses?.company;
    const known = !!company && company.status !== "unknown";
    r.crownLevel = easeLight(r.crownLevel, known ? company.amplitude * (company.bpm === 0 ? REST_SHARE : 1) : 0, dt, s.reducedMotion);
    r.crownPhase = advanceBreath(r.crownPhase, dt, breathPeriodS(known ? company.bpm : 0));
    SHARED_UNIFORMS.uPulse.value = s.reducedMotion ? 0 : r.crownLevel * breath(r.crownPhase);

    if (import.meta.env.DEV) {
      lifeDebug.hour = hour;
      lifeDebug.targetHour = target;
      lifeDebug.phase = dayPhase(hour);
      lifeDebug.lookVersion = LIFE.version;
      lifeDebug.sunIntensity = LIFE.look.sunIntensity;
      lifeDebug.litWindows = LIFE.look.litWindows;
      lifeDebug.calm = LIFE.calm;
      lifeDebug.quiet = LIFE.quiet;
      lifeDebug.company = company ? { status: company.status, bpm: company.bpm, perMinute: company.perMinute } : null;
      lifeDebug.groups = Object.fromEntries(Object.entries(LIFE.pulses?.groups ?? {}).map(([id, p]) => [id, p.status]));
      lifeDebug.uPulse = SHARED_UNIFORMS.uPulse.value;
      lifeDebug.frame++;
    }
  });

  return (
    <>
      <LobbyVisitors />
      <OfficeLifeLayer />
    </>
  );
}
