/**
 * The procedural figure (the one drawn whenever the model is not: software renderer, the model missing
 * or still loading): head + neck, torso, arms resting on the desk, seated or walking legs, hair,
 * optional glasses; a digital worker carries its status LEDs here too (avatarSkin.ts).
 * Pose/animation per state, and a digital worker's reactions, run in useFrame via avatarRig.ts on the
 * groups below; the groups are the joints of ONE skinned mesh (avatarSkin.ts), so a person costs one
 * draw call at every level of detail (none in the sun's shadow map). React only re-renders on discrete
 * changes (state, selection, partner).
 * Click ⇒ focus (camera close-up + profile) · hover ⇒ store.hoverWorker.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { Vec3 } from "@/domain/types";
import { personFloor } from "./liveAnchor";
import { usePeople, type Person } from "./people";
import { selectWorkerState, useStore } from "@/engine/store";
import { localYawTo, workerAnchor } from "./anchors";
import { geo, makeRadialTexture } from "./sceneMaterials";
import { AVATAR_BONES, AVATAR_FAR_M, avatarLed, avatarMaterial, avatarSkin, type AvatarBone } from "./avatarSkin";
import { cameraPixel, ledOf, setLed, tickLeds } from "./figureShaderLed";
import { DIMS, aimPose, animateRig, armPoses, initialRigState, joints, limbPose, mirrorX, type RigState } from "./avatarRig";
import { poseNow } from "./encounters";
import { usePartnerOf, useWorkerState } from "./useSceneState";
import { useFigureHandlers } from "./figurePointer";
import { bidReaction, cueNow, isProminent, towardsYaw } from "./figureProfileCue";

/** Seated or standing, arms out: the figure is always inside this sphere (root space, before the build's scale). */
const BOUNDS = new THREE.Sphere(new THREE.Vector3(0, 0.8, 0.2), 1.25);
const _world = new THREE.Vector3();
/** The pointer's hit volume (root space): a cylinder around the torso and head, as tall as the person is now. */
const HIT_R = 0.28;
const HIT_Z = 0.06;
const HIT_SEATED_BOTTOM = 0.4;
const HIT_SEATED_TOP = 1.42;
const HIT_STANDING_TOP = 1.8;

/**
 * Nobody casts into the sun's shadow map (Stage 6B r2, LOOK: it converges once and freezes; a moving
 * caster would keep it re-rendering). Seated, the chair and desk ground a person. On their feet they
 * need a soft shadow under them or they float: one quad, shown only while standing. `shadows` off
 * (the degraded and low tiers): not even that, since one blob under each person (BlobShadows.tsx)
 * grounds everyone there.
 */
let footShadow: THREE.MeshBasicMaterial | null = null;
export function footShadowMaterial(): THREE.MeshBasicMaterial {
  footShadow ??= new THREE.MeshBasicMaterial({ map: makeRadialTexture(), color: "#000000", transparent: true, opacity: 0.88, depthWrite: false });
  return footShadow;
}

