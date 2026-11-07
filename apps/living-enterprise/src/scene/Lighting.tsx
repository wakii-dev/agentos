/**
 * Lighting rig: one shadow-casting key sun, a cool hemisphere fill, a few warm ceiling point
 * lights and a PROCEDURAL studio environment built from Lightformers (never a preset / HDR —
 * no network assets). Shadow-map size follows the quality setting.
 *
 * Three floors (engine/levels.ts): only the floor in view is lit in full, so the rig follows it —
 * the warm ceiling lights hang under that floor's ceiling and the sun's shadow camera frames that
 * floor (`viewFloor`, or the ground floor when the whole building is in view). The ceiling light
 * positions come from ceilingPlan.ts (one layout, repeated per floor); the building's per-floor
 * fixtures (src/scene/building/plan.ts) export no light positions yet.
 */
import { useLayoutEffect, useRef } from "react";
import * as THREE from "three";
import { Environment, Lightformer } from "@react-three/drei";
import { useStore } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { CEILING_CLEAR, floorY } from "@/engine/levels";
import { OFFICE } from "@/engine/presets";
import { CEILING_POINT_LIGHTS } from "./ceilingPlan";

const SHADOW_EXTENT = { x: OFFICE.width / 2 + 10, z: OFFICE.depth / 2 + 10 };

/** Warm ceiling lights, kept at 4 so the forward renderer stays cheap; placed from the floor plan (ceilingPlan.ts). */
const CEILING_LIGHTS: [number, number, number][] = CEILING_POINT_LIGHTS.map(([x, z]) => [x, CEILING_CLEAR - 0.4, z]);
const SUN_POS: [number, number, number] = [34, 16, -9];

export function Lighting() {
  const quality = useStore((s) => s.quality);
  const floor = useWalk((s) => s.viewFloor) ?? 0;
  const y0 = floorY(floor);
  const sun = useRef<THREE.DirectionalLight>(null);
  const mapSize = quality === "low" ? 1024 : 2048;

  // Shadow camera bounds are set imperatively: three only re-reads them after updateProjectionMatrix().
  useLayoutEffect(() => {
    const light = sun.current;
    if (!light) return;
    const cam = light.shadow.camera;
    cam.left = -SHADOW_EXTENT.x;
    cam.right = SHADOW_EXTENT.x;
    cam.top = SHADOW_EXTENT.z;
    cam.bottom = -SHADOW_EXTENT.z;
    cam.near = 1;
    cam.far = 110;
    cam.updateProjectionMatrix();
    light.shadow.mapSize.set(mapSize, mapSize);
    light.shadow.bias = -0.00035;
    light.shadow.normalBias = 0.035;
    light.shadow.radius = 6;
    if (light.shadow.map) { light.shadow.map.dispose(); light.shadow.map = null; }
  }, [mapSize]);

  // The sun keeps its angle and moves with the floor in view; its target is in the scene so three updates it.
  useLayoutEffect(() => {
    const light = sun.current;
    if (!light) return;
    light.position.set(SUN_POS[0], SUN_POS[1] + y0, SUN_POS[2]);
    light.target.position.set(0, y0, 0);
    light.target.updateMatrixWorld();
    light.parent?.add(light.target);
    return () => { light.target.removeFromParent(); };
  }, [y0]);

  return (
    <>
      <hemisphereLight args={["#9db8ff", "#1c2038", 0.42]} />
      <directionalLight
        ref={sun}
        castShadow
        position={SUN_POS}
        intensity={2.1}
        color="#ffc48a"
      />
      <group position={[0, y0, 0]}>
        {CEILING_LIGHTS.map((p, i) => (
          <pointLight key={i} position={p} intensity={95} distance={30} decay={2} color="#ffdcb4" />
        ))}
      </group>
      {/* Warm key from the entrance side, so people facing the room have readable faces (no shadow; direction only, so no floor offset). */}
      <directionalLight position={[10, 7, 24]} intensity={1.5} color="#ffe8d2" />
      <Environment resolution={256} frames={1} environmentIntensity={0.62}>
        {/* Soft top panel, cool-white. */}
        <Lightformer form="rect" intensity={2.6} color="#dfe9ff" position={[0, 14, 0]} scale={[28, 28, 1]} />
        {/* Side washes: navy-blue and violet, the product identity. */}
        <Lightformer form="rect" intensity={1.8} color="#4f7cff" position={[-18, 5, 2]} scale={[20, 7, 1]} />
        <Lightformer form="rect" intensity={1.5} color="#a78bfa" position={[18, 5, 2]} scale={[20, 7, 1]} />
        {/* Cyan ring behind the meeting room (reads in glass + monitors). */}
        <Lightformer form="ring" intensity={2.2} color="#22d3ee" position={[0, 7, -20]} scale={8} />
        {/* Faint warm bounce from the "floor" so metals do not go black underneath. */}
        <Lightformer form="rect" intensity={0.5} color="#2a2f55" position={[0, -6, 0]} scale={[40, 40, 1]} />
      </Environment>
    </>
  );
}
