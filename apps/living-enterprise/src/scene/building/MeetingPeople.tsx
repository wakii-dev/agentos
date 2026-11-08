/**
 * Colleagues in the glass meeting rooms while a mission runs (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều").
 * `meetingsAt` (demo/meetings.ts) says which rooms are in session and who sits where; the seats are the rooms' real chairs
 * (./meetingRooms.ts). Each attendee is one figure on the same licensed rig as the lobby's visitors, seated and facing the table,
 * built when the session starts and freed when it ends. Demo only, and only on a floor drawn in full: Live has no
 * such colleagues, and where the rig cannot load the rooms stay empty rather than show a wrong figure.
 */
import { Component, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import type { HumanColleague, Mission } from "@/domain/types";
import { meetingsAt, meetingsOf, type Attendee, type Meeting } from "@/demo/meetings";
import { floorY, type FloorIndex } from "@/engine/levels";
import { selectMission, useStore } from "@/engine/store";
import type { Message } from "@/i18n";
import { buildFigure, driveFigure, FIGURE_URL, type Figure } from "../humanRig";
import { figureKind } from "../figureProfile";
import { geo } from "../sceneMaterials";
import { footShadowMaterial } from "../WorkerAvatar";
import { freezeSkeleton, hideWhenCulled, inView } from "../viewCull";
import { keepsZ, type FloorView } from "./floorView";
import { MEETING_ROOMS, MEETING_SPOTS, type RoomSeat } from "./meetingRooms";

const CULL_RADIUS_M = 2.0;
const GUEST: Message = { vi: "Đồng nghiệp", en: "Colleague" };
/** Seated figures hold their pose this many frames between updates: a meeting is quiet, and the rooms are seldom near the lens. */
const HOLD_FRAMES = 6;

class QuietBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.warn("MeetingPeople: the avatar model failed; the meeting rooms stay empty.", error); }
  render() { return this.state.failed ? null : this.props.children; }
}

function Guest({ attendee, seat }: { attendee: Attendee; seat: RoomSeat }) {
  const gltf = useGLTF(FIGURE_URL, false, false);
  const person = useMemo<HumanColleague>(() => ({
    id: attendee.id, role: GUEST, department: "executive", responsibility: GUEST, look: attendee.look,
    workstation: { position: [seat.x, 0, seat.z], rotationY: seat.yaw }, baseState: "IDLE",
  }), [attendee, seat]);
  const figure = useMemo<Figure>(() => {
    const f = buildFigure(gltf.scene, gltf.animations, person, false);
    hideWhenCulled(f.root, () => f.frozen);
    freezeSkeleton(f.body.skeleton, () => f.frozen);
    return f;
  }, [gltf, person]);
  useEffect(() => {
    for (const a of Object.values(figure.actions)) a.play();
    return () => { figure.mixer.stopAllAction(); figure.material.dispose(); };
  }, [figure]);
  const world = useMemo(() => new THREE.Vector3(), []);
  const mover = useRef<THREE.Group>(null);
  useFrame(({ clock, camera }, dt) => {
    const g = mover.current;
    if (!g) return;
    g.getWorldPosition(world);
    const seen = inView(camera, clock.elapsedTime, world.x, world.y + 0.9, world.z, CULL_RADIUS_M);
    figure.root.visible = seen;
    if (!seen) return;
    const reduced = useStore.getState().reducedMotion;
    driveFigure(figure, { pose: null, state: "IDLE", human: true, clock: clock.elapsedTime, dt: Math.min(dt, 0.1), animate: !reduced, lookYaw: null, viewer: camera.position, far: false, hold: HOLD_FRAMES });
  });
  return (
    <group ref={mover} name={`meeting-guest-${attendee.id}`} position={[seat.x, 0, seat.z]} rotation={[0, seat.yaw, 0]}>
      <primitive object={figure.root} />
      <mesh position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(1.0, 1.0)} material={footShadowMaterial()} />
    </group>
  );
}

/** The sessions in progress on the floors drawn in full, as a list that changes only when a session starts or ends. */
function useSessions(mission: Mission, floors: readonly FloorIndex[]): Meeting[] {
  const [key, setKey] = useState("");
  const want = floors.join(",");
  useFrame(() => {
    const next = meetingsAt(mission, MEETING_ROOMS, useStore.getState().tMs).map((m) => `${m.roomId}@${m.from}`).join("|");
    setKey((prev) => (prev === next ? prev : next));
  });
  return useMemo(() => {
    if (!key || !want) return [];
    const on = new Set(key.split("|"));
    const onFloor = new Set(want.split(",").map(Number));
    return meetingsOf(mission, MEETING_ROOMS).filter((m) => on.has(`${m.roomId}@${m.from}`) && onFloor.has(MEETING_SPOTS.find((s) => s.id === m.roomId)?.floor ?? -1));
  }, [key, want, mission]);
}
function Sessions({ mission, view }: { mission: Mission; view: FloorView }) {
  const floors = ([0, 1, 2] as const).filter((f) => view.show[f] === "full");
  const sessions = useSessions(mission, floors);
  return (
    <>
      {sessions.map((m) => {
        const spot = MEETING_SPOTS.find((s) => s.id === m.roomId);
        if (!spot) return null;
        return (
          <group key={`${m.roomId}@${m.from}`} name={`meeting-${m.roomId}`} position={[0, floorY(spot.floor), 0]} userData={{ floor: spot.floor, level: "full" }}>
            {m.attendees.map((a) => {
              const seat = spot.seatAt[a.seat];
              if (!seat || !keepsZ(view, spot.floor, seat.z)) return null;
              return <QuietBoundary key={a.id}><Suspense fallback={null}><Guest attendee={a} seat={seat} /></Suspense></QuietBoundary>;
            })}
          </group>
        );
      })}
    </>
  );
}

/** Mounted with the interiors: Demo, a rig that can load; each floor in full view shows its own rooms. */
export function MeetingPeople({ view }: { view: FloorView }) {
  const demo = useStore((s) => s.mode === "demo");
  const mission = useStore(selectMission);
  if (!demo || figureKind() !== "rigged") return null;
  return <Sessions mission={mission} view={view} />;
}
