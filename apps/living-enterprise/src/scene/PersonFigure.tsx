/**
 * One person on the floor, on the licensed rig (humanRig.ts). The procedural avatar stays as what
 * shows while the model loads, as the fallback if it cannot load at all (the office never empties
 * because a file is missing, and a failure is reported on the console, not hidden), and as the
 * figure on software renderers, which cannot afford the rig.
 */
import { Component, Suspense, useEffect, useMemo, useRef, type ReactNode } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import { selectWorkerState, useStore } from "@/engine/store";
import { poseNow } from "./encounters";
import { buildFigure, driveFigure, FIGURE_URL } from "./humanRig";
import { isHuman, type Person } from "./people";
import { usePartnerOf, useWorkerState } from "./useSceneState";
import { localYawTo, workerAnchor } from "./anchors";
import { WorkerAvatar } from "./WorkerAvatar";
import { geo, makeRadialTexture } from "./sceneMaterials";
import { figureHandlers } from "./figurePointer";
import { freezeSkeleton, hideWhenCulled, inView } from "./viewCull";

class FigureBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.warn("PersonFigure: the avatar model failed; using the procedural avatar.", error); }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

const FAR_M = 24;
/** A figure is kept animated while any part of this sphere around it is on screen: a person, their shadow, a raised arm. */
const CULL_RADIUS_M = 2.4;

/** Someone on their feet needs a shadow under them or they float; seated, the chair and desk ground them. */
let footShadow: THREE.MeshBasicMaterial | null = null;
function footShadowMaterial(): THREE.MeshBasicMaterial {
  footShadow ??= new THREE.MeshBasicMaterial({ map: makeRadialTexture(), color: "#000000", transparent: true, opacity: 0.88, depthWrite: false });
  return footShadow;
}
const _world = new THREE.Vector3();

function RiggedFigure({ person }: { person: Person }) {
  const gltf = useGLTF(FIGURE_URL, false, false);
  const state = useWorkerState(person.id);
  const offline = state === "OFFLINE";
  const figure = useMemo(() => {
    const f = buildFigure(gltf.scene, gltf.animations, person, offline);
    hideWhenCulled(f.root, () => f.frozen);
    freezeSkeleton(f.body.skeleton, () => f.frozen);
    return f;
  }, [gltf, person, offline]);
  // Started here, not when built: StrictMode runs this cleanup once, and a stopped action stays stopped.
  useEffect(() => {
    for (const a of Object.values(figure.actions)) a.play();
    return () => { figure.mixer.stopAllAction(); figure.material.dispose(); };
  }, [figure]);
  const mover = useRef<THREE.Group>(null);
  const shadow = useRef<THREE.Mesh>(null);
  const partnerId = usePartnerOf(person.id);
  const people = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const partnerYaw = useRef<number | null>(null);
  useEffect(() => {
    const p = partnerId ? [...people, ...humans].find((x) => x.id === partnerId) : undefined;
    partnerYaw.current = p ? localYawTo(person, workerAnchor(p).head) : null;
  }, [partnerId, people, humans, person]);
  const human = isHuman(person);

  useFrame(({ clock, camera }, dt) => {
    const s = useStore.getState();
    const pose = poseNow(s, person.id);
    // Position and facing are pure functions of (mission, tMs): applied directly, never eased.
    const r = person.workstation.rotationY;
    let lookYaw = partnerYaw.current;
    if (pose && mover.current) {
      const dx = pose.x - person.workstation.position[0];
      const dz = pose.z - person.workstation.position[2];
      mover.current.position.set(dx * Math.cos(r) - dz * Math.sin(r), 0, dx * Math.sin(r) + dz * Math.cos(r));
      mover.current.rotation.y = pose.yaw - r;
      if (pose.look) {
        const want = Math.atan2(pose.look[0] - pose.x, pose.look[1] - pose.z) - pose.yaw;
        lookYaw = Math.atan2(Math.sin(want), Math.cos(want));
      }
    }
    mover.current?.getWorldPosition(_world);
    // Off screen: not animated, skinned, drawn or shadowed (viewCull.ts); picked up again the frame it comes into view.
    const seen = inView(camera, clock.elapsedTime, _world.x, _world.y + 0.9, _world.z, CULL_RADIUS_M);
    // Back in view: one full update first, so nothing is drawn from matrices kept while it was hidden.
    const returning = seen && !figure.root.visible;
    figure.root.visible = seen;
    if (shadow.current) shadow.current.visible = seen && (pose?.stand ?? 0) > 0.4;
    if (!seen) return;
    driveFigure(figure, {
      pose,
      state: selectWorkerState(s, person.id),
      human,
      clock: clock.elapsedTime,
      dt: Math.min(dt, 0.1),
      animate: !s.reducedMotion,
      lookYaw,
      viewer: camera.position,
      far: !returning && camera.position.distanceTo(_world) > FAR_M && s.selectedWorkerId !== person.id && selectWorkerState(s, person.id) !== "FAILED",
    });
  });

  // Click: go to the person and open their profile. Hover: their LED card. Right-click / long press: the figure menu.
  const handlers = useMemo(() => figureHandlers(person.id), [person.id]);

  return (
    <group ref={mover} name={`worker-${person.id}`}>
      <primitive object={figure.root} />
      <mesh ref={shadow} visible={false} position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(1.05, 1.05)} material={footShadowMaterial()} />
      {/* The hit target: testing a skinned mesh per pointer move would cost more than rendering it. */}
      <mesh visible={false} position={[0, 0.9, 0.2]} geometry={geo.cylinder(0.36, 0.36, 1.85, 8)} {...handlers} />
    </group>
  );
}

/** `simple`: the procedural figure (software renderer, degraded or low tier), drawn without body shadows when `shadows` is off. */
export function PersonFigure({ person, simple, shadows = true }: { person: Person; simple: boolean; shadows?: boolean }) {
  const fallback = <WorkerAvatar worker={person} shadows={shadows} />;
  if (simple) return fallback;
  return (
    <FigureBoundary fallback={fallback}>
      <Suspense fallback={fallback}>
        <RiggedFigure person={person} />
      </Suspense>
    </FigureBoundary>
  );
}
