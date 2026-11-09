/**
 * One person on the floor, on the licensed rig (humanRig.ts): a colleague in their own clothes, a
 * digital worker (AI or automation) in the DW uniform with its status LEDs, staff badge and shoulder
 * icon, and its character (cue and reactions, figureProfile.ts). An automation worker is the same
 * figure; it only never leaves its chair (automation/station.ts). The procedural avatar stays as what shows while the model loads, as the
 * fallback if it cannot load at all (the office never empties because a file is missing, and a failure
 * is reported on the console, not hidden), and as the figure on software renderers, which cannot afford the rig.
 */
import { Component, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import { selectWorkerState, useStore } from "@/engine/store";
import { personFloor } from "./liveAnchor";
import { poseNow } from "./encounters";
import { figurePending } from "./figureGate";
import { buildFigure, disposeFigure, driveFigure, FIGURE_URL } from "./humanRig";
import { isHuman, type Person } from "./people";
import { usePartnerOf, useWorkerState } from "./useSceneState";
import { localYawTo, workerAnchor } from "./anchors";
import { footShadowMaterial, WorkerAvatar } from "./WorkerAvatar";
import { geo } from "./sceneMaterials";
import { useFigureHandlers } from "./figurePointer";
import { followFocus } from "./followFocus";
import { inStream } from "./streams";
import { freezeSkeleton, hideWhenCulled, inView } from "./viewCull";
import { badgeOf } from "./figureShaderBadge";
import { cameraPixel, tickLeds } from "./figureShaderLed";
import { bidReaction, cueNow, isProminent, towardsYaw } from "./figureProfileCue";
import { roleOf, staffNoOf } from "./figureProfileRole";

class FigureBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.warn("PersonFigure: the avatar model failed; using the procedural avatar.", error); }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

const FAR_M = 24;
/**
 * Hair, ears and glasses are drawn near by only: from this size on screen (metres per drawn pixel; a head about 28
 * px tall) and back off past HAIR_OFF_M_PER_PX, so it never flips on the edge. Beyond, the hair is painted on the
 * scalp (figureShader.ts) and a person is one draw call.
 */
const HAIR_ON_M_PER_PX = 0.0086;
const HAIR_OFF_M_PER_PX = 0.0102;
/** A figure is kept animated while any part of this sphere around it is on screen: a person, their shadow, a raised arm. */
const CULL_RADIUS_M = 2.4;

/**
 * Every tier draws the rig (Gate 6B: the degraded tier's procedural figures read as mannequins); the
 * tiers only change its cost. The nearest NEAR_COUNT people on screen, and whoever the visitor or the
 * story is on, are driven in full every frame; the rest keep the same look on a cheaper drive: seated
 * at the desk, their pose is recomputed every few frames and held (skeleton and matrices frozen) in
 * between, with no arm work. Lite tiers (low, degraded) hold them longer; Smooth ("Mượt", a fixed light
 * profile) passes its own `drive` (adaptiveQuality.renderProfile): fewer driven every frame, held longer.
 */
const NEAR_COUNT = 12;
const HOLD_FRAMES = 4;
const HOLD_FRAMES_LITE = 8;

/** How many of the nearest on-screen people are driven every frame, and how long the others hold a pose (frames). */
export interface FigureDrive { near: number; hold: number }

/** The on-screen distances reported this frame, and the cut-off computed from last frame's. */
const budget = { frame: Number.NaN, cutoff: Number.POSITIVE_INFINITY, seen: [] as number[] };

/** Distance beyond which a figure is not among the nearest `n` (Infinity when there are no more than `n`). */
function nearCutoff(distances: number[], n: number): number {
  if (distances.length <= n) return Number.POSITIVE_INFINITY;
  distances.sort((a, b) => a - b);
  return distances[n - 1];
}

/** Report a visible figure's distance for this frame; returns the near cut-off from the frame before. */
function reportDistance(frame: number, d: number, near: number): number {
  if (frame !== budget.frame) {
    budget.cutoff = nearCutoff(budget.seen, near);
    budget.seen.length = 0;
    budget.frame = frame;
  }
  budget.seen.push(d);
  return budget.cutoff;
}

