/**
 * Interactive camera (drei CameraControls): orbit / dolly-to-cursor / pan with clamped bounds.
 * Reacts to `store.camera` requests (presets, worker close-up, department fit). Mounted only once
 * the intro is done, so the cinematic path owns the camera until then, and it lands on the
 * executive overview — through the store, so the header's preset picker stays truthful. Nothing
 * else is exposed — the UI only writes store.camera.
 *
 * The camera moves by itself in exactly one preset: `follow-workflow` follows the work
 * (followCamera.ts). On every other preset it stays where the preset or the user put it: the
 * default view holds the whole floor while the attract loop runs (owner, 2026-11-07 round 2). A
 * close-up on one person keeps that person in frame if they walk off, which is what was asked for.
 * Any direct input ends following.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { useFrame, useThree } from "@react-three/fiber";
import { CameraControls, CameraControlsImpl } from "@react-three/drei";
import { floorOf, walkable } from "@/engine/levels";
import { PRESET_POSE } from "@/engine/presets";
import { useStore, type AppState, type CameraRequest } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { departmentBox, trackBlocked, trackPose, type Pose } from "./anchors";
import { isAway, raised } from "./cameraShots";
import { poseNow } from "./encounters";
import { approvalCardSide, followKey, followShot, onePersonShot } from "./followCamera";
import { followFocus, subjectOf } from "./followFocus";
import { shaftOf } from "./packets/route";
import { findPerson } from "./people";
import { sceneDebug } from "./sceneDebug";
import { craneWaypoints } from "./walk/crane";
import { WalkRig } from "./walk/WalkRig";
import type { PacketWas } from "./CameraRigPacket";
import { followSmoothTime, travellingAim } from "./followLong";
import { splitPose } from "./parallel/frame";
import { splitTeamOf } from "./parallel/team";

const { ACTION } = CameraControlsImpl;
const MAX_POLAR = (85 * Math.PI) / 180;
/** Elevated 3/4 view used after fitting a department zone. */
const ZONE_VIEW = { azimuth: 0.45, polar: 0.95 };

const SMOOTH_TIME = 0.6;
/** Following moves slower than a requested move: it should feel like a camera operator. */
const AUTO_SMOOTH_TIME = 1.3;
const TRACK_SMOOTH_TIME = 0.55;
/** Each leg of a crane move between floors: brisk, it is a passage, not a shot. */
const CRANE_SMOOTH_TIME = 0.35;
/** A crane leg is done when the camera is this close to its waypoint. */
const CRANE_REACHED_M = 0.6;

const _t = new THREE.Vector3();
const _aim: Pose = { position: [0, 0, 0], target: [0, 0, 0] };
export { StageFraming } from "./CameraRigFraming";

/** `seq` of the last request applied. Module-level: must survive the unmount during an intro replay. */
let lastAppliedSeq = 0;

function look(c: CameraControlsImpl, p: Pose, smoothTime: number): void {
  c.smoothTime = smoothTime;
  void c.setLookAt(p.position[0], p.position[1], p.position[2], p.target[0], p.target[1], p.target[2], !useStore.getState().reducedMotion);
}

/** The split pose for a half-width frame of this camera (each half is half the canvas wide). */
function splitFrame(s: AppState, camera: THREE.Camera): Pose | null {
  const team = splitTeamOf(s);
  const persp = camera as THREE.PerspectiveCamera;
  return team && persp.isPerspectiveCamera ? splitPose(team, persp.aspect / 2, persp.fov, walkable().bounds(team.floor)) : null;
}

