/**
 * Every desk's lit parts on one floor, instanced (R3-1 perf, spec R-30): the monitor screens (desktop
 * tinted by state, a digital worker's idle screen in its kind's colour), their scrolling activity lines,
 * and the light pool on the floor around an active desk. They were one to three meshes per person, so
 * ~100 of the default view's ~260 draw calls; here they are four per floor whatever the head count, plus
 * one per screen showing a video call (the colleague's portrait is a texture of its own). Same look,
 * same per-frame rules as before: state and call partner are read from the store each frame.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";
import { KIND_HEX, STATE_HEX } from "@/ui/labels";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { poseNow } from "./encounters";
import { occupantAway } from "./markerRules";
import { displayName, findPerson, isHuman, type Person } from "./people";
import { callTexture, geo, glowMat, makeRadialTexture, makeScreenTexture } from "./sceneMaterials";
import { sceneDebug } from "./sceneDebug";
import { LIFE } from "./life/lifeState";
import { screenGain, screenLevel } from "./life/screenLevel";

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

/** Screen tint per state: colour × intensity (multiplies the desktop texture); `lines` = scrolling activity strips. */
const SCREEN: Record<WorkerState, { color: string; intensity: number; lines: boolean }> = {
  IDLE: { color: "#8fb0e8", intensity: 1.15, lines: false },
  WORKING: { color: STATE_HEX.WORKING, intensity: 2.1, lines: true },
  COLLABORATING: { color: STATE_HEX.COLLABORATING, intensity: 1.9, lines: true },
  WAITING_APPROVAL: { color: STATE_HEX.WAITING_APPROVAL, intensity: 1.7, lines: false },
  COMPLETED: { color: STATE_HEX.COMPLETED, intensity: 1.6, lines: false },
  FAILED: { color: STATE_HEX.FAILED, intensity: 1.6, lines: false },
  OFFLINE: { color: "#1a2240", intensity: 0.6, lines: false },
};

/** A digital worker's idle screen glows in their kind's colour; a person's stays desktop blue. */
export function screenTint(p: Person, st: WorkerState): { color: string; intensity: number; lines: boolean } {
  return st === "IDLE" && !isHuman(p) ? { ...SCREEN.IDLE, color: KIND_HEX[p.kind], intensity: 1.35 } : SCREEN[st];
}

/** Light pool on the floor around an active workstation (0 = none). Visible from the overview. */
const POOL: Record<WorkerState, number> = {
  IDLE: 0, WORKING: 0.26, COLLABORATING: 0.26, WAITING_APPROVAL: 0.26, COMPLETED: 0.2, FAILED: 0.42, OFFLINE: 0,
};
/** A digital worker's desk is lit in their kind's colour even at rest: from across the floor the glow says "digital" before any figure can. */
const DIGITAL_DESK_POOL = 0.16;

const LINES = 6;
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
function poolMatrix(p: Person): THREE.Matrix4 {
  return workstationMatrix(p).multiply(new THREE.Matrix4().makeTranslation(0, 0.016, 0.45)).multiply(new THREE.Matrix4().makeRotationX(-Math.PI / 2));
}

interface DeskLit {
  person: Person;
  kind: "ai" | "automation";
  /** Index in its screen mesh (the "ai" or the "automation" desktop). */
  slot: number;
  screen: THREE.Matrix4;
  hidden: THREE.Matrix4;
  pool: THREE.Matrix4;
  partner: string | null;
  poolOpacity: number;
  poolColor: THREE.Color;
}

