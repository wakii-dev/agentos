/**
 * The ground-floor lobby with people in it (spec R-22; the owner's Gate 6B bar "the lobby has nobody in it").
 * The front desk sits at the reception counter like any colleague (the store's `humans`, drawn by Workstations);
 * the visitors are drawn here, on the same licensed rig, from the mission clock: `lobbyAt(mission, tMs)` (demo/lobby.ts)
 * says who is on the floor and in which phase, `visitorPose` (./lobbyPose.ts) puts each one on the aisles.
 * Demo only: Live has no front desk and no visitors, and nothing here exists there (R-15, R-28).
 *
 * Up to three visitors are on the floor at once; each is one rig, built when the visit starts and freed when it ends.
 * Visitors also wait on the lobby's sofas (density-2): `lobbyWaitingAt` (demo/lobby.ts) on the seats of ./LobbyVisitorsSeats.ts,
 * seated, two side by side turned to each other or one on a call, built when they sit down and freed when they leave.
 * Where the rig cannot load (no model, a software renderer) the lobby shows no visitors rather than a wrong figure.
 * Speech: the visitor's line and the front desk's answer, as small bubbles (the name tags' own bubbles are for the
 * people of the store).
 */
import { Component, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { Html, useGLTF } from "@react-three/drei";
import type { HumanColleague, Mission } from "@/domain/types";
import { lobbyAt, lobbyVisitsOf, lobbyWaitingAt, lobbyWaitsOf, FRONT_DESK_SEAT, type LobbyFrame, type LobbyVisit, type LobbyWait, type VisitorFrame } from "@/demo/lobby";
import { selectMission, useStore } from "@/engine/store";
import { t, useLocale, type Message } from "@/i18n";
import type { WorkerPose } from "../encounterPose";
import { buildFigure, disposeFigure, driveFigure, FIGURE_URL, type Figure } from "../humanRig";
import { figureKind } from "../figureProfile";
import { peopleOf } from "../people";
import { geo } from "../sceneMaterials";
import { footShadowMaterial } from "../WorkerAvatar";
import { freezeSkeleton, hideWhenCulled, inView } from "../viewCull";
import { useFloorView } from "../building/floorView";
import { deskReply, lobbyRoutes, visitorPose } from "./lobbyPose";
import { lifeDebug } from "./lifeDebug";
import { LOBBY_WAIT_SEATS, SOFA_DROP_M } from "./LobbyVisitorsSeats";
import { MARGIN, RAIL_W } from "@/ui/shell/layout";

const CULL_RADIUS_M = 2.4;
const VISITOR_ROLE: Message = { vi: "Khách", en: "Visitor" };
/** Two seats a sofa (./LobbyVisitorsSeats.ts). */
const SOFAS = LOBBY_WAIT_SEATS.length / 2;

let memo: { mission: Mission; tMs: number; frame: LobbyFrame } | null = null;
/** `lobbyAt` once per frame however many visitors ask. */
function frameAt(mission: Mission, tMs: number): LobbyFrame {
  if (!memo || memo.mission !== mission || memo.tMs !== tMs) memo = { mission, tMs, frame: lobbyAt(mission, tMs) };
  return memo.frame;
}

class QuietBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.warn("LobbyVisitors: the avatar model failed; the lobby shows no visitors.", error); }
  render() { return this.state.failed ? null : this.props.children; }
}

/** A bubble is at most this wide (its max-w class) and keeps this far from the stage's sides and the nav rail (px). */
const BUBBLE_MAX_W = 220;
const BUBBLE_PAD = 8;
const _b = new THREE.Vector3();
/**
 * Where a bubble stands on the stage: over its speaker, but never past the stage's sides or under the nav rail (final-fix
 * review, floor-0: a visitor's bubble cut by the left edge). drei's own placement, then held inside. Pure but for `_b`.
 */
export function bubbleAt(el: THREE.Object3D, camera: THREE.Camera, size: { width: number; height: number }): [number, number] {
  _b.setFromMatrixPosition(el.matrixWorld).project(camera);
  const x = (_b.x * 0.5 + 0.5) * size.width;
  const y = (0.5 - _b.y * 0.5) * size.height;
  const half = BUBBLE_MAX_W / 2 + BUBBLE_PAD;
  const lo = MARGIN + RAIL_W + half;
  const hi = size.width - half;
  return [lo <= hi ? Math.min(hi, Math.max(lo, x)) : size.width / 2, y];
}

function Bubble({ text, position }: { text: Message; position: [number, number, number] }) {
  useLocale();
  return (
    <Html position={position} center calculatePosition={bubbleAt} zIndexRange={[15, 0]} style={{ pointerEvents: "none" }}>
      <p data-testid="lobby-bubble" className="m-0 w-max max-w-[220px] rounded-2xl border border-line-soft bg-bg-2/90 px-3 py-2 text-[13px] font-medium leading-[18px] text-ink shadow-float">{t(text)}</p>
    </Html>
  );
}