function applyCamera(c: CameraControlsImpl, cam: CameraRequest, transition: boolean): void {
  const s = useStore.getState();
  if (cam.department) {
    // Two futures (R-26): both halves frame the department being tried, its people and the extra desks.
    const split = s.split && s.whatIf?.groupId === cam.department ? splitFrame(s, c.camera) : null;
    if (split) { look(c, split, c.smoothTime); return; }
    const dept = s.departments.find((d) => d.id === cam.department);
    if (dept) {
      void c.fitToBox(departmentBox(dept), transition, { paddingTop: 1.5, paddingBottom: 1.5, paddingLeft: 1.5, paddingRight: 1.5 });
      void c.rotateTo(ZONE_VIEW.azimuth, ZONE_VIEW.polar, transition);
      return;
    }
  }
  if (cam.preset === "worker-closeup") {
    const w = findPerson(s, cam.workerId ?? s.selectedWorkerId);
    if (w) { look(c, onePersonShot(s, w), c.smoothTime); return; }
  }
  if (cam.preset === "follow-workflow") {
    // Something to follow: the frame loop frames it at once. Nothing yet: the overview, until there is.
    const key = followKey(s, performance.now());
    const shot = key ? followShot(s, key, approvalCardSide()) : null;
    if (shot) { look(c, shot, c.smoothTime); return; }
  }
  const pose = PRESET_POSE[cam.preset === "worker-closeup" || cam.preset === "follow-workflow" ? "executive-overview" : cam.preset];
  void c.setLookAt(pose.position[0], pose.position[1], pose.position[2], pose.target[0], pose.target[1], pose.target[2], transition);
}

