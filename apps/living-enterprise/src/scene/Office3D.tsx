/**
 * The 3D office — full-bleed R3F canvas mounted once in the centre of the layout (overlays sit on
 * top). Composes lighting, building, workstations + avatars, links, nameplates, the camera rig or
 * the cinematic intro, and bloom. Falls back to a DOM roster when WebGL is unavailable (checked
 * up front — R3F's `fallback` prop is <canvas> alt-content and is always mounted, so not used).
 */
import { Suspense, useLayoutEffect, useReducer, useState } from "react";
import * as THREE from "three";
import { Canvas } from "@react-three/fiber";
import { AdaptiveDpr, ContactShadows, PerformanceMonitor } from "@react-three/drei";
import { useStore } from "@/engine/store";
import { OFFICE, PRESET_POSE } from "@/engine/presets";
import { FPS_BOUNDS, initialAdaptive, isSoftwareRenderer, nextAdaptive } from "./adaptiveQuality";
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
import { SceneTelemetry } from "./SceneTelemetry";
import { WebGLFallback } from "./WebGLFallback";
import { WorldBackdrop } from "./WorldBackdrop";
import { Workstations } from "./Workstation";
import { KindBadges } from "./KindBadges";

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

declare global {
  interface Window {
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
  const [adaptive, report] = useReducer(nextAdaptive, webgl.renderer, initialAdaptive);
  // With no GPU, 22 skinned figures and their shader cost more than the page can spare: the simpler figures.
  const simpleFigures = isSoftwareRenderer(webgl.renderer);
  // Only "auto" adapts: an explicit choice in Settings is the user's to make.
  const degraded = quality === "auto" && adaptive.degraded;
  // The low and degraded tiers draw the simple figure without body shadows (Workstations).
  const liteFigures = quality === "low" || degraded;
  // Every head-borne marker reads where the drawn figure's head is from one place.
  const figureKind = simpleFigures || liteFigures ? "simple" : "rigged";
  useLayoutEffect(() => { setFigureKind(figureKind); }, [figureKind]);
  if (!webgl.available) return <WebGLFallback />;

  const dpr: number | [number, number] = quality === "low" || degraded ? 1 : quality === "balanced" ? [1, 1.5] : [1, 2];
  // Planar floor reflections re-render the scene once more per frame: only on capable machines.
  const reflections = !degraded && (quality === "high" || quality === "auto");
  return (
    <div data-testid="office-canvas" data-render-tier={degraded ? "degraded" : "full"} className="absolute inset-0 overflow-hidden">
      <Canvas
        shadows="percentage"
        dpr={dpr}
        gl={{ antialias: true, powerPreference: "high-performance", toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 1.18 }}
        camera={{ fov: 48, near: 0.25, far: 12000, position: OVERVIEW.position }}
        onCreated={({ gl, scene, camera }) => { if (import.meta.env.DEV) { window.__livingEnterpriseGL = gl; window.__livingEnterpriseScene = scene; window.__livingEnterpriseCamera = camera; } }}
      >
        <color attach="background" args={["#070c1a"]} />
        <Suspense fallback={null}>
          <PerformanceMonitor bounds={() => FPS_BOUNDS} onDecline={() => report("decline")} onIncline={() => report("incline")}>
            <AdaptiveDpr pixelated={false} />
            <Lighting />
            <WorldBackdrop />
            <OfficeBuilding reflections={reflections} />
            <Workstations simpleFigures={simpleFigures} lite={liteFigures} />
            <KindBadges />
            {/* Soft contact shadows under desks and people; baked once. Above the floor decals, whose
                closeness to the shadow camera would otherwise render whole zones black. */}
            {quality !== "low" && <ContactShadows position={[0, 0.05, 0]} scale={[OFFICE.width, OFFICE.depth]} resolution={1024} far={1.4} blur={3} opacity={0.42} frames={1} color="#05070f" />}
            <CollaborationLinks lite={quality === "low" || degraded} />
            <HoloStatus />
            <StageFraming />
            {intro === "done" ? <CameraRig /> : <CinematicIntro />}
            {/* After the rig: the marker reads the beat's subject the rig has just chosen, never last frame's. */}
            <FollowMarker />
            {import.meta.env.DEV && <SceneTelemetry />}
            <NameplateProjector />
            <Effects degraded={degraded} />
          </PerformanceMonitor>
        </Suspense>
      </Canvas>
      <Nameplates />
    </div>
  );
}
