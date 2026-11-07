/**
 * The fallback figure (PersonFigure uses it while the model loads or if it cannot): head + neck, capsule torso, arms resting on the desk,
 * seated legs, hair cap, optional glasses. Pose/animation per state runs in useFrame via
 * avatarRig.ts; React only re-renders on discrete changes (state, selection, partner).
 * Click ⇒ focus (camera close-up + profile) · hover ⇒ store.hoverWorker.
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { Vec3 } from "@/domain/types";
import { isHuman, usePeople, type Person } from "./people";
import { selectWorkerState, useStore } from "@/engine/store";
import { STATE_HEX } from "@/ui/labels";
import { localYawTo, workerAnchor } from "./anchors";
import { geo } from "./sceneMaterials";
import { AVATAR_GLOW_MAT, AVATAR_HOLO_MAT, AVATAR_MAT, avatarGeometry } from "./avatarGeometry";
import { DIMS, aimPose, animateRig, armPoses, initialRigState, joints, limbPose, mirrorX, type RigState } from "./avatarRig";
import { poseNow } from "./encounters";
import { usePartnerOf, useWorkerState } from "./useSceneState";
import { figureHandlers } from "./figurePointer";

/**
 * `shadows` off (the degraded and low tiers): no part of the body casts into the shadow map, ~7 shadow
 * draws less per person; a blob under each person (BlobShadows.tsx) grounds them instead.
 */
