/**
 * The 3D office — full-bleed R3F canvas mounted once in the centre of the layout (overlays sit on
 * top). Composes lighting, building, workstations + avatars, links, nameplates, the camera rig or
 * the cinematic intro, and bloom. Falls back to a DOM roster when WebGL is unavailable (checked
 * up front — R3F's `fallback` prop is <canvas> alt-content and is always mounted, so not used).
 */
import { Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { ContactShadows } from "@react-three/drei";
import { useStore } from "@/engine/store";
import { floorY } from "@/engine/levels";
import { OFFICE, PRESET_POSE } from "@/engine/presets";
import type { Quality } from "@/engine/store";
import { initialSettled, isSoftwareRenderer, nativeDpr, renderProfile, settle, settles, settleStep, startSettle, type Settled, type SettleRun } from "./adaptiveQuality";
// Registers the building's walkable (floors, obstacles, stair and lift) with walk mode at load.
import "./building/walkable";
import { useFloorView } from "./building/floorView";
import { CameraRig, StageFraming } from "./CameraRig";
import { CinematicIntro } from "./CinematicIntro";
import { CollaborationLinks } from "./CollaborationLinks";
import { Effects } from "./Effects";
import { FollowMarker } from "./FollowMarker";
import { setFigureKind } from "./figureProfile";
import { HoloStatus } from "./HoloStatus";
import { Lighting } from "./Lighting";
import { Nameplates } from "./Nameplate";
import { NameplateProjector } from "./NameplateProjector";
import { OfficeBuilding } from "./OfficeBuilding";
import { sceneDebug } from "./sceneDebug";
import { SceneTelemetry } from "./SceneTelemetry";
import { WebGLFallback } from "./WebGLFallback";
import { SmoothHint } from "@/ui/shell/SmoothHint";
import { WorldBackdrop } from "./WorldBackdrop";
import { Workstations } from "./Workstation";
import { ProgressBars } from "./progressBar/ProgressBars";
import { LifeLayer } from "./life";
import { ParallelLayer } from "./parallel";
import { XrayLayer } from "./xray";

const NO_WEBGL = { available: false, renderer: null } as const;

/** Is WebGL usable, and what renders it? `renderer` is null when the browser will not say. */
function probeWebGL(): { available: boolean; renderer: string | null } {
  if (typeof window === "undefined" || !window.WebGLRenderingContext) return NO_WEBGL;
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl");
    if (!gl) return NO_WEBGL;
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    return { available: true, renderer: info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : null };
  } catch {
    return NO_WEBGL;
  }
}

const OVERVIEW = PRESET_POSE["executive-overview"];

/** Contact shadows on the floor in view (the ground floor for the whole tower), re-baked when it changes. */
function FloorContactShadows() {
  const focus = useFloorView().focus ?? 0;
  return <ContactShadows key={focus} position={[0, floorY(focus) + 0.05, 0]} scale={[OFFICE.width, OFFICE.depth]} resolution={1024} far={1.4} blur={3} opacity={0.42} frames={1} color="#05070f" />;
}

/** After the composer, which renders at priority 1 (@react-three/postprocessing): the frame is complete. */
const RENDER_STATS_PRIORITY = 2;

/**
 * DEV only: the renderer's counts for the whole last frame, every pass (shadow map, scene, post-FX),
 * into `window.__le_scene.render` (R-30: e2e/budget.spec.ts and scripts/fps-probe.cjs read it). three
 * resets its counters at every render call, so they are summed over the frame here and reset after it.
 */
function RenderStats() {
  const gl = useThree((s) => s.gl);
  const frame = useRef(0);
  useEffect(() => {
    gl.info.autoReset = false;
    return () => { gl.info.autoReset = true; sceneDebug.render = null; };
  }, [gl]);
  useFrame(() => {
    sceneDebug.render = { calls: gl.info.render.calls, triangles: gl.info.render.triangles, frame: ++frame.current };
    gl.info.reset();
  }, RENDER_STATS_PRIORITY);
  return null;
}