const _world = new THREE.Vector3();

function RiggedFigure({ person, lite, drive }: { person: Person; lite: boolean; drive?: FigureDrive }) {
  const gltf = useGLTF(FIGURE_URL, false, false);
  const state = useWorkerState(person.id);
  const offline = state === "OFFLINE";
  const mode = useStore((s) => s.mode);
  const missions = useStore((s) => s.missions);
  const roster = useStore((s) => s.workers);
  // A digital worker's badge and shoulder icon, from the data only (figureProfileRole.ts): nothing in Live Mode.
  const badge = useMemo(() => (isHuman(person) ? null : badgeOf(roleOf(person, { mode, missions, workers: roster }), staffNoOf(person, { mode, missions, workers: roster }))), [person, mode, missions, roster]);
  const figure = useMemo(() => {
    const f = buildFigure(gltf.scene, gltf.animations, person, offline, badge);
    hideWhenCulled(f.root, () => f.frozen);
    freezeSkeleton(f.body.skeleton, () => f.frozen);
    return f;
  }, [gltf, person, offline, badge]);
  // Started here, not when built: StrictMode runs this cleanup once, and a stopped action stays stopped.
  useEffect(() => {
    for (const a of Object.values(figure.actions)) a.play();
    return () => disposeFigure(figure);
  }, [figure]);
  const mover = useRef<THREE.Group>(null);
  const shadow = useRef<THREE.Mesh>(null);
  const partnerId = usePartnerOf(person.id);
  const humans = useStore((s) => s.humans);
  const partnerYaw = useRef<number | null>(null);
  useEffect(() => {
    const p = partnerId ? [...roster, ...humans].find((x) => x.id === partnerId) : undefined;
    partnerYaw.current = p ? localYawTo(person, workerAnchor(p).head) : null;
  }, [partnerId, roster, humans, person]);
  const human = isHuman(person);
  const aim = useRef<{ id: string | null; yaw: number | null }>({ id: null, yaw: null });

  useFrame(({ clock, camera, size, viewport }, dt) => {
    const s = useStore.getState();
    const px = cameraPixel(camera, size.height * viewport.dpr);
    tickLeds({ seconds: clock.elapsedTime, reducedMotion: s.reducedMotion, icons: s.display.emblems, ...px });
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
    const dist = camera.position.distanceTo(_world);
    const cutoff = reportDistance(clock.elapsedTime, dist, drive?.near ?? NEAR_COUNT);
    const story = s.selectedWorkerId === person.id || s.hoveredWorkerId === person.id || followFocus.id === person.id || inStream(s, person.id) || selectWorkerState(s, person.id) === "FAILED";
    // A digital worker's character (figureProfile.ts): its cue, and one of the three slots for an arm gesture.
    const cue = cueNow(s, person);
    const granted = bidReaction(clock.elapsedTime, isProminent(cue) && !s.reducedMotion && dist <= FAR_M ? { id: person.id, relevant: story, dist } : null);
    // Up and about (walking, getting up or sitting down, standing somewhere: an encounter or office life) is motion the eye
    // follows: driven in full every frame at any distance, in every tier including Smooth, never held between updates.
    const moving = pose !== null && (pose.activity !== "desk" || pose.stand > 0);
    // Near, in the story, reacting or moving: every frame. Beyond the nearest few: held between updates. Far: no posture or arm work either.
    const near = returning || story || granted || moving || (figure.character.kind !== null && dist <= FAR_M) || dist <= cutoff;
    driveFigure(figure, {
      pose,
      state: selectWorkerState(s, person.id),
      human,
      clock: clock.elapsedTime,
      dt: Math.min(dt, 0.1),
      animate: !s.reducedMotion,
      lookYaw,
      viewer: camera.position,
      far: !near && dist > FAR_M,
      hold: near ? 1 : drive?.hold ?? (lite ? HOLD_FRAMES_LITE : HOLD_FRAMES),
      cue,
      granted,
      towardsYaw: towardsYaw(s, person, cue.towards, aim.current),
    });
    const mPerPx = px.pxPerDepth * dist + px.pxFlat;
    figure.hair.visible = figure.hair.visible ? mPerPx <= HAIR_OFF_M_PER_PX : mPerPx <= HAIR_ON_M_PER_PX;
  });

  // Click: go to the person and open their profile. Hover: their LED card. Right-click / long press: the figure menu.
  const handlers = useFigureHandlers(person.id);

  return (
    <group ref={mover} name={`worker-${person.id}`} userData={{ floor: personFloor(person).floor }}>
      <primitive object={figure.root} />
      <mesh ref={shadow} visible={false} position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(1.05, 1.05)} material={footShadowMaterial()} />
      {/* The hit target: testing a skinned mesh per pointer move would cost more than rendering it. */}
      <mesh visible={false} position={[0, 0.9, 0.2]} geometry={geo.cylinder(0.36, 0.36, 1.85, 8)} {...handlers} />
    </group>
  );
}