function Visitor({ visit }: { visit: LobbyVisit }) {
  const gltf = useGLTF(FIGURE_URL, false, false);
  const person = useMemo<HumanColleague>(() => ({
    id: visit.id, role: VISITOR_ROLE, department: visit.groupId, responsibility: VISITOR_ROLE, look: visit.look,
    workstation: { position: [0, 0, 0], rotationY: 0 }, baseState: "IDLE",
  }), [visit]);
  const figure = useMemo<Figure>(() => {
    const f = buildFigure(gltf.scene, gltf.animations, person, false);
    hideWhenCulled(f.root, () => f.frozen);
    freezeSkeleton(f.body.skeleton, () => f.frozen);
    return f;
  }, [gltf, person]);
  useEffect(() => {
    for (const a of Object.values(figure.actions)) a.play();
    return () => disposeFigure(figure);
  }, [figure]);

  const mover = useRef<THREE.Group>(null);
  const shadow = useRef<THREE.Mesh>(null);
  const world = useMemo(() => new THREE.Vector3(), []);
  const [says, setSays] = useState<Message | null>(null);
  const [head, setHead] = useState<[number, number, number]>([0, 1.95, 0]);
  const saying = useRef<Message | null>(null);

  useFrame(({ clock, camera }, dt) => {
    const s = useStore.getState();
    const f = frameAt(selectMission(s), s.tMs).visitors.find((v) => v.visit.id === visit.id);
    const g = mover.current;
    if (!f || !g) { if (g) g.visible = false; return; }
    g.visible = true;
    const pose = visitorPose(f, lobbyRoutes(visit, peopleOf(s), s.departments));
    g.position.set(pose.x, 0, pose.z);
    g.rotation.y = pose.yaw;
    g.getWorldPosition(world);
    const seen = inView(camera, clock.elapsedTime, world.x, world.y + 0.9, world.z, CULL_RADIUS_M);
    figure.root.visible = seen;
    if (shadow.current) shadow.current.visible = seen;
    // The bubble follows the line being said, set only when it changes (a state write is a render). While the intro tour
    // plays the scene says nothing (packets/speech.ts `speechOf`, the one rule every bubble reader asks; intro-2 Request 3).
    const line = s.intro === "done" ? pose.speech : null;
    if (line !== saying.current) { saying.current = line; setSays(line); }
    if (line) setHead((h) => (h[0] === pose.x && h[2] === pose.z ? h : [pose.x, 2.05, pose.z]));
    if (!seen) return;
    let lookYaw: number | null = null;
    if (pose.look) {
      const want = Math.atan2(pose.look[0] - pose.x, pose.look[1] - pose.z) - pose.yaw;
      lookYaw = Math.atan2(Math.sin(want), Math.cos(want));
    }
    driveFigure(figure, { pose, state: "IDLE", human: true, clock: clock.elapsedTime, dt: Math.min(dt, 0.1), animate: !s.reducedMotion, lookYaw, viewer: camera.position, far: false, hold: 1 });
  });

  return (
    <>
      <group ref={mover} name={`lobby-visitor-${visit.id}`} visible={false}>
        <primitive object={figure.root} />
        <mesh ref={shadow} position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(1.05, 1.05)} material={footShadowMaterial()} />
      </group>
      {says && <Bubble text={says} position={head} />}
    </>
  );
}

/** What the front desk is saying, as a bubble over her seat; changes only when the line does. */
function DeskReply({ mission }: { mission: Mission }) {
  const [line, setLine] = useState<Message | null>(null);
  const shown = useRef<Message | null>(null);
  useFrame(() => {
    const s = useStore.getState();
    const now = frameAt(mission, s.tMs).visitors;
    const f = now.find((v) => deskReply(v) !== null);
    const next = f ? deskReply(f) : null;
    if (next !== shown.current) { shown.current = next; setLine(next); }
  });
  return line ? <Bubble text={line} position={[FRONT_DESK_SEAT.position[0], 2.0, FRONT_DESK_SEAT.position[2]]} /> : null;
}

/** Who waits on the sofas now, as the list of sittings (changes only when someone sits down or leaves). */
function useWaiting(mission: Mission): LobbyWait[] {
  const [ids, setIds] = useState("");
  useFrame(() => {
    const next = lobbyWaitingAt(mission, SOFAS, useStore.getState().tMs).map((w) => w.id).join("|");
    setIds((prev) => (prev === next ? prev : next));
  });
  return useMemo(() => {
    if (!ids) return [];
    const on = new Set(ids.split("|"));
    return lobbyWaitsOf(mission, SOFAS).filter((w) => on.has(w.id));
  }, [ids, mission]);
}

/**
 * A visitor waiting on a lobby sofa: seated, facing the way the sofa faces. Two side by side turn to each other; one alone is
 * on a call. Same rig as the walking visitors, no foot shadow (the sofa is under them), culled off screen.
 */
