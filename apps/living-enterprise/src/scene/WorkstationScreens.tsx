/**
 * Every desk's lit parts on one floor, instanced (R3-1 perf, spec R-30): the monitor screens (desktop
 * tinted by state, the same for a person and a digital worker), their scrolling activity lines,
 * and the light pool on the floor around an active desk. They were one to three meshes per person, so
 * ~100 of the default view's ~260 draw calls; here they are four per floor whatever the head count, plus
 * one per screen showing a video call (the colleague's portrait is a texture of its own). Same look,
 * same per-frame rules as before: state and call partner are read from the store each frame.
 *
 * Calm light (crisp slice, life/calmLight.ts): a screen, its activity lines and its pool fade to a new state's
 * level over about a second instead of cutting; a failed screen breathes slowly in the failure colour instead of
 * flickering (it flickered at ~3.7 Hz, over WCAG 2.3.1's three flashes a second).
 *
 * Kind is not a colour (owner design sheet 2026-11-08: the shoulder icon and the badge say it): a digital worker's desk
 * no longer glows in its kind's colour at rest, nor its idle screen. A desk lights by what happens at it, for anyone.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";
import { STATE_HEX } from "@/ui/labels";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { poseNow } from "./encounters";
import { occupantAway } from "./markerRules";
import { displayName, findPerson, isHuman, type Person } from "./people";
import { callTexture, geo, glowMat, makeRadialTexture, makeScreenTexture } from "./sceneMaterials";
import { sceneDebug } from "./sceneDebug";
import { LIFE } from "./life/lifeState";
import { screenGain, screenLevel } from "./life/screenLevel";
import { breath, easeLight, lightShare } from "./life/calmLight";

const { screen } = WORKSTATION;

/** Shared procedural textures (created on first use: needs a DOM canvas). */
const textures: { screen?: Record<"ai" | "automation", THREE.CanvasTexture>; radial?: THREE.CanvasTexture } = {};
function screenTexture(kind: "ai" | "automation"): THREE.CanvasTexture {
  textures.screen ??= { ai: makeScreenTexture("ai"), automation: makeScreenTexture("automation") };
  return textures.screen[kind];
}
function radialTexture(): THREE.CanvasTexture {
  textures.radial ??= makeRadialTexture();
  return textures.radial;
}

/**
 * Screen tint per state: colour × intensity (multiplies the desktop texture); `lines` = scrolling activity strips.
 * final-look (art director: "cyan monitor glow blows out"): a working screen at 2.1× its tint went past the bloom threshold
 * and haloed over the face behind it; every screen now stays under it at its brightest (WorkstationScreens.test.ts), lit
 * like a monitor in a dusk office rather than a light box.
 */
const SCREEN: Record<WorkerState, { color: string; intensity: number; lines: boolean }> = {
  IDLE: { color: "#8fb0e8", intensity: 1.0, lines: false },
  WORKING: { color: STATE_HEX.WORKING, intensity: 1.3, lines: true },
  COLLABORATING: { color: STATE_HEX.COLLABORATING, intensity: 1.3, lines: true },
  WAITING_APPROVAL: { color: STATE_HEX.WAITING_APPROVAL, intensity: 1.15, lines: false },
  COMPLETED: { color: STATE_HEX.COMPLETED, intensity: 1.1, lines: false },
  FAILED: { color: STATE_HEX.FAILED, intensity: 1.1, lines: false },
  OFFLINE: { color: "#1a2240", intensity: 0.6, lines: false },
};

/** A screen's tint is its state's, whoever sits at it: kind is never a colour. */
export function screenTint(st: WorkerState): { color: string; intensity: number; lines: boolean } {
  return SCREEN[st];
}
/** The tints as colours, parsed once, not a colour string per desk per frame. */
const SCREEN_COLOR = Object.fromEntries(Object.entries(SCREEN).map(([k, v]) => [k, new THREE.Color(v.color)])) as Record<WorkerState, THREE.Color>;

/** Below this (sum of channel differences, or of opacity), an eased light has arrived: it snaps and stops changing. */
const SETTLED = 1e-3;
/** Eases `drawn` toward `goal` by `k`; true when what is drawn changed, so a settled light asks for no GPU upload. */
export function easeColor(drawn: THREE.Color, goal: THREE.Color, k: number): boolean {
  const d = Math.abs(drawn.r - goal.r) + Math.abs(drawn.g - goal.g) + Math.abs(drawn.b - goal.b);
  if (d === 0) return false;
  if (d < SETTLED) drawn.copy(goal);
  else drawn.lerp(goal, k);
  return true;
}