/** The screen's pixel ratio (adaptiveQuality.nativeDpr), followed when the window moves to another display or the page is zoomed. */
function useNativeDpr(): number {
  const [dpr, setDpr] = useState(() => nativeDpr(typeof window === "undefined" ? 1 : window.devicePixelRatio));
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const q = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`);
    const changed = () => setDpr(nativeDpr(window.devicePixelRatio));
    q.addEventListener("change", changed);
    return () => q.removeEventListener("change", changed);
  }, [dpr]);
  return dpr;
}

/**
 * "auto" and Smooth measure once and settle (adaptiveQuality.settle). The new pixel ratio is applied inside the
 * frame, before the composer draws it (the composer resizes itself in the same frame), so the canvas is never shown
 * cleared between the two sizes; Office3D then renders the same ratio as the Canvas prop.
 */
function SettleQuality({ runKey, quality, start, onSettled }: { runKey: string; quality: Quality; start: number; onSettled(key: string, s: Settled, fps: number): void }) {
  const setDpr = useThree((s) => s.setDpr);
  const run = useRef<{ key: string; run: SettleRun | null; last: number }>({ key: "", run: null, last: 0 });
  useFrame(() => {
    const r = run.current;
    const now = performance.now();
    if (r.key !== runKey || !r.run) { r.key = runKey; r.run = startSettle(now); r.last = now; return; }
    const step = settleStep(r.run, now, now - r.last);
    r.last = now;
    r.run = step.run;
    if (step.fps === null) return;
    const s = settle(quality, start, step.fps);
    if (s.dpr !== start) setDpr(s.dpr);
    onSettled(runKey, s, step.fps);
  });
  return null;
}

declare global {
  interface Window {
    /** Dev-only: what "auto" or Smooth settled at, and the frame rate it measured (crisp e2e). */
    __le_settled?: { key: string; dpr: number; degraded: boolean; fps: number } | null;
    /** Dev-only handle for the smoke lane to read renderer stats (draw calls, triangles). */
    __livingEnterpriseGL?: THREE.WebGLRenderer;
    /** Dev-only handle for the smoke lane to inspect the scene graph. */
    __livingEnterpriseScene?: THREE.Scene;
    /** Dev-only handle: the active camera, to project world points for pixel checks. */
    __livingEnterpriseCamera?: THREE.Camera;
  }
}

export function Office3D() {
  const [webgl] = useState(probeWebGL);
  const quality = useStore((s) => s.quality);
  const intro = useStore((s) => s.intro);
  const native = useNativeDpr();
  // One measurement per quality and screen: a new choice, or another display, measures again.
  const runKey = `${quality}@${native}`;
  const [settled, setSettled] = useState<{ key: string; value: Settled } | null>(null);
  const preset = initialSettled(quality, webgl.renderer);
  const current = preset ?? (settled?.key === runKey ? settled.value : null);
  // With no GPU, 22 skinned figures and their shader cost more than the page can spare: the simpler figures.
  const simpleFigures = isSoftwareRenderer(webgl.renderer);
  // What this quality draws (adaptiveQuality.renderProfile): "auto" and Smooth settle once; the others stay as chosen.
  const profile = renderProfile(quality, current, native);
  const measuring = !preset && settles(quality) && current === null && intro === "done";
  const onSettled = (key: string, value: Settled, fps: number) => {
    setSettled({ key, value });
    if (import.meta.env.DEV) window.__le_settled = { key, dpr: value.dpr, degraded: value.degraded, fps: +fps.toFixed(1) };
  };
  const { degraded, liteFigures } = profile;
  // Every head-borne marker reads where the drawn figure's head is from one place. Every GPU tier draws
  // the rig (Gate 6B: the degraded tier's procedural figures read as mannequins); tiers only change its cost.
  const figureKind = simpleFigures ? "simple" : "rigged";
  useLayoutEffect(() => { setFigureKind(figureKind); }, [figureKind]);
  if (!webgl.available) return <WebGLFallback />;

  // Planar floor reflections re-render the scene once more per frame: only on capable machines.
  const reflections = !degraded && !profile.smooth && (quality === "high" || quality === "auto");
  return (
    <div data-testid="office-canvas" data-render-tier={profile.smooth ? "smooth" : degraded ? "degraded" : "full"} className="absolute inset-0 overflow-hidden">
      <Canvas
        shadows="percentage"
        dpr={profile.dpr}
        gl={{ antialias: true, powerPreference: "high-performance", toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 1.18 }}
        camera={{ fov: 48, near: 0.25, far: 12000, position: OVERVIEW.position }}
        onCreated={({ gl, scene, camera }) => { if (import.meta.env.DEV) { window.__livingEnterpriseGL = gl; window.__livingEnterpriseScene = scene; window.__livingEnterpriseCamera = camera; } }}
      >
        <color attach="background" args={["#070c1a"]} />
        <Suspense fallback={null}>
          {measuring && <SettleQuality runKey={runKey} quality={quality} start={native} onSettled={onSettled} />}
          <Lighting />
          <WorldBackdrop />
          <OfficeBuilding reflections={reflections} />
          <Workstations simpleFigures={simpleFigures} lite={liteFigures} drive={profile.figureDrive ?? undefined} />
          {/* Soft contact shadows under desks and people of the floor in view; baked once per floor. Above the
              floor decals, whose closeness to the shadow camera would otherwise render whole zones black. */}
          {profile.contactShadows && <FloorContactShadows />}
          <CollaborationLinks lite={profile.liteLinks} />
          <HoloStatus />
          {/* Round 3 (spec T-8 mount points): time of day + heartbeat (R-22, R-23), X-Ray (R-24), split view (R-26). */}
          <LifeLayer />
          <XrayLayer />
          <ParallelLayer />
          <StageFraming />
          {intro === "done" ? <CameraRig /> : <CinematicIntro />}
          {/* After the rig: the pools and the bars read the beat's subject the rig has just chosen, never last frame's. */}
          <FollowMarker />
          <ProgressBars />
          {import.meta.env.DEV && <SceneTelemetry />}
          {import.meta.env.DEV && <RenderStats />}
          <NameplateProjector />
          <Effects degraded={degraded} />
        </Suspense>
      </Canvas>
      <Nameplates />
      {/* On "auto" only, once it has settled: a machine still slow is offered Smooth mode once per session. */}
      <SmoothHint armed={!measuring && current !== null} />
    </div>
  );
}
