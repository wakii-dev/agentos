/**
 * Walk mode's camera (owner 2026-11-07: "góc nhìn thứ 1 như 1 nhân viên đi vòng cty"). Mounted by the
 * camera rig next to the orbit controls; while the walk store is not idle it is the only thing that
 * moves the camera: the orbit controls are switched off (CameraRig) and this frame callback runs after
 * theirs, so the walker's pose is what is drawn. Reads intents from the walk store and the input
 * module, runs one `WalkSession` step, and reports back (floor, activity, who is under the reticle).
 * Pointer events on the 3D scene are off while walking: the reticle picks people, not the mouse.
 * Looking at someone shows only the small prompt (calm view); E opens their card.
 */
import { useEffect, useMemo, useRef, type RefObject } from "react";
import * as THREE from "three";
import { useFrame, useThree } from "@react-three/fiber";
import type { CameraControlsImpl } from "@react-three/drei";
import { useStore } from "@/engine/store";
// The building registers its walkable (floors, lift) on load: walk mode and packets between floors read it.
import "../building/walkable";
import { useWalk, type WalkPrompt } from "@/engine/walkStore";
import { clearInput, consumeLook, readIntent, walkInput } from "./input";
import { offsetsOf, pickTarget, type Candidate } from "./interact";
import { speedOf } from "./physics";
import { WalkSession } from "./session";
import { useWalkInput } from "./useWalkInput";
import { walkPose } from "./walkPose";
import { atDesk, candidatesOn, packetLeaving, walkWorld } from "./world";

/** The reticle target is looked up every few frames: people move slowly. */
const PICK_EVERY = 4;
const _dir = new THREE.Vector3();

export function WalkRig({ controls }: { controls: RefObject<CameraControlsImpl | null> }) {
  const session = useMemo(() => new WalkSession(), []);
  const gl = useThree((s) => s.gl);
  const setEvents = useThree((s) => s.setEvents);
  const mode = useWalk((s) => s.mode);
  const candidates = useRef<Candidate[]>([]);
  const frame = useRef(0);
  const talkSeq = useRef(0);
  useWalkInput(gl.domElement);

  // The reticle picks people while walking; the mouse is for looking.
  useEffect(() => {
    if (mode !== "walk") return;
    setEvents({ enabled: false });
    return () => {
      setEvents({ enabled: true });
      useStore.getState().hoverWorker(null);
      clearInput();
    };
  }, [mode, setEvents]);

  useFrame(({ camera }, rawDt) => {
    const ws = useWalk.getState();
    const c = controls.current;
    walkPose.phase = ws.phase;
    if (ws.phase === "idle") { if (c && !c.enabled) c.enabled = true; return; }
    const dt = Math.min(rawDt, 0.1);
    const s = useStore.getState();
    const world = walkWorld(s);
    if (c) c.enabled = false;
    if (session.kind === "idle") {
      // Entering (or a remount mid-walk): fly from wherever the camera is now.
      if (ws.phase === "exiting") { land(); return; }
      camera.getWorldDirection(_dir);
      const p = camera.position;
      session.begin({ position: [p.x, p.y, p.z], target: [p.x + _dir.x * 5, p.y + _dir.y * 5, p.z + _dir.z * 5] }, ws.floor, world);
    }
    if (ws.phase === "exiting") session.leave(world);
    const req = ws.request;
    if (req && req.kind === "action" && req.action === "talk" && req.seq > talkSeq.current) {
      talkSeq.current = req.seq;
      if (ws.prompt) {
        if (document.pointerLockElement) document.exitPointerLock?.();
        s.selectWorker(ws.prompt.id);
      }
    }
    session.request(req, world, ws.prompt?.id ?? null);
    const touched = walkInput.touched;
    walkInput.touched = false;
    const r = session.step(dt, { intent: readIntent(), look: consumeLook(), touched }, world);
    camera.position.set(r.pose.position[0], r.pose.position[1], r.pose.position[2]);
    camera.lookAt(r.pose.target[0], r.pose.target[1], r.pose.target[2]);
    if (r.event === "entered") ws.finishEnter();
    if (r.event === "exited") { land(); return; }

    // Who is under the reticle: only on one's own feet (not mid-glide, not in the lift).
    let prompt: WalkPrompt | null = ws.prompt;
    if (++frame.current % PICK_EVERY === 0 || session.activity !== "free") {
      const id = session.kind === "free" ? pickTarget(r.pose.position, session.body.yaw, session.body.pitch, session.floor, candidatesOn(s, session.floor, candidates.current), session.arrivedAt) : null;
      prompt = id ? { id, screen: atDesk(s, id), follow: !!packetLeaving(s, id) } : null;
    }
    ws.report({ floor: session.floor, viewFloor: session.viewFloor, activity: session.activity, rideTo: session.rideTo, focusId: session.focusId, prompt });

    walkPose.activity = session.activity;
    walkPose.floor = session.floor;
    walkPose.position = [r.pose.position[0], r.pose.position[1], r.pose.position[2]];
    walkPose.x = session.body.x;
    walkPose.z = session.body.z;
    walkPose.yaw = session.body.yaw;
    walkPose.pitch = session.body.pitch;
    walkPose.speed = speedOf(session.body);
    walkPose.prompt = prompt?.id ?? null;
    if (import.meta.env.DEV) {
      walkPose.frames++;
      walkPose.inObstacle = session.inObstacle(world.walkable);
      walkPose.obstacles = world.walkable.obstacles(session.floor).length;
      walkPose.arrivedAt = session.arrivedAt;
      walkPose.near = offsetsOf(r.pose.position, session.body.yaw, session.body.pitch, session.floor, candidatesOn(s, session.floor, candidates.current));
    }

    function land() {
      // Hand the camera back to the orbit controls exactly where the fly out ended, then name the preset.
      const o = world.overview;
      if (c) { void c.setLookAt(o.position[0], o.position[1], o.position[2], o.target[0], o.target[1], o.target[2], false); c.enabled = true; }
      useWalk.getState().finishExit();
      useStore.getState().setCameraPreset("executive-overview");
      walkPose.phase = "idle";
    }
  });

  return null;
}