/** A failed screen breathes between these intensities, one breath every FAILED_BREATH_S (calmLight: ≥ BREATH_MIN_S). */
const FAILED_LOW = 0.95;
const FAILED_HIGH = 1.2;
export const FAILED_BREATH_S = 3;

/** Intensity of a failed screen at `seconds` (still at the middle with reduced motion). Pure. */
export function failedIntensity(seconds: number, reducedMotion: boolean): number {
  return FAILED_LOW + (FAILED_HIGH - FAILED_LOW) * (reducedMotion ? 0.5 : breath(seconds / FAILED_BREATH_S));
}

/**
 * Light pool on the floor around an active workstation (0 = none), in one warm desk-light white whatever the state:
 * final-look (art director: "desk floor pools read as a stain in an error state"): a red pool, the strongest of all
 * (0.42), lay on the rug like a spill. Status is on the worker's LEDs; the pool says only "someone is at work here".
 */
export const POOL: Record<WorkerState, number> = {
  IDLE: 0, WORKING: 0.2, COLLABORATING: 0.2, WAITING_APPROVAL: 0.2, COMPLETED: 0.16, FAILED: 0.16, OFFLINE: 0,
};
export const POOL_HEX = "#f2e4d2";
const POOL_COLOR = new THREE.Color(POOL_HEX);

const LINES = 6;
/** Height of one activity line, metres (its plane below). */
const LINE_H = 0.014;
/**
 * Level of detail: a scrolling line is drawn only where it stands at least LINE_MIN_PX device pixels tall, fading in over
 * the next LINE_FADE_PX. Thinner, a moving line crawls across pixel rows (it is drawn one row tall, then two): from the
 * overview that read as a shimmer on every working screen (crisp slice). Close up, nothing changes.
 */
export const LINE_MIN_PX = 1.5;
const LINE_FADE_PX = 1.5;
export function lineDetail(heightPx: number): number {
  return Math.min(1, Math.max(0, (heightPx - LINE_MIN_PX) / LINE_FADE_PX));
}
const LINE_WIDTHS = Array.from({ length: LINES }, (_, i) => 0.35 + ((i * 37) % 11) / 20);
const LINE_MAT = glowMat("#dbe7ff", 2.2, 0.75, true);
/** Screens on a video call at once, per floor (each draws its colleague's portrait). */
const MAX_CALLS = 8;
/** Collapsed to nothing where it stands (a screen on a call is drawn by its own mesh): never at the world origin, another floor. */
const COLLAPSE = new THREE.Matrix4().makeScale(0, 0, 0);

/** Where each person's screen is, world space: the desk's frame, then the monitor's face (turned to the sitter). */
function screenMatrix(p: Person): THREE.Matrix4 {
  return workstationMatrix(p).multiply(new THREE.Matrix4().makeTranslation(0, screen.y, screen.z)).multiply(new THREE.Matrix4().makeRotationY(Math.PI));
}
/**
 * The desk's light pool lies this high: 4 mm over the pods' rugs (PodMarkers RUG_Y, 16 mm), under their rims (30 mm).
 * It lay exactly at the rug's height, a depth tie only the covering's offset resolved (look-2 request 1).
 */
export const DESK_POOL_Y = 0.02;
function poolMatrix(p: Person): THREE.Matrix4 {
  return workstationMatrix(p).multiply(new THREE.Matrix4().makeTranslation(0, DESK_POOL_Y, 0.45)).multiply(new THREE.Matrix4().makeRotationX(-Math.PI / 2));
}

interface DeskLit {
  person: Person;
  kind: "ai" | "automation";
  /** Index in its screen mesh (the "ai" or the "automation" desktop). */
  slot: number;
  screen: THREE.Matrix4;
  /** The screen's centre, world space. */
  at: THREE.Vector3;
  hidden: THREE.Matrix4;
  pool: THREE.Matrix4;
  partner: string | null;
  poolOpacity: number;
  poolColor: THREE.Color;
  /** The screen's colour × intensity as drawn, eased toward its state's. */
  screenColor: THREE.Color;
  /** 0 … 1: how much of the activity lines show, eased. */
  lineLevel: number;
}

