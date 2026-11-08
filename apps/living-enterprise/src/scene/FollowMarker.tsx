/**
 * While the camera follows the workflow, the beat's subject (followFocus.ts) carries a pulsing ring
 * on the floor at their feet, so a still frame shows who the camera is on. Follows them when they
 * walk; gone the moment the rig stops following. White, so it is not mistaken for a kind or a state.
 */
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { floorOf, floorY } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { followFocus } from "./followFocus";
import { floorHidden, liveAnchor } from "./liveAnchor";
import { findPerson } from "./people";
import { geo } from "./sceneMaterials";

const Y = 0.034;
/** One pulse every 1.2 s: a beat, not a strobe. */
const PERIOD_S = 1.2;
const STEADY_R: [number, number] = [0.66, 0.74];
const PULSE_R: [number, number] = [0.74, 0.8];

export function FollowMarker() {
  const group = useRef<THREE.Group>(null);
  const pulse = useRef<THREE.Mesh>(null);
  const mats = useMemo(() => ({
    steady: new THREE.MeshBasicMaterial({ color: new THREE.Color("#ffffff").multiplyScalar(1.6), toneMapped: false, transparent: true, opacity: 0.9, depthWrite: false, side: THREE.DoubleSide }),
    pulse: new THREE.MeshBasicMaterial({ color: new THREE.Color("#ffffff").multiplyScalar(1.6), toneMapped: false, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide }),
  }), []);
  useFrame(({ clock }) => {
    const g = group.current;
    if (!g) return;
    const s = useStore.getState();
    const who = findPerson(s, followFocus.id);
    // The people's own rule (liveAnchor.floorHidden): a subject on a shell, hidden or cut-away floor has no figure to ring.
    if (!who || floorHidden(who)) { g.visible = false; return; }
    const floor = floorOf(who.workstation.position[1] ?? 0);
    const a = liveAnchor(s, who);
    g.visible = true;
    g.userData.floor = floor;
    // On the floor they are on (three floors).
    g.position.set(a.feet[0], floorY(floor) + Y, a.feet[1]);
    const p = pulse.current;
    if (!p) return;
    if (s.reducedMotion) { p.visible = false; return; }
    const u = (clock.elapsedTime % PERIOD_S) / PERIOD_S;
    p.visible = true;
    p.scale.setScalar(1 + u * 0.7);
    mats.pulse.opacity = (1 - u) * 0.8;
  });
  return (
    <group ref={group} name="follow-marker" visible={false} rotation={[-Math.PI / 2, 0, 0]} renderOrder={4} userData={{ floor: 0 }}>
      <mesh geometry={geo.ring(STEADY_R[0], STEADY_R[1], 64)} material={mats.steady} renderOrder={4} />
      <mesh ref={pulse} geometry={geo.ring(PULSE_R[0], PULSE_R[1], 64)} material={mats.pulse} renderOrder={4} />
    </group>
  );
}
