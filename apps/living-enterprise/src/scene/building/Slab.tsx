/**
 * The polished stone top of the floor in view (the structural slab under it is part of the storey's
 * merged shell, building/shell.ts): warm mid-grey stone, its sheen from the procedural environment
 * (Lighting.tsx). No planar mirror on any tier (Gate 6B blind review, round 2b): even faint (mixStrength
 * 0.22) the mirror's blurred reflection of the lit ceiling read as a blown-out white band across the
 * default view on the top tier (floor pixels: mean luminance 218 / 255, 87 % above 200), and it re-rendered
 * the scene once more per frame (+311 draw calls). One draw call, the same on every tier.
 */
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import type { FloorIndex } from "@/engine/levels";
import { makeStoneTexture, withXray } from "../sceneMaterials";
import { plateShape } from "./shell";

/**
 * Warm mid-grey stone (look-2: at #e2d6c6 the floor read pink-beige and, with the room's ambient raised, brighter than the
 * owner's bar; this reads a neutral mid-grey next to the rugs, with the sheen kept lower so it does not take the room's tint).
 */
const FLOOR_COLOR = "#a8a2a1";
/** One stone tile pattern (2×2 slabs) per this many metres. */
const STONE_REPEAT_M = 2.4;
/** The stone's roughness: a soft sheen, no mirror of the low sun (see slabMaterial). */
const FLOOR_ROUGHNESS = 0.62;

export function Slab({ floor, cut }: { floor: FloorIndex; cut: boolean }) {
  const top = useMemo(() => new THREE.ShapeGeometry(plateShape(floor, cut), 1).rotateX(-Math.PI / 2), [floor, cut]);
  useEffect(() => () => top.dispose(), [top]);
  return <mesh name={`slab-top-${floor}`} receiveShadow position={[0, 0.002, 0]} geometry={top} material={slabMaterial()} />;
}

let shared: THREE.MeshStandardMaterial | null = null;

/**
 * One stone material for every floor, never disposed (T-14): a per-floor material freed its shader program
 * when its floor left the view, and the next floor compiled it again (part of the floor-switch hitch).
 * Created on first use (the stone is a canvas texture).
 */
function slabMaterial(): THREE.MeshStandardMaterial {
  if (!shared) {
    const stone = makeStoneTexture();
    // Shape UVs are plan metres: one repeat per tile pattern.
    stone.repeat.set(1 / STONE_REPEAT_M, 1 / STONE_REPEAT_M);
    // final-look (art director: "floor-1 sunlight blows out the centre aisle"): the floor-1 preset looks towards the low sun,
    // and at roughness 0.42 the stone mirrored it as a near-white streak down the aisle; at 0.62 the glint spreads into a
    // soft sheen. The sun itself is untouched (Lighting RIG, pinned to daylight.ts DUSK).
    shared = withXray(new THREE.MeshStandardMaterial({ map: stone, color: FLOOR_COLOR, roughness: FLOOR_ROUGHNESS, metalness: 0.02, envMapIntensity: 0.7 }));
  }
  return shared;
}