export function WorkstationScreens({ workers }: { workers: readonly Person[] }) {
  const desks = useMemo<DeskLit[]>(() => {
    const slots = { ai: 0, automation: 0 };
    return workers.map((p) => {
      // A desk's screen is one of two desktops; a kind not known (Live) shows the plain one, which claims nothing.
      const kind = isHuman(p) ? "ai" : p.kind === "unknown" ? "automation" : p.kind;
      const screen = screenMatrix(p);
      return { person: p, kind, slot: slots[kind]++, screen, at: new THREE.Vector3().setFromMatrixPosition(screen), hidden: screen.clone().multiply(COLLAPSE), pool: poolMatrix(p), partner: null, poolOpacity: 0, poolColor: new THREE.Color(), screenColor: new THREE.Color(0, 0, 0), lineLevel: 0 };
    });
  }, [workers]);
  const counts = useMemo(() => ({ ai: desks.filter((d) => d.kind === "ai").length, automation: desks.filter((d) => d.kind === "automation").length }), [desks]);
  const aiScreens = useRef<THREE.InstancedMesh>(null);
  const automationScreens = useRef<THREE.InstancedMesh>(null);
  const meshOf = (kind: DeskLit["kind"]) => (kind === "ai" ? aiScreens.current : automationScreens.current);
  const lines = useRef<THREE.InstancedMesh>(null);
  const pools = useRef<THREE.InstancedMesh>(null);
  const calls = useRef<(THREE.Mesh | null)[]>([]);
  const screenMats = useMemo(() => ({
    ai: new THREE.MeshBasicMaterial({ map: screenTexture("ai"), toneMapped: false }),
    automation: new THREE.MeshBasicMaterial({ map: screenTexture("automation"), toneMapped: false }),
  }), []);
  const poolMat = useMemo(() => new THREE.MeshBasicMaterial({ map: radialTexture(), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }), []);
  const callMats = useMemo(() => Array.from({ length: MAX_CALLS }, () => new THREE.MeshBasicMaterial({ toneMapped: false })), []);
  useEffect(() => () => { screenMats.ai.dispose(); screenMats.automation.dispose(); poolMat.dispose(); for (const m of callMats) m.dispose(); }, [screenMats, poolMat, callMats]);

  useLayoutEffect(() => {
    // Colours are set before the first frame so each mesh compiles once, with its instance colours.
    const black = new THREE.Color(0, 0, 0);
    desks.forEach((d, i) => {
      d.partner = null;
      const m = d.kind === "ai" ? aiScreens.current : automationScreens.current;
      m?.setMatrixAt(d.slot, d.screen);
      m?.setColorAt(d.slot, black);
      pools.current?.setMatrixAt(i, d.pool);
      pools.current?.setColorAt(i, black);
    });
    for (const m of [aiScreens.current, automationScreens.current, pools.current]) {
      if (!m) continue;
      m.instanceMatrix.needsUpdate = true;
      m.computeBoundingSphere();
    }
  }, [desks]);

  const tmp = useMemo(() => ({ c: new THREE.Color(), goal: new THREE.Color(), m: new THREE.Matrix4(), l: new THREE.Matrix4() }), []);
  // The dev readout lists only the desks that are drawn: a floor that leaves the view takes its screens off it.
  useEffect(() => () => { if (import.meta.env.DEV) for (const d of desks) delete sceneDebug.screens[d.person.id]; }, [desks]);
  useFrame(({ clock, camera, size, viewport }, dt) => {
    const s = useStore.getState();
    const t = clock.elapsedTime;
    // Device pixels per metre at 1 m from the camera (a line's height on screen is LINE_H × this / distance).
    const fov = (camera as THREE.PerspectiveCamera).isPerspectiveCamera ? (camera as THREE.PerspectiveCamera).fov : 48;
    const pxPerM = (size.height * viewport.dpr) / 2 / Math.tan(THREE.MathUtils.degToRad(fov) / 2);
    const k = lightShare(dt, s.reducedMotion);
    let call = 0;
    let line = 0;
    let moved = false;
    // Colours are uploaded only when one changed (a quiet office settles and uploads nothing).
    let screensLit = false;
    let poolsLit = false;
    for (let i = 0; i < desks.length; i++) {
      const d = desks[i];
      const st = selectWorkerState(s, d.person.id);
      const tint = screenTint(st);
      const mesh = meshOf(d.kind);
      // On a call the screen shows the colleague: a pure function of (mission, tMs), like the pose.
      const partner = poseNow(s, d.person.id)?.callPartner ?? null;
      const who = partner ? findPerson(s, partner) : undefined;
      if (partner !== d.partner) { d.partner = partner; mesh?.setMatrixAt(d.slot, who ? d.hidden : d.screen); moved = true; }
      if (who && call < MAX_CALLS) {
        const c = calls.current[call];
        const mat = callMats[call++];
        const tex = callTexture(who.id, displayName(who), who.look);
        if (mat.map !== tex) { mat.map = tex; mat.needsUpdate = true; mat.color.setScalar(1.25); }
        if (c) { c.matrix.copy(d.screen); c.matrixWorldNeedsUpdate = true; c.visible = true; }
      }
      // A failing screen breathes slowly in the failure colour; otherwise the state's tint. A desk with nothing to do
      // shows a dimmer screen (R-22). The drawn colour eases to it: a change of state is a fade, never a cut.
      const failing = st === "FAILED" && !who;
      const level = screenLevel(st);
      if (import.meta.env.DEV) sceneDebug.screens[d.person.id] = level;
      tmp.goal.copy(SCREEN_COLOR[st]).multiplyScalar((failing ? failedIntensity(t, s.reducedMotion) : tint.intensity) * screenGain(level));
      if (easeColor(d.screenColor, tmp.goal, k)) { mesh?.setColorAt(d.slot, d.screenColor); screensLit = true; }
      // Activity lines scroll up the screen while the person works (not on a call), fading in and out with the work.
      const detail = lineDetail((LINE_H * pxPerM) / Math.max(0.1, camera.position.distanceTo(d.at)));
      d.lineLevel = easeLight(d.lineLevel, tint.lines && !who && !s.reducedMotion ? detail : 0, dt, s.reducedMotion);
      if (d.lineLevel > 0.01 && lines.current) {
        for (let j = 0; j < LINES; j++) {
          const u = (t * 0.22 + j / LINES) % 1;
          // Thin at the ends of the scroll, so a line wraps from bottom to top unseen.
          const edge = Math.min(1, u * 8, (1 - u) * 8);
          tmp.l.makeScale(LINE_WIDTHS[j], d.lineLevel * edge, 1).setPosition(-screen.w * 0.42 + (LINE_WIDTHS[j] * 0.42) / 2, screen.h * 0.42 - u * screen.h * 0.84, 0.004);
          lines.current.setMatrixAt(line++, tmp.m.multiplyMatrices(d.screen, tmp.l));
        }
      }
      // The pool eases to the state's level (none while the desk is empty), lower while the office is quiet (R-22);
      // additive, so colour × opacity is the light.
      const goal = (occupantAway(s, d.person) ? 0 : POOL[st]) * LIFE.calm;
      const was = d.poolOpacity;
      d.poolOpacity = Math.abs(goal - was) < SETTLED ? goal : was + (goal - was) * k;
      if (easeColor(d.poolColor, POOL_COLOR, k) || d.poolOpacity !== was) {
        pools.current?.setColorAt(i, tmp.c.copy(d.poolColor).multiplyScalar(d.poolOpacity > 0.01 ? d.poolOpacity : 0));
        poolsLit = true;
      }
    }
    for (let j = call; j < MAX_CALLS; j++) { const c = calls.current[j]; if (c) c.visible = false; }
    for (const m of [aiScreens.current, automationScreens.current]) {
      if (!m) continue;
      if (screensLit && m.instanceColor) m.instanceColor.needsUpdate = true;
      if (moved) m.instanceMatrix.needsUpdate = true;
    }
    if (poolsLit && pools.current?.instanceColor) pools.current.instanceColor.needsUpdate = true;
    if (lines.current) { lines.current.count = line; lines.current.visible = line > 0; if (line > 0) lines.current.instanceMatrix.needsUpdate = true; }
  });

  const plane = geo.plane(screen.w, screen.h);
  return (
    <group name="desk-screens">
      {counts.ai > 0 && <instancedMesh ref={aiScreens} name="screens-ai" args={[plane, screenMats.ai, counts.ai]} />}
      {counts.automation > 0 && <instancedMesh ref={automationScreens} name="screens-automation" args={[plane, screenMats.automation, counts.automation]} />}
      <instancedMesh ref={lines} name="screen-lines" args={[geo.plane(0.42, LINE_H), LINE_MAT, Math.max(1, desks.length * LINES)]} frustumCulled={false} visible={false} />
      <instancedMesh ref={pools} name="light-pools" args={[geo.plane(3.6, 3.6), poolMat, Math.max(1, desks.length)]} renderOrder={1} />
      {callMats.map((m, i) => (
        <mesh key={i} ref={(o) => { calls.current[i] = o; }} name="screen-call" visible={false} matrixAutoUpdate={false} geometry={plane} material={m} />
      ))}
    </group>
  );
}