/**
 * `simple`: the procedural figure, for software renderers only. `lite` (the low and degraded tiers):
 * the same rig, cheaper (see RiggedFigure); `drive` overrides how many are driven every frame and how
 * long the rest hold (Smooth). Body shadows off when `shadows` is off.
 */
export function PersonFigure({ person, simple, lite = false, shadows = true, drive }: { person: Person; simple: boolean; lite?: boolean; shadows?: boolean; drive?: FigureDrive }) {
  const model = useModelState();
  const fallback = <WorkerAvatar worker={person} shadows={shadows} />;
  if (simple || model === "missing") return fallback;
  // Standing in while the model is probed or loaded: counted, so the intro's warm-up waits for the rigged figure (figureGate.ts).
  const waiting = <Waiting>{fallback}</Waiting>;
  if (model !== "ok") return waiting;
  return (
    <FigureBoundary fallback={fallback}>
      <Suspense fallback={waiting}>
        <RiggedFigure person={person} lite={lite} drive={drive} />
      </Suspense>
    </FigureBoundary>
  );
}

/** A stand-in counted as waiting for its rigged figure while it is mounted. */
function Waiting({ children }: { children: ReactNode }) {
  useLayoutEffect(() => { figurePending(1); return () => figurePending(-1); }, []);
  return children;
}

type ModelState = "unknown" | "ok" | "missing";
let modelState: ModelState = "unknown";
let modelProbe: Promise<ModelState> | null = null;

/**
 * Is the model there at all? Asked once for the whole office, before any figure tries to load it: a
 * checkout without the file (it is not in the repository) otherwise threw one load error per person,
 * every time the tier came back up. The dev server answers a missing file with the app's HTML page,
 * so an HTML answer counts as missing. Missing ⇒ one warning, and everyone keeps the procedural figure.
 */
function probeModel(): Promise<ModelState> {
  // Counted as loading (three's default loading manager, which drei's useProgress reads): the intro's warm-up waits for it
  // and for the model load it leads to, so the people's rigged figures arrive before the tour moves, never mid-tour
  // (final-look: with the people built after the first frame, the probe was still out when the scene looked settled).
  const tracked = typeof window !== "undefined" && !modelProbe;
  if (tracked) THREE.DefaultLoadingManager.itemStart(`${FIGURE_URL}#probe`);
  modelProbe ??= fetch(FIGURE_URL, { method: "HEAD" })
    .then((r) => r.ok && !(r.headers.get("content-type") ?? "").includes("text/html"))
    .catch(() => false)
    .then((ok) => {
      if (!ok) console.warn(`PersonFigure: the avatar model ${FIGURE_URL} is not available; every figure uses the procedural avatar.`);
      modelState = ok ? "ok" : "missing";
      return modelState;
    })
    .finally(() => { if (tracked) THREE.DefaultLoadingManager.itemEnd(`${FIGURE_URL}#probe`); });
  return modelProbe;
}

function useModelState(): ModelState {
  const [state, setState] = useState(modelState);
  useEffect(() => {
    if (state !== "unknown") return;
    let live = true;
    void probeModel().then((s) => { if (live) setState(s); });
    return () => { live = false; };
  }, [state]);
  return state;
}