function Waiter({ wait }: { wait: LobbyWait }) {
  const seat = LOBBY_WAIT_SEATS[wait.seat];
  const gltf = useGLTF(FIGURE_URL, false, false);
  const person = useMemo<HumanColleague>(() => ({
    id: wait.id, role: VISITOR_ROLE, department: "fpt_shop", responsibility: VISITOR_ROLE, look: wait.look,
    workstation: { position: [seat.x, 0, seat.z], rotationY: seat.yaw }, baseState: "IDLE",
  }), [wait, seat]);
  const figure = useMemo<Figure>(() => {
    const f = buildFigure(gltf.scene, gltf.animations, person, false);
    hideWhenCulled(f.root, () => f.frozen);
    freezeSkeleton(f.body.skeleton, () => f.frozen);
    return f;
  }, [gltf, person]);
  useEffect(() => {
    for (const a of Object.values(figure.actions)) a.play();
    return () => disposeFigure(figure);
  }, [figure]);
  const { pose, lookYaw } = useMemo(() => {
    const mate = LOBBY_WAIT_SEATS[seat.mate];
    // Turned a little towards each other, at a point ahead between them (the table): a full turn to the side twists the chest
    // past where the seated hands can follow.
    const ahead = 2;
    const look: [number, number] | null = wait.alone ? null : [mate.x + Math.sin(seat.yaw) * ahead, mate.z + Math.cos(seat.yaw) * ahead];
    // Side by side, the two turn to each other, hands in front over the lap (a phone or a brochure between them); one alone is
    // on a call. (The rig's "talking" gesture is a standing one: seated, it holds the arm out level.)
    const p: WorkerPose = { x: seat.x, z: seat.z, yaw: seat.yaw, stand: 0, stride: null, activity: wait.alone ? "calling" : "listening", look, carrying: false, speech: null, callPartner: null };
    const want = look ? Math.atan2(look[0] - seat.x, look[1] - seat.z) - seat.yaw : 0;
    return { pose: p, lookYaw: look ? Math.atan2(Math.sin(want), Math.cos(want)) : null };
  }, [seat, wait.alone]);
  const mover = useRef<THREE.Group>(null);
  const world = useMemo(() => new THREE.Vector3(), []);
  // The rig starts in its bind pose with every clip at weight 0: the first drive snaps to the seated clip (no blend from a
  // standing, arms-out figure), even while culled, so the visitor is never seen anything but seated.
  const primed = useRef(false);
  useFrame(({ clock, camera }, dt) => {
    const g = mover.current;
    if (!g) return;
    g.getWorldPosition(world);
    const seen = inView(camera, clock.elapsedTime, world.x, world.y + 0.9, world.z, CULL_RADIUS_M);
    figure.root.visible = seen;
    if (!seen && primed.current) return;
    const animate = primed.current && !useStore.getState().reducedMotion;
    primed.current = true;
    driveFigure(figure, { pose, state: "IDLE", human: true, clock: clock.elapsedTime, dt: Math.min(dt, 0.1), animate, lookYaw, viewer: camera.position, far: false, hold: 1 });
  });
  return (
    <group ref={mover} name={`lobby-waiting-${wait.id}`} position={[seat.x, -SOFA_DROP_M, seat.z]} rotation={[0, seat.yaw, 0]}>
      <primitive object={figure.root} />
    </group>
  );
}

/** Visits on the floor now, as the list of visits (changes only when someone comes or goes). */
function useVisitors(mission: Mission): LobbyVisit[] {
  const [ids, setIds] = useState("");
  useFrame(() => {
    const next = frameAt(mission, useStore.getState().tMs).visitors.map((v: VisitorFrame) => v.visit.id).join("|");
    setIds((prev) => (prev === next ? prev : next));
  });
  return useMemo(() => {
    if (!ids) return [];
    const on = new Set(ids.split("|"));
    return lobbyVisitsOf(mission).filter((v) => on.has(v.id));
  }, [ids, mission]);
}

function Lobby({ mission }: { mission: Mission }) {
  const visits = useVisitors(mission);
  const waits = useWaiting(mission);
  useEffect(() => {
    lifeDebug.lobby = { visitors: visits.length };
  }, [visits]);
  useEffect(() => () => { lifeDebug.lobby = { visitors: 0 }; }, []);
  return (
    <group name="lobby-people" userData={{ floor: 0, level: "full" }}>
      {visits.map((v) => (
        <QuietBoundary key={v.id}>
          <Suspense fallback={null}><Visitor visit={v} /></Suspense>
        </QuietBoundary>
      ))}
      {waits.map((w) => (
        <QuietBoundary key={w.id}>
          <Suspense fallback={null}><Waiter wait={w} /></Suspense>
        </QuietBoundary>
      ))}
      <DeskReply mission={mission} />
    </group>
  );
}

/** Mounted inside the Canvas by LifeLayer: Demo, the ground floor in full view, a rig that can load. */
export function LobbyVisitors() {
  const demo = useStore((s) => s.mode === "demo");
  const mission = useStore(selectMission);
  const full = useFloorView().show[0] === "full";
  if (!demo || !full || figureKind() !== "rigged") return null;
  return <Lobby mission={mission} />;
}