export function WorkerAvatar({ worker, shadows = true }: { worker: Person; shadows?: boolean }) {
  const state = useWorkerState(worker.id);
  const partnerId = usePartnerOf(worker.id);
  const workers = usePeople();
  const d = DIMS[worker.look.build];
  const offline = state === "OFFLINE";

  const j = useMemo(() => joints(d), [d]);
  const foreL = useMemo(() => aimPose(mirrorX(j.elbow), mirrorX(j.hand)), [j]);
  const foreR = useMemo(() => aimPose(j.elbow, j.hand), [j]);
  const skin = useMemo(() => avatarSkin(worker, offline), [worker, offline]);
  const material = useMemo(() => avatarMaterial(worker, offline), [worker, offline]);
  const arms = useMemo(() => armPoses(d), [d]);
  const elbowFromShoulder = useMemo<Vec3>(() => [j.elbow[0] - j.shoulder[0], j.elbow[1] - j.shoulder[1], j.elbow[2] - j.shoulder[2]], [j]);
  const thighLen = useMemo(() => limbPose(j.hip, j.knee).length, [j]);

  const joint = useRef<Partial<Record<AvatarBone, THREE.Object3D | null>>>({});
  const at = (b: AvatarBone) => (o: THREE.Object3D | null) => { joint.current[b] = o; };
  const walkingLegs = useRef<THREE.Group>(null);
  const mover = useRef<THREE.Group>(null);
  const hit = useRef<THREE.Mesh>(null);
  const foot = useRef<THREE.Mesh>(null);
  const rig = useRef<RigState>(initialRigState());
  const ledState = useRef<{ state: string | null; material: THREE.Material | null }>({ state: null, material: null });
  const aim = useRef<{ id: string | null; yaw: number | null }>({ id: null, yaw: null });
  const phase = useMemo(() => (worker.id.split("").reduce((a, c) => a + c.charCodeAt(0), 0) % 97) / 7, [worker.id]);

  // One skinned mesh for the whole person; its joints are the groups below, bound once they exist.
  const [body] = useState(() => {
    const m = new THREE.SkinnedMesh(skin.near, material);
    m.name = "avatar-body";
    m.boundingSphere = BOUNDS.clone();
    // The hit test is the proxy cylinder below: testing a skinned mesh per pointer move costs more than drawing it.
    m.raycast = () => {};
    return m;
  });
  useLayoutEffect(() => {
    const bones = AVATAR_BONES.map((b) => {
      const o = joint.current[b];
      if (!o) throw new Error(`WorkerAvatar: joint "${b}" is not mounted`);
      return o as THREE.Bone;
    });
    // Every part is authored in its joint's frame: identity inverses and an identity bind.
    const skeleton = new THREE.Skeleton(bones, bones.map(() => new THREE.Matrix4()));
    body.bind(skeleton, new THREE.Matrix4());
    return () => skeleton.dispose();
  }, [body]);
  useEffect(() => { body.material = material; }, [body, material]);

  // Yaw towards the partner's head, recomputed only when the partner changes (discrete).
  const partnerYaw = useRef<number | null>(null);
  useEffect(() => {
    const p = partnerId ? workers.find((w) => w.id === partnerId) : undefined;
    partnerYaw.current = p ? localYawTo(worker, workerAnchor(p).head) : null;
  }, [partnerId, workers, worker]);

  useFrame(({ clock, camera, size, viewport }, dt) => {
    const s = useStore.getState();
    const st = selectWorkerState(s, worker.id);
    // A digital worker's LEDs: its status (figureShaderLed.ts), set again only when the state or the material changes.
    tickLeds({ seconds: clock.elapsedTime, reducedMotion: s.reducedMotion, icons: s.display.emblems, ...cameraPixel(camera, size.height * viewport.dpr) });
    const led = avatarLed(material);
    if (led && (ledState.current.state !== st || ledState.current.material !== material)) { setLed(led, ledOf(st), phase); ledState.current = { state: st, material }; }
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
    const g = joint.current;
    // A digital worker's reaction (figureProfile.ts): arm gestures only in one of the three slots on screen.
    mover.current?.getWorldPosition(_world);
    const dist = camera.position.distanceTo(_world);
    const cue = cueNow(s, worker);
    const granted = bidReaction(clock.elapsedTime, isProminent(cue) && !s.reducedMotion ? { id: worker.id, relevant: worker.id === s.selectedWorkerId || worker.id === s.hoveredWorkerId, dist } : null);
    const reaction = cue.reaction && (granted || !isProminent(cue)) ? { kind: cue.reaction, s: cue.s, yaw: towardsYaw(s, worker, cue.towards, aim.current) } : null;
    const refs = {
      body: g.body as THREE.Group, head: g.head as THREE.Group, typingL: g.typingL as THREE.Group, typingR: g.typingR as THREE.Group,
      shoulderL: g.shoulderL as THREE.Group, shoulderR: g.shoulderR as THREE.Group, arms, tablet: g.tablet ?? null, headset: g.headset ?? null,
      legs: { seated: g.seatedLegs ?? null, walking: walkingLegs.current, hipL: g.hipL as THREE.Group, kneeL: g.kneeL as THREE.Group, hipR: g.hipR as THREE.Group, kneeR: g.kneeR as THREE.Group },
      badge: null,
    };
    if (s.reducedMotion) animateRig(refs, rig.current, st, 0, 0, faceYaw, false, pose, reaction);
    else animateRig(refs, rig.current, st, clock.elapsedTime + phase, Math.min(dt, 0.1), faceYaw, true, pose, reaction);
    // The rig shows and hides parts; on a skin a hidden part is a joint scaled to nothing.
    for (const o of [g.seatedLegs, walkingLegs.current, g.tablet, g.headset]) if (o) o.scale.setScalar(o.visible ? 1 : 0);
    // Level of detail by distance; the person in focus always gets the near one.
    const near = dist <= AVATAR_FAR_M || worker.id === s.selectedWorkerId || worker.id === s.hoveredWorkerId;
    const want = near ? skin.near : skin.far;
    if (body.geometry !== want) body.geometry = want;
    // The hit volume follows the body: seated, hips to the top of the head; standing, shoes to head.
    // Taller than the person, it would catch the pointer meant for whoever sits behind them.
    const stand = pose?.stand ?? 0;
    const top = HIT_SEATED_TOP + (HIT_STANDING_TOP - HIT_SEATED_TOP) * stand;
    const bottom = HIT_SEATED_BOTTOM * (1 - stand);
    hit.current?.position.setY((top + bottom) / 2);
    hit.current?.scale.set(1, top - bottom, 1);
    if (foot.current) foot.current.visible = shadows && stand > 0.4;
  });

  // Click: go to the colleague and open their profile. Hover: their LED card. Right-click / long press: the figure menu.
  const handlers = useFigureHandlers(worker.id);

  const floor = personFloor(worker).floor;

  return (
    <group ref={mover} name={`worker-${worker.id}`} userData={{ floor }}>
      <group ref={at("root")} scale={d.scale} {...handlers}>
        <primitive object={body} />
        <group ref={at("body")}>
          <group ref={at("shoulderL")} position={mirrorX(j.shoulder)}>
            <group position={mirrorX(elbowFromShoulder)} quaternion={foreL.quaternion}>
              <group ref={at("typingL")} />
            </group>
          </group>
          <group ref={at("shoulderR")} position={j.shoulder}>
            <group position={elbowFromShoulder} quaternion={foreR.quaternion}>
              <group ref={at("typingR")}>
                <group ref={at("tablet")} visible={false} scale={0} />
              </group>
            </group>
          </group>
          <group ref={at("head")} name="avatar-head" position={[0, d.neckY, 0]}>
            <group ref={at("headset")} visible={false} scale={0} />
          </group>
        </group>
        <group ref={at("seatedLegs")} />
        <group ref={walkingLegs} visible={false} scale={0}>
          <group ref={at("hipL")} name="hipL">
            <group ref={at("kneeL")} name="kneeL" position={[0, -thighLen, 0]} />
          </group>
          <group ref={at("hipR")} name="hipR">
            <group ref={at("kneeR")} name="kneeR" position={[0, -thighLen, 0]} />
          </group>
        </group>
        {/* The hit target: a simple proxy (as on the rigged figure, PersonFigure), fitted to the body each frame. */}
        <mesh ref={hit} visible={false} position={[0, 0.88, HIT_Z]} geometry={geo.cylinder(HIT_R, HIT_R, 1, 10)} />
      </group>
      <mesh ref={foot} visible={false} position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(1.05, 1.05)} material={footShadowMaterial()} />
    </group>
  );
}