export function WorkerAvatar({ worker, shadows = true }: { worker: Person; shadows?: boolean }) {
  const state = useWorkerState(worker.id);
  const partnerId = usePartnerOf(worker.id);
  const workers = usePeople();
  const d = DIMS[worker.look.build];
  const offline = state === "OFFLINE";

  const j = useMemo(() => joints(d), [d]);
  const foreL = useMemo(() => aimPose(mirrorX(j.elbow), mirrorX(j.hand)), [j]);
  const foreR = useMemo(() => aimPose(j.elbow, j.hand), [j]);
  const parts = useMemo(() => avatarGeometry(worker, offline), [worker, offline]);
  // A person is solid and matte; a digital worker is a hologram in the kind's colour (avatarGeometry.ts).
  const bodyMat = isHuman(worker) ? AVATAR_MAT : AVATAR_HOLO_MAT;
  const arms = useMemo(() => armPoses(d), [d]);
  const elbowFromShoulder = useMemo<Vec3>(() => [j.elbow[0] - j.shoulder[0], j.elbow[1] - j.shoulder[1], j.elbow[2] - j.shoulder[2]], [j]);
  const thighLen = useMemo(() => limbPose(j.hip, j.knee).length, [j]);

  const body = useRef<THREE.Group>(null);
  const head = useRef<THREE.Group>(null);
  const typingL = useRef<THREE.Group>(null);
  const typingR = useRef<THREE.Group>(null);
  const shoulderL = useRef<THREE.Group>(null);
  const shoulderR = useRef<THREE.Group>(null);
  const mover = useRef<THREE.Group>(null);
  const seatedLegs = useRef<THREE.Mesh>(null);
  const walkingLegs = useRef<THREE.Group>(null);
  const hipL = useRef<THREE.Group>(null);
  const kneeL = useRef<THREE.Group>(null);
  const hipR = useRef<THREE.Group>(null);
  const kneeR = useRef<THREE.Group>(null);
  const tablet = useRef<THREE.Mesh>(null);
  const headset = useRef<THREE.Mesh>(null);
  const pulse = useRef<THREE.Mesh>(null);
  const rig = useRef<RigState>(initialRigState());
  const phase = useMemo(() => (worker.id.split("").reduce((a, c) => a + c.charCodeAt(0), 0) % 97) / 7, [worker.id]);

  // Yaw towards the partner's head, recomputed only when the partner changes (discrete).
  const partnerYaw = useRef<number | null>(null);
  useEffect(() => {
    const p = partnerId ? workers.find((w) => w.id === partnerId) : undefined;
    partnerYaw.current = p ? localYawTo(worker, workerAnchor(p).head) : null;
  }, [partnerId, workers, worker]);

  useFrame(({ clock }, dt) => {
    const s = useStore.getState();
    const st = selectWorkerState(s, worker.id);
    const pose = poseNow(s, worker.id);
    // Position and facing are pure functions of (mission, tMs): applied directly, never eased.
    const r = worker.workstation.rotationY;
    let faceYaw = partnerYaw.current;
    if (pose && mover.current) {
      const dx = pose.x - worker.workstation.position[0];
      const dz = pose.z - worker.workstation.position[2];
      mover.current.position.set(dx * Math.cos(r) - dz * Math.sin(r), 0, dx * Math.sin(r) + dz * Math.cos(r));
      mover.current.rotation.y = pose.yaw - r;
      if (pose.look) {
        const want = Math.atan2(pose.look[0] - pose.x, pose.look[1] - pose.z) - pose.yaw;
        faceYaw = Math.atan2(Math.sin(want), Math.cos(want));
      }
    }
    const refs = {
      body: body.current, head: head.current, typingL: typingL.current, typingR: typingR.current,
      shoulderL: shoulderL.current, shoulderR: shoulderR.current, arms, tablet: tablet.current, headset: headset.current,
      legs: { seated: seatedLegs.current, walking: walkingLegs.current, hipL: hipL.current, kneeL: kneeL.current, hipR: hipR.current, kneeR: kneeR.current },
      badge: null, pulse: pulse.current,
    };
    if (s.reducedMotion) animateRig(refs, rig.current, st, 0, 0, faceYaw, false, pose);
    else animateRig(refs, rig.current, st, clock.elapsedTime + phase, Math.min(dt, 0.1), faceYaw, true, pose);
  });

  // Click: go to the colleague and open their profile. Hover: their LED card. Right-click / long press: the figure menu.
  const handlers = useMemo(() => figureHandlers(worker.id), [worker.id]);

  const pulseMat = useMemo(() => new THREE.MeshBasicMaterial({ color: new THREE.Color(STATE_HEX.COMPLETED).multiplyScalar(1.6), toneMapped: false, transparent: true, opacity: 0.8, depthWrite: false, side: THREE.DoubleSide }), []);

  return (
    <group ref={mover} name={`worker-${worker.id}`}>
      <group scale={d.scale} {...handlers}>
        <group ref={body}>
          <mesh castShadow={shadows} geometry={parts.body} material={bodyMat} />
          {!isHuman(worker) && <mesh geometry={parts.glow} material={AVATAR_GLOW_MAT} />}
          <group ref={shoulderL} position={mirrorX(j.shoulder)}>
            <mesh castShadow={shadows} geometry={parts.shoulderL} material={bodyMat} />
            <group position={mirrorX(elbowFromShoulder)} quaternion={foreL.quaternion}>
              <group ref={typingL}>
                <mesh castShadow={shadows} geometry={parts.foreL} material={bodyMat} />
              </group>
            </group>
          </group>
          <group ref={shoulderR} position={j.shoulder}>
            <mesh castShadow={shadows} geometry={parts.shoulderR} material={bodyMat} />
            <group position={elbowFromShoulder} quaternion={foreR.quaternion}>
              <group ref={typingR}>
                <mesh castShadow={shadows} geometry={parts.foreR} material={bodyMat} />
                <mesh ref={tablet} visible={false} castShadow={shadows} geometry={parts.tablet} material={bodyMat} />
              </group>
            </group>
          </group>
          <group ref={head} position={[0, d.neckY, 0]}>
            <mesh castShadow={shadows} geometry={parts.head} material={bodyMat} />
            <mesh ref={headset} visible={false} geometry={parts.headset} material={bodyMat} />
          </group>
        </group>
        <mesh ref={seatedLegs} castShadow={shadows} geometry={parts.legs} material={bodyMat} />
        <group ref={walkingLegs} visible={false}>
          <group ref={hipL} name="hipL">
            <mesh castShadow={shadows} geometry={parts.thigh} material={bodyMat} />
            <group ref={kneeL} name="kneeL" position={[0, -thighLen, 0]}>
              <mesh castShadow={shadows} geometry={parts.shin} material={bodyMat} />
            </group>
          </group>
          <group ref={hipR} name="hipR">
            <mesh castShadow={shadows} geometry={parts.thigh} material={bodyMat} />
            <group ref={kneeR} name="kneeR" position={[0, -thighLen, 0]}>
              <mesh castShadow={shadows} geometry={parts.shin} material={bodyMat} />
            </group>
          </group>
        </group>
        <mesh ref={pulse} visible={false} position={[0, 0.02, 0.2]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.ring(0.5, 0.56, 48)} material={pulseMat} />
      </group>
    </group>
  );
}