export function WorkstationScreens({ workers }: { workers: readonly Person[] }) {
  const desks = useMemo<DeskLit[]>(() => {
    const slots = { ai: 0, automation: 0 };
    return workers.map((p) => {
      const kind = isHuman(p) ? "ai" : p.kind;
      const screen = screenMatrix(p);
      return { person: p, kind, slot: slots[kind]++, screen, hidden: screen.clone().multiply(COLLAPSE), pool: poolMatrix(p), partner: null, poolOpacity: 0, poolColor: new THREE.Color() };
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
  useFrame(({ clock }, dt) => {
    const s = useStore.getState();
    const t = clock.elapsedTime;
    const k = s.reducedMotion ? 1 : 1 - Math.exp(-dt * 3);
    let call = 0;
    let line = 0;
    let moved = false;
    for (let i = 0; i < desks.length; i++) {
      const d = desks[i];
      const st = selectWorkerState(s, d.person.id);
      const tint = screenTint(d.person, st);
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
      // A failing screen flickers; otherwise the state's tint. A desk with nothing to do shows a dimmer screen (R-22).
      const flicker = st === "FAILED" && !who && !s.reducedMotion;
      const level = screenLevel(st);
      if (import.meta.env.DEV) sceneDebug.screens[d.person.id] = level;
      tmp.c.set(flicker ? SCREEN.FAILED.color : tint.color).multiplyScalar((flicker ? 1.1 + (Math.sin(t * 23) > 0.6 ? 0.6 : 0) : tint.intensity) * screenGain(level));
      mesh?.setColorAt(d.slot, tmp.c);
      // Activity lines scroll up the screen while the person works (not on a call).
      if (tint.lines && !who && !s.reducedMotion && lines.current) {
        for (let j = 0; j < LINES; j++) {
          const u = (t * 0.22 + j / LINES) % 1;
          tmp.l.makeScale(LINE_WIDTHS[j], 1, 1).setPosition(-screen.w * 0.42 + (LINE_WIDTHS[j] * 0.42) / 2, screen.h * 0.42 - u * screen.h * 0.84, 0.004);
          lines.current.setMatrixAt(line++, tmp.m.multiplyMatrices(d.screen, tmp.l));
        }
      }
      // The pool eases to the state's level (none while the desk is empty), lower while the office is quiet (R-22);
      // additive, so colour × opacity is the light.
      const digital = isHuman(d.person) ? null : d.person;
      const resting = !!digital && POOL[st] === 0 && st !== "OFFLINE";
      const goal = (occupantAway(s, d.person) ? 0 : resting ? DIGITAL_DESK_POOL : POOL[st]) * LIFE.calm;
      d.poolOpacity += (goal - d.poolOpacity) * k;
      d.poolColor.lerp(tmp.goal.set(digital && resting ? KIND_HEX[digital.kind] : STATE_HEX[st]), k);
      pools.current?.setColorAt(i, tmp.c.copy(d.poolColor).multiplyScalar(d.poolOpacity > 0.01 ? d.poolOpacity : 0));
    }
    for (let j = call; j < MAX_CALLS; j++) { const c = calls.current[j]; if (c) c.visible = false; }
    for (const m of [aiScreens.current, automationScreens.current]) {
      if (!m) continue;
      if (m.instanceColor) m.instanceColor.needsUpdate = true;
      if (moved) m.instanceMatrix.needsUpdate = true;
    }
    if (pools.current?.instanceColor) pools.current.instanceColor.needsUpdate = true;
    if (lines.current) { lines.current.count = line; lines.current.visible = line > 0; lines.current.instanceMatrix.needsUpdate = true; }
  });

  const plane = geo.plane(screen.w, screen.h);
  return (
    <group name="desk-screens">
      {counts.ai > 0 && <instancedMesh ref={aiScreens} name="screens-ai" args={[plane, screenMats.ai, counts.ai]} />}
      {counts.automation > 0 && <instancedMesh ref={automationScreens} name="screens-automation" args={[plane, screenMats.automation, counts.automation]} />}
      <instancedMesh ref={lines} name="screen-lines" args={[geo.plane(0.42, 0.014), LINE_MAT, Math.max(1, desks.length * LINES)]} frustumCulled={false} visible={false} />
      <instancedMesh ref={pools} name="light-pools" args={[geo.plane(3.6, 3.6), poolMat, Math.max(1, desks.length)]} renderOrder={1} />
      {callMats.map((m, i) => (
        <mesh key={i} ref={(o) => { calls.current[i] = o; }} name="screen-call" visible={false} matrixAutoUpdate={false} geometry={plane} material={m} />
      ))}
    </group>
  );
}