export function CameraRig() {
  const ref = useRef<CameraControlsImpl>(null);
  const gl = useThree((s) => s.gl);
  const view = useThree((s) => s.camera);
  const walking = useWalk((s) => s.mode === "walk");
  /** Follow mode runs until the user says otherwise; asking for the follow preset arms it again. */
  const follow = useRef(false);
  const track = useRef<{ key: string; side: 1 | -1; yaw: number } | null>(null);
  /** The person a close-up is on, and where they were when last framed: they may walk off. */
  const following = useRef<{ who: string; place: "desk" | "away" | "walking" } | null>(null);
  /** The follow-workflow shot last placed, so a shot is only re-placed when the work moves on. */
  const followLast = useRef<string | null>(null);
  /** The two-shot of the current handoff, and where its packet was last frame (for the lead). */
  const handoffPose = useRef<Pose | null>(null);
  const packetWas = useRef<PacketWas | null>(null);
  /** A crane move between floors under way: the waypoint being flown to, then the rest (the shot last). */
  const crane = useRef<Pose[]>([]);
  /** The pace of the follow move under way: the lean keeps it. */
  const followPace = useRef(AUTO_SMOOTH_TIME);

  /** A follow shot; between floors it cranes through the building's shaft instead of through a slab. */
  const lookFollow = (c: CameraControlsImpl, shot: Pose) => {
    c.getPosition(_t);
    const w = walkable();
    const via = useStore.getState().reducedMotion ? [] : craneWaypoints({ position: [_t.x, _t.y, _t.z], target: shot.target }, shot, w.bounds(0), shaftOf(w, floorOf(_t.y))?.core ?? null);
    crane.current = via.length ? [...via, shot] : [];
    followPace.current = followSmoothTime(Math.hypot(_t.x - shot.position[0], _t.y - shot.position[1], _t.z - shot.position[2]), AUTO_SMOOTH_TIME);
    look(c, via[0] ?? shot, via.length ? CRANE_SMOOTH_TIME : followPace.current);
  };
  /** While craning: on to the next waypoint once this one is reached. True while a crane is under way. */
  const craneFrame = (c: CameraControlsImpl): boolean => {
    const q = crane.current;
    if (!q.length) return false;
    c.getPosition(_t);
    const goal = q[0].position;
    if (Math.hypot(_t.x - goal[0], _t.y - goal[1], _t.z - goal[2]) > CRANE_REACHED_M) return true;
    q.shift();
    if (q.length) look(c, q[0], q.length === 1 ? AUTO_SMOOTH_TIME : CRANE_SMOOTH_TIME);
    return q.length > 1;
  };

  /** A packet on its way: the camera holds the shot and leans its aim towards the packet, a little ahead of it, at the shot's own down-look. */
  const trackPacket = (c: CameraControlsImpl, s: AppState, dt: number) => {
    // As slow as following: an operator panning with the packet, not a cut.
    if (handoffPose.current && travellingAim(s, handoffPose.current, dt, packetWas, _aim)) look(c, _aim, followPace.current);
  };

  const trackWalker = (c: CameraControlsImpl, key: string, x: number, z: number, yaw: number, dt: number, back: boolean, y = 0) => {
    // The camera's heading turns gently at corners; the person turns as they turn.
    if (track.current?.key !== key) {
      // Standing to the outer side looks in across the office; the way back is seen from the other side.
      const a = trackPose(x, z, yaw, 1).position;
      const b = trackPose(x, z, yaw, -1).position;
      const outer: 1 | -1 = Math.hypot(a[0], a[2]) >= Math.hypot(b[0], b[2]) ? 1 : -1;
      track.current = { key, side: back ? (outer === 1 ? -1 : 1) : outer, yaw };
    }
    const t = track.current;
    const turn = Math.atan2(Math.sin(yaw - t.yaw), Math.cos(yaw - t.yaw));
    t.yaw += turn * Math.min(1, dt * 1.6);
    let view = trackPose(x, z, t.yaw, t.side);
    if (trackBlocked(view, x, z)) {
      const other = trackPose(x, z, t.yaw, t.side === 1 ? -1 : 1);
      if (!trackBlocked(other, x, z)) { t.side = t.side === 1 ? -1 : 1; view = other; }
    }
    look(c, raised(view, y), TRACK_SMOOTH_TIME);
  };

  /** Follow-workflow, per frame: a new shot when the key changes; a walking subject is tracked. */
  const followFrame = (c: CameraControlsImpl, s: AppState, dt: number) => {
    const key = followKey(s, performance.now());
    if (key && key !== followLast.current) {
      followLast.current = key;
      track.current = null;
      const shot = followShot(s, key, approvalCardSide());
      handoffPose.current = key.startsWith("handoff|") ? shot : null;
      packetWas.current = null;
      if (shot) lookFollow(c, shot);
    }
    sceneDebug.shot = followLast.current;
    followFocus.id = subjectOf(followLast.current);
    sceneDebug.subject = followFocus.id;
    if (craneFrame(c)) return;
    const [kind, who] = (followLast.current ?? "").split("|");
    if (kind === "handoff") { trackPacket(c, s, dt); return; }
    if (kind !== "worker" && kind !== "mobilize") return;
    const w = findPerson(s, who);
    const pose = w ? poseNow(s, w.id) : null;
    if (w && pose && pose.activity === "walking") trackWalker(c, `follow|${w.id}`, pose.x, pose.z, pose.yaw, dt, false, w.workstation.position[1]);
    else if (track.current && w && pose && !isAway(w, pose)) { track.current = null; look(c, onePersonShot(s, w), AUTO_SMOOTH_TIME); }
  };

  useFrame((_, dt) => {
    const c = ref.current;
    if (!c) return;
    // Walking: the walk rig owns the camera; nothing here follows anyone until the walker is back.
    if (useWalk.getState().phase !== "idle") { follow.current = false; following.current = null; followFocus.id = null; return; }
    const s = useStore.getState();
    sceneDebug.preset = s.camera.preset;
    sceneDebug.following = follow.current;
    if (import.meta.env.DEV) {
      sceneDebug.frame++;
      c.getTarget(_t);
      sceneDebug.target = [_t.x, _t.y, _t.z];
      c.getPosition(_t);
      sceneDebug.position = [_t.x, _t.y, _t.z];
    }
    if (follow.current) { followFrame(c, s, dt); return; }
    followFocus.id = null;
    sceneDebug.subject = null;
    sceneDebug.shot = null;
    if (s.reducedMotion) return;
    // A close-up stays on its person: if they get up and walk away, the camera goes with them.
    const on = following.current;
    if (!on) return;
    const w = findPerson(s, on.who);
    const pose = w ? poseNow(s, w.id) : null;
    if (!w || !pose) return;
    const place = pose.activity === "walking" ? "walking" : isAway(w, pose) ? "away" : "desk";
    if (place === "walking") trackWalker(c, `face|${w.id}`, pose.x, pose.z, pose.yaw, dt, false, w.workstation.position[1]);
    else if (place !== on.place) look(c, onePersonShot(s, w), AUTO_SMOOTH_TIME);
    on.place = place;
  });

  useEffect(() => {
    const apply = (cam: CameraRequest) => {
      lastAppliedSeq = cam.seq;
      follow.current = !cam.department && cam.preset === "follow-workflow";
      followLast.current = null;
      track.current = null;
      const s = useStore.getState();
      const subject = cam.preset === "worker-closeup" ? findPerson(s, cam.workerId ?? s.selectedWorkerId) : undefined;
      const pose = subject ? poseNow(s, subject.id) : null;
      following.current = subject ? { who: subject.id, place: pose?.activity === "walking" ? "walking" : pose && isAway(subject, pose) ? "away" : "desk" } : null;
      if (!ref.current) return;
      ref.current.smoothTime = SMOOTH_TIME;
      applyCamera(ref.current, cam, !useStore.getState().reducedMotion);
    };
    const unsubscribeCamera = useStore.subscribe((s) => s.camera, apply);
    // The controls start where the camera is (the intro's last frame), not at camera-controls' own origin: the landing
    // preset then moves from the picture on screen (intro-2 Request 4: the first frame after "done" jumped 81 cm and
    // pitched to -36° before easing back). Aimed along the camera's own view, as far out as the overview's target.
    if (ref.current) {
      const at = view.position;
      const ahead = _t.set(0, 0, -1).applyQuaternion(view.quaternion);
      const reach = Math.hypot(...PRESET_POSE["executive-overview"].target.map((v, i) => v - at.getComponent(i)) as [number, number, number]) || 10;
      void ref.current.setLookAt(at.x, at.y, at.z, at.x + ahead.x * reach, at.y + ahead.y * reach, at.z + ahead.z * reach, false);
    }
    // Landing after the intro: a request made while it played wins; a request from before it (say,
    // the close-up the user replayed from) is stale, so go to the default view.
    const { camera, setCameraPreset } = useStore.getState();
    if (camera.seq === lastAppliedSeq) setCameraPreset("executive-overview");
    else apply(camera);

    // Any direct input ends following at once: the user always wins.
    const disarm = () => { follow.current = false; following.current = null; followLast.current = null; followFocus.id = null; sceneDebug.shot = null; };
    const el = gl.domElement;
    el.addEventListener("pointerdown", disarm, { passive: true });
    el.addEventListener("wheel", disarm, { passive: true });
    return () => {
      unsubscribeCamera();
      el.removeEventListener("pointerdown", disarm);
      el.removeEventListener("wheel", disarm);
      followFocus.id = null;
    };
  }, [gl, view]);

  return (
    <>
    <CameraControls
      ref={ref}
      enabled={!walking}
      makeDefault
      minDistance={1.6}
      maxDistance={90}
      maxPolarAngle={MAX_POLAR}
      dollyToCursor
      smoothTime={0.6}
      draggingSmoothTime={0.12}
      mouseButtons={{ left: ACTION.ROTATE, middle: ACTION.DOLLY, right: ACTION.TRUCK, wheel: ACTION.DOLLY }}
      touches={{ one: ACTION.TOUCH_ROTATE, two: ACTION.TOUCH_DOLLY_TRUCK, three: ACTION.TOUCH_TRUCK }}
    />
    <WalkRig controls={ref} />
    </>
  );
}
